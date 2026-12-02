import argparse
import csv
from pathlib import Path


def recover_code(receipts: Path) -> str:
    with receipts.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    shares = {int(row["x"]): row for row in rows}
    if len(rows) != 3 or set(shares) != {1, 2, 3}:
        raise ValueError("Expected receipts 1, 2 and 3")

    pairs = []
    for column in ("A", "B", "C", "D"):
        first, second, third = (int(shares[x][column]) for x in (1, 2, 3))
        pair = (3 * first - 3 * second + third) % 101
        if pair == 100:
            raise ValueError(f"Column {column} does not give a two-digit code")
        pairs.append(f"{pair:02d}")
    return "".join(pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Собрать код из трёх квитанций")
    parser.add_argument("public_dir", type=Path)
    args = parser.parse_args()
    print("RCPISS{" + recover_code(args.public_dir / "receipts.csv") + "}")
