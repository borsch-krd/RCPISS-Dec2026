#!/usr/bin/env python3
"""Independent solve from output.txt and values read from the participant PNG."""

import argparse
from functools import reduce
from operator import xor
import re
from pathlib import Path

MASK32 = (1 << 32) - 1
MASK64 = (1 << 64) - 1


def encrypt_zero(block, sbox, wire, rotation):
    # With K=0, only the published round constants remain.
    left, right = divmod(block, 1 << 32)
    for i in range(1, 7):
        mixed = ((0x9E3779B9 * i) & MASK32) ^ right
        transformed = 0
        for n in wire:
            index = (mixed >> (4 * (7 - n))) & 15
            transformed = transformed * 16 + sbox[index]
        transformed = (transformed << rotation) | (transformed >> (32 - rotation))
        left, right = right, left ^ (transformed & MASK32)
    return ((left << 32) | right) & MASK64


def multiply(columns, value):
    out = 0
    for i, column in enumerate(columns):
        if (value >> i) & 1:
            out ^= column
    return out


def solve_binary(rows, width):
    """Solve XOR equations with integer bitmasks on the left and vectors on the right."""
    basis = {}
    for mask, value in rows:
        while mask:
            pivot = mask.bit_length() - 1
            if pivot not in basis:
                basis[pivot] = mask, value
                break
            prior, result = basis[pivot]
            mask ^= prior
            value ^= result
        else:
            if value:
                raise ValueError("inconsistent calibration or matrix")
    if len(basis) != width:
        raise ValueError(f"rank {len(basis)}; expected {width}")

    results = []
    for pivot in range(width):
        mask, value = basis[pivot]
        value ^= multiply(results, mask)
        results.append(value)
    return results


def read_log(path):
    lines = path.read_text(encoding="ascii").splitlines()
    if not lines or not re.fullmatch(r"CAPTURE [0-9A-F]{8}", lines[0]):
        raise ValueError("expected CAPTURE header")
    axes = tuple(int(axis, 16) for axis in lines[1].removeprefix("AXES ").split())
    if len(axes) != 2 or not all(axes) or axes[0] == axes[1]:
        raise ValueError("invalid AXES")
    lanes, live = {}, []
    for row in lines[2:]:
        if not row or row.startswith("#"):
            continue
        kind, *fields = row.split()
        if kind == "LIVE":
            plain, cipher = fields
            live.append((int(plain, 16), int(cipher, 16)))
            continue
        lane, first, second, cipher = fields
        sweep, calib, checks, payload = lanes.setdefault(int(lane), ({}, [], [], {}))
        record = int(cipher, 16)
        if kind == "SWEEP":
            plain = int(second, 16)
            if first != "000" or plain in sweep:
                raise ValueError("bad SWEEP point")
            sweep[plain] = record
        elif kind in {"TRAIN", "CHECK"}:
            group = calib if kind == "TRAIN" else checks
            group.append((int(first, 2), int(second, 16), record))
        elif kind == "DATA":
            seq = int(first)
            if seq in payload:
                raise ValueError(f"duplicate DATA block {seq}")
            payload[seq] = (int(second, 2), record)
        else:
            raise ValueError(f"unexpected record type: {kind}")
    if len(live) != 4:
        raise ValueError("expected four distinct LIVE trials")
    anchor = live[0][0]
    u, v = axes
    if {plain for plain, _ in live} != {anchor, anchor ^ u, anchor ^ v, anchor ^ u ^ v}:
        raise ValueError("LIVE points do not form the AXES rectangle")
    if len(lanes) != 2:
        raise ValueError("expected two recorder lanes")
    for _, _, checks, payload in lanes.values():
        if not payload or sorted(payload) != list(range(len(payload))):
            raise ValueError("missing DATA block")
        if not checks:
            raise ValueError("missing CHECK records")
    return lanes, axes, live


def recover(path, sbox, wire, rotation):
    if sorted(sbox) != list(range(16)) or sorted(wire) != list(range(8)):
        raise ValueError("invalid permutation in the transcription")
    if not 0 < rotation < 32:
        raise ValueError("rotation must be in 1..31")
    if any(sbox[a] ^ sbox[b] ^ sbox[a ^ b] ^ sbox[0]
           for a in range(16) for b in range(16)):
        raise ValueError("transcribed S-box is not affine")

    lanes, axes, live = read_log(path)
    origin = encrypt_zero(0, sbox, wire, rotation)
    columns = [encrypt_zero(1 << i, sbox, wire, rotation) ^ origin for i in range(64)]
    live_feedback = reduce(xor, (cipher for _, cipher in live))
    matches = []
    for lane, (sweep, calib, checks, payload) in sorted(lanes.items()):
        try:
            flag, feedback = decrypt_lane(columns, axes, sweep, calib, checks,
                                          [payload[i] for i in range(len(payload))])
        except (KeyError, ValueError):
            continue
        matches.append((lane, flag, len(checks), feedback))
    if len(matches) != 1:
        raise ValueError(f"expected a single lane matching the diagram; got {len(matches)}")
    lane, flag, checked, feedback = matches[0]
    return lane, flag, checked, feedback == live_feedback


