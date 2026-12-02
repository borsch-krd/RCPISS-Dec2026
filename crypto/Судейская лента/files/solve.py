import argparse
from configparser import ConfigParser
from pathlib import Path


def recover(public_dir: Path) -> str:
    record = ConfigParser()
    with (public_dir / "ribbons.txt").open(encoding="utf-8-sig") as file:
        record.read_file(file)
    sample = record["calibration"]
    finish = record["finish"]
    reference = sample["text"].encode("ascii")
    first_tape = bytes.fromhex(sample["tape"])
    if len(reference) != 8 or len(first_tape) != 8:
        raise ValueError("Calibration must cover all eight sectors exactly once.")
    masks = bytearray(8)
    first_sector = sample.getint("start") - 1
    for i, plain in enumerate(reference):
        masks[(first_sector + i) % 8] = plain ^ first_tape[i]
    finish_sector = finish.getint("start") - 1
    last_tape = bytes.fromhex(finish["tape"])
    return bytes(
        byte ^ masks[(finish_sector + i) % 8] for i, byte in enumerate(last_tape)
    ).decode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read the two judging ribbons.")
    parser.add_argument("public_dir", type=Path)
    print(recover(parser.parse_args().public_dir))
