"""Write tests/data/{2d,3d}/in from Cellpose's own test data, as OME-TIFF with explicit axes.

Cellpose's test data (https://osf.io/download/s52q3/, data.zip, as its conftest.py downloads it) holds
the images in data/2D and data/3D. They are written here as OME-TIFF with their axes, as the Slurm
client gives images (one image per file, axes known):

    gray_2D.png    (677, 677)       YX    -> 2d/in/gray_2D.ome.tif
    rgb_2D.png     (383, 512, 3)    YXS   -> 2d/in/rgb_2D.ome.tif      CYX
    rgb_2D_tif.tif (384, 512, 3)    YXS   -> 2d/in/rgb_2D_tif.ome.tif  CYX
    gray_3D.tif    (75, 75, 75)     ZYX   -> 3d/in/gray_3D.ome.tif
    rgb_3D.tif     (75, 2, 75, 75)  ZCYX  -> 3d/in/rgb_3D.ome.tif      CZYX

Usage: python tests/data/make_test_data.py <cellpose data folder (the zip's data/)>
"""
import sys
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image

HERE = Path(__file__).parent


def write(array: np.ndarray, axes: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tifffile.imwrite(dest, array, ome=True, photometric="minisblack", metadata={"axes": axes})
    print(dest.relative_to(HERE), axes, array.shape, array.dtype)


def main(source: Path) -> None:
    png = lambda name: np.asarray(Image.open(source / "2D" / name))  # noqa: E731
    write(png("gray_2D.png"), "YX", HERE / "2d/in/gray_2D.ome.tif")
    write(np.moveaxis(png("rgb_2D.png"), -1, 0), "CYX", HERE / "2d/in/rgb_2D.ome.tif")
    write(np.moveaxis(tifffile.imread(source / "2D/rgb_2D_tif.tif"), -1, 0), "CYX", HERE / "2d/in/rgb_2D_tif.ome.tif")
    write(tifffile.imread(source / "3D/gray_3D.tif"), "ZYX", HERE / "3d/in/gray_3D.ome.tif")
    write(np.moveaxis(tifffile.imread(source / "3D/rgb_3D.tif"), 1, 0), "CZYX", HERE / "3d/in/rgb_3D.ome.tif")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
