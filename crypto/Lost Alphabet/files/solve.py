#!/usr/bin/env python3
"""Read both transcriptions, then compare them with the accession register."""
import math
from pathlib import Path
import sys

from PIL import Image

image_path = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    Path(__file__).resolve().parent / "participants" / "lost_alphabet.png"
)
source = Image.open(image_path)
index_text, separator, fragment = source.info["Accession check"].partition(":")
assert separator and fragment
index = int(index_text) - 1
assert index >= 0
image = source.convert("L")


def code(column, y):
    x = 69 + column * 54
    votes = [0] * 8
    for dx in range(-14, 15):
        for dy in range(-14, 15):
            if 81 <= dx * dx + dy * dy <= 196 and image.getpixel((x + dx, y + dy)) < 80:
                arm = round(math.atan2(dy, dx) * 8 / math.tau) % 8
                votes[arm] += 1
    return tuple(arm for arm, hits in enumerate(votes) if hits >= 3)


known = {}
for y, phrase in ((155, "PACK MY BOX WITH FIVE"), (219, "DOZEN LIQUOR JUGS")):
    for column, letter in enumerate(phrase):
        if letter != " ":
            signature = code(column, y)
            assert len(signature) == 4 and known.get(signature, letter) == letter
            known[signature] = letter
assert len(known) == 26


def mark(column, y):
    x = 69 + column * 54
    crop = image.crop((x - 15, y - 20, x + 16, y + 21))
    coords = [(px - 15, py - 20) for py in range(crop.height) for px in range(crop.width)
              if crop.getpixel((px, py)) < 80]
    if not coords:
        return " "
    if all(py > 8 for _, py in coords):
        return "_"
    # The orientation of the centre bend distinguishes the braces.
    center = [px for px, py in coords if abs(py) <= 2]
    ends = [px for px, py in coords if abs(py) > 8]
    return "{" if sum(center) * len(ends) < sum(ends) * len(center) else "}"


def unturned(column, y, turn):
    return tuple(sorted((arm - 2 * turn) % 8 for arm in code(column, y)))


def read(y, turn):
    symbols = []
    for column in range(24):
        signature = unturned(column, y, turn)
        # Letter glyphs always have a small ring at the centre.
        x = 69 + column * 54
        ring = sum(image.getpixel((x + dx, y + dy)) < 80
                   for dx in range(-4, 5) for dy in range(-4, 5))
        symbols.append(known[signature] if signature in known and ring >= 9 else mark(column, y))
    return "".join(symbols).rstrip()


strips, turns = {}, set()
for y in (366, 430, 494, 558):
    [turn] = [t for t in range(4)
              if "".join(known.get(unturned(c, y, t), "?") for c in range(4)) == "SEAL"]
    text = read(y, turn)
    assert text[4] in "ABCD" and text[4] not in strips
    strips[text[4]] = text[5:]
    turns.add(turn)
    print(f"{text[:5]}: rotate the stamps back {turn * 90} degrees")
assert turns == set(range(4))
passed = []
for order in ("ABCD", "ACBD"):
    flag = "".join(strips[letter] for letter in order)
    assert flag.startswith("RCPISS{") and flag.endswith("}"), flag
    actual = flag[index:index + len(fragment)]
    valid = actual == fragment
    print(f"{order}: {flag} | accession check {'PASS' if valid else 'FAIL'} ({actual})")
    if valid:
        passed.append(flag)
[accepted] = passed
print(f"Verified: {accepted}")
