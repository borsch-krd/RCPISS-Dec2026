#!/usr/bin/env python3
"""Build a damaged twin-track ledger and encrypt the flag."""

import argparse
import csv
import hashlib
import json
import random
import re
import secrets
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from audit import locator
from solve import combine, evaluate, multiply, punch_token, recover_punches

PRIME = 2**127 - 1
DEGREE = 22
PUNCH_DEGREE = 9
RECORDS = 63
ERASURES = 8
ERRORS = 16
GAIN_DEGREE = 3
PARTIAL = 9
SPOOL_SIZE = 23
REHEARSAL = "RCPISS{TWO_TRACKS_ONE_ARCHIVE_KD4R8F}"
PUBLIC = Path(__file__).resolve().parent / "participants"
FILES = ("protocol.txt", "ledger.csv", "seal.json")
PROTOCOL = """PARITY LEDGER / R-17

The archive punched two tracks A and B along each strip. The read heads
are cross-connected. The head signals at stamp x are

    U(x) = A(x) + x B(x),       V(x) = x^2 A(x) + B(x)
    left = U(x)^2 + V(x)^2,     right = U(x) V(x).

Both punch polynomials have degree exactly punch_degree. The leading
coefficient of A is represented by an integer between 1 and (p-1)/2.
This is the workshop's polarity mark.

Our reader keeps a running total modulo p and zeros it
at the start of each strip. It logs that total after the first head
and again after the second. On a forward pass (F) it meets left first.
On a return pass (R) it meets right first. The stamp is the evaluation
point x for both tracks, regardless of pass direction.

The reader divides every increment on a strip by its exposure gain
G(x), in the same field. Both heads use that same gain. The gain card
is missing. Its profile was a monic cubic in x and had no zero at any
recorded stamp.

The two head readings before gain correction have degree at most
max_degree. Work over GF(p); the prime and degree limits are in seal.json.
An empty cell is an erasure. Some strips retained only one of the two
logged totals. The fire damaged whole strips, and up to 16 surviving
strips may contain wrong readings in any nonempty cell. Stamps and pass
directions were logged separately and are intact.

The stamp pickups wrote to a separate ring from the measurements. The
two rings for spool P stayed aligned. For spool Q, the stamp pickup ring
was detached and reinstalled before export. Its stamps are all present,
but their phase relative to the measured cells is unknown, and the ring
may have been reinstalled with the opposite winding. Within spool Q use
file order as the cyclic order for each of the two rings. The pass
column belongs to the measurements and is not on the stamp ring.

R-17 has two seals from two wiring trials. The panel derives a 16-byte
token from each original punch polynomial. Encode its coefficients as
16-byte unsigned big-endian integers, lowest degree first, with exactly
punch_degree+1 coefficients. Put ASCII R17-PUNCH and one zero byte
before them. The token is the first 16 bytes of the SHA-256 digest.
One trial loaded the tokens in order A,B, and the other used B,A.
The trial order was not written down. Both records have a valid trial check.

For each trial, concatenate its nonce_hex bytes, then the two ordered
tokens. check_hex is SHA-256
of ASCII R17-CHECK, one zero byte, then these assembled bytes. The sealed
text is XORed with SHAKE256 of ASCII R17-SEAL, one zero byte, then those
same assembled bytes. Take one stream byte for each byte in seal_hex.

The separate panel_check_hex latch was copied at the moment of dispatch.
It is SHA-256 of ASCII R17-PANEL, one zero byte, and the two tokens
in the active socket order (no trial nonce).
"""


