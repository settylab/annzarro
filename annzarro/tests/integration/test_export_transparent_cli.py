"""A transparent export through ``annzarro export`` (design-next/transparent-export.md, test 6).

A panel set whose first plot never set Transparent background (on by default): ``annzarro export`` makes its PNG with clear corners and its recipe says so
(``export.transparent``); the second plot has it set off, is opaque and its recipe has no such key; and ``--from`` the transparent figure
makes a transparent figure again. Run as a user runs it: a fresh server process and a fresh headless Chromium.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import copy
import json
import os
import shutil
import subprocess
import sys

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401,E402  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.export import read_recipe
from annzarro.tests.integration.test_export_reproducible import FIXTURE, PANEL_SET, REPO, _export, _files  # noqa: F401

PANEL_SET = copy.deepcopy(PANEL_SET)
# plot 1 never set the option (on by default); plot 2 set it off
PANEL_SET["view"]["layout"]["panelConfigs"]["cell-plot-2"]["exportTransparent"] = False


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    base = tmp_path_factory.mktemp("export_transparent")
    store = base / "fixture_small.zarr"
    shutil.copytree(FIXTURE, store)
    (base / "view.json").write_text(json.dumps(PANEL_SET))
    return base, store


@pytest.fixture(scope="module")
def made(work):
    base, store = work
    out = {}
    for fmt in ("png", "svg"):
        target = base / f"t.{fmt}"
        proc = _export([str(base / "view.json"), "--store", str(store), "--out", str(target)], base)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        out[fmt] = _files(target)
    return out


def _corners(path):
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    return [im.getpixel(p)[3] for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]


def test_the_unset_plot_is_transparent_and_the_one_set_off_is_opaque(made):
    one, two = made["png"]
    assert _corners(one) == [0, 0, 0, 0]
    assert _corners(two) == [255, 255, 255, 255]


def test_the_unset_svg_has_no_background_rect(made):
    one, two = made["svg"]
    assert b'<rect class="bg"' not in one.read_bytes() and b"fill-opacity" not in one.read_bytes().split(b"<defs", 1)[0]
    assert b'<rect' in two.read_bytes()


def test_the_recipe_says_transparent_only_where_it_was(made):
    one, two = made["png"]
    assert read_recipe(str(one))["export"]["transparent"] is True
    assert "transparent" not in read_recipe(str(two))["export"]
    assert read_recipe(str(made["svg"][0]))["export"]["transparent"] is True
    assert "transparent" not in read_recipe(str(made["svg"][1]))["export"]


def test_from_the_transparent_figure_makes_a_transparent_figure(made, work):
    base, store = work
    again = base / "again.png"
    proc = _export(["--from", str(made["png"][0]), "--store", str(store), "--out", str(again)], base)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert _corners(again) == [0, 0, 0, 0]
