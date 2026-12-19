# How this repository was generated

Created on 2026-12-01 from [Cellpose](https://github.com/mouseland/cellpose), release v4.2.1.1 (a
Python package with a command line, `python -m cellpose`). It followed the `create-bilayers-container`
procedure of [bilayers-auto-container](https://github.com/NL-BioImaging/bilayers-auto-container), with
AI assistance (Claude Code). Choices made with the user: all four built-in models, PyTorch with CUDA
and a CPU fallback, Cellpose's own test data, and the image published to Docker Hub `cellularimagingcf`
by the Release workflow. The repository is for github.com/Cellular-Imaging-Amsterdam-UMC.

## Tasks performed

| Change | What it does |
|---|---|
| `config.yaml` | Written from `cellpose/cli.py` at v4.2.1.1. The input is `--dir`: TIFF, because Cellpose reads TIFF/PNG and not OME-Zarr, so bilayers_auto converts. It is 2-D/3-D with time points. The output is `--savedir`: label TIFF. Parameters are the inference options a user tunes, with Cellpose's CLI defaults: model (4 options), diameter, flow/cellprob thresholds, min size, edges, niter, augment, normalization, resampling, 3-D, stitching, anisotropy, 3-D smoothing, GPU, batch size. `channels` is the hook's own parameter; it is given a `cli_tag` because the Slurm client passes values by tag. Left out: training, custom models, deprecated v3 flags, and outputs that would be imported as extra images or are written next to the input (PNG, outlines, flows, ROIs, `_seg.npy`). `cli_command` carries the fixed flags `--verbose --save_tif --no_npy`. Citations: Cellpose-SAM, Cellpose 2021, DINOv3. |
| `wrapper.py` | A `tool(ctx)` hook, needed because Cellpose's readers guess the axes. On a converted 5-D OME-TIFF (TCZYX) `imread_2D` fails or picks wrong axes, and `--chan` is deprecated in v4. Per image the hook reads the axes and keeps `channels` (at most 3; default the first three, as Cellpose). It splits the image per time point (3-D) or per time point and Z plane (2-D), and stages each piece as YX/YXC or ZYX/ZYXC (padded to 3 channels, as Cellpose pads). It runs Cellpose's CLI once on all pieces, with `HOME` set to the work folder (`--verbose` logs to `~/.cellpose`). It stacks the masks back to `[T][Z]YX` as `<name>_cp_masks.ome.tif` with the input's pixel sizes. Single-piece images keep Cellpose's masks unchanged. |
| `Dockerfile` | Template base (`python:3.12-slim`). Tool layer: venv `/opt/cellpose` from `requirements-tool.txt`, the 4 models from huggingface.co/mouseland/cellpose-sam at revision `7c61431b`, checked with `cellpose-models.sha256`, in `CELLPOSE_LOCAL_MODELS_PATH=/opt/cellpose-models` (no network at run time). Bilayers layer: bilayers-auto-container from GitHub. OCI labels with the generated-with notice. Image: 7.9 GB compressed, 20 GB unpacked. |
| `requirements-tool.txt` | `pip freeze` of Cellpose 4.2.1.1 with torch 2.14.1+cu126 / torchvision 0.29.1+cu126, and dinov3 at commit `a044468d` (the last before the Cellpose release; needed by `cpdino`/`cpdino-vitb`, whose checkpoints include the backbone, so Meta's gated DINOv3 weights are not needed). It is a separate venv, so bilayers_auto's unpinned dependencies cannot change the tool's pins. |
| `run.sh` | Template script with `--dir`/`--savedir`. It also takes `GPU=1` (Docker `--gpus all`, Podman CDI, Apptainer `--nv`), which this workflow needs for practical run times. |
| `tests/` | `test_workflow.py`: validation, the Slurm client's arguments, the Cellpose command (wrapper parameters left off), defaults equal to Cellpose's, models equal to the image's, channel parsing, staging (2-D/3-D layouts, T/Z split and stack, pixel sizes), Dockerfile rules, no descriptor, and the container test (2-D OME-TIFF, 2-D export-like OME-Zarr, 3-D). `tests/data`: Cellpose's test images and reference masks (README there), with `make_test_data.py`. `pytest.ini`. |
| CI, release | `.github/workflows/ci.yml` (validate and unit tests; the ~10 GB image is not built in CI). `release.yml` and `.claude/skills/{update-workflow,release-workflow}` copied from the template, with `PUBLISH: "true"`. |
| Docs | `README.md` (notice, what it does, GPU, parameters, outputs, run it yourself, releasing, credit), `.claude/skills/workflow-outputs/SKILL.md`, `notebooks/read-outputs.ipynb`, `LICENSE` (Apache-2.0, as the template; Cellpose stays BSD-3-Clause). |

## Test data

Cellpose's own test data (`data.zip` from OSF, as its `conftest.py`), written as OME-TIFF with explicit
axes (`tests/data/make_test_data.py`). The expected outputs come from a **reference run**: Cellpose
4.2.1.1's own CLI called directly in the image, on the CPU, on the original files (PNG/TIFF), with
default parameters and `--do_3D` for 3-D. Results, all on the CPU:

- 2-D, OME-TIFF input: gray_2D 227, rgb_2D 74, rgb_2D_tif 38 objects; Dice 1.000. The masks are
  identical pixel for pixel to the reference.
- 2-D, export-like OME-Zarr input (converted to OME-TIFF by bilayers_auto): identical, Dice 1.000.
- Against Cellpose's ground truth (`*_cp4_gt_masks.png`, made with `cpsam`): the reference (`cpsam_v2`)
  gives Dice 0.971/0.987/0.984; the container with `pretrained_model=cpsam` gives rgb_2D_tif Dice 0.999,
  37 of 37 objects.
- `run.sh`: a T=2, Z=2, three-channel stack with pixel sizes, `channels=1,0`, `cpdino-vitb`. Output
  `stack_cp_masks.ome.tif` TZYX (2, 2, 192, 256), 10–12 objects per plane, pixel sizes kept. `cpsam` and
  `cpdino` each run on rgb_2D_tif.
- 3-D (`do_3D`): gray_3D ZYX (75, 75, 75) 7 objects, rgb_3D (two channels) 9 objects, identical to the reference (Dice 1.000); the reference against Cellpose's ground truth: Dice 0.971 (7 of 8 objects) and 0.980 (9 of 9). The whole `pytest` run including the container test (2-D, OME-Zarr, 3-D) took 8 minutes on the CPU.

## Verified

- `bilayers-auto validate config.yaml --slurm`; `bilayers-auto command` gives Cellpose's command line.
- `pytest -m "not container"` (12 tests).
- Container test like a Slurm job (CPU): 2-D OME-TIFF, 2-D OME-Zarr and 3-D, matching the reference run.
- `run.sh` with Docker; all four models load from the image without network.
- The `workflow-outputs` loader and `notebooks/read-outputs.ipynb` ran without errors on the kept outputs.
- Release v1.0.0 (2026-12-01): the Release workflow built the image on a standard GitHub runner (about
  9 minutes, enough disk) and published `cellularimagingcf/bilayers_cellpose:v1.0.0` and `latest`
  (index digest `sha256:67c43ec6…`); tag `v1.0.0` has `docker_image.tag: "v1.0.0"`; GitHub release
  https://github.com/Cellular-Imaging-Amsterdam-UMC/bilayers_Cellpose/releases/tag/v1.0.0.

## Template pinned to v0.1.0 (2026-12-14)

With AI assistance (Claude Code), for
[bilayers-auto-container#6](https://github.com/NL-BioImaging/bilayers-auto-container/issues/6): the
template was installed from its default branch, so rebuilding a release tag later could give a
different image and RO-Crate. It is now pinned to its first release.

| Change | What it does |
|---|---|
| `Dockerfile`, `requirements-dev.txt` | Install `bilayers-auto-container` at `@v0.1.0` (was: the default branch). That release requires `fair-metadata-integration>=0.16.0`; `bilayers-schema` stays unpinned upstream. |
| `.claude/skills/update-workflow/SKILL.md` | The template's v0.1.0 `workflow-files/`: keep the template pinned to a release tag, and move it in both files together. |

Verified on Windows (Docker 29.10.1, CPU): `bilayers-auto validate config.yaml --slurm` no issues;
`pytest -m "not container"` 12 passed; `pytest -m container` passed (image rebuilt; it has
bilayers-auto-container `505bd34` = `v0.1.0` and fair-metadata-integration 0.16.0);
`./run.sh tests/data/2d/in <out>`: the three masks identical to `tests/data/2d/expected` (0 pixels
differ). No change in results.

## Template v0.2.0: label outputs (2026-12-15)

With AI assistance (Claude Code), for
[biomero-workflows#3](https://github.com/NL-BioImaging/biomero-workflows/issues/3): the template's
v0.2.0 writes outputs with `subtype: [label]` as the run's `output_labels_only` parameter says.

| Change | What it does |
|---|---|
| `Dockerfile`, `requirements-dev.txt` | Install `bilayers-auto-container` at `@v0.2.0` (was `@v0.1.0`). |
| `config.yaml` | New `output_labels_only` checkbox (default on, `outputs` section, advanced): on, only the masks, as before (`_cp_masks` already has a label hint, so the names do not change); off, each mask goes into an OME-Zarr copy of its input image, as `labels/<name>_cp_masks`. The template handles it; it is not passed to Cellpose. |
| `README.md`, `.claude/skills/workflow-outputs/SKILL.md` | The parameter, and the output with it off. |

Verified on Windows (Docker 29.10.1, CPU): `bilayers-auto validate config.yaml --slurm` no issues
(the parameter is not in `bilayers-auto command`'s tool command); `pytest -m "not container"` 12
passed; `pytest -m container` passed (image rebuilt with v0.2.0); `./run.sh tests/data/2d/in <out>
--use_gpu=False`: the three masks match `tests/data/2d/expected` (Dice 1.000, 227/74/38 objects, same
names). `bilayers-auto container-test --param output_labels_only=False` on `tests/data/2d/in`: per
image `<name>.ome.zarr` (OME-Zarr 0.4 copy of the TIFF input) with `labels/<name>_cp_masks`
(`image-label`, `source: ../../`). No change in results with the default.

## Still to verify

- **GPU**: not tested; the machine used has no NVIDIA GPU. The CUDA 12.6 build needs a driver ≥ 560
  and the GPU passed to the container (`--gpus all` / `apptainer --nv`). GPU results may differ from
  the CPU reference in a few pixels.
- BIOMERO/Slurm: not deployed (not part of this procedure). The Slurm job must request a GPU and run
  Apptainer with `--nv` to use it, and needs room for a 20 GB image (≈8 GB SIF).
- BIOMERO import of the `output_labels_only` off output (`Import_Label_Zarrs`, `Import_Only_Labels`).
- Apptainer/Podman runs of `run.sh`; `augment`, `no_resample`, `niter`, `flow3D_smooth`,
  `stitch_threshold` not exercised in a run.

## Template v0.2.1 (2026-12-15)

With AI assistance (Claude Code), for
[biomero-workflows#3](https://github.com/NL-BioImaging/biomero-workflows/issues/3).

| Change | What it does |
|---|---|
| `Dockerfile`, `requirements-dev.txt` | Install `bilayers-auto-container` at `@v0.2.1` (was `@v0.2.0`): with `output_labels_only` off, the masks inside the image copy get the image's pixel sizes, origin and units (were scale 1) and no nested RO-Crate. |
| `.claude/skills/update-workflow/SKILL.md` | The template's v0.2.1 version: results are checked within margins (Dice, object counts, tolerances), not for identity. |

Verified on Windows (Docker, CPU): `bilayers-auto validate config.yaml --slurm` no issues;
`pytest -m "not container"` 12 passed; `pytest -m container` passed (image rebuilt, template 0.2.1
in the image); `./run.sh tests/data/2d/in <out> --use_gpu=False` matches `tests/data/2d/expected`
within the margins (Dice 1.000; 227/74/38 objects); with `--output_labels_only=False` each mask is in
`<name>.ome.zarr/labels/<name>_cp_masks`. No change in results with the default.

## Template update v0.3.0 (2026-12-19)

[v0.3.0](https://github.com/NL-BioImaging/bilayers-auto-container/releases/tag/v0.3.0) lets `--params` take an
earlier run's `parameters.yaml` or output folder, to run again with its values (command line arguments still
win; the output folder is the new run's), refuses a params file's unknown keys or invalid options with every
problem listed, and takes bilayers' `secret` parameters only from the environment (this workflow has none).
The tool layer and its results are unchanged.

| What | Change |
|---|---|
| `Dockerfile`, `requirements-dev.txt` | `bilayers-auto-container` pinned to **v0.3.0** (was v0.2.1). |
| `run.sh` | `--params` also takes an earlier run's output folder, mounted read-only for the container. |
| `README.md` | The README's *Run it yourself* says how to run again with an earlier run's values; the container contract link points to v0.3.0. |

Verified: `bilayers-auto validate config.yaml --slurm` and `pytest -m "not container"` pass with v0.3.0. Not
run locally: `pytest -m container` and `run.sh` (Docker was not running); the Release workflow runs the
container test on the rebuilt image before it publishes it.
