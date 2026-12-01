"""bilayers container entrypoint for Cellpose 4.2.1.1 (Cellpose-SAM, CellposeDINO).

bilayers_auto resolves the values the Slurm client passes (config.yaml), converts OME-Zarr to OME-TIFF
(Cellpose reads TIFF) and writes the RO-Crate. ``tool`` runs Cellpose's own command line
(``exec_function.cli_command``, ``python -m cellpose --dir ... --savedir ...``) once on all images,
after staging them, because Cellpose guesses the axes of what it reads:

- each image is read with its axes (OME-TIFF: TCZYX) and the chosen ``channels`` (at most three;
  default the first three) are kept;
- it is split into the pieces Cellpose segments: one per time point for 3-D (``do_3D``, or a
  ``stitch_threshold``), one per time point and Z plane otherwise; a piece is staged as YX / YXC
  (2-D) or ZYX / ZYXC (3-D, channels padded to three with zeros, as Cellpose itself pads them), the
  layouts Cellpose's readers recognise;
- the masks of the pieces are stacked back to the image's time points and Z planes and written as
  ``<name>_cp_masks.ome.tif`` with the input's pixel sizes.

An image that is a single piece (2-D, or a Z stack segmented in 3-D) is staged under its own name, so its
masks are exactly what Cellpose's command line writes for it.
"""
import copy
import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import tifffile

from bilayers_auto import run
from bilayers_auto.conversion import find_images, image_stem

CONFIG = Path(__file__).with_name("config.yaml")
WRAPPER_ONLY = ("channels",)  # parameters the hook uses; not Cellpose flags
MASKS_SUFFIX = "_cp_masks"  # Cellpose's default suffix when --savedir differs from --dir

logger = logging.getLogger("cellpose_wrapper")


def parse_channels(text) -> list[int] | None:
    """``"0,2"`` -> ``[0, 2]``; empty -> None (the first three channels)."""
    text = str(text or "").strip()
    if not text:
        return None
    try:
        channels = [int(part) for part in text.replace(";", ",").split(",") if part.strip()]
    except ValueError:
        raise ValueError(f"channels must be comma-separated channel numbers (0-based), got {text!r}") from None
    if not 1 <= len(channels) <= 3 or min(channels) < 0 or len(set(channels)) != len(channels):
        raise ValueError(f"channels: one to three different channel numbers (0-based), got {text!r}")
    return channels


def to_tczyx(data: np.ndarray, axes: str) -> np.ndarray:
    """The array with axes T, C, Z, Y, X (missing axes added, RGB samples as channels)."""
    axes = axes.upper().replace("S", "C")
    unknown = [axis for axis in axes if axis not in "TCZYX"]
    if len(unknown) == 1 and unknown[0] in "QI" and "Z" not in axes:  # a plain TIFF stack: planes are Z
        axes = axes.replace(unknown[0], "Z")
    elif unknown or len(set(axes)) != len(axes) or not {"Y", "X"} <= set(axes):
        raise ValueError(f"cannot interpret image axes {axes!r}")
    for axis in "TCZYX":
        if axis not in axes:
            data, axes = data[np.newaxis], axis + axes
    return np.transpose(data, [axes.index(axis) for axis in "TCZYX"])


def physical_sizes(tiff: tifffile.TiffFile) -> dict:
    """PhysicalSize{X,Y,Z}(+Unit) of an OME-TIFF, as tifffile's OME writer takes them."""
    if not tiff.ome_metadata:
        return {}
    image = tifffile.xml2dict(tiff.ome_metadata).get("OME", {}).get("Image", {})
    pixels = (image[0] if isinstance(image, list) else image).get("Pixels", {})
    return {key: pixels[key] for key in ("PhysicalSizeX", "PhysicalSizeXUnit", "PhysicalSizeY", "PhysicalSizeYUnit",
                                         "PhysicalSizeZ", "PhysicalSizeZUnit") if key in pixels}


@dataclass
class Plan:
    """How one input image was split into staged pieces, to stack their masks back."""

    stem: str
    shape_tz: tuple[int, int]  # time points, Z planes of the input
    three_d: bool
    pieces: dict[tuple[int, int | None], str] = field(default_factory=dict)  # (t, z or None) -> staged name
    sizes: dict = field(default_factory=dict)


