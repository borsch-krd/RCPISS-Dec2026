"""Read the two imprints and their control marks. Usage: solve.py plates.mp4 result.png"""
import argparse
from pathlib import Path

import cv2
import numpy as np


KERNEL = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
PAPER = (243, 247, 249)
INK = (46, 53, 48)
GREEN = (97, 104, 34)


def read_imprints(frames):
    changes = [np.count_nonzero(cv2.absdiff(a, b) >= 4) for a, b in zip(frames, frames[1:])]
    k = 1 + int(np.argmax(np.minimum(changes[:-1], changes[1:])))
    normal = frames[k - 1]
    delta = frames[k].astype(np.int16) - normal.astype(np.int16)

    # Erode the printed dots slightly so narrow gaps survive compression.
    dots = cv2.erode((normal < 235).astype(np.uint8), KERNEL)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(dots, connectivity=8)
    keep = np.zeros(len(stats), dtype=bool)
    for i in range(1, len(stats)):
        x, y, w, h, area = stats[i]
        if not (7 <= area <= 1600 and 0.65 <= w / h <= 1.5):
            continue
        strip = delta[y + int(.35*h):y + int(.65*h) + 1, x:x + w]
        left = np.median(strip[:, int(.16*w):int(.38*w) + 1])
        right = np.median(strip[:, int(.61*w):int(.83*w) + 1])
        keep[i] = left * right > 0 and min(abs(left), abs(right)) >= 2.5

    mask = cv2.dilate(keep[labels].astype(np.uint8) * 255, KERNEL)
    # The two isolated dots under the plate use exactly the same test as the glyph dots.
    controls = [np.count_nonzero(mask[800:845, x-20:x+21]) for x in (282, 582)]
    if sum(value > 50 for value in controls) != 1:
        raise ValueError(f"Ambiguous controls: {controls}")
    return k, mask, int(np.argmax(controls))


def text(image, label, x, y, size=0.55):
    cv2.putText(image, label, (x, y), cv2.FONT_HERSHEY_SIMPLEX,
                size, INK, 1, cv2.LINE_AA)


def tile(ordinary, mask, active, moment):
    panel = np.full((166, 370, 3), PAPER, dtype=np.uint8)
    panel[27:155, 6:134] = cv2.resize(ordinary[60:804, 60:804], (128, 128),
                                      interpolation=cv2.INTER_AREA)
    text(panel, f"{moment:.2f} s", 38, 20)
    for index, center in enumerate((282, 582)):
        start = 142 + index * 112
        glyph = mask[270:594, center-110:center+110]
        glyph = cv2.resize(glyph, (92, 132), interpolation=cv2.INTER_AREA)
        panel[26:158, start:start+92] = cv2.cvtColor(255 - glyph, cv2.COLOR_GRAY2BGR)
        text(panel, ("L", "R")[index], start+41, 20)
        if index == active:
            cv2.rectangle(panel, (start-3, 23), (start+94, 160), GREEN, 3)
    return panel


def solve(video, output):
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f"Cannot open {video}")
    tiles = []
    try:
        if abs(cap.get(cv2.CAP_PROP_FPS) - 25) > .01:
            raise ValueError("Expected the original 25 fps recording")
        for second in range(10):
            frames = []
            for j in range(25):
                ok, frame = cap.read()
                if not ok or frame.shape[:2] != (864, 864):
                    raise ValueError("Expected ten 864 x 864 plates of 25 frames")
                if j == 0:
                    ordinary = frame
                frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
            k, mask, active = read_imprints(frames)
            moment = second + k / 25
            tiles.append(tile(ordinary, mask, active, moment))
            print(f"{moment:5.2f} s   {('L', 'R')[active]}")
        if cap.read()[0]:
            raise ValueError("Unexpected frames after the last plate")
    finally:
        cap.release()

    rows = [np.hstack(tiles[i:i+2]) for i in range(0, 10, 2)]
    ok, encoded = cv2.imencode(".png", np.vstack(rows))
    if not ok:
        raise ValueError("Cannot encode the contact sheet")
    output.write_bytes(encoded.tobytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    solve(args.video, args.output)

