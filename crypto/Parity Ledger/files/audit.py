#!/usr/bin/env python3
"""Independent recovery by dual-code syndromes and Lagrange interpolation."""

import argparse
from pathlib import Path

from solve import (
    PUBLIC, alignments, combine, divide, evaluate, multiply, open_seal,
    punch_token, read_public, recover_punches, solve_modular,
)


def weights(xs, p):
    denominators = []
    for x in xs:
        product = 1
        for other in xs:
            if other != x:
                product = product * (x - other) % p
        denominators.append(pow(product, -1, p))
    return denominators


def locator(points, degree, denominator_degree, p, gain_degree=3):
    q_degree = degree + denominator_degree - gain_degree
    rows = []
    for lane in (1, 2, 3):
        readings = [(point[0], point[lane]) for point in points if point[lane] is not None]
        xs = [x for x, _ in readings]
        dual = weights(xs, p)
        weighted = [w * value % p for w, (_, value) in zip(dual, readings)]
        count = len(xs) - q_degree - 1
        syndromes = [
            sum(v * pow(x, j, p) for x, v in zip(xs, weighted)) % p
            for j in range(count + denominator_degree)
        ]
        for j in range(count):
            rhs = -syndromes[j + denominator_degree] % p
            rows.append(syndromes[j:j + denominator_degree] + [rhs])
    coefficients, rank = solve_modular(rows, denominator_degree, p)
    return coefficients + [1] if rank == denominator_degree else None


def independently_recover(seal, points):
    p = int(seal["prime"])
    degree, errors = seal["max_degree"], seal["max_damaged"]
    gain_degree = seal["gain_degree"]
    denominator = locator(points, degree, errors + gain_degree, p, gain_degree)
    if denominator is None:
        raise ValueError("the released instance does not have a full-rank syndrome system")
    broken = [x for x, *_ in points if not evaluate(denominator, x, p)]
    if len(broken) != errors:
        raise ValueError("the combined denominator has the wrong number of stamped roots")
    broken_set = set(broken)
    calibrated = []
    for x, *readings in points:
        if x in broken_set:
            continue
        product = 1
        for bad in broken:
            product = product * (x - bad) % p
        gain = evaluate(denominator, x, p) * pow(product, -1, p) % p
        calibrated.append((x, *(None if y is None else y * gain % p for y in readings)))

    def interpolation(lane):
        basis = [(point[0], point[lane]) for point in calibrated if point[lane] is not None][:degree + 1]
        if len(basis) != degree + 1:
            raise ValueError("not enough clean readings to audit this track")
        xs = [x for x, _ in basis]
        product = [1]
        for x in xs:
            product = multiply(product, [-x % p, 1], p)
        poly = []
        for (x, y), weight in zip(basis, weights(xs, p)):
            term, remainder = divide(product, [-x % p, 1], p)
            assert not remainder
            poly = combine(poly, term, p, y * weight)
        return poly

    a, b = interpolation(1), interpolation(2)
    for x, left, right, total in calibrated:
        av, bv = evaluate(a, x, p), evaluate(b, x, p)
        for y, expected in ((left, av), (right, bv), (total, (av + bv) % p)):
            if y is not None and y != expected:
                raise ValueError("clean points fail independent interpolation")
    punches = recover_punches(a, b, seal["punch_degree"], p)
    return tuple(map(punch_token, punches))


def verify(public):
    seal, rows = read_public(public)
    solutions = []
    for winding, offset, (points, _) in alignments(rows, int(seal["prime"])):
        try:
            constants = independently_recover(seal, points)
        except ValueError:
            continue
        solutions.append((winding, offset, constants))
    if len(solutions) != 1:
        raise ValueError(f"{len(solutions)} possible stamp alignments in syndrome audit")
    winding, offset, (a0, b0) = solutions[0]
    print(f"stamp Q alignment: {'reversed' if winding else 'forward'}, rotate left by {offset}")
    print(open_seal(seal, a0, b0, True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", nargs="?", type=Path, default=PUBLIC)
    verify(parser.parse_args().public)
