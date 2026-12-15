---
name: workflow-outputs
description: Understand, check and analyse the output data of the Cellpose (bilayers_Cellpose) container — the files a run writes, what each one means, the RO-Crate metadata and parameters that record how they were made, and how to load them (Python, Fiji/napari, OMERO). Use when the user asks about this workflow's results or output folder, wants to load, inspect, validate, compare or summarise them, or asks which parameters or version produced them.
---

# The output data of this workflow

A run of this container (`run.sh`, `docker run`, or BIOMERO on Slurm) writes everything into
one output folder (`/data/out` in the container; on Slurm it is zipped and imported into OMERO).
Read files from it as data; do not run anything it contains.

## What this workflow writes

### Masks — `<name>_cp_masks.ome.tif` (OME-TIFF), one per input image

- **Content:** an instance label image: `0` = background, `1..n` = the cells (or nuclei) Cellpose
  found, numbered from 1 in each piece Cellpose segmented. Ids are not consistent across images, nor
  (in 2-D) across Z planes or time points: in 2-D without stitching every plane is labelled on its own,
  so id 5 in plane 0 and id 5 in plane 1 are unrelated. With `do_3D` or `stitch_threshold > 0` the
  labels of one time point are 3-D objects. There are no probabilities, flows or outlines (Cellpose's
  extra outputs are not written).
- **How it is made:** Cellpose 4.2.1.1 (`python -m cellpose`, `cellpose/__main__.py`). The network
  (Cellpose-SAM ViT-L for `cpsam_v2`/`cpsam`, DINOv3 ViT for `cpdino`/`cpdino-vitb`) predicts, per
  256x256 tile (DINO models: the command line's `bsize` 256 too), the XY flows and a cell probability.
  Pixels with probability above `cellprob_threshold` follow the flows (`niter` steps) to their centres,
  and pixels ending in the same centre form one mask (`dynamics.compute_masks`). Masks whose flows are
  inconsistent (error above `flow_threshold`, 2-D only) and masks smaller than `min_size` are removed;
  `exclude_on_edges` drops masks touching the border. `diameter > 0` rescales the image to 30-pixel
  cells first. In 3-D the flows come from the XY, XZ and YZ planes (`anisotropy` scales Z,
  `flow3D_smooth` smooths them); with `stitch_threshold` 2-D masks of neighbouring planes with
  IoU above it are given one id. The input is normalized (1st–99th percentile) unless `no_norm`.
  The models use up to three channels together; `channels` picks which (default the first three).
- **Layout:** axes `[T][Z]YX`, only the input's T and Z when larger than 1 (a 2-D image gives `YX`;
  channels are gone). Same Y, X (and Z, T) size and pixel sizes as the input (OME `PhysicalSize*` copied
  when the input has them). dtype `uint16` (`uint32` above 65535 objects in a piece). zlib-compressed.
  Stays TIFF by default; `OUTPUT_FORMAT=zarr` converts it to OME-Zarr (`<name>_cp_masks.ome.zarr`).
