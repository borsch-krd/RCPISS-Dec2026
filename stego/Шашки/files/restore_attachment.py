"""Join the checked-in pieces of the original player attachment. Python 3.8+."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path


def restore():
    directory = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--parts", choices=("parts", "scene-parts"), default="parts")
    args = parser.parse_args()
    parts = directory / args.parts
    manifest = json.loads((parts / "index.json").read_text(encoding="utf-8"))
    target = args.output if args.output else directory / manifest["filename"]
    if target.exists():
        raise SystemExit(f"Файл уже существует: {target}. Укажите другое имя.")
    digest = hashlib.sha256()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        with temporary.open("wb") as output:
            for item in manifest["parts"]:
                block = (parts / item["filename"]).read_bytes()
                if len(block) != item["size"] or hashlib.sha256(block).hexdigest() != item["sha256"]:
                    raise ValueError(f"Повреждена часть {item['filename']}")
                output.write(block)
                digest.update(block)
        if digest.hexdigest() != manifest["sha256"] or temporary.stat().st_size != manifest["size"]:
            raise ValueError("Контрольная сумма раздачи не совпала")
        with target.open("xb") as reserved:
            pass
        try:
            os.replace(temporary, target)
        except BaseException:
            target.unlink()
            raise
    finally:
        if temporary.exists():
            temporary.unlink()
    print(f"{target}  SHA-256 {digest.hexdigest()}")


if __name__ == "__main__":
    restore()
