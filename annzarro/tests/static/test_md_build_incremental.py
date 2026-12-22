"""``llms-full.txt`` keeps its pages when a docs build is incremental (review M1-r2 L1).

The extension used to collect each page on ``doctree-resolved``, which fires only for the documents rewritten in this build:
after a second build that rewrote one other page, the file held its title and nothing else.
"""
import os
import re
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


def test_the_markdown_copy_of_a_page_in_a_folder_links_its_picture_and_its_file(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    (src / "paper").mkdir(parents=True)
    (src / "files").mkdir()
    (src / "files" / "one.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    (src / "files" / "set.json").write_text("{}")
    (src / "conf.py").write_text("project = 'p'\n")
    (src / "index.rst").write_text("Index\n=====\n\n.. toctree::\n\n   paper/pagea\n")
    (src / "paper" / "pagea.rst").write_text(
        "Page A\n======\n\n.. figure:: ../files/one.svg\n\n   A picture.\n\nThe :download:`set <../files/set.json>`.\n")
    _build(src, out, tmp_path / "doctrees")
    links = re.findall(r"\]\(([^)]+)\)", (out / "paper" / "pagea.md").read_text())
    assert [os.path.basename(link) for link in links] == ["one.svg", "set.json"]
    assert [link for link in links if not (out / "paper" / link).is_file()] == []
