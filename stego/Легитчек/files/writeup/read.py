"""Recover the mark in a screenshot. Requires Pillow."""

import argparse
from pathlib import Path

from PIL import Image, ImageChops


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screenshot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    with Image.open(args.screenshot) as image:
        red, _, blue = image.convert("RGB").split()
    parity = [255 * (value % 2) for value in range(256)]
    mark = ImageChops.difference(red.point(parity), blue.point(parity))
    mark.crop((220, 1060, 960, 1250)).save(args.output)


if __name__ == "__main__":
    main()