def stage(image: Path, staged: Path, channels: list[int] | None, three_d: bool) -> Plan:
    """Write the pieces of ``image`` that Cellpose segments into ``staged`` (see the module docstring)."""
    with tifffile.TiffFile(image) as tiff:
        series = tiff.series[0]
        data, sizes = to_tczyx(series.asarray(), series.axes), physical_sizes(tiff)
    n_t, n_c, n_z = data.shape[:3]
    selected = channels if channels is not None else list(range(min(n_c, 3)))
    if max(selected) >= n_c:
        raise ValueError(f"{image.name}: channels {selected} requested, the image has {n_c}")
    data = data[:, selected]
    if three_d and n_z == 1:
        logger.warning("%s has one Z plane: segmented in 2-D", image.name)
    three_d = three_d and n_z > 1
    if three_d and len(selected) > 1 and n_z <= 3:
        raise ValueError(f"{image.name}: 3-D segmentation of several channels needs more than 3 Z planes "
                         f"(Cellpose takes the smallest axis as channels)")
    plan = Plan(image_stem(image), (n_t, n_z), three_d, sizes=sizes)
    keys = [(t, None) for t in range(n_t)] if three_d else [(t, z) for t in range(n_t) for z in range(n_z)]
    for t, z in keys:
        name = plan.stem if len(keys) == 1 else f"{plan.stem}__t{t:04d}" + ("" if z is None else f"_z{z:04d}")
        piece = data[t] if z is None else data[t, :, z]  # CZYX or CYX
        if piece.shape[0] == 1:
            piece = piece[0]  # ZYX / YX
        else:
            piece = np.moveaxis(piece, 0, -1)  # ZYXC / YXC
            if z is None and piece.shape[-1] < 3:
                piece = np.concatenate([piece, np.zeros((*piece.shape[:-1], 3 - piece.shape[-1]), piece.dtype)], -1)
        tifffile.imwrite(staged / f"{name}.tif", piece, photometric="minisblack")
        plan.pieces[(t, z)] = name
    logger.info("Staged %s: T=%d Z=%d channels %s, %s, %d piece(s)", image.name, n_t, n_z, selected,
                "3-D" if three_d else "2-D", len(keys))
    return plan


def assemble(plan: Plan, masks: Path, out: Path) -> Path:
    """Stack the pieces' masks to the input's T and Z and write ``<stem>_cp_masks.ome.tif``."""
    arrays = {}
    for key, name in plan.pieces.items():
        path = masks / f"{name}{MASKS_SUFFIX}.tif"
        if not path.exists():
            raise FileNotFoundError(f"Cellpose wrote no masks for {name} ({path.name})")
        arrays[key] = tifffile.imread(path)
    n_t, n_z = plan.shape_tz
    dtype = np.result_type(*[array.dtype for array in arrays.values()])
    planes = [arrays[(t, None)] if plan.three_d else np.stack([arrays[(t, z)] for z in range(n_z)])
              for t in range(n_t)]
    stack = np.stack(planes).astype(dtype, copy=False)  # TZYX
    axes = ("T" if n_t > 1 else "") + ("Z" if n_z > 1 else "") + "YX"
    stack = stack.reshape([size for size, axis in zip(stack.shape, "TZYX") if axis in axes])
    sizes = {key: value for key, value in plan.sizes.items() if "Z" in axes or not key.startswith("PhysicalSizeZ")}
    dest = out / f"{plan.stem}{MASKS_SUFFIX}.ome.tif"
    tifffile.imwrite(dest, stack, ome=True, photometric="minisblack", compression="zlib",
                     metadata={"axes": axes, "Name": dest.name, **sizes})
    logger.info("Wrote %s: %s %s, %d objects", dest.name, axes, stack.shape, len(np.unique(stack)) - 1)
    return dest


def tool(ctx) -> None:
    params = ctx.params
    three_d = bool(params["do_3D"]) or float(params["stitch_threshold"]) > 0
    channels = parse_channels(params.get("channels"))
    staged, masks = ctx.workdir / "staged", ctx.workdir / "masks"
    staged.mkdir(parents=True, exist_ok=True)
    masks.mkdir(parents=True, exist_ok=True)
    images = find_images(ctx.inputs["input_folder"])
    if not images:
        raise FileNotFoundError(f"no images in {ctx.inputs['input_folder']}")
    plans = [stage(image, staged, channels, three_d) for image in images]

    values = copy.deepcopy(ctx.tool_values())
    values.inputs["input_folder"], values.outputs["output_folder"] = staged, masks
    for name in WRAPPER_ONLY:
        values.params[name] = ""  # left off the command line
    argv = ctx.spec.command(values)
    logger.info("Running: %s", " ".join(argv))
    # Cellpose's --verbose logs to ~/.cellpose/run.log: keep that out of the caller's home
    subprocess.run(argv, check=True, env={**os.environ, "HOME": str(ctx.workdir)})

    out = ctx.outputs["output_folder"]
    out.mkdir(parents=True, exist_ok=True)
    for plan in plans:
        assemble(plan, masks, out)


if __name__ == "__main__":
    raise SystemExit(run(spec=CONFIG, tool=tool))
