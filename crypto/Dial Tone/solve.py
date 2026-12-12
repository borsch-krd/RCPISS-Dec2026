#!/usr/bin/env python3
"""Dial Tone — эталонное решение по WAV и карточке раскладки.

1. Режем запись на окна по 10 мс и алгоритмом Гёрцеля ищем пары DTMF-частот.
2. Склеиваем окна в нажатия и меряем паузы между ними.
3. Паузы делятся на два кластера: короткие (внутри буквы) и длинные (между буквами).
4. Группа одинаковых нажатий -> буква по раскладке multi-tap.

    python3 solve.py [путь/к/dial_tone.wav]
"""
import os, re, sys, wave
from pathlib import Path
import numpy as np

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "participants", "dial_tone.wav")
with wave.open(path) as w:
    sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32768

LOWS, HIGHS = [697, 770, 852, 941], [1209, 1336, 1477]
PAD = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["*", "0", "#"]]
card = Path(path).with_name("keypad.txt").read_text(encoding="utf-8")
test_phrase = re.search(r"operator keys ([A-Z ]+) before", card).group(1)
cards = {}
for part in re.split(r"^INSERT ", card, flags=re.MULTILINE)[1:]:
    revision, _, entries = part.partition("\n")
    keys = dict(re.findall(r"^([2-9]) = ([A-Z]+)$", entries, re.MULTILINE))
    if len(keys) != 8 or sorted("".join(keys.values())) != list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        raise ValueError(f"invalid keypad insert {revision}")
    keys.update({"0": " ", "1": "_", "*": "{", "#": "}"})
    if revision in cards:
        raise ValueError(f"duplicate keypad insert {revision}")
    cards[revision] = keys


def goertzel(frame, f):
    k = 2 * np.cos(2 * np.pi * f / sr)
    s1 = s2 = 0.0
    for v in frame:
        s1, s2 = v + k * s1 - s2, s1
    return s1 * s1 + s2 * s2 - k * s1 * s2


# 1. окна по 10 мс
win = int(sr * 0.010)
labels = []
for i in range(0, len(x) - win, win):
    fr = x[i:i + win]
    pl = [goertzel(fr, f) for f in LOWS]
    ph = [goertzel(fr, f) for f in HIGHS]
    lo, hi = int(np.argmax(pl)), int(np.argmax(ph))
    noise = np.median(pl + ph)
    labels.append(PAD[lo][hi] if pl[lo] > 8 * noise and ph[hi] > 8 * noise else None)

# 2. нажатия = непрерывные участки одинаковой метки (≥3 окон)
events, i = [], 0
while i < len(labels):
    if labels[i] is None:
        i += 1; continue
    j = i
    while j < len(labels) and labels[j] == labels[i]:
        j += 1
    if j - i >= 2:
        if events and events[-1][0] == labels[i] and i - events[-1][2] <= 3:
            events[-1] = (labels[i], events[-1][1], j)   # шум разорвал одно нажатие
        else:
            events.append((labels[i], i, j))
    i = j
gaps = np.array([(b[1] - a[2]) * 10 for a, b in zip(events, events[1:])])  # мс

# 3. порог между короткими и длинными паузами (2-means)
t = gaps.mean()
for _ in range(20):
    t = (gaps[gaps < t].mean() + gaps[gaps >= t].mean()) / 2
print(f"нажатий: {len(events)}, паузы: короткие ~{gaps[gaps < t].mean():.0f} мс, "
      f"длинные ~{gaps[gaps >= t].mean():.0f} мс, порог {t:.0f} мс")
print("наивный DTMF-декодер видит:", "".join(e[0] for e in events)[:60], "...")

# 4. группы -> буквы
groups, cur = [], events[0][0]
for (k1, _, _), (k2, _, _), g in zip(events, events[1:], gaps):
    if g >= t or k1 != k2:
        groups.append(cur); cur = k2
    else:
        cur += k2
groups.append(cur)
def read_groups(keys, encoded):
    return "".join(keys[g[0]][len(g) - 1] if len(g) <= len(keys[g[0]]) else "?"
                   for g in encoded)


matches = []
for revision, keys in cards.items():
    decoded = read_groups(keys, groups)
    probe, candidate = decoded[:len(test_phrase) + 1], decoded[len(test_phrase) + 1:]
    valid_format = re.fullmatch(r"RCPISS\{[A-Z_]+\}", candidate)
    valid_probe = probe == test_phrase + " "
    print(f"INSERT {revision}: {probe.strip()!r} | {candidate} | "
          f"{'PASS' if valid_probe and valid_format else 'FAIL'}")
    if valid_probe and valid_format:
        matches.append((revision, candidate))

if len(matches) != 1:
    raise SystemExit(f"expected exactly one matching insert; got {len(matches)}")
revision, flag = matches[0]
print(f"active insert: {revision}")
print("groups:", " ".join(groups))
print("flag:", flag)
