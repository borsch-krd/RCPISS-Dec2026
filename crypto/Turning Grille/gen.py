#!/usr/bin/env python3
"""Turning Grille — генератор.

Решётка Флейсснера 10×10. На карточке записаны заголовки проходов.

Запуск:  python3 gen.py [--flag 'RCPISS{...}'] [--seed N]
Пишет:
  participants/turning_grille.zip — таблица, трафарет и карточка
  steps.png                   — 4 положения трафарета поверх таблицы (райтап)
  answer.txt                  — открытый текст целиком
"""
import argparse, os, random, re, string
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from PIL import Image, ImageDraw, ImageFont

FLAG = "RCPISS{FOUR_QUARTER_TURNS_REVEAL_ALL_WELXTNDRKX}"
SHIFT_HANDOVER = "RCPISS{WATCH_RELIEVED_AT_MIDNIGHT_XFNDWH}"
PREFIX = "NIGHTWATCHCODE"
N, CELL, MARGIN = 10, 64, 70
S = MARGIN * 2 + N * CELL
CORNERS = ("NW", "NE", "SE", "SW")
TAG_SIZE = 3
PACKET_SIZE = N * N // 4 - TAG_SIZE


def rot_cw(r, c):
    return c, N - 1 - r


def scan(holes, turns, right_to_left):
    for _ in range(turns):
        holes = [rot_cw(*p) for p in holes]
    return sorted(holes, key=lambda p: (p[0], -p[1] if right_to_left else p[1]))