def sample(rng):
    p = PRIME
    a = [rng.randrange(p) for _ in range(PUNCH_DEGREE)] + [rng.randrange(1, p // 2 + 1)]
    b = [rng.randrange(p) for _ in range(PUNCH_DEGREE)] + [rng.randrange(1, p)]
    u = combine(a, b, p, shift=1)
    v = combine(b, a, p, shift=2)
    left_poly = combine(multiply(u, u, p), multiply(v, v, p), p)
    right_poly = multiply(u, v, p)
    try:
        if recover_punches(left_poly, right_poly, PUNCH_DEGREE, p) != (a, b):
            return None
    except ValueError:
        return None
    coordinates = rng.sample(range(1, 2**32), RECORDS)
    while True:
        gain = [rng.randrange(p) for _ in range(GAIN_DEGREE)] + [1]
        if all(evaluate(gain, x, p) for x in coordinates):
            break
    erasures = set(rng.sample(coordinates, ERASURES))
    surviving = [x for x in coordinates if x not in erasures]
    damaged = set(rng.sample(surviving, ERRORS))
    partial_stamps = rng.sample(surviving, PARTIAL)
    partial = {x: 2 + i % 2 for i, x in enumerate(partial_stamps)}
    rows, points = [], []
    for x in coordinates:
        reverse = rng.choice([False, True])
        direction = "R" if reverse else "F"
        if x in erasures:
            rows.append([x, direction, "", ""])
            continue
        reciprocal_gain = pow(evaluate(gain, x, p), -1, p)
        left, right = (evaluate(lane, x, p) * reciprocal_gain % p for lane in (left_poly, right_poly))
        if x in damaged:
            left = (left + rng.randrange(1, p)) % p
            right = (right + rng.randrange(1, p)) % p
        first, total = right if reverse else left, (left + right) % p
        row = [x, direction, first, total]
        if x in partial:
            row[partial[x]] = ""
        if row[2] == "":
            points.append((x, None, None, total))
        elif row[3] == "":
            points.append((x, None if reverse else first, first if reverse else None, None))
        else:
            points.append((x, left, right, total))
        rows.append(row)
    return rows, points, damaged, punch_token(a), punch_token(b)


def trial(flag, first, second, nonce):
    material = nonce + first.to_bytes(16, "big") + second.to_bytes(16, "big")
    plaintext = flag.encode("ascii")
    stream = hashlib.shake_256(b"R17-SEAL\x00" + material).digest(len(plaintext))
    return {
        "nonce_hex": nonce.hex(),
        "check_hex": hashlib.sha256(b"R17-CHECK\x00" + material).hexdigest(),
        "seal_hex": bytes(a ^ b for a, b in zip(plaintext, stream)).hex(),
    }


def stamp_rings(rows, rng):
    head, tail = rows[:-SPOOL_SIZE], rows[-SPOOL_SIZE:]
    stamped = [row[0] for row in tail]
    phase = rng.randrange(1, SPOOL_SIZE)
    if rng.getrandbits(1):
        stamped.reverse()
    stamped = stamped[phase:] + stamped[:phase]
    return [["P", *row] for row in head] + [
        ["Q", stamp, *measurement[1:]]
        for stamp, measurement in zip(stamped, tail)
    ]


def build(flag, rng, public):
    for _ in range(8):
        instance = sample(rng)
        if instance is None:
            continue
        rows, points, damaged, a0, b0 = instance
        combined = locator(points, DEGREE, ERRORS + GAIN_DEGREE, PRIME)
        if combined is not None and {x for x, *_ in points if evaluate(combined, x, PRIME) == 0} == damaged:
            break
    else:
        raise RuntimeError("could not create a full-rank coupled system")

    if a0 == b0:
        raise RuntimeError("The two panel orders must have distinct constants")
    active = (b0, a0) if rng.getrandbits(1) else (a0, b0)
    trials = [
        trial(flag, *active, rng.randbytes(12)),
        trial(REHEARSAL, *active[::-1], rng.randbytes(12)),
    ]
    rng.shuffle(trials)
    panel_bytes = b"".join(value.to_bytes(16, "big") for value in active)

    public.mkdir(parents=True, exist_ok=True)
    (public / "protocol.txt").write_text(PROTOCOL, encoding="utf-8")
    with (public / "ledger.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["spool", "stamp", "pass", "first_total", "second_total"])
        writer.writerows(stamp_rings(rows, rng))

    seal = {
        "prime": str(PRIME),
        "max_degree": DEGREE,
        "max_damaged": ERRORS,
        "gain_degree": GAIN_DEGREE,
        "punch_degree": PUNCH_DEGREE,
        "panel_check_hex": hashlib.sha256(b"R17-PANEL\x00" + panel_bytes).hexdigest(),
        "trials": trials,
    }
    (public / "seal.json").write_text(json.dumps(seal, indent=2) + "\n", encoding="utf-8")
    with ZipFile(public / "parity_ledger.zip", "w") as archive:
        for name in FILES:
            archive.writestr(ZipInfo(name), (public / name).read_bytes(), ZIP_DEFLATED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flag")
    parser.add_argument("--seed", type=int, help="reproduce ledger data")
    parser.add_argument("--output", type=Path, default=PUBLIC)
    args = parser.parse_args()
    rng = random.Random(args.seed) if args.seed is not None else secrets.SystemRandom()
    flag = args.flag or f"RCPISS{{THE_LEDGER_REMEMBERS_{secrets.token_hex(5).upper()}}}"
    if not re.fullmatch(r"RCPISS\{[A-Z0-9_]+\}", flag):
        parser.error("expected RCPISS{...} with uppercase ASCII, digits and underscores")
    if flag == REHEARSAL:
        parser.error("the flag must differ from the rehearsal text")
    build(flag, rng, args.output)
    print(flag)


if __name__ == "__main__":
    main()
