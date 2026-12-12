#!/usr/bin/env python3
"""Recover the flag using the participant files and the documented frame format."""
import argparse
import binascii
import csv
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re

DEFAULT_CAPTURE = Path(__file__).resolve().parent / "participants" / "capture.csv"
MAX_DELAY = 100_000_000_000
SELECTOR = (23, (0, 18))
DATA = ((17, (0, 14)), (19, (0, 1, 2, 5)))
CONTROL_PAIRS = ((1, 2), (5, 9))
SELECTOR_DEGREE = SELECTOR[0]
PAIR_TERMS = tuple(combinations(range(SELECTOR_DEGREE), 2))
LIFTED_WIDTH = SELECTOR_DEGREE + len(PAIR_TERMS)


def read_frames(path):
    frames = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            frame = row["kind"], row["spool"], int(row["seq"])
            origin = int(row["bank"]), int(row["start"])
            previous_origin, octets = frames.setdefault(frame, (origin, {}))
            if previous_origin != origin:
                raise ValueError(f"Different origins for {frame}")
            for offset, value in enumerate(bytes.fromhex(row["data"]), int(row["offset"])):
                if octets.setdefault(offset, value) != value:
                    raise ValueError(f"Conflicting fragments for {frame}, byte {offset}")
    return frames


def combine(mask, rows):
    result = 0
    while mask:
        bit = mask & -mask
        result ^= rows[bit.bit_length() - 1]
        mask ^= bit
    return result


def mask_sequence(width, taps, n_ticks, skip=0):
    """The mask at tick t maps the initial state to the output at t."""
    register = [1 << index for index in range(width)]
    power = register[1:] + [sum(1 << tap for tap in taps)]
    while skip:
        if skip & 1:
            register = [combine(mask, register) for mask in power]
        power = [combine(mask, power) for mask in power]
        skip >>= 1
    outputs = []
    for _ in range(n_ticks):
        outputs.append(register[0])
        feedback = 0
        for tap in taps:
            feedback ^= register[tap]
        register = register[1:] + [feedback]
    return outputs


def known_stream(frames):
    observations = [{}, {}]
    for (kind, _, sequence), ((bank, start), octets) in frames.items():
        if kind != "CAL":
            continue
        body = b"\xAA\x55" + sequence.to_bytes(2, "little")
        body += bytes((83 + 29 * sequence + 17 * j * j) & 255 for j in range(6))
        body += binascii.crc_hqx(body, 65535).to_bytes(2, "little")
        observed = observations[bank].setdefault(sequence, {})
        for offset, encoded in octets.items():
            stream_byte = encoded ^ body[offset]
            for bit in range(8):
                tick = start + 8 * offset + bit
                observed[tick] = (stream_byte >> bit) & 1
    return observations


def most_correlated(width, masks, observations):
    scores = [0] * (1 << width)
    for tick, bit in observations.items():
        scores[masks[tick]] += 1 if bit == 0 else -1

    stride = 1
    while stride < len(scores):
        for left in range(0, len(scores), 2 * stride):
            for i in range(left, left + stride):
                j = i + stride
                a, b = scores[i], scores[j]
                scores[i], scores[j] = a + b, a - b
        stride *= 2

    best = runner_up = 0
    for seed in range(1, len(scores)):
        if best == 0 or scores[seed] > scores[best]:
            runner_up, best = best, seed
        elif runner_up == 0 or scores[seed] > scores[runner_up]:
            runner_up = seed
    if scores[best] == scores[runner_up]:
        raise ValueError("Multiple correlation maxima")
    print(f"{width} bit: state=0x{best:x}, correlation {scores[best]}/{len(observations)} "
          f"(next {scores[runner_up]})")
    return best