def make_holes(rng):
    holes = []
    for r in range(N // 2):            # по одной клетке из каждой орбиты поворота
        for c in range(N // 2):
            p = (r, c)
            for _ in range(rng.randrange(4)):
                p = rot_cw(*p)
            holes.append(p)
    return holes


def build(holes, tags, message, lock_rows, route):
    grid = [[None] * N for _ in range(N)]
    packets = []
    for i, (turns, right_to_left) in enumerate(route):
        windows = scan(holes, turns, right_to_left)
        shift = lock_rows[i] + sum(r == lock_rows[i] - 1 for r, _ in windows)
        chunk = message[i * PACKET_SIZE : (i + 1) * PACKET_SIZE]
        packet = tags[i] + chunk.translate(str.maketrans(
            string.ascii_uppercase, string.ascii_uppercase[shift:] + string.ascii_uppercase[:shift]
        ))
        for (r, c), char in zip(windows, packet):
            grid[r][c] = char
        packets.append((shift, chunk))
    return grid, packets


def has_unique_tags(grid, holes, tags, route):
    reversed_tags = [
        "".join(grid[r][c] for r, c in scan(holes, corner, not direction)[:TAG_SIZE])
        for corner, direction in route
    ]
    return not set(reversed_tags).intersection(tags)


def cell_xy(r, c):
    return MARGIN + c * CELL, MARGIN + r * CELL


def render_grid(grid):
    img = Image.new("RGB", (S, S), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=38)
    small = ImageFont.load_default(size=18)
    for r in range(N):
        for c in range(N):
            x, y = cell_xy(r, c)
            d.rectangle([x, y, x + CELL, y + CELL], outline=(150, 150, 150), width=2)
            d.text((x + CELL / 2, y + CELL / 2), grid[r][c], font=font, fill="black", anchor="mm")
    for i in range(N):                 # номера строк и столбцов — удобно выписывать
        d.text((MARGIN + i * CELL + CELL / 2, MARGIN / 2), str(i + 1), font=small, fill=(120, 120, 120), anchor="mm")
        d.text((MARGIN / 2, MARGIN + i * CELL + CELL / 2), str(i + 1), font=small, fill=(120, 120, 120), anchor="mm")
    return img


def render_grille(holes):
    img = Image.new("RGBA", (S, S), (120, 85, 55, 255))
    d = ImageDraw.Draw(img)
    for r, c in holes:
        x, y = cell_xy(r, c)
        d.rectangle([x + 4, y + 4, x + CELL - 4, y + CELL - 4], fill=(0, 0, 0, 0))
    d.ellipse([18, 18, 50, 50], fill=(230, 40, 40, 255))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flag", default=FLAG)
    ap.add_argument("--seed", type=int, default=5280600375618723620)
    a = ap.parse_args()
    if not re.fullmatch(r"RCPISS\{[A-Z_]+\}", a.flag):
        ap.error("expected RCPISS{...} with uppercase letters and underscores")
    rng = random.Random(a.seed)

    capacity = PACKET_SIZE * 4
    msg = PREFIX + a.flag
    if len(msg) > capacity:
        ap.error(f"flag is too long (maximum {capacity - len(PREFIX)} characters)")
    msg += "".join(rng.choice(string.ascii_uppercase) for _ in range(capacity - len(msg)))
    alternate = SHIFT_HANDOVER
    if alternate.count("E") == a.flag.count("E"):
        alternate = alternate[:-1] + "_E}"
    draft = PREFIX + alternate
    draft += "".join(rng.choice(string.ascii_uppercase) for _ in range(capacity - len(draft)))
    while True:
        letters = rng.sample(string.ascii_uppercase, 4 * TAG_SIZE)
        tags = ["".join(letters[i:i + TAG_SIZE]) for i in range(0, len(letters), TAG_SIZE)]
        route = [(k, bool(rng.randrange(2))) for k in rng.sample(range(4), 4)]
        lock_rows = rng.sample(range(2, 10), 4)
        holes = make_holes(rng)
        grid, packets = build(holes, tags, msg, lock_rows, route)
        preliminary, _ = build(holes, tags, draft, lock_rows, route)
        if all(has_unique_tags(sheet, holes, tags, route) for sheet in (grid, preliminary)):
            break

    g, t = render_grid(grid), render_grille(holes)

    # райтап: 4 положения трафарета поверх таблицы
    steps = Image.new("RGB", (S * 2 + 20, S * 2 + 20), "white")
    for k, (turns, _) in enumerate(route):
        tt = t.rotate(-90 * turns)
        comp = g.convert("RGBA"); comp.alpha_composite(tt)
        steps.paste(comp.convert("RGB").resize((S, S)), ((k % 2) * (S + 20), (k // 2) * (S + 20)))
    here = os.path.dirname(os.path.abspath(__file__))
    pub = os.path.join(here, "participants")
    os.makedirs(pub, exist_ok=True)
    g.save(os.path.join(pub, "ledger_23.png"))
    render_grid(preliminary).save(os.path.join(pub, "ledger_17.png"))
    t.save(os.path.join(pub, "grille.png"))
    card = ["ВЕЧЕРНЯЯ СМЕНА / ЖУРНАЛ ПРИЁМА", "",
            "Листы 17 и 23 хранили в одной папке. Оба готовили по этой решётке.",
            "Подлинный лист определяют по квитанции отправки в конце журнала.", "",
            "Повернуть решётку четырьмя способами, красной меткой к каждому углу.",
            "Набирать окна сверху вниз. Внутри строк одного прохода идти всегда",
            "от одного края: либо слева направо, либо справа налево.", "",
            "Печать у начала каждого прохода занимает три клетки. Перед отправкой",
            "сверить печати по журналу. В донесение идут только клетки после печати.", "",
            "Для букв после печати: сложить номер контрольной строки с числом окон",
            "этой строки. На столько позиций мы сдвинули буквы вперёд по A–Z",
            "(после Z идёт A). Скобки и подчёркивания оставили на месте.", "",
            "№   Печать   Строка"]
    card.extend(f"{i}   {tag}      {row}" for i, (tag, row) in enumerate(zip(tags, lock_rows), 1))
    card.extend(("", "КВИТАНЦИЯ ОТПРАВКИ",
                 f"Число букв E внутри фигурных скобок: {a.flag.count('E')}"))
    (Path(pub) / "route.txt").write_text("\n".join(card) + "\n", encoding="utf-8")
    with ZipFile(Path(pub) / "turning_grille.zip", "w", ZIP_DEFLATED) as archive:
        for name in ("ledger_17.png", "ledger_23.png", "grille.png", "route.txt"):
            archive.write(Path(pub) / name, name)
    steps.resize((S, S)).save(os.path.join(here, "steps.png"))
    answer = [f"{tag} {CORNERS[turns]} {'<-' if rtl else '->'} row={row} shift={shift} {chunk}"
              for tag, (turns, rtl), row, (shift, chunk) in zip(tags, route, lock_rows, packets)]
    (Path(here) / "answer.txt").write_text("\n".join([*answer, "", msg]) + "\n", encoding="utf-8")
    print("ok:", msg)


if __name__ == "__main__":
    main()
