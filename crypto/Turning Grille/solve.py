#!/usr/bin/env python3
"""Turning Grille — эталонное решение только по файлам участника.

Окна трафарета находим по прозрачности grille.png, буквы таблицы grid.png
распознаём сравнением с эталонными глифами шрифта (участник читает
их глазами). Направления проверяем по печатям в начале проходов.

    python3 solve.py [путь/к/participants]
"""
import os, re, string, sys
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

N, CELL, MARGIN = 10, 64, 70
pub = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "participants")

grille = Image.open(os.path.join(pub, "grille.png")).convert("RGBA")
center = lambda r, c: (MARGIN + c * CELL + CELL // 2, MARGIN + r * CELL + CELL // 2)

holes = [(r, c) for r in range(N) for c in range(N) if grille.getpixel(center(r, c))[3] == 0]
assert len(holes) == 25, f"окон {len(holes)}, ожидалось 25"

font = ImageFont.load_default(size=38)
alphabet = string.ascii_uppercase + "{}_"
templates = {}
for ch in alphabet:
    im = Image.new("L", (CELL - 8, CELL - 8), 255)
    ImageDraw.Draw(im).text(((CELL - 8) / 2, (CELL - 8) / 2), ch, font=font, fill=0, anchor="mm")
    templates[ch] = im


def read(grid, r, c):
    x, y = MARGIN + c * CELL + 4, MARGIN + r * CELL + 4
    crop = grid.crop((x, y, x + CELL - 8, y + CELL - 8))
    diff = lambda ch: ImageStat.Stat(ImageChops.difference(crop, templates[ch])).sum[0]
    return min(alphabet, key=diff)


corners = ("NW", "NE", "SE", "SW")
card = (Path(pub) / "route.txt").read_text(encoding="utf-8")
route = re.findall(r"^([1-4]) +([A-Z]{3}) +([2-9])$", card, re.MULTILINE)
assert [int(i) for i, _, _ in route] == list(range(1, 5))
lock_rows = {tag: int(row) for _, tag, row in route}
assert len(lock_rows) == 4
[seal_count] = re.findall(r"^Число букв E внутри фигурных скобок: (\d+)$", card, re.MULTILINE)


def decode(path):
    grid = Image.open(path).convert("L")
    rows = ["".join(read(grid, r, c) for c in range(N)) for r in range(N)]
    hits = {tag: [] for tag in lock_rows}
    cur = holes
    for corner in corners:
        for direction in (1, -1):
            order = sorted(cur, key=lambda p: (p[0], p[1] * direction))
            candidate = "".join(rows[r][c] for r, c in order)
            tag = candidate[:3]
            if tag in hits:
                row = lock_rows[tag]
                shift = row + sum(r == row - 1 for r, _ in cur)
                abc = string.ascii_uppercase
                payload = candidate[3:].translate(str.maketrans(abc, abc[-shift:] + abc[:-shift]))
                hits[tag].append((corner, direction, shift, payload))
        cur = [(c, N - 1 - r) for r, c in cur]
    out, seen = "", set()
    for pass_no, tag, _ in route:
        [(corner, direction, shift, payload)] = hits[tag]
        assert corner not in seen
        seen.add(corner)
        print(f"проход {pass_no}: {tag} {corner} {'->' if direction == 1 else '<-'}, сдвиг {shift}: {payload}")
        out += payload
    match = re.search(r"RCPISS\{([A-Z_]+)\}", out)
    assert match
    return match.group(), match.group(1).count("E")


verified = []
for filename in ("ledger_17.png", "ledger_23.png"):
    flag, count = decode(Path(pub) / filename)
    valid = count == int(seal_count)
    print(f"{filename}: {flag} | receipt {'PASS' if valid else 'FAIL'} ({count} E)")
    if valid:
        verified.append(flag)
[accepted] = verified
print(f"Verified: {accepted}")
