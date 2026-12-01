"""Checks of the workflow: config, the Slurm client's arguments, the Cellpose command, the staging of
images in wrapper.py, the image, and container runs compared with a reference run of Cellpose 4.2.1.1.

Test data (tests/data, see its README): Cellpose's own test images as OME-TIFF (2d/in, 3d/in) and the
masks Cellpose 4.2.1.1's command line writes for the original files with the default model cpsam_v2
(2d/expected, 3d/expected with --do_3D), run on the CPU in the image.
"""
import sys
from pathlib import Path, PurePosixPath

import numpy as np
import pytest
import tifffile
import yaml

from bilayers_auto.cli import main
from bilayers_auto.contract import add_omero_metadata, slurm_argv
from bilayers_auto.conversion import ZARR, convert
from bilayers_auto.spec import BilayersSpec

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config.yaml"
DATA = Path(__file__).parent / "data"
MODELS = ["cpsam_v2", "cpsam", "cpdino", "cpdino-vitb"]

sys.path.insert(0, str(ROOT))
import wrapper  # noqa: E402


def test_config_is_valid_for_bilayers_and_slurm():
    assert main(["validate", str(CONFIG), "--slurm"]) == 0


def test_slurm_arguments_resolve_to_the_values():
    args = slurm_argv(CONFIG, PurePosixPath("/"), pretrained_model="cpdino", channels="1,0", do_3D=True, diameter=25)
    values = BilayersSpec(CONFIG).parse_args(args)
    assert values.inputs["input_folder"] == Path("/data/in") and values.outputs["output_folder"] == Path("/data/out")
    assert values.params["pretrained_model"] == "cpdino" and values.params["channels"] == "1,0"
    assert values.params["do_3D"] is True and values.params["diameter"] == 25
    assert values.params["use_gpu"] is True and values.params["flow_threshold"] == 0.4


def test_defaults_are_cellposes():
    """The defaults are those of Cellpose's command line (cellpose/cli.py at v4.2.1.1)."""
    defaults = {p["name"]: p["default"] for p in yaml.safe_load(CONFIG.read_text())["parameters"]}
    assert defaults["pretrained_model"] == "cpsam_v2" and defaults["diameter"] == 0  # None: no rescaling
    assert defaults["flow_threshold"] == 0.4 and defaults["cellprob_threshold"] == 0
    assert defaults["min_size"] == 15 and defaults["niter"] == 0 and defaults["batch_size"] == 8
    assert defaults["stitch_threshold"] == 0 and defaults["anisotropy"] == 1 and defaults["flow3D_smooth"] == 0
    assert not any(defaults[name] for name in ("do_3D", "augment", "no_norm", "no_resample", "exclude_on_edges"))


def test_model_options_are_the_built_in_models_in_the_image():
    [model] = [p for p in yaml.safe_load(CONFIG.read_text())["parameters"] if p["name"] == "pretrained_model"]
    assert [option["value"] for option in model["options"]] == MODELS
    checksums = (ROOT / "cellpose-models.sha256").read_text().split()
    assert checksums[1::2] == MODELS and all(len(digest) == 64 for digest in checksums[::2])


def test_cellpose_command_is_its_cli_without_the_wrapper_parameters():
    spec = BilayersSpec(CONFIG)
    values = spec.parse_args(slurm_argv(CONFIG, PurePosixPath("/"), channels="0", do_3D=True, use_gpu=False))
    values.params["channels"] = ""  # as the hook does
    argv = spec.command(values)
    assert argv[:7] == ["/opt/cellpose/bin/python", "-m", "cellpose", "--verbose", "--save_tif", "--no_npy", "--dir"]
    assert "--do_3D" in argv and "--use_gpu" not in argv and "--channels" not in argv
    assert Path(argv[argv.index("--savedir") + 1]) == Path("/data/out") and argv[argv.index("--pretrained_model") + 1] == "cpsam_v2"


def test_channels_are_parsed():
    assert wrapper.parse_channels("") is None and wrapper.parse_channels(None) is None
    assert wrapper.parse_channels("1") == [1] and wrapper.parse_channels(" 2, 0 ") == [2, 0]
    for bad in ("a", "0,1,2,3", "1,1", "-1"):
        with pytest.raises(ValueError):
            wrapper.parse_channels(bad)


def _staged(tmp_path, image, channels=None, three_d=False):
    staged = tmp_path / "staged"
    staged.mkdir(exist_ok=True)
    plan = wrapper.stage(image, staged, channels, three_d)
    return plan, {key: tifffile.imread(staged / f"{name}.tif") for key, name in plan.pieces.items()}


def test_2d_images_are_staged_as_cellpose_reads_the_originals(tmp_path):
    """RGB as YXC (Cellpose reads the PNG/TIFF so), grayscale as YX, under the image's own name."""
    rgb = tifffile.imread(DATA / "2d/in/rgb_2D_tif.ome.tif")  # CYX
    plan, pieces = _staged(tmp_path, DATA / "2d/in/rgb_2D_tif.ome.tif")
    assert plan.pieces == {(0, 0): "rgb_2D_tif"} and np.array_equal(pieces[(0, 0)], np.moveaxis(rgb, 0, -1))
    plan, pieces = _staged(tmp_path, DATA / "2d/in/gray_2D.ome.tif")
    assert pieces[(0, 0)].shape == (677, 677)
    plan, pieces = _staged(tmp_path, DATA / "2d/in/rgb_2D_tif.ome.tif", channels=[2, 0])
    assert np.array_equal(pieces[(0, 0)], np.moveaxis(rgb[[2, 0]], 0, -1))


