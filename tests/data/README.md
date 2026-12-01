# Test data

From Cellpose's own test data, `data.zip` from https://osf.io/download/s52q3/ (as Cellpose's
`conftest.py` downloads it; Cellpose, BSD-3-Clause). `make_test_data.py` writes the inputs from it.

| Folder | Files | What |
|---|---|---|
| `2d/in` | `gray_2D.ome.tif` (YX 677×677 uint8), `rgb_2D.ome.tif` (CYX 3×383×512), `rgb_2D_tif.ome.tif` (CYX 3×384×512) | `data/2D/gray_2D.png`, `rgb_2D.png`, `rgb_2D_tif.tif` as OME-TIFF with their axes |
| `2d/expected` | `<name>_cp_masks.tif` | the masks Cellpose 4.2.1.1's command line writes for the **original** files: `python -m cellpose --dir data/2D --savedir <out> --save_tif --no_npy` (default model `cpsam_v2`, default parameters), run in the image (`/opt/cellpose`) on the CPU |
| `3d/in` | `gray_3D.ome.tif` (ZYX 75³ uint16), `rgb_3D.ome.tif` (CZYX 2×75×75×75 uint16) | `data/3D/gray_3D.tif`, `rgb_3D.tif` (ZCYX) as OME-TIFF |
| `3d/expected` | `<name>_cp_masks.tif` | the same with `--do_3D` on `data/3D` |

Reference objects: gray_2D 227, rgb_2D 74, rgb_2D_tif 38; 3-D gray_3D 7, rgb_3D 9 (ground truth 8 and 9, Dice 0.971 and 0.980). Against Cellpose's own 2-D ground truth in the
zip (`*_cp4_gt_masks.png`, made with the `cpsam` model) these give foreground Dice 0.971, 0.987 and 0.984
(225, 74 and 37 objects). With `pretrained_model=cpsam` the container gives rgb_2D_tif Dice 0.999 and 37
of 37 objects.

The container test (`tests/test_workflow.py::test_container_like_slurm`) runs the image on `2d/in`, on
`2d/in` converted to export-like OME-Zarr, and on `3d/in` with `do_3D`, and compares with `expected`.
