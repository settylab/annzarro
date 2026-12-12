"""``llms-full.txt`` keeps its pages when a docs build is incremental (review M1-r2 L1).

The extension used to collect each page on ``doctree-resolved``, which fires only for the documents rewritten in this build:
after a second build that rewrote one other page, the file held its title and nothing else.
"""
import os
import sys
import time

import pytest

pytest.importorskip("sphinx")
from sphinx.application import Sphinx  # noqa: E402

TOOLS = os.path.join(os.path.dirname(__file__), "..", "..", "..", "docs", "_tools")


def _build(src, out, doctrees):
    sys.path.insert(0, os.path.abspath(TOOLS))
    try:
        app = Sphinx(str(src), str(src), str(out), str(doctrees), "html", status=None, warning=None,
                     confoverrides={"extensions": ["md_build"], "llms_full_docs": ["pagea"], "llms_txt_summary": "s"})
        app.build()
    finally:
        sys.path.remove(os.path.abspath(TOOLS))
        sys.modules.pop("md_build", None)


def test_llms_full_keeps_its_pages_after_an_incremental_build(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "conf.py").write_text("project = 'p'\n")
    (src / "index.rst").write_text("Index\n=====\n\n.. toctree::\n\n   pagea\n   pageb\n")
    (src / "pagea.rst").write_text("Page A\n======\n\nUNIQUE-TEXT-OF-A\n")
    (src / "pageb.rst").write_text("Page B\n======\n\nB\n")
    out, doctrees = tmp_path / "out", tmp_path / "doctrees"
    _build(src, out, doctrees)
    first = (out / "llms-full.txt").read_text()
    assert "UNIQUE-TEXT-OF-A" in first
    time.sleep(1.1)                       # a later mtime, as a real edit has
    (src / "pageb.rst").write_text("Page B\n======\n\nB changed\n")
    _build(src, out, doctrees)
    assert "B changed" in (out / "pageb.md").read_text(), "the second build was incremental and rewrote the other page"
    assert (out / "llms-full.txt").read_text() == first