def test_3d_images_are_staged_zyxc_padded_to_three_channels(tmp_path):
    czyx = tifffile.imread(DATA / "3d/in/rgb_3D.ome.tif")
    plan, pieces = _staged(tmp_path, DATA / "3d/in/rgb_3D.ome.tif", three_d=True)
    staged = pieces[(0, None)]
    assert plan.three_d and staged.shape == (75, 75, 75, 3)
    assert np.array_equal(staged[..., :2], np.moveaxis(czyx, 0, -1)) and not staged[..., 2].any()
    plan, pieces = _staged(tmp_path, DATA / "3d/in/gray_3D.ome.tif", three_d=True)
    assert pieces[(0, None)].shape == (75, 75, 75)


def test_time_points_and_planes_are_split_and_stacked_back(tmp_path):
    """T=2, Z=3 in 2-D: six pieces; their masks are stacked to TZYX with the input's pixel sizes."""
    image = tmp_path / "tz.ome.tif"
    data = np.random.default_rng(0).integers(0, 255, (2, 3, 1, 16, 20), dtype=np.uint8)  # TZCYX
    tifffile.imwrite(image, data, ome=True, metadata={"axes": "TZCYX", "PhysicalSizeX": 0.5, "PhysicalSizeY": 0.5,
                                                      "PhysicalSizeZ": 2.0})
    plan, pieces = _staged(tmp_path, image)
    assert len(pieces) == 6 and plan.pieces[(1, 2)] == "tz__t0001_z0002" and pieces[(1, 2)].shape == (16, 20)
    masks, out = tmp_path / "masks", tmp_path / "out"
    masks.mkdir(), out.mkdir()
    for (t, z), name in plan.pieces.items():
        tifffile.imwrite(masks / f"{name}_cp_masks.tif", np.full((16, 20), 10 * t + z, np.uint16))
    dest = wrapper.assemble(plan, masks, out)
    assert dest.name == "tz_cp_masks.ome.tif"
    with tifffile.TiffFile(dest) as tiff:
        assert tiff.series[0].axes == "TZYX" and tiff.series[0].shape == (2, 3, 16, 20)
        stack = tiff.series[0].asarray()
        assert wrapper.physical_sizes(tiff)["PhysicalSizeZ"] == 2.0
    assert stack[1, 2, 0, 0] == 12 and stack[0, 1, 5, 5] == 1

    plan3d, pieces3d = _staged(tmp_path, image, three_d=True)  # 3-D: one piece per time point
    assert sorted(plan3d.pieces) == [(0, None), (1, None)] and pieces3d[(0, None)].shape == (3, 16, 20)


def test_single_plane_masks_keep_cellposes_output(tmp_path):
    plan, _ = _staged(tmp_path, DATA / "2d/in/gray_2D.ome.tif")
    masks, out = tmp_path / "masks", tmp_path / "out"
    masks.mkdir(), out.mkdir()
    labels = np.random.default_rng(1).integers(0, 50, (677, 677)).astype(np.uint16)
    tifffile.imwrite(masks / "gray_2D_cp_masks.tif", labels)
    with tifffile.TiffFile(wrapper.assemble(plan, masks, out)) as tiff:
        assert tiff.series[0].axes == "YX" and np.array_equal(tiff.series[0].asarray(), labels)


def test_dockerfile_runs_the_wrapper_as_slurm_expects():
    text = (ROOT / "Dockerfile").read_text()
    assert 'ENTRYPOINT ["python", "/app/wrapper.py"]' in text
    assert all(line.split()[1].startswith("docker.io/") for line in text.splitlines() if line.startswith("FROM"))
    assert not any(line.startswith("USER") for line in text.splitlines())
    requirements = (ROOT / "requirements-tool.txt").read_text()
    assert "cellpose==4.2.1.1" in requirements and "torch==" in requirements


def test_no_biaflows_descriptor():
    assert not (ROOT / "descriptor.json").exists() and not (ROOT / "descriptor.yaml").exists()


def export_like(source: Path, folder: Path) -> Path:
    """The test images as OME-Zarr with the "omero" rendering block, as the Slurm client exports them."""
    folder.mkdir(parents=True)
    for image in sorted(source.iterdir()):
        with tifffile.TiffFile(image) as tiff:
            series = tiff.series[0]
            channels = series.shape[series.axes.index("C")] if "C" in series.axes else 1
        [store] = convert(image, folder, ZARR)
        add_omero_metadata(store, channels=channels)
    return folder


def _engine():
    from bilayers_auto.container_test import detect_runtime

    try:
        return detect_runtime()
    except RuntimeError:
        return None


@pytest.mark.container
@pytest.mark.skipif(_engine() is None, reason="Docker is not running")
def test_container_like_slurm(tmp_path):
    """On the CPU (no GPU in the test run): the default use_gpu falls back to it."""
    from bilayers_auto.container_test import container_test

    container_test(CONFIG, sample=DATA / "2d/in", expected=DATA / "2d/expected", keep=tmp_path / "2d")
    container_test(CONFIG, sample=export_like(DATA / "2d/in", tmp_path / "zarr-in"), expected=DATA / "2d/expected",
                   build=False, keep=tmp_path / "zarr")
    container_test(CONFIG, sample=DATA / "3d/in", expected=DATA / "3d/expected", build=False,
                   params={"do_3D": True}, keep=tmp_path / "3d")