def solve_binary(equations, width):
    basis = {}
    for row, rhs in equations:
        while row:
            pivot = row.bit_length() - 1
            if pivot not in basis:
                basis[pivot] = row, rhs
                break
            known_row, known_rhs = basis[pivot]
            row ^= known_row
            rhs ^= known_rhs
        else:
            if rhs:
                raise ValueError("Inconsistent selector equations")
    if len(basis) != width:
        raise ValueError(f"Selector rank {len(basis)}, expected {width}")
    result = 0
    for pivot, (row, rhs) in sorted(basis.items()):
        result |= (rhs ^ parity(row & result)) << pivot
    return result


def parity(value):
    return value.bit_count() & 1


def control_at(state, masks, tick):
    bits = [parity(masks[tick + offset] & state) for offset in (0, 1, 2, 5, 9)]
    return bits[0] ^ (bits[1] & bits[2]) ^ (bits[3] & bits[4])


def orbit_residue(width, taps, first, second):
    tap_mask = sum(1 << tap for tap in taps)
    state = first
    residue = None
    for distance in range(1 << width):
        if state == second:
            residue = distance
        state = (state >> 1) | (parity(state & tap_mask) << (width - 1))
        if state == first:
            if residue is None:
                raise ValueError("The recovered states belong to different register cycles")
            return residue, distance + 1
    raise ValueError("The register did not return to its initial state")


def combine_residues(first, second):
    residue_a, period_a = first
    residue_b, period_b = second
    multiplier = ((residue_b - residue_a) * pow(period_a, -1, period_b)) % period_b
    delay = residue_a + multiplier * period_a
    return range(delay, MAX_DELAY, period_a * period_b)


def lifted_control(masks, tick):
    """Linear form in the 23 bits and their 253 square-free products."""
    row = masks[tick]
    for first, second in CONTROL_PAIRS:
        x, y = masks[tick + first], masks[tick + second]
        row ^= x & y  # x_i² = x_i over GF(2)
        for offset, (i, j) in enumerate(PAIR_TERMS, SELECTOR_DEGREE):
            term = ((x >> i) & (y >> j)) ^ ((x >> j) & (y >> i))
            row ^= (term & 1) << offset
    return row


def lift(state):
    result = state
    for offset, (i, j) in enumerate(PAIR_TERMS, SELECTOR_DEGREE):
        result |= ((state >> i) & (state >> j) & 1) << offset
    return result


def choose_selector(observations, make_equation, check_stream):
    rows = {seq: [make_equation(tick, bit) for tick, bit in frame.items()]
            for seq, frame in sorted(observations.items())}
    impossible = {seq for seq, equations in rows.items() if (0, 1) in equations}
    if len(impossible) > 3:
        raise ValueError("Too many damaged calibration frames")
    remaining = [seq for seq in rows if seq not in impossible]
    # A clean system persists even when some additional clean frames are omitted.
    for extra in combinations(remaining, 3 - len(impossible)):
        skipped = impossible | set(extra)
        try:
            products = solve_binary((eq for seq in remaining if seq not in skipped for eq in rows[seq]),
                                    LIFTED_WIDTH)
        except ValueError:
            continue
        state = products & ((1 << SELECTOR_DEGREE) - 1)
        if not state or lift(state) != products:
            continue
        clean = [seq for seq, frame in sorted(observations.items())
                 if all(check_stream(state, tick) == bit for tick, bit in frame.items())]
        if len(observations) - len(clean) <= 3:
            return state, clean
    raise ValueError("No coherent quadratic selector fits the calibration frames")


