"""Reproduce the editor workflow on the original photos inside the player ZIP."""

import argparse
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageChops, ImageOps


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    with ZipFile(args.archive) as archive:
        with Image.open(BytesIO(archive.read("IMG_2314.png"))) as frame:
            dark = frame.getchannel("B")
        with Image.open(BytesIO(archive.read("IMG_2315.png"))) as frame:
            light = frame.getchannel("B")

    aligned = Image.new("L", dark.size)
    aligned.paste(light, (4, -3))
    patch = ImageChops.difference(dark, aligned).crop((500, 378, 594, 466))
    levels = [max(0, min(255, round((value - 8) * 255 / 90))) for value in range(256)]
    legible = ImageOps.mirror(patch.point(levels))
    legible.resize((564, 528), Image.Resampling.NEAREST).save(args.output)


if __name__ == "__main__":
    main()