def decrypt_lane(core, axes, sweep, calib, checks, payload):
    u, v = axes
    origin = sweep[0]

    def rectangle(a, b):
        return origin ^ sweep[a] ^ sweep[b] ^ sweep[a ^ b]

    feedback = rectangle(u, v)
    if not feedback:
        raise ValueError("degenerate probe axes")

    def polar_mask(axis):
        mask = 0
        for i in range(64):
            delta = rectangle(axis, 1 << i)
            if delta not in (0, feedback):
                raise ValueError("SWEEP rectangles do not share one feedback vector")
            if delta:
                mask |= 1 << i
        return mask

    left = polar_mask(u)
    right = polar_mask(v)

    def quadratic_bit(plain):
        return ((left & plain).bit_count() & (right & plain).bit_count()) & 1

    def quadratic(plain):
        return feedback if quadratic_bit(plain) else 0

    columns = [sweep[1 << i] ^ origin ^ quadratic(1 << i) for i in range(64)]
    if any((column ^ original) not in (0, feedback) for column, original in zip(columns, core)):
        raise ValueError("affine component conflicts with the diagram")

    def sweep_model(plain):
        return origin ^ multiply(columns, plain) ^ quadratic(plain)

    if any(sweep_model(plain) != cipher for plain, cipher in sweep.items()):
        raise ValueError("SWEEP does not fit the recovered quadratic form")

    # SWEEP used slot 000, so only the three jumper values remain unknown.
    offsets = solve_binary([(slot, cipher ^ sweep_model(plain)) for slot, plain, cipher in calib], 3)
    for slot, plain, cipher in [*calib, *checks]:
        if cipher != sweep_model(plain) ^ multiply(offsets, slot):
            raise ValueError(f"CHECK {slot:03b} failed: wrong board or transcription")

    # Transpose A, carrying the corresponding unit vector on each right-hand side.
    equations = []
    for bit in range(64):
        mask = sum(((column >> bit) & 1) << j for j, column in enumerate(columns))
        equations.append((mask, 1 << bit))
    inverse_rows = solve_binary(equations, 64)

    answer = bytearray()
    for slot, cipher in payload:
        residual = cipher ^ origin ^ multiply(offsets, slot)
        candidates = []
        for bit in (0, 1):
            target = residual ^ (feedback if bit else 0)
            block = sum(((row & target).bit_count() & 1) << i
                        for i, row in enumerate(inverse_rows))
            if quadratic_bit(block) == bit:
                candidates.append(block)
        if len(candidates) != 1:
            raise ValueError("inverse circuit does not have a unique preimage")
        block, = candidates
        answer.extend(block.to_bytes(8, "big"))

    pad = answer[-1]
    if not 1 <= pad <= 8 or answer[-pad:] != bytes([pad]) * pad:
        raise ValueError("invalid PKCS#7 padding")
    flag = answer[:-pad].decode("ascii")
    if not re.fullmatch(r"RCPISS\{[A-Z0-9_]+\}", flag):
        raise ValueError("decoded flag does not match the competition format")
    return flag, feedback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--board", required=True, help="ID at the top of the diagram")
    parser.add_argument("--s", required=True, help="16 hexadecimal S-box outputs, in order")
    parser.add_argument("--wire", required=True, help="input index for each output, in order")
    parser.add_argument("--rot", required=True, type=int, help="F rotation in bits")
    args = parser.parse_args()
    try:
        lane, flag, checked, on_live_line = recover(
            args.capture, [int(ch, 16) for ch in args.s],
            [int(ch) for ch in args.wire], args.rot,
        )
    except ValueError as exc:
        parser.exit(1, f"BOARD {args.board.upper()}: {exc}\n")
    verdict = "PASS" if on_live_line else "FAIL"
    print(f"BOARD {args.board.upper()} LANE {lane}: CHECK {checked}/{checked}; LIVE {verdict} | {flag}")
    if not on_live_line:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