def decode_message(frames, spool, stream):
    pages = []
    for index in range(4):
        (bank, start), octets = frames["MSG", spool, index]
        raw = bytes(
            octets[offset] ^ sum(stream(bank, start + 8 * offset + bit) << bit
                                  for bit in range(8))
            for offset in range(max(octets) + 1)
        )
        payload, digest = raw[:-4], raw[-4:]
        if not payload or hashlib.blake2s(payload, digest_size=4).digest() != digest:
            return None
        pages.append(payload)
    if [len(page) for page in pages] != [(sum(map(len, pages)) + 3 - i) // 4 for i in range(4)]:
        return None
    flag = bytes(
        pages[index][offset]
        for offset in range(max(map(len, pages)))
        for index in range(4)
        if offset < len(pages[index])
    )
    return flag.decode("ascii") if re.fullmatch(rb"RCPISS\{[A-Z0-9_]+\}", flag) else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs="?", default=DEFAULT_CAPTURE)
    parser.add_argument("--show-branches", action="store_true")
    args = parser.parse_args()
    frames = read_frames(args.capture)
    phase = json.loads(args.capture.with_name("phase.json").read_text(encoding="utf-8"))
    ticks, measured = phase["local_ticks"], phase["filter_bits"]
    if (len(ticks) != 12 or any(type(tick) is not int or tick < 0 for tick in ticks)
            or ticks != sorted(set(ticks)) or not re.fullmatch(r"[01]{12}", measured)):
        raise ValueError("Invalid selector probe")
    n_ticks = max(ticks[-1] + 1,
                  max(start + 8 * (max(octets) + 1) for (_, start), octets in frames.values()))
    left = mask_sequence(*DATA[0], n_ticks)
    right = mask_sequence(*DATA[1], n_ticks)
    calibration = known_stream(frames)
    observations = [{tick: bit for frame in bank.values() for tick, bit in frame.items()}
                    for bank in calibration]

    width_a, width_b = DATA[0][0], DATA[1][0]
    original = (
        most_correlated(width_a, left, observations[0]),
        most_correlated(width_b, right, observations[0]),
    )
    loopback = ((left[tick] | (right[tick] << width_a), bit)
                for tick, bit in observations[1].items())
    combined = solve_binary(loopback, width_a + width_b)
    late = (combined & ((1 << width_a) - 1), combined >> width_a)
    print(f"Late data states: A=0x{late[0]:x}, B=0x{late[1]:x}; loopback rank 36")
    states = original, late
    residues = [orbit_residue(*register, first, second)
                for register, first, second in zip(DATA, states[0], states[1])]
    delays = combine_residues(*residues)
    print(f"Delay residues: {residues}; candidate delays={list(delays)}")
    selector = mask_sequence(*SELECTOR, n_ticks + 9)

    def make_equation(tick, output):
        left_bit = parity(left[tick] & original[0])
        right_bit = parity(right[tick] & original[1])
        row = lifted_control(selector, tick) if left_bit != right_bit else 0
        return row, output ^ right_bit

    def stream(state, masks, bank, tick):
        left_seed, right_seed = states[bank]
        if control_at(state, masks, tick):
            return parity(left[tick] & left_seed)
        return parity(right[tick] & right_seed)

    select_seed, clean = choose_selector(calibration[0], make_equation,
                                         lambda state, tick: stream(state, selector, 0, tick))
    check_products = solve_binary(
        (make_equation(tick, bit) for seq in clean for tick, bit in calibration[0][seq].items()),
        LIFTED_WIDTH,
    )
    if check_products != lift(select_seed):
        raise ValueError("Clean calibration frames recover a different selector")
    damaged = sorted(calibration[0].keys() - set(clean))
    print(f"23 bit: state=0x{select_seed:x}, lifted rank {LIFTED_WIDTH}, "
          f"{len(clean)} clean frames; damaged {damaged}")

    spools = sorted({spool for kind, spool, _ in frames if kind == "MSG"})
    selected = []
    for delay in delays:
        late_selector = mask_sequence(*SELECTOR, n_ticks + 9, skip=delay)
        masks = selector, late_selector
        predicted = "".join(str(control_at(select_seed, late_selector, tick)) for tick in ticks)
        phase_ok = measured == predicted
        for spool in spools:
            flag = decode_message(frames, spool,
                                  lambda bank, tick: stream(select_seed, masks[bank], bank, tick))
            if flag is None:
                continue
            if args.show_branches:
                print(f"{spool} D={delay}: {'PASS' if phase_ok else 'FAIL'} selector probe: {flag}")
            if phase_ok:
                selected.append(flag)
    if len(selected) != 1:
        raise ValueError("Selector probe does not select exactly one coherent message")
    print(selected[0])


if __name__ == "__main__":
    main()
