#!/usr/bin/env python3
"""Recover both tracks with a shared error-locator polynomial."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

PUBLIC = Path(__file__).resolve().parent / "participants"


def solve_modular(rows, width, p):
    """Solve an augmented matrix over GF(p), setting free variables to zero."""
    pivots = []
    for column in range(width):
        rank = len(pivots)
        pivot = next((i for i in range(rank, len(rows)) if rows[i][column]), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        inverse = pow(rows[rank][column], -1, p)
        rows[rank] = [value * inverse % p for value in rows[rank]]
        for i in range(rank + 1, len(rows)):
            scale = rows[i][column]
            if scale:
                rows[i] = [(a - scale * b) % p for a, b in zip(rows[i], rows[rank])]
        pivots.append(column)
    if any(row[-1] for row in rows[len(pivots):]):
        raise ValueError("the readings do not have a common locator within the error budget")
    result = [0] * width
    for row, column in reversed(list(zip(rows, pivots))):
        residual = row[-1] - sum(a * b for a, b in zip(row[:-1], result))
        result[column] = residual % p
    return result, len(pivots)


def trim(poly):
    while poly and poly[-1] == 0:
        poly.pop()
    return poly


def divide(numerator, locator, p):
    numerator = trim(numerator[:])
    polynomial = [0] * max(0, len(numerator) - len(locator) + 1)
    inverse = pow(locator[-1], -1, p)
    for i in range(len(polynomial) - 1, -1, -1):
        coefficient = numerator[i + len(locator) - 1] * inverse % p
        polynomial[i] = coefficient
        for j, value in enumerate(locator):
            numerator[i + j] = (numerator[i + j] - coefficient * value) % p
    return polynomial, trim(numerator)


def gcd(a, b, p):
    a, b = trim(a[:]), trim(b[:])
    while b:
        a, b = b, divide(a, b, p)[1]
    scale = pow(a[-1], -1, p)
    return [c * scale % p for c in a]


def evaluate(poly, x, p):
    result = 0
    for c in reversed(poly):
        result = (result * x + c) % p
    return result


def combine(a, b, p, scale=1, shift=0):
    result = a[:] + [0] * max(0, len(b) + shift - len(a))
    for i, value in enumerate(b, shift):
        result[i] = (result[i] + scale * value) % p
    return trim(result)


def multiply(a, b, p):
    if not a or not b:
        return []
    result = [0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            result[i + j] = (result[i + j] + x * y) % p
    return trim(result)


def square_root(poly, p):
    if not poly or len(poly) % 2 == 0:
        raise ValueError("the trace is not a nonzero polynomial square")
    degree = (len(poly) - 1) // 2
    leading = pow(poly[-1], (p + 1) // 4, p)
    if leading * leading % p != poly[-1]:
        raise ValueError("the leading coefficient is not a field square")
    root = [0] * degree + [leading]
    divisor = pow(2 * leading, -1, p)
    for i in range(degree - 1, -1, -1):
        middle = sum(root[j] * root[degree + i - j] for j in range(i + 1, degree))
        root[i] = (poly[degree + i] - middle) * divisor % p
    if multiply(root, root, p) != poly:
        raise ValueError("the computed square root does not match the trace")
    return root


def recover_punches(m, n, degree, p):
    plus = square_root(combine(m, n, p, 2), p)
    minus = square_root(combine(m, n, p, -2), p)
    half = pow(2, -1, p)
    determinant = [1, 0, 0, p-1]
    candidates = []
    for sign_plus in (1, -1):
        for sign_minus in (1, -1):
            s = [sign_plus * c % p for c in plus]
            t = [sign_minus * c % p for c in minus]
            u = [c * half % p for c in combine(s, t, p)]
            v = [c * half % p for c in combine(s, t, p, -1)]
            a, rem_a = divide(combine(u, v, p, -1, 1), determinant, p)
            b, rem_b = divide(combine(v, u, p, -1, 2), determinant, p)
            if not rem_a and not rem_b and len(a) == len(b) == degree + 1 and a[-1] <= p // 2:
                candidates.append((a, b))
    if len(candidates) != 1:
        raise ValueError(f"{len(candidates)} valid punch orientations")
    return candidates[0]


def punch_token(poly):
    material = b"".join(c.to_bytes(16, "big") for c in poly)
    return int.from_bytes(hashlib.sha256(b"R17-PUNCH\x00" + material).digest()[:16], "big")


def recover(points, degree, errors, gain_degree, p):
    q_width = degree + errors + 1
    u_degree = errors + gain_degree
    width = 2 * q_width + u_degree
    rows = []
    for x, a, b, total in points:
        powers = [1]
        for _ in range(1, q_width):
            powers.append(powers[-1] * x % p)
        zeros = [0] * q_width
        channels = [(a, powers + zeros), (b, zeros + powers)]
        if a is None or b is None:
            channels.append((total, powers + powers))
        for value, signal in channels:
            if value is not None:
                noise = [(-value * power) % p for power in powers[:u_degree]]
                rows.append(signal + noise + [value * powers[u_degree] % p])
    solution, rank = solve_modular(rows, width, p)
    u = solution[2 * q_width:] + [1]
    q_a, q_b = solution[:q_width], solution[q_width:2 * q_width]
    e = gcd(gcd(u, q_a, p), q_b, p)
    a, r_a = divide(q_a, e, p)
    b, r_b = divide(q_b, e, p)
    gain, r_u = divide(u, e, p)
    if r_a or r_b or r_u or len(gain) != gain_degree + 1 or max(len(a), len(b)) > degree + 1:
        raise ValueError("the common denominator does not yield a cubic gain and valid punches")
    damages = []
    for x, left, right, total in points:
        g = evaluate(gain, x, p)
        if not g:
            raise ValueError("gain is singular at a surviving stamp")
        expected_a, expected_b = (evaluate(poly, x, p) for poly in (a, b))
        observed = ((left, expected_a), (right, expected_b), (total, (expected_a + expected_b) % p))
        if any(value is not None and value * g % p != expected for value, expected in observed):
            damages.append(x)
    if len(damages) > errors:
        raise ValueError("recovered pair does not fit the damage budget")
    return trim(a), trim(b), gain, sorted(damages), rank


def read_public(public):
    seal = json.loads((public / "seal.json").read_text(encoding="utf-8"))
    with (public / "ledger.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    stamps = [int(row["stamp"]) for row in rows]
    if any(row["spool"] not in ("P", "Q") for row in rows) or "Q" not in {row["spool"] for row in rows}:
        raise ValueError("unrecognized or missing spool")
    if len({x % int(seal["prime"]) for x in stamps}) != len(stamps):
        raise ValueError("duplicate stamps")
    return seal, rows


def alignments(rows, p):
    q_indices = [i for i, row in enumerate(rows) if row["spool"] == "Q"]
    stamps = [int(row["stamp"]) for row in rows]
    recorded = [stamps[i] for i in q_indices]
    for reversed_winding in (False, True):
        ring = recorded[::-1] if reversed_winding else recorded
        for offset in range(len(ring)):
            for i, stamp in zip(q_indices, ring[offset:] + ring[:offset]):
                stamps[i] = stamp
            yield reversed_winding, offset, readings(rows, stamps, p)


def readings(rows, stamps, p):
    points, erased = [], 0
    for row, stamp in zip(rows, stamps):
        first = int(row["first_total"]) if row["first_total"] else None
        total = int(row["second_total"]) if row["second_total"] else None
        if first is None and total is None:
            erased += 1
            continue
        second = (total - first) % p if first is not None and total is not None else None
        direction = row["pass"]
        if direction == "F":
            a, b = first, second
        elif direction == "R":
            a, b = second, first
        else:
            raise ValueError("unknown scan direction")
        points.append((stamp, a, b, total))
    return points, erased


def open_seal(seal, a0, b0, show_branches=False):
    orders = {"A,B": (a0, b0), "B,A": (b0, a0)}
    matched, selected = set(), []
    for index, trial in enumerate(seal["trials"], 1):
        nonce = bytes.fromhex(trial["nonce_hex"])
        ciphertext = bytes.fromhex(trial["seal_hex"])
        candidates = []
        for label, values in orders.items():
            panel_bytes = b"".join(value.to_bytes(16, "big") for value in values)
            material = nonce + panel_bytes
            if hashlib.sha256(b"R17-CHECK\x00" + material).hexdigest() != trial["check_hex"]:
                continue
            stream = hashlib.shake_256(b"R17-SEAL\x00" + material).digest(len(ciphertext))
            plaintext = bytes(a ^ b for a, b in zip(ciphertext, stream))
            if not re.fullmatch(rb"RCPISS\{[A-Z0-9_]+\}", plaintext):
                raise ValueError("bad seal format")
            panel_ok = hashlib.sha256(b"R17-PANEL\x00" + panel_bytes).hexdigest() == seal["panel_check_hex"]
            candidates.append((label, plaintext.decode("ascii"), panel_ok))
        if len(candidates) != 1:
            raise ValueError(f"trial {index} does not match exactly one socket order")
        label, flag, panel_ok = candidates[0]
        matched.add(label)
        if show_branches:
            print(f"trial {index} ({label}): {'PASS' if panel_ok else 'FAIL'} panel check: {flag}")
        if panel_ok:
            selected.append(flag)
    if matched != set(orders) or len(seal["trials"]) != 2 or len(selected) != 1:
        raise ValueError("panel check does not select exactly one authentic order")
    return selected[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", nargs="?", type=Path, default=PUBLIC)
    parser.add_argument("--show-branches", action="store_true")
    args = parser.parse_args()
    seal, rows = read_public(args.public)
    p = int(seal["prime"])
    solutions = []
    for winding, offset, (points, erased) in alignments(rows, p):
        try:
            recovered = recover(points, seal["max_degree"], seal["max_damaged"], seal["gain_degree"], p)
            punches = recover_punches(*recovered[:2], seal["punch_degree"], p)
        except ValueError:
            continue
        solutions.append((winding, offset, points, erased, recovered, punches))
    if len(solutions) != 1:
        raise ValueError(f"{len(solutions)} possible stamp alignments")
    winding, offset, points, erased, (_, _, gain, damages, rank), (a, b) = solutions[0]
    print(f"stamp Q alignment: {'reversed' if winding else 'forward'}, rotate left by {offset}")
    partial = sum(None in point for point in points)
    print(f"strips: {len(points)}, full erasures: {erased}, partial: {partial}, errors: {len(damages)}, rank: {rank}")
    print("gain coefficients:", ", ".join(map(str, gain)))
    print("damaged stamps:", ", ".join(map(str, damages)))
    print("punch degrees:", len(a) - 1, len(b) - 1)
    print(open_seal(seal, punch_token(a), punch_token(b), args.show_branches))


if __name__ == "__main__":
    main()
