"""Whatever is kept of a chosen part of the cells is kept under ``subset.kept_as()``: the choice as it is written AND the files of its columns.

Under the choice as written alone, what was made of the old cells is given for the new ones when a column is written over in the open dataset."""
import re
from pathlib import Path

import annzarro

ROOT = Path(annzarro.__file__).parent
WRITTEN = re.compile(r"spec\.(?:key|canonical)\(\)|\"subset\": *(?:request|plan|parsed|self)\.subset\b")


def _written():
    files = [*sorted((ROOT / "core").rglob("*.py")), *sorted((ROOT / "server").rglob("*.py"))]
    return [f"{path.relative_to(ROOT).as_posix()}: {line.strip()}" for path in files if path.name != "subset.py"
            for line in path.read_text(encoding="utf-8").splitlines() if WRITTEN.search(line)]


def test_nothing_is_kept_by_the_choice_as_written():
    assert _written() == []


def test_the_look_finds_one():
    assert WRITTEN.search('index_key = f"cells@{searched.spec.key()}"') and WRITTEN.search('{"subset": request.subset, "limits": 1}')
