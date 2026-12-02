import argparse
from pathlib import Path


def decode(log: str) -> str:
    records = dict(line.split("=", 1) for line in log.splitlines())
    rows = records["demo_display"].split("/")
    height, width = len(rows), len(rows[0])
    if not width or any(len(row) != width for row in rows):
        raise ValueError("Invalid calibration display")
    columns = ["".join(column) for column in zip(*rows)]
    if len(set(columns)) != width:
        raise ValueError("Calibration columns must be distinct")

    demo = records["demo_wire"]
    cable_order = [columns.index(demo[i:i + height]) for i in range(0, len(demo), height)]
    if sorted(cable_order) != list(range(width)):
        raise ValueError("Calibration wire must contain each column once")

    final = records["final_wire"]
    height, remainder = divmod(len(final), width)
    if remainder or not height:
        raise ValueError("Final frame must contain complete rows")
    screen = [""] * width
    for cable, column in enumerate(cable_order):
        screen[column] = final[cable * height:(cable + 1) * height]
    announcement = "".join("".join(row) for row in zip(*screen))
    return announcement.rstrip(".")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read the scoreboard controller log.")
    parser.add_argument("public_dir", type=Path)
    directory = parser.parse_args().public_dir
    print(decode((directory / "controller.txt").read_text(encoding="utf-8")))
