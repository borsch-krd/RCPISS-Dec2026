#!/usr/bin/env python3
"""Dial Tone — генератор.

Сообщение набрано на кнопочном телефоне в режиме SMS (multi-tap).
Группы букв переставлены по клавишам 2–9. Сервисное досье содержит две редакции.
  0 = пробел, 1 = '_', * = '{', # = '}'
Нажатия одной буквы разделены короткой паузой,
соседние буквы — длинной. Обычный DTMF-декодер выдаёт только цифры и теряет
паузы, поэтому «2 22» и «222» для него одинаковы.

Запуск:  python3 gen.py [--flag ...] [--seed N]
Пишет:
  participants/dial_tone.zip — dial_tone.wav и keypad.txt
  waveform.png   — осциллограмма начала записи для райтапа
  answer.txt     — сообщение и последовательность нажатий
"""
import argparse, re, string, wave
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FLAG = "RCPISS{PAUSES_MATTER_MORE_THAN_TONES_WUKEVZHMCX}"
SELF_TEST = "HELLO RADIO"
SR = 8000

KEYS = {"2": "ABC", "3": "DEF", "4": "GHI", "5": "JKL", "6": "MNO",
        "7": "PQRS", "8": "TUV", "9": "WXYZ"}
SPECIAL = {" ": "0", "_": "1", "{": "*", "}": "#"}
LOW = {"1": 697, "2": 697, "3": 697, "4": 770, "5": 770, "6": 770,
       "7": 852, "8": 852, "9": 852, "*": 941, "0": 941, "#": 941}
HIGH = {"1": 1209, "4": 1209, "7": 1209, "*": 1209, "2": 1336, "5": 1336,
        "8": 1336, "0": 1336, "3": 1477, "6": 1477, "9": 1477, "#": 1477}


def presses(ch, keys):
    if ch in SPECIAL:
        return SPECIAL[ch]
    for k, v in keys.items():
        if ch in v:
            return k * (v.index(ch) + 1)
    raise ValueError(ch)


def tone(key, dur, rng):
    t = np.arange(int(SR * dur)) / SR
    drift = 1 + rng.uniform(-0.006, 0.006)          # «живой» аппарат
    s = 0.5 * np.sin(2 * np.pi * LOW[key] * drift * t) + 0.5 * np.sin(2 * np.pi * HIGH[key] * drift * t)
    env = np.minimum(1, np.minimum(t, t[::-1]) / 0.005)   # без щелчков
    return s * env


def silence(dur):
    return np.zeros(int(SR * dur))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flag", default=FLAG)
    ap.add_argument("--seed", type=int, default=777)
    ap.add_argument("--out", type=Path,
                    default=Path(__file__).resolve().parent / "participants")
    a = ap.parse_args()
    if not re.fullmatch(r"RCPISS\{[A-Z_]+\}", a.flag):
        ap.error("expected RCPISS{...} with uppercase letters and underscores")
    rng = np.random.default_rng(a.seed)

    protected = set(SELF_TEST + "RCPISS")
    eligible = [letter for letter in a.flag[7:-1] if letter in string.ascii_uppercase
                and letter not in protected]
    if not eligible:
        ap.error("the flag body must contain a letter outside HELLO, RADIO and RCPISS")
    witness = eligible[-1]
    alternatives = [letter for letter in reversed(string.ascii_uppercase)
                    if letter not in protected and letter != witness]
    other = next((letter for letter in alternatives if letter not in a.flag), alternatives[0])
    test_phrase = f"{SELF_TEST} {witness}"
    msg = f"{test_phrase} {a.flag}"
    symbols = list(KEYS)
    shuffled = rng.permutation(list(KEYS.values()))
    if list(shuffled) == list(KEYS.values()):
        shuffled = np.roll(shuffled, 1)
    keys = dict(zip(symbols, shuffled))
    groups = [presses(c, keys) for c in msg]

    # One exchange of labels preserves the key sizes and the whole flag wrapper.
    swap = str.maketrans(witness + other, other + witness)
    older_keys = {digit: letters.translate(swap) for digit, letters in keys.items()}
    revisions = sorted(rng.choice(np.arange(100, 999), size=2, replace=False), reverse=True)
    cards = sorted(zip(revisions, (keys, older_keys)))

    parts = [silence(0.8)]
    for g in groups:
        for i, k in enumerate(g):
            parts.append(tone(k, rng.uniform(0.07, 0.10), rng))
            if i < len(g) - 1:
                parts.append(silence(rng.uniform(0.07, 0.13)))      # внутри буквы
        parts.append(silence(rng.uniform(0.45, 0.75)))             # между буквами
    parts.append(silence(0.6))
    x = np.concatenate(parts) * 0.45
    x += rng.normal(0, 0.06, len(x))                                # шум линии
    x += 0.05 * np.sin(2 * np.pi * 50 * np.arange(len(x)) / SR)     # фон 50 Гц
    pcm = np.clip(x, -1, 1)
    pcm = (pcm * 32000).astype("<i2").tobytes()

    here = Path(__file__).resolve().parent
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "dial_tone.wav"
    card = [
        "BENCH FILE / LINE 9",
        "",
        "Two keypad inserts were filed for this handset. Neither was marked as fitted.",
        f"On line check, the operator keys {test_phrase} before typing the message.",
        "0 = space   1 = underscore   * = left brace   # = right brace",
    ]
    for revision, labels in cards:
        card.extend(("", f"INSERT {revision}", "Digit on line   Letters on key"))
        card.extend(f"{digit} = {letters}" for digit, letters in labels.items())
    (a.out / "keypad.txt").write_text("\n".join(card) + "\n", encoding="ascii")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm)

    with ZipFile(a.out / "dial_tone.zip", "w", ZIP_DEFLATED) as archive:
        for name in ("dial_tone.wav", "keypad.txt"):
            archive.write(a.out / name, name)

    # Осциллограмма с амплитудной огибающей для первых 6.5 секунд.
    seg = x[: int(SR * 6.5)]
    image = Image.new("RGB", (1100, 270), "white")
    pen = ImageDraw.Draw(image)
    pen.text((30, 18), "HELLO  /  " + "   ".join(groups[:5]), fill="#1f3b5b",
             font=ImageFont.load_default(size=24))
    for i, block in enumerate(np.array_split(seg, 1040)):
        pen.line((30 + i, 137 - 120 * block.max(), 30 + i, 137 - 120 * block.min()),
                 fill="#1f3b5b")
    for sec in range(7):
        column = 30 + round(sec / 6.5 * 1040)
        pen.text((column, 239), str(sec) + " s", fill="#1f3b5b")
    if a.out.resolve() == here / "participants":
        image.save(here / "waveform.png")

    if a.out.resolve() == here / "participants":
        (here / "answer.txt").write_text(
            msg + "\n" + " ".join(groups) + f"\nINSERT {revisions[0]}\n", encoding="ascii")
    print(f"Active insert: {revisions[0]}")
    print(f"ok: {len(x) / SR:.1f} c, {sum(map(len, groups))} нажатий")
    print(" ".join(groups))


if __name__ == "__main__":
    main()
