#!/usr/bin/env python3
"""Build the BLUEPRINT-64 diagram, capture and participant ZIP."""
import argparse
import math
import random
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from PIL import Image, ImageDraw, ImageFont

MASK_32 = (1 << 32) - 1
MASK_64 = (1 << 64) - 1


def make_board(rng):
    while True:
        columns = rng.sample(range(1, 16), 4)
        values = [0]
        for column in columns:
            values += [value ^ column for value in values]
        if len(set(values)) == 16:
            break

    bias = rng.randrange(1, 16)
    sbox = [value ^ bias for value in values]
    perm = rng.sample(range(8), 8)
    rotation = rng.choice([3, 5, 7, 9, 11, 13, 15])
    return sbox, perm, rotation


def enc_block(block, key, sbox, perm, rotation):
    left, right = block >> 32, block & MASK_32
    for i in range(6):
        shift = 13 * i % 64
        rotated = ((key << shift) | (key >> (64 - shift))) & MASK_64
        round_key = (rotated >> 32) ^ (0x9E3779B9 * (i + 1) & MASK_32)
        word = right ^ round_key
        substituted = [sbox[(word >> (28 - 4 * n)) & 15] for n in range(8)]
        joined = 0
        for n in perm:
            joined = (joined << 4) | substituted[n]
        mixed = ((joined << rotation) | (joined >> (32 - rotation))) & MASK_32
        left, right = right, left ^ mixed
    return (left << 32) | right


FLAG = "RCPISS{L1N34R_SB0X_M34NS_L1N34R_C1PH3R_DNSMLMEYWZRR}"
FAKE = "RCPISS{F31ST3L_1S_UNBR34K4BL3}"

BG, FG, ACC, DIM = (22, 52, 96), (235, 242, 250), (255, 200, 90), (120, 150, 190)
W, H = 1900, 1440
SANS = ("DejaVuSans.ttf", "arial.ttf")
BOLD = ("DejaVuSans-Bold.ttf", "arialbd.ttf")
MONO = ("DejaVuSansMono-Bold.ttf", "consolab.ttf")


def f(candidates, size):
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def arrow(d, a, b, col=FG, w=3):
    d.line([a, b], fill=col, width=w)
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    L = 14
    p1 = (b[0] - L * math.cos(ang - 0.4), b[1] - L * math.sin(ang - 0.4))
    p2 = (b[0] - L * math.cos(ang + 0.4), b[1] - L * math.sin(ang + 0.4))
    d.polygon([b, p1, p2], fill=col)


def box(d, cx, cy, w, h, text, font, col=FG, fill=None):
    d.rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], outline=col, width=3, fill=fill)
    d.text((cx, cy), text, font=font, fill=col, anchor="mm")


def xor(d, cx, cy, r=18, col=FG):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=3)
    d.line([cx - r, cy, cx + r, cy], fill=col, width=3)
    d.line([cx, cy - r, cx, cy + r], fill=col, width=3)


def dashed_rect(d, x0, y0, x1, y1, col=DIM):
    for x in range(int(x0), int(x1), 24):
        d.line([x, y0, min(x + 12, x1), y0], fill=col, width=2)
        d.line([x, y1, min(x + 12, x1), y1], fill=col, width=2)
    for y in range(int(y0), int(y1), 24):
        d.line([x0, y, x0, min(y + 12, y1)], fill=col, width=2)
        d.line([x1, y, x1, min(y + 12, y1)], fill=col, width=2)