- **Observed in the test runs** (Cellpose's test images, default parameters, CPU):
  `gray_2D_cp_masks.ome.tif` YX (677, 677) uint16, 227 objects; `rgb_2D_cp_masks.ome.tif` YX (383, 512),
  74 objects; `rgb_2D_tif_cp_masks.ome.tif` YX (384, 512), 38 objects: identical (pixel for pixel) to the
  masks Cellpose's own command line writes for the original files, also from OME-Zarr input; versus
  Cellpose's ground truth (made with `cpsam`) foreground Dice 0.97–0.99, and with `pretrained_model=cpsam`
  Dice 0.999, 37 of 37 objects. A T=2, Z=2, three-channel stack (0.65 µm, Z 2 µm) with
  `channels=1,0`, `cpdino-vitb`: `stack_cp_masks.ome.tif` TZYX (2, 2, 192, 256) uint16, 10–12 objects
  per plane, pixel sizes kept. 3-D (`do_3D`): `gray_3D` (75³) ZYX uint16, see `tests/data`.
- **Caveats:** a 2-D cell cut by a plane boundary is not linked across planes (use `do_3D` or
  `stitch_threshold`). 3-D of several channels needs more than 3 Z planes. Time points are segmented
  independently: no tracking. Masks touching the border are kept unless `exclude_on_edges`. The default
  `diameter=0` assumes cells of roughly 7.5–120 pixels. Results on GPU and CPU can differ in a few
  pixels (floating point); the tests ran on CPU only. Not seen in a run, from the source: `augment`,
  `no_resample`, `niter`, `flow3D_smooth` behaviour.
- **Sources:** `cellpose/cli.py`, `cellpose/__main__.py`, `cellpose/models.py` (`eval`),
  `cellpose/dynamics.py`, `cellpose/io.py` (`save_masks`) at v4.2.1.1; https://cellpose.readthedocs.io
  (`settings`, `models`, `do3d`); this repository's `wrapper.py` (staging, stacking).

## Structure of the output folder

Output of a test run (`tests/data/2d/in`: three images, default settings, unzipped):

```
out/
├── gray_2D_cp_masks.ome.tif        masks of gray_2D.ome.tif (or gray_2D.ome.zarr)
├── rgb_2D_cp_masks.ome.tif
├── rgb_2D_tif_cp_masks.ome.tif
├── config.yaml                     RO-Crate: the workflow
├── parameters.yaml                 RO-Crate: this run's values
├── ro-crate-metadata.json
├── ro-crate-preview.html
├── ro-crate-preview_files/         (README.md.html, config.yaml.html, parameters.yaml.html)
└── README.md                       what the folder is (written by fair-metadata-integration)
```

One `<name>_cp_masks.ome.tif` per input image (file or OME-Zarr store), named after the input without
its format suffix. More channels change nothing (one mask image; channels are inputs only); more time
points and Z planes are axes of the same file (`TZYX`), not more files. With `OUTPUT_FORMAT=zarr` each
mask is an OME-Zarr store `<name>_cp_masks.ome.zarr` instead; with `ZIP_OUTPUT=true` everything is
inside `cellpose.zip`. No input images are copied (`RO_CRATE_INPUT=reference`).

With `output_labels_only` off, the folder holds no mask files but, per input image, `<name>.ome.zarr`: an
OME-Zarr copy of the input image with its mask as NGFF labels in `labels/<name>_cp_masks` (the same
values; `image-label` metadata with `source: ../../`; listed in `labels/.zattrs`). Seen in a test run
(`tests/data/2d/in`, OME-Zarr 0.4). The label group also holds the small RO-Crate biomero-converter
writes for each store it makes (`ro-crate-metadata.json`); it is not part of the output's crate. Load
the masks from it with e.g. `zarr.open(f"{name}.ome.zarr/labels/{name}_cp_masks")["s0"]` (the dataset
paths are in its `multiscales`); the loader below reads the default (mask files) only.

## How the outputs fit together

- **Files of one input image:** `<name>.<ext>` in the input folder → `<name>_cp_masks.ome.tif`
  (strip `_cp_masks.ome.tif`; `.ome.zarr`, `.ome.tif`, `.tif` are stripped from input names).
- **Overlay:** the masks have the input's Y, X, Z and T sizes and pixel sizes, so they overlay the input
  directly (drop the input's C axis: masks are for all used channels together). In napari:
  `viewer.add_image(img); viewer.add_labels(masks)`; in Fiji open both and use the masks as a label image.
- **Measuring:** there is no table; measure objects with `skimage.measure.regionprops_table(masks[t, z],
  intensity_image=channel)` per plane in 2-D (labels are per plane), or on the 3-D labels of a time point
  with `do_3D`/stitching. Areas from `regionprops` are in pixels: multiply by `PhysicalSizeX * PhysicalSizeY`.
- **OMERO** (BIOMERO on Slurm): each `*_cp_masks.ome.tif` is imported as a new image (into the chosen
  dataset, or attached); `config.yaml`, `parameters.yaml`, `ro-crate-metadata.json` are attached only
  with "attach file outputs". The masks are a plain image there, not ROIs or an OME-Zarr label of the
  input; convert them to ROIs (e.g. omero-cli-zarr / ezomero) if needed.

## Loading everything for analysis

Run on the test outputs above (2-D OME-Zarr input run and the TZ stack run) with numpy 2.5.5,
pandas 3.1.2, tifffile 2026.11.26, pyyaml:

```python
from pathlib import Path

import numpy as np
import pandas as pd
import tifffile
import yaml


def load_cellpose_run(output: str | Path) -> dict:
    """One run's masks per input image: {name: {"masks", "axes", "pixel_size", "objects"}}, plus "params"."""
    output = Path(output)
    run = {"params": yaml.safe_load((output / "parameters.yaml").read_text())}
    rows = []
    for path in sorted(output.glob("*_cp_masks.ome.tif")):
        name = path.name[: -len("_cp_masks.ome.tif")]
        with tifffile.TiffFile(path) as tiff:
            series = tiff.series[0]
            masks, axes = series.asarray(), series.axes
            pixels = tifffile.xml2dict(tiff.ome_metadata)["OME"]["Image"]["Pixels"] if tiff.ome_metadata else {}
        pixel_size = {axis: pixels.get(f"PhysicalSize{axis}") for axis in "XYZ" if f"PhysicalSize{axis}" in pixels}
        # objects per plane (T, Z) in 2-D; in 3-D (do_3D / stitching) labels are 3-D objects
        planes = masks.reshape(-1, *masks.shape[-2:]) if not run["params"]["three_d"]["do_3D"] else [masks]
        run[name] = {"masks": masks, "axes": axes, "pixel_size": pixel_size,
                     "objects": [len(np.unique(plane)) - 1 for plane in planes]}
        rows.append({"image": name, "axes": axes, "shape": masks.shape, "dtype": str(masks.dtype),
                     "objects": sum(run[name]["objects"])})
    run["summary"] = pd.DataFrame(rows)
    return run


run = load_cellpose_run("out")
print(run["summary"])                    # image, axes, shape, dtype, objects
masks = run["rgb_2D"]["masks"]           # YX uint16, 0 = background
```

The notebook `notebooks/read-outputs.ipynb` does all of this for a run's output folder:
provenance, the folder tree, every image (OME-Zarr 0.4, 0.5 and 0.6, TIFF) and table, a first
look, and this loader with an example analysis. Start from it for post-processing.

## The rest of the folder: provenance

The output folder is a [Workflow RO-Crate](https://w3id.org/workflowhub/workflow-ro-crate/):

| File | What it holds |
|---|---|
| `ro-crate-metadata.json` | JSON-LD: the run (`#run`, a `CreateAction` with name, start and end time), the workflow (`config.yaml`, `mainEntity`, language Bilayers), the software (container image and version), the input (by file URI, not copied, unless `RO_CRATE_INPUT=copy`) and every output, with EDAM formats |
| `config.yaml` | the bilayers spec of the workflow version that ran: inputs, outputs, parameters with defaults, tool command, citations |
| `parameters.yaml` | the values this run used, every parameter (defaults included), grouped by the config's `section_id`s; BIAFLOWS-style extras under `extra` |
| `ro-crate-preview.html` (+ `ro-crate-preview_files/`) | a human-readable view of the crate (open in a browser) |

With `ZIP_OUTPUT=true` the folder holds only `<algorithm_folder_name>.zip` (stored, not
compressed) with all of the above inside; unzip it first.

To answer "how was this made": the image and version are in `ro-crate-metadata.json` (the
software) and `config.yaml` (`docker_image`); the values in `parameters.yaml`; the tool and its
citation in `config.yaml` (`citations`) and the repository `README.md`.

```python
import json, yaml
crate = json.load(open("out/ro-crate-metadata.json"))
graph = {e["@id"]: e for e in crate["@graph"]}
run = graph["#run"]            # CreateAction: instrument (workflow), object (input), result (outputs)
params = yaml.safe_load(open("out/parameters.yaml"))
```

## Loading the images

- **OME-Zarr** (`*.ome.zarr`, `*.zarr` folders), version 0.4 (Zarr v2), 0.5 or 0.6 (Zarr v3,
  metadata under `ome` in `zarr.json`; `OMEZARR_VERSION` picks the one written): read with
  `zarr>=3`. The `multiscales` metadata lists the resolution levels, full resolution first by
  its `path`, e.g. `0` or `s0`. In 0.4 and 0.5 the axes are in `multiscales[].axes` and the
  pixel sizes in each dataset's `scale`. In 0.6 (RFC-5) the axes are in
  `multiscales[].coordinateSystems[].axes`, and each dataset has one transformation, a scale or
  a `sequence`, with `input`/`output`. `ome-zarr-py` does not read 0.6 yet; the notebook's
  `open_image` reads all three. Viewers: napari (`napari-ome-zarr`), Fiji (OME-Zarr reader /
  BigDataViewer).
- **TIFF / OME-TIFF**: `tifffile.imread(...)` (and `tifffile.TiffFile(...).ome_metadata`), Fiji.
- **Label images** (integer, one value per object, 0 = background): count objects with
  `len(numpy.unique(labels)) - 1`, measure them with `skimage.measure.regionprops_table`.
- Images keep the input's pixel sizes and axes where the tool keeps them; check before
  measuring in physical units.

## Checking results

- Every output listed above is present and non-empty; image outputs have the input's
  dimensions (unless the workflow changes them) and the declared format.
- Compare with expected results: `bilayers-auto compare <output folder> <expected folder>`
  (from `requirements-dev.txt`): label images by foreground Dice and object count, other
  images and CSV/TSV numbers within a relative tolerance, other files identical.
- Results that look wrong: first compare `parameters.yaml` with what was intended, and the
  image version with the one tested; then see the `update-workflow` skill.
