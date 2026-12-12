#!/usr/bin/env python3
"""Build a bilingual ledger fragment and a sealed inscription."""
import argparse
from itertools import combinations
import math
from pathlib import Path
import random
import re
import string

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

FLAG = "RCPISS{SCRIBES_NEVER_REALLY_VANISH_LXDTVYFONS}"
CRIB = ("PACK MY BOX WITH FIVE", "DOZEN LIQUOR JUGS")
CELL, LEFT = 54, 42
ROWS = (155, 219, 366, 430, 494, 558)
INK, PAPER = "#2c2622", "#fcf4e4"
HERE = Path(__file__).resolve().parent


def rotated(spokes, turns):
    return tuple(sorted((arm + 2 * turns) % 8 for arm in spokes))


def compose_strips(flag):
    """Keep the wrappers on the outer strips in both binding orders."""
    partitions = []
    for a, b, c in combinations(range(7, len(flag)), 3):
        pieces = flag[:a], flag[a:b], flag[b:c], flag[c:]
        if max(map(len, pieces)) > 19 or pieces[1] + pieces[2] == pieces[2] + pieces[1]:
            continue
        weight = sum(flag[i - 1] == "_" for i in (a, b, c))
        partitions.append((weight, -sum((4 * len(p) - len(flag)) ** 2 for p in pieces), pieces))
    if not partitions:
        raise ValueError("the flag must split into four strips with distinct middle orderings")
    _, _, pieces = max(partitions)
    return pieces


def glyph(draw, x, y, spokes, rng):
    draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline=INK, width=2)
    for arm in spokes:
        angle = arm * math.tau / 8 + rng.uniform(-0.06, 0.06)
        end = rng.uniform(15, 19)
        draw.line(
            (x + 4 * math.cos(angle), y + 4 * math.sin(angle),
             x + end * math.cos(angle), y + end * math.sin(angle)),
            fill=INK, width=rng.choice((2, 3)),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--flag", default=FLAG)
    parser.add_argument("--seed", type=int, default=17583831041572956532)
    args = parser.parse_args()
    if not re.fullmatch(r"RCPISS\{[A-Z_]{1,61}\}", args.flag):
        parser.error("use RCPISS{...} with 1–61 uppercase letters or underscores")
    try:
        pieces = compose_strips(args.flag)
    except ValueError as exc:
        parser.error(str(exc))
    original, flipped = pieces[1] + pieces[2], pieces[2] + pieces[1]
    left = max(0, len(pieces[1]) - 4)
    right = len(pieces[1]) + 4
    middle = original[left:right]
    # Full size for short custom cases or for a repeated substring at the seam.
    if flipped[left:right] == middle:
        left, middle = 0, original
    start = len(pieces[0]) + left
    rng = random.Random(args.seed)
    shapes = list(combinations(range(8), 4))
    while True:
        key = dict(zip(string.ascii_uppercase, rng.sample(shapes, 26)))
        if all(any(rotated(key[ch], turn) != key[ch] for ch in "SEAL") for turn in (1, 2, 3)):
            break

    image = Image.new("RGB", (LEFT * 2 + CELL * 24, 755), PAPER)
    pen = ImageDraw.Draw(image)
    pen.rectangle((18, 18, image.width - 18, image.height - 18), outline="#ad9879", width=2)
    pen.text((LEFT, 36), "THE SCRIBES' LEDGER", fill=INK, font=ImageFont.load_default(size=34))
    pen.text((LEFT, 91), "1  /  PRACTICE COPY", fill="#754630", font=ImageFont.load_default(size=21))
    pen.text((LEFT, 254), "Practice reading: PACK MY BOX WITH FIVE / DOZEN LIQUOR JUGS",
             fill=INK, font=ImageFont.load_default(size=20))
    pen.text((LEFT, 302), "2  /  FOUR LOOSE IMPRESSIONS",
             fill="#754630", font=ImageFont.load_default(size=21))
    strips = [f"SEAL{letter}{piece}" for letter, piece in zip("ABCD", pieces)]
    rng.shuffle(strips)
    turns = [0, 0, *rng.sample(range(4), 4)]
    for y, line, turn in zip(ROWS, [*CRIB, *strips], turns):
        for column, symbol in enumerate(line):
            x = LEFT + (column + 0.5) * CELL
            bounds = (x - 24, y - 24, x + 24, y + 24)
            pen.rectangle(bounds, fill="#ecddc4" if y >= ROWS[2] and column < 5 else PAPER,
                          outline="#d9cbb4")
            if symbol in key:
                glyph(pen, x + rng.uniform(-1, 1), y + rng.uniform(-1, 1),
                      rotated(key[symbol], turn), rng)
            elif symbol != " ":
                pen.text((x, y), symbol, fill=INK, anchor="mm", font=ImageFont.load_default(size=30))
    pen.line((LEFT, 605, image.width - LEFT, 605), fill="#ad9879", width=2)
    note = [
        "Binding slips disagree: A B C D / A C B D. The first four stamps on each strip read SEAL.",
        "The stamps may be turned in quarter-turn steps. Keep the boxes in place.",
        f"Accession check: after removing the seals, read {len(middle)} characters starting at cell {start + 1}.",
        f"The index starts at the first R. The separate register gives: {middle}",
    ]
    for i, line in enumerate(note):
        pen.text((LEFT, 620 + 25 * i), line, fill=INK, font=ImageFont.load_default(size=19))
    tags = PngImagePlugin.PngInfo()
    tags.add_text("Accession check", f"{start + 1}:{middle}")
    public = HERE / "participants"
    public.mkdir(parents=True, exist_ok=True)
    image.save(public / "lost_alphabet.png", pnginfo=tags)


if __name__ == "__main__":
    main()
