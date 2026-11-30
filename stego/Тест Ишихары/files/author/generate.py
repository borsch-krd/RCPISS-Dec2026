"""Rebuild the shared tournament ZIP and its fixed organizer key. Requires FFmpeg with libx264."""

import argparse
import hashlib
import json
import math
import os
import random
import subprocess
import tempfile
import zipfile
from collections import defaultdict
from itertools import chain
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


SIZE = 864
SCALE = 2
CENTER = (432, 432)
RADIUS = 360
FPS = 25
PAPER = (250, 249, 243)
SHIFT = 4
ALPHABET = "ACDEFHJKMNPRTUVWXY3479"
VIDEO_SHA256 = "3e86f41b29e73e4cb8bf8fbce55088276a67c944898b91be29f074bef2aaf9dd"
COLUMNS = (282, 582)
CONTROL_Y = 824
CONTROLS = tuple((x, CONTROL_Y, 13) for x in COLUMNS)

# Each pair supplies the inks for the field and for its visible number.
PALETTES = (
    ("57777a 71908d 849899 698289 52787a 90a39a", "e09b54 f4bd73 efab62 edc089 f0b461"),
    ("a5ae70 c3bb7e b8b274 98a46b cac18f c5bc74", "ab5946 bc6b4f b76056 965155 c67155"),
    ("e29b68 eeb07b dfa261 e6b083 efb47d e8a57a", "546c51 697e63 3c735e 688e73 537c61"),
    ("776b96 5b678f 837aa8 6979a4 8384a8 665e88", "e1a2a2 d9bbc0 eabbab e1a6ae d5ac9e"),
    ("c4c778 b8c677 b1c38c cdd38b adc48a c9cf92", "386c6e 537b74 658478 547568 44727a"),
    ("95785f 886a59 a08163 826957 a78a6d 97806c", "e9aaa1 e1a596 edbead dca4a3 e5b3a8"),
    ("65738f 4f748c 5e799b 727c9e 546d86 697f9b", "d3acd0 cba7c7 d8bbd3 d0b4d0 e3b9cb"),
    ("c1ad6a dcb978 d1b47b debb85 cba66a d2bd93", "87536b 985b76 995f69 865a70 a16875"),
    ("728269 82926d 67836d 899570 627d67 788f78", "e3b675 ebbe81 dfaa74 f2c78f efb57b"),
    ("bcacc4 c1b2cc cab9ce b9acc5 d2bfd3 c5b7ce", "645c8a 70648e 57688c 6a6992 5e6794"),
)


def find_font(size, windows_file, linux_file, env_name):
    custom = os.getenv(env_name)
    if custom:
        return ImageFont.truetype(custom, size)
    if "WINDIR" in os.environ:
        path = Path(os.environ["WINDIR"]) / "Fonts" / windows_file
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.truetype(linux_file, size)


