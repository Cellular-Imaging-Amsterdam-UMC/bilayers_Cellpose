# bilayers_Cellpose

> 🧩 **Standalone tool, also integrated in <img src="https://raw.githubusercontent.com/NL-BioImaging/OMERO.biomero/refs/tags/v1.2.1/webapp/src/img/biomero-logo.svg" alt="BIOMERO" height="16" style="height:16px; width:auto; vertical-align:middle;"> BIOMERO 2.0** — Use it on its own (see below), or as part of a complete FAIR infrastructure: see the [**NL-BIOMERO Documentation**](https://nl-bioimaging.github.io/NL-BIOMERO/) 📖

> This bilayers workflow container was generated with AI assistance (Claude Code, using the
> `create-bilayers-container` skill) using
> [bilayers-auto-container](https://github.com/NL-BioImaging/bilayers-auto-container) from
> [Cellpose](https://github.com/mouseland/cellpose). It runs on Slurm,
> is described by a [bilayers](https://github.com/bilayer-containers/bilayers) spec
> (`config.yaml`), and adds OME-Zarr conversion and RO-Crate metadata. See
> [generated-notes.md](generated-notes.md) for how it was made.

Instance segmentation of cells and nuclei with [Cellpose](https://github.com/mouseland/cellpose) 4.2.1.1:
Cellpose-SAM (`cpsam_v2`, the default, and `cpsam`) and CellposeDINO (`cpdino`, `cpdino-vitb`). The models
need no cell type or channel roles. They use up to three channels together, in 2-D or 3-D. The container
runs Cellpose's own command line (`python -m cellpose`) on every image in the input folder and writes one
label image per input.

## What it does

`wrapper.py` runs this for each image:

1. **Read** it with its axes. The Slurm client's OME-Zarr is converted to OME-TIFF first, because Cellpose reads TIFF.
   Keep the **channels** you chose (default: the first three).
2. **Split** it into what Cellpose segments: each time point, and in 2-D each Z plane. Each piece is staged in the
   layout Cellpose's readers recognise (YX/YXC, ZYX/ZYXC), because Cellpose otherwise guesses the axes.
3. **Run** `python -m cellpose --dir <staged> --savedir <masks> --save_tif --no_npy --verbose <parameters>` once
   for all images, so the model is loaded once.
4. **Stack** the masks back to the input's time points and Z planes as `<name>_cp_masks.ome.tif`, with the input's
   pixel sizes.

A 2-D image, or a Z stack segmented in 3-D, is a single piece. Its masks are exactly what Cellpose's command
line writes for it.

The four models' weights are in the image, from [huggingface.co/mouseland/cellpose-sam](https://huggingface.co/mouseland/cellpose-sam)
at a fixed revision, because the job has no network. That puts about 4 GB of weights in the image.

### GPU

The image has PyTorch with CUDA 12.6. With `use_gpu` (the default) it uses an NVIDIA GPU when the container
gets one, and the CPU otherwise. Cellpose-SAM is a large vision transformer: on a GPU a 2-D image takes about
a second; on a CPU it takes tens of seconds to minutes, and 3-D far longer. To give the container the GPU:
Slurm needs a GPU partition / `--gres=gpu:1` and `apptainer run --nv`; Docker needs `--gpus all`;
`run.sh` needs `GPU=1`. The host needs an NVIDIA driver for CUDA 12.6 (driver 560 or newer).

## Parameters

| Flag | Type | Default | Meaning |
|---|---|---|---|
| `--pretrained_model` | dropdown | `cpsam_v2` | Model: `cpsam_v2`, `cpsam`, `cpdino`, `cpdino-vitb` |
| `--channels` | text | (empty) | Channels to use, 0-based, comma-separated, at most 3 (e.g. `1` or `0,2`); empty: the first three |
| `--diameter` | float | `0` | Cell diameter in pixels: the image is rescaled so cells are about 30 px. `0`: no rescaling |
| `--flow_threshold` | float | `0.4` | Maximum flow error of a mask (higher: more masks); `0` turns it off; not used in 3-D |
| `--cellprob_threshold` | float | `0.0` | Cell probability threshold (lower: more and larger masks) |
| `--min_size` | integer | `15` | Remove masks smaller than this (pixels/voxels); `-1` keeps all |
| `--exclude_on_edges` | checkbox | off | Remove masks touching the border |
| `--niter` | integer | `0` | Flow dynamics iterations; `0`: from the diameter |
| `--augment` | checkbox | off | Average over overlapping, flipped tiles |
| `--no_norm` | checkbox | off | Do not normalize intensities (1st-99th percentile) |
| `--no_resample` | checkbox | off | Compute masks at the rescaled size (faster, more jagged) |
| `--do_3D` | checkbox | off | Segment Z stacks in 3-D; off: each Z plane in 2-D |
| `--stitch_threshold` | float | `0.0` | 2-D per plane, then join masks across planes with IoU above this |
| `--anisotropy` | float | `1.0` | Z step / XY pixel size, for 3-D |
| `--flow3D_smooth` | float | `0.0` | Gaussian smoothing of the 3-D flows (e.g. `1` against fragmented masks) |
| `--use_gpu` | checkbox | on | Use a CUDA GPU when available |
| `--batch_size` | integer | `8` | Tiles per batch; lower it when the GPU runs out of memory |
| `--output_labels_only` | checkbox | on | Only the masks; off: each mask inside an OME-Zarr copy of its input image (`labels/`) |

The defaults are those of Cellpose's command line. Not exposed: training, custom models, image restoration,
and the extra Cellpose outputs (PNG masks, outlines, flows, ImageJ ROIs). These would be imported into OMERO
as extra images or are written next to the input.

## Inputs and outputs

- **Input**: a folder with one image per file or OME-Zarr store: OME-Zarr or (OME-)TIFF, 2-D or 3-D, with any
  number of channels and time points. OME-Zarr is converted to OME-TIFF for Cellpose.
- **Output**: per image, `<name>_cp_masks.ome.tif`. This is the instance label image: `0` is background,
  `1..n` are the cells. It is uint16, or uint32 above 65535 cells, with axes `[T][Z]YX` (only the input's
  axes larger than 1) and the input's pixel sizes. In 2-D without stitching, each Z plane and time point is
  labelled on its own; label numbers don't follow cells across planes or time points. The output folder also
  holds the RO-Crate: `ro-crate-metadata.json`, `config.yaml` and `parameters.yaml`.
- **With `--output_labels_only` off**: instead of the mask files, per image `<name>.ome.zarr`, an OME-Zarr copy
  of the input image with its mask in `labels/<name>_cp_masks` (NGFF labels), for viewers and imports that
  take labels inside the image (BIOMERO: `Import_Label_Zarrs` with `Import_Only_Labels`, or the copied image
  is imported again).

## Run it yourself

**Get the image**: `docker pull cellularimagingcf/bilayers_cellpose:v1.0.1`, or build it:
`docker build -t cellularimagingcf/bilayers_cellpose:v1.0.1 .`
(about 10 GB: PyTorch with CUDA and the four models).

**With the script** (on Windows from Git Bash):

```bash
./run.sh <input folder> <output folder> --diameter=30
GPU=1 ./run.sh <input folder> <output folder> --do_3D=True --anisotropy=2
RUNTIME=apptainer GPU=1 IMAGE=bilayers_cellpose.sif ./run.sh <in> <out> --pretrained_model=cpdino
```

`RUNTIME=docker|podman|apptainer|singularity`, `IMAGE=...` (an image, or a `.sif` file for Apptainer), and
`GPU=1` to give the container the GPUs. `./run.sh --help` lists them.

**Without the script**, the commands it runs:

```bash
docker run --rm --gpus all -v <in>:/data/in -v <out>:/data/out cellularimagingcf/bilayers_cellpose:v1.0.1 \
  --dir=/data/in --savedir=/data/out --diameter=30
apptainer run --nv --bind <in>:/data/in,<out>:/data/out docker://cellularimagingcf/bilayers_cellpose:v1.0.1 \
  --dir=/data/in --savedir=/data/out --diameter=30
```

Podman is the same as Docker, with `--device nvidia.com/gpu=all` for the GPU and `:Z` on the volumes on SELinux
hosts. Leave out `--gpus all` / `--nv` to run on the CPU.

**Parameters**: parameters you leave out take their defaults (table above). You can also put them all in a
file, `--params params.yaml`:

```yaml
pretrained_model: cpsam_v2
channels: "1,0"
diameter: 30
do_3D: true
anisotropy: 2.0
```

To run again with an earlier run's values, give its `parameters.yaml` (every output folder has one):
`./run.sh images/ more-results/ --params results/parameters.yaml`. Arguments on the command line still
win, e.g. to change one value, and the output folder is the new run's. With `docker run`, mount the
earlier output folder and give it as `--params` (template v0.3.0).

**Settings** (environment, e.g. `ZIP_OUTPUT=true ./run.sh ...`, or `-e NAME=value` / `--env NAME=value`):
`OUTPUT_FORMAT` (`auto`: keep the TIFF masks; `zarr`: convert them to OME-Zarr), `ZIP_OUTPUT` (`true`: one
uncompressed zip), `RO_CRATE` (`false`: no RO-Crate), `RO_CRATE_INPUT` (`reference`, the default, or `copy`),
`CONVERT_INPUTS`, `TOOL_FORMATS`, `OMEZARR_VERSION`.

## Development

`config.yaml` is the bilayers spec, and `wrapper.py` is the hook (staging and stacking). The Dockerfile installs
Cellpose into `/opt/cellpose` from `requirements-tool.txt` (every package pinned) and the models checked against
`cellpose-models.sha256`. Tests: `pip install -r requirements-dev.txt`, then `pytest -m "not container"`; with
Docker, `pytest` also builds the image and runs it on the test data (`tests/data`, see its README). The
`update-workflow` skill (`.claude/skills/`) describes how to change and verify the workflow. The
`workflow-outputs` skill and `notebooks/read-outputs.ipynb` describe and read its outputs.

## Releasing

Run the **Release** workflow (Actions → Release → Run workflow, or `gh workflow run release.yml -f version=v1.0.0`).
It sets `docker_image.tag` in `config.yaml`, tests, builds the image and pushes it to Docker Hub
(`cellularimagingcf/bilayers_cellpose:<version>` and `latest`; needs the `REGISTRY_USERNAME`/`REGISTRY_TOKEN`
secrets). Only then does it push the tag and the GitHub release. See the `release-workflow` skill.

The image is large: about 8 GB compressed and 20 GB unpacked, mostly PyTorch's CUDA libraries and the
four models. v1.0.0 built on a standard GitHub runner in about 9 minutes. If a later build runs out of
disk, free disk on the runner first (in the template's `release.yml`), or use a larger runner.

## Credit and license

- **Cellpose**: Carsen Stringer, Michael Rariden, Marius Pachitariu (HHMI Janelia), BSD-3-Clause.
  Cite Pachitariu M, Rariden M, Stringer C (2025), *Cellpose-SAM: superhuman generalization for cellular
  segmentation*, bioRxiv [10.1101/2025.04.28.651001](https://doi.org/10.1101/2025.04.28.651001), and
  Stringer C et al. (2021), *Cellpose: a generalist algorithm for cellular segmentation*, Nature Methods
  [10.1038/s41592-020-01018-x](https://doi.org/10.1038/s41592-020-01018-x).
- **Models**: [mouseland/cellpose-sam](https://huggingface.co/mouseland/cellpose-sam) (Cellpose-SAM builds on
  Segment Anything, Apache-2.0).
- **DINOv3** (code for the `cpdino` models): Meta, [DINOv3 License](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md).
  Check its terms before you use the `cpdino` models.
- This repository (wrapper, configuration, tests): Apache-2.0 (`LICENSE`), as bilayers-auto-container. Cellpose itself stays BSD-3-Clause.