def draw(board, sbox, perm, rotation):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):               # «миллиметровка»
        d.line([x, 0, x, H], fill=(30, 63, 110))
    for y in range(0, H, 40):
        d.line([0, y, W, y], fill=(30, 63, 110))

    T, B, S, Mn = f(BOLD, 34), f(BOLD, 24), f(SANS, 21), f(MONO, 22)
    d.text((40, 30), "BLUEPRINT-64", font=f(BOLD, 44), fill=ACC)
    d.text((40, 84), "64-bit block  ·  64-bit key  ·  Feistel network", font=S, fill=FG)

    d.text((1840, 50), f"BOARD {board}", font=Mn, fill=ACC, anchor="ra")

    # ---------------- левая панель: Фейстель
    Lx, Rx, Fx = 230, 690, 460
    box(d, 460, 160, 300, 54, "P  (64 bit)", B)
    d.line([460, 187, 460, 210], fill=FG, width=3)
    d.line([Lx, 210, Rx, 210], fill=FG, width=3)
    arrow(d, (Lx, 210), (Lx, 245)); arrow(d, (Rx, 210), (Rx, 245))
    box(d, Lx, 272, 200, 50, "L  (high 32)", S)
    box(d, Rx, 272, 200, 50, "R  (low 32)", S)

    y0, yx = 300, 400
    dashed_rect(d, 90, 318, 830, 640)
    d.text((105, 330), "round i", font=B, fill=ACC)
    d.text((460, 622), "i = 0 … 5   (6 rounds)", font=S, fill=ACC, anchor="mm")
    d.line([Lx, y0, Lx, yx - 18], fill=FG, width=3)
    d.line([Rx, y0, Rx, 520], fill=FG, width=3)
    arrow(d, (Rx, yx), (Fx + 75, yx))
    box(d, Fx, yx, 150, 64, "F", T, col=ACC)
    arrow(d, (Fx, 330), (Fx, yx - 32), col=ACC)
    d.text((Fx - 10, 342), "k_i", font=B, fill=ACC, anchor="rm")
    arrow(d, (Fx - 75, yx), (Lx + 18, yx))
    xor(d, Lx, yx)
    d.line([Lx, yx + 18, Lx, 520], fill=FG, width=3)
    d.line([Lx, 520, Rx, 600], fill=FG, width=3)      # перекрёст
    d.line([Rx, 520, Lx, 600], fill=FG, width=3)
    arrow(d, (Lx, 600), (Lx, 660)); arrow(d, (Rx, 600), (Rx, 660))
    box(d, Lx, 688, 200, 50, "L6", S); box(d, Rx, 688, 200, 50, "R6", S)
    d.line([Lx, 713, Lx, 740], fill=FG, width=3); d.line([Rx, 713, Rx, 740], fill=FG, width=3)
    d.line([Lx, 740, Rx, 740], fill=FG, width=3)
    arrow(d, (460, 740), (460, 770))
    box(d, 460, 797, 340, 54, "E(P) = L6 || R6", B)
    d.text((460, 840), "(no swap after the last round)", font=S, fill=DIM, anchor="mm")

    # key schedule
    dashed_rect(d, 60, 880, 860, 1060)
    d.text((80, 895), "KEY SCHEDULE", font=B, fill=ACC)
    d.text((80, 940), "k_i  =  high32( K <<< 13·i )  XOR  RC_i", font=Mn, fill=FG)
    d.text((80, 980), "RC_i =  0x9E3779B9 · (i + 1)  mod 2^32", font=Mn, fill=FG)
    d.text((80, 1020), "<<< : 64-bit rotate left", font=S, fill=DIM)

    # ---------------- правая панель: F
    X0 = 1000
    d.text((X0, 140), "F(x, k)", font=T, fill=ACC)
    box(d, 1430, 210, 260, 50, "x  (32 bit)", S)
    arrow(d, (1430, 235), (1430, 272))
    xor(d, 1430, 290)
    arrow(d, (1250, 290), (1412, 290)); d.text((1240, 290), "k", font=B, fill=FG, anchor="rm")
    arrow(d, (1430, 308), (1430, 340))
    d.rectangle([1040, 342, 1820, 378], outline=FG, width=3)
    d.text((1430, 360), "split into 8 nibbles   n0 … n7   (n0 = most significant)", font=S, fill=FG, anchor="mm")
    xs = [1090 + j * 97 for j in range(8)]
    sb = f(BOLD, 26)
    for j, x in enumerate(xs):
        arrow(d, (x, 378), (x, 410))
        box(d, x, 440, 62, 56, "S", sb, col=ACC)
        d.text((x - 8, 394), f"n{j}", font=f(SANS, 17), fill=DIM, anchor="rm")
    # В каждом выходе o_j одна дорожка. Пересечения без точки не соединены.
    top, bot = 468, 625
    for j, source in enumerate(perm):
        d.line([(xs[source], top), (xs[source], top + 18),
                (xs[j], bot - 18)], fill=FG, width=3)
        arrow(d, (xs[j], bot - 18), (xs[j], bot))
        d.text((xs[j], 642), f"o{j}", font=Mn, fill=DIM, anchor="mm")
    d.rectangle([1040, 680, 1820, 716], outline=FG, width=3)
    d.text((1430, 698), "join 8 nibbles   o0 … o7   (o0 = most significant)", font=S, fill=FG, anchor="mm")
    arrow(d, (1430, 716), (1430, 752))
    box(d, 1430, 782, 300, 58, f"<<< {rotation}", T)
    d.text((1600, 782), "32-bit rotate left", font=S, fill=DIM, anchor="lm")
    arrow(d, (1430, 811), (1430, 850))
    box(d, 1430, 878, 260, 50, "F(x, k)", S)

    # S-box таблица
    d.text((X0, 950), "S-BOX", font=B, fill=ACC)
    cw, tx = 50, 1080
    for i in range(16):
        x = tx + i * cw
        d.rectangle([x, 990, x + cw, 1030], outline=DIM, width=2)
        d.rectangle([x, 1030, x + cw, 1070], outline=FG, width=2)
        d.text((x + cw / 2, 1010), f"{i:X}", font=Mn, fill=DIM, anchor="mm")
        d.text((x + cw / 2, 1050), f"{sbox[i]:X}", font=Mn, fill=FG, anchor="mm")
    d.text((tx - 12, 1010), "x", font=Mn, fill=DIM, anchor="rm")
    d.text((tx - 12, 1050), "S(x)", font=Mn, fill=FG, anchor="rm")

    dashed_rect(d, 40, 1110, 1860, 1370)
    d.text((65, 1130), "OUTPUT BOARD", font=B, fill=ACC)
    d.text((65, 1172), "Slot tag abc is printed in capture order (a = leftmost).",
           font=S, fill=FG)
    d.text((65, 1214),
           "X = E(P)    q = parity(X AND U) * parity(X AND V)    Y = X XOR (q ? M : 0)",
           font=Mn, fill=FG)
    d.text((65, 1256),
           "C = Y XOR (a ? J_A : 0) XOR (b ? J_B : 0) XOR (c ? J_C : 0)",
           font=S, fill=FG)
    d.text((65, 1298),
           "U and V are independent taps. Both have even parity against M. All masks are unmarked.",
           font=S, fill=FG)
    d.text((65, 1330),
           "Blocks processed independently. PKCS#7 on DATA only (8-byte blocks). All words big-endian.",
           font=S, fill=FG)
    return img


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flag", default=FLAG)
    parser.add_argument("--seed", type=int, default=49618270)
    parser.add_argument("--key", type=lambda value: int(value, 16))
    parser.add_argument("--out", type=Path,
                        default=Path(__file__).resolve().parent / "participants")
    args = parser.parse_args()
    if not re.fullmatch(r"RCPISS\{[A-Z0-9_]+\}", args.flag):
        parser.error("flag must match RCPISS{[A-Z0-9_]+}")
    if args.key is not None and not 0 <= args.key < 2**64:
        parser.error("key must fit in 64 bits")

    rng = random.Random(args.seed)
    board = f"{rng.getrandbits(32):08X}"
    sbox, perm, rotation = make_board(rng)
    active = (sbox, perm, rotation)
    capture = f"{rng.getrandbits(32):08X}"
    alternate_id = f"{rng.getrandbits(32):08X}"
    while alternate_id == board:
        alternate_id = f"{rng.getrandbits(32):08X}"

    def linear_columns(config):
        origin = enc_block(0, 0, *config)
        return [enc_block(1 << bit, 0, *config) ^ origin for bit in range(64)]

    active_columns = linear_columns(active)
    while True:
        alternate = make_board(rng)
        alternate_columns = linear_columns(alternate)
        if active_columns != alternate_columns:
            break

    def parity(value):
        return value.bit_count() & 1

    def nonlinear_module():
        tap_a, tap_b = rng.getrandbits(64), rng.getrandbits(64)
        while not tap_a or not tap_b or tap_a == tap_b:
            tap_a, tap_b = rng.getrandbits(64), rng.getrandbits(64)
        while True:
            feedback = rng.getrandbits(64)
            if feedback and not (parity(feedback & tap_a) or parity(feedback & tap_b)):
                return tap_a, tap_b, feedback

    def product_slope(left, right, config, module):
        tap_a, tap_b, _ = module
        x0 = enc_block(0, 0, *config)
        x = enc_block(left, 0, *config) ^ x0
        y = enc_block(right, 0, *config) ^ x0
        return (parity(x & tap_a) & parity(y & tap_b)) ^ (parity(x & tap_b) & parity(y & tap_a))

    active_module = nonlinear_module()
    alternate_module = nonlinear_module()
    while active_module[2] == alternate_module[2]:
        alternate_module = nonlinear_module()
    while True:
        u, v = rng.getrandbits(64), rng.getrandbits(64)
        if (product_slope(u, v, active, active_module)
                and product_slope(u, v, alternate, alternate_module)):
            break
    key = args.key if args.key is not None else rng.getrandbits(64)
    jumpers = [rng.getrandbits(64) for _ in range(3)]

    def encrypt(block, slot, config, round_key, masks, module):
        cipher = enc_block(block, round_key, *config)
        tap_a, tap_b, feedback = module
        if parity(cipher & tap_a) and parity(cipher & tap_b):
            cipher ^= feedback
        for mask, bit in zip(masks, (4, 2, 1)):
            if slot & bit:
                cipher ^= mask
        return cipher

    args.out.mkdir(parents=True, exist_ok=True)
    sheets = []
    for identifier, (box, wire, shift) in sorted(((board, active), (alternate_id, alternate))):
        name = f"sheet_{identifier}.png"
        draw(identifier, box, wire, shift).save(args.out / name)
        sheets.append(name)

    # TRAIN includes only nontrivial mixed slots, so the four solutions require
    # elimination. CHECK exercises unrelated plaintexts and unused slot tags.
    slots = [0b011, 0b110, 0b111, 0b101]
    witness = rng.getrandbits(64)
    live_inputs = [witness, witness ^ u, witness ^ v, witness ^ u ^ v]
    sweep_inputs = {0, u, v, u ^ v}
    for bit in range(64):
        point = 1 << bit
        sweep_inputs.update((point, u ^ point, v ^ point))
    archive_key = rng.getrandbits(64)
    archive_masks = [rng.getrandbits(64) for _ in range(3)]
    archive_flag = FAKE if args.flag != FAKE else "RCPISS{TEST_ENVELOPE_A3BD9E}"
    lanes = [
        (alternate, archive_key, archive_masks, alternate_module, archive_flag),
        (active, key, jumpers, active_module, args.flag),
    ]
    rows = []
    for lane, (config, round_key, masks, module, flag) in enumerate(lanes):
        lane_rows = []
        for plain in sorted(sweep_inputs):
            cipher = encrypt(plain, 0, config, round_key, masks, module)
            lane_rows.append(f"SWEEP {lane} 000 {plain:016x} {cipher:016x}")
        for slot in slots:
            plain = rng.getrandbits(64)
            cipher = encrypt(plain, slot, config, round_key, masks, module)
            lane_rows.append(f"TRAIN {lane} {slot:03b} {plain:016x} {cipher:016x}")
        checks = [(slot, rng.getrandbits(64)) for slot in (0, 0, 1, 2, 4)]
        for slot, plain in checks:
            cipher = encrypt(plain, slot, config, round_key, masks, module)
            lane_rows.append(f"CHECK {lane} {slot:03b} {plain:016x} {cipher:016x}")

        data = flag.encode("ascii")
        pad = 8 - len(data) % 8
        data += bytes([pad]) * pad
        for seq, start in enumerate(range(0, len(data), 8)):
            slot = rng.randrange(8)
            block = int.from_bytes(data[start:start + 8], "big")
            cipher = encrypt(block, slot, config, round_key, masks, module)
            lane_rows.append(f"DATA {lane} {seq:d} {slot:03b} {cipher:016x}")
        rng.shuffle(lane_rows)
        rows.extend(lane_rows)
    # The station ran the same four-point stencil with its own key and jumpers.
    live_key = rng.getrandbits(64)
    live_jumpers = [rng.getrandbits(64) for _ in range(3)]
    rows.extend(f"LIVE {p:016x} {encrypt(p, 6, active, live_key, live_jumpers, active_module):016x}"
                for p in live_inputs)
    header = [
        f"CAPTURE {capture}",
        f"AXES {u:016x} {v:016x}",
        "# Both recorder lanes were retained; the equipment serial is missing.",
        "# SWEEP/TRAIN/CHECK  lane  slot  plaintext(hex)  ciphertext(hex)",
        "# DATA  lane  sequence(0-based decimal)  slot  ciphertext(hex)",
        "# SWEEP = service sweep at 000; AXES are its two fixed probe words.",
        "# TRAIN = jumper calibration; CHECK = independent local validation samples.",
        "# LIVE plaintext(hex) ciphertext(hex): independent line station.",
        "# The station held its independent key and jumpers fixed for all four trials.",
        "# The message to submit belongs to the revision installed on the live line.",
    ]
    names = (*sheets, "output.txt")
    (args.out / "output.txt").write_text("\n".join(header + rows) + "\n", encoding="ascii")
    with ZipFile(args.out / "blueprint.zip", "w", ZIP_DEFLATED) as archive:
        for name in names:
            archive.write(args.out / name, name)
    for label, identifier, config in (("ACTIVE", board, active), ("REJECT", alternate_id, alternate)):
        box, wire, shift = config
        print(f"{label} {identifier} | S={''.join(f'{v:X}' for v in box)} | "
              f"WIRE={''.join(map(str, wire))} | ROT={shift}")


if __name__ == "__main__":
    main()