def glyph_mask(character, font, height, width, stroke=0, *, center=CENTER):
    stamp = Image.new("L", (1050, 1050))
    ImageDraw.Draw(stamp).text((50, 50), character, font=font, anchor="lt",
                               fill=255, stroke_width=stroke, stroke_fill=255)
    stamp = stamp.crop(stamp.getbbox())
    scale = min(width / stamp.width, height / stamp.height)
    stamp = stamp.resize((round(stamp.width * scale), round(stamp.height * scale)),
                         Image.Resampling.LANCZOS)
    mask = Image.new("L", (SIZE, SIZE))
    mask.paste(stamp, (center[0] - stamp.width // 2, center[1] - stamp.height // 2))
    return np.asarray(mask) > 127


def pack_dots():
    rng = random.Random(4573)
    cell = 42
    centers = defaultdict(list)
    dots = []
    for low, high, attempts in ((12, 19, 740), (7.3, 12, 18000), (4.4, 7.4, 27000),
                                (2.9, 4.7, 31000)):
        for _ in range(attempts):
            radius = rng.uniform(low, high)
            x, y = rng.uniform(-RADIUS, RADIUS), rng.uniform(-RADIUS, RADIUS)
            if x*x + y*y > (RADIUS - radius) ** 2:
                continue
            cx, cy = math.floor(x/cell), math.floor(y/cell)
            neighbors = (dot for i in range(cx-1, cx+2) for j in range(cy-1, cy+2)
                         for dot in centers.get((i, j), ()))
            if any((x-u)**2 + (y-v)**2 < (radius+r+1.25)**2 for u, v, r in neighbors):
                continue
            dot = (x, y, radius)
            dots.append(dot)
            centers[cx, cy].append(dot)
    return dots


def colors(hex_codes):
    return [tuple(bytes.fromhex(value)) for value in hex_codes.split()]


def shifted(color, delta):
    return tuple(min(255, max(0, value + delta)) for value in color)


def dot_bounds(x, y, radius):
    return tuple(round(t * SCALE) for t in (x-radius, y-radius, x+radius, y+radius))


def placed_dots(card, dots):
    angle = card * 2.399963
    sin, cos = math.sin(angle), math.cos(angle)
    for u, v, radius in dots:
        x = CENTER[0] + cos*u - sin*v
        y = CENTER[1] + sin*u + cos*v
        yield round(y), round(x), radius, dot_bounds(x, y, radius)


def print_halves(draw, bbox, ink, common, split):
    draw.ellipse(bbox, fill=shifted(ink, common + split))
    draw.pieslice(bbox, -90, 90, fill=shifted(ink, common - split))


def exposures(card, visible, hidden, dots):
    rng = random.Random(0xD0E7 + 3059*card)
    field, numeral = map(colors, PALETTES[card])
    frames = [Image.new("RGB", (SIZE*SCALE, SIZE*SCALE), PAPER) for _ in range(2)]
    ordinary, rare = [ImageDraw.Draw(frame) for frame in frames]
    controls = ((y, x, r, dot_bounds(x, y, r)) for x, y, r in CONTROLS)
    for row, col, _, bbox in chain(placed_dots(card, dots), controls):
        ink = tuple(max(16, min(239, c)) for c in rng.choice(numeral if visible[row, col] else field))
        common_step = rng.choice((-SHIFT, SHIFT))
        split_step = rng.choice((-SHIFT, SHIFT))
        common = rng.randint(-3, 3) + common_step
        split = rng.randint(-3, 3) + split_step

        # Flip one symmetric random term. Each still has the same ink distribution;
        # across time the two halves move together inside the glyph and apart outside.
        print_halves(ordinary, bbox, ink, common, split)
        if hidden[row, col]:
            common -= 2 * common_step
        else:
            split -= 2 * split_step
        print_halves(rare, bbox, ink, common, split)
    for frame in frames:
        yield frame.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def hidden_mask(card, font):
    left, right = COLUMNS
    mask = glyph_mask(card["left"], font, 292, 206, stroke=9, center=(left, CENTER[1]))
    mask |= glyph_mask(card["right"], font, 292, 206, stroke=9, center=(right, CENTER[1]))
    mask[CONTROL_Y, left if card["active"] == "left" else right] = True
    return mask


def render(cards, destination, ffmpeg):
    dots = pack_dots()
    number_font = find_font(770, "trebucit.ttf", "DejaVuSans-Oblique.ttf", "KARTOTEKA_NUMBER_FONT")
    secret_font = find_font(700, "arialbd.ttf", "DejaVuSans-Bold.ttf", "KARTOTEKA_SYMBOL_FONT")
    command = [
        ffmpeg, "-v", "error", "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{SIZE}x{SIZE}", "-framerate", str(FPS), "-i", "pipe:0",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-frames:v", str(len(cards) * FPS), "-an", "-map_metadata", "-1", "-c:v", "libx264",
        "-preset", "fast", "-qp", "12", "-bf", "0", "-g", str(FPS), "-sc_threshold", "0",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-movflags", "+faststart", str(destination),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        try:
            for index, card in enumerate(cards):
                visible = glyph_mask(str(card["cell"]), number_font, 425, 336, stroke=6)
                hidden = hidden_mask(card, secret_font)
                ordinary, rare = (image.tobytes() for image in exposures(index, visible, hidden, dots))
                for frame in range(FPS):
                    process.stdin.write(rare if frame == card["frame_in_second"] else ordinary)
        finally:
            process.stdin.close()
        if process.wait():
            raise RuntimeError("FFmpeg could not finish encoding.")


def read_instance(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cards"), list) or len(data["cards"]) != 10:
        raise ValueError("The key must describe ten cards.")
    letters = {}
    moments = set()
    for card in data["cards"]:
        cell, frame = card["cell"], card["frame_in_second"]
        if type(cell) is not int or cell not in range(10) or cell in letters:
            raise ValueError("Each cell from 0 to 9 must occur exactly once.")
        if type(frame) is not int or frame not in range(1, FPS-1) or frame in moments:
            raise ValueError("Each card requires a distinct interior frame.")
        left, right = card["left"], card["right"]
        if (left not in set(ALPHABET) or right not in set(ALPHABET) or left == right
                or card["active"] not in ("left", "right")):
            raise ValueError("Invalid pair of candidates or control side.")
        letters[cell] = card[card["active"]]
        moments.add(frame)
    answer = "".join(letters[cell] for cell in range(10))
    if data.get("flag") != f"RCPISS{{{answer}}}":
        raise ValueError("The flag disagrees with the active columns in the key.")
    return data


def issue(destination, instance, ffmpeg):
    if destination.exists():
        raise FileExistsError(f"Choose a new directory: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    brief = Path(__file__).with_name("brief.txt").read_text(encoding="utf-8-sig").encode("utf-8")
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        staging = Path(scratch)
        release = staging / "release"
        release.mkdir()
        video = staging / "plates.mp4"
        render(instance["cards"], video, ffmpeg)
        movie = video.read_bytes()
        if hashlib.sha256(movie).hexdigest() != VIDEO_SHA256:
            raise ValueError("Rendered video differs from the tournament master. Use the shipped ishihara.zip "
                             "or rebuild with the fonts and encoder listed in the README.")
        with zipfile.ZipFile(release / "ishihara.zip", "x") as archive:
            for name, content in (("Условие.txt", brief), ("plates.mp4", movie)):
                entry = zipfile.ZipInfo(name)
                entry.create_system = 0
                archive.writestr(entry, content, compress_type=zipfile.ZIP_STORED)
        (release / "instance.json").write_bytes((json.dumps(instance, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        release.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path, help="A new directory for the ZIP and organizer key.")
    parser.add_argument("--instance", type=Path, help="Optional copy of the fixed tournament key.")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="FFmpeg executable with libx264.")
    args = parser.parse_args()
    try:
        key = read_instance(Path(__file__).with_name("instance.json"))
        if args.instance and read_instance(args.instance) != key:
            raise ValueError("All teams use the fixed tournament key in files/author/instance.json.")
        issue(args.output_dir.resolve(), key, args.ffmpeg)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
