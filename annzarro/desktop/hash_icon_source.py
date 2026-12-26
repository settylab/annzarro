"""The hash recorded beside ``electron/icons/Assets.car``: it changes whenever the Icon Composer source does.

``python -m annzarro.desktop.hash_icon_source`` prints it; ``--write`` stores it in
``electron/icons/Assets.car.source-sha256`` after ``Assets.car`` was rebuilt from ``icon-src/AnnZarro.icon``.
"""
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).parent
SOURCE = HERE / "icon-src" / "AnnZarro.icon"
RECORD = HERE / "electron" / "icons" / "Assets.car.source-sha256"


def source_hash(source: Path = SOURCE) -> str:
    """SHA-256 over every file of the .icon bundle: relative path, then bytes, in sorted order."""
    digest = hashlib.sha256()
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        digest.update(path.relative_to(source).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


if __name__ == "__main__":
    value = source_hash()
    if "--write" in sys.argv:
        RECORD.write_text(value + "\n", encoding="utf-8")
    print(value)
