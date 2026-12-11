"""G1: a plot drawn once on the staged graph is the same figure as its FULL export (drawn twice), file for file.

Each row of the set below is one plot. The set is exported twice in this process, once with ``ANNZARRO_EXPORT_PATH=full`` (FULL from
the stage, the reference) and once with ``staged`` (the plot drawn once at its export size, read as it is), in PNG, SVG, JPEG and WEBP,
at scale 1, and at 2 and 3 for the rows that say so. SVG and JPEG: bytes. PNG and WEBP: decoded RGBA, alpha included. The recipe:
as parsed JSON. A row that is not equal keeps its class on the fallback (static/js/utils/export-path.js STAGED) and is reported here
by name; nothing is loosened.

Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import io
import json
import os
import re
import shutil

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro import export  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")
UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
CAT = {"type": "obs", "key": "cell_type", "column": ""}
GENE = {"type": "layer", "key": "X", "column": "GENE004"}
SIZE = {"exportWidth": 640, "exportHeight": 480}

#: row name -> (class, panel type, settings); one plot each. The class says which STAGED entry the row gates.
ROWS = {
    "categorical-legend-right": ("cell2d", {"color": CAT}),
    "legend-below": ("cell2d", {"color": CAT, "legendPosition": "bottom"}),
    "legend-3-columns": ("cell2d", {"color": CAT, "legendColumns": 3}),
    "numeric-colour-bar": ("cell2d", {"color": GENE}),
    "scale-bar-equal-aspect": ("cell2d", {"color": CAT, "equalAspect": True, "showScaleBar": True}),
    "translucent-transparent": ("cell2d", {"color": CAT, "pointOpacity": 0.3, "exportTransparent": True}),
    "translucent-opaque": ("cell2d", {"color": CAT, "pointOpacity": 0.3, "exportTransparent": False}),
    "automatic-size-and-opacity": ("cell2d", {"color": CAT, "autoPointSize": True, "autoPointOpacity": True}),
    "zoomed-equal-aspect": ("cell2d", {"color": CAT, "equalAspect": True,
                                      "viewport2D": {"axes": "xy", "xrange": [-2, 2], "yrange": [-1, 1]}}),
    "gene-plot": ("gene2d", {"type": "gene-plot", "color": CAT}),
    # a filter that hides cells: the coverage notice is in the image (exportWithCoverage), the table is an open panel of the set
    "coverage-notice-table-filter": ("cell2d", {"color": CAT, "tableFilter": "cell-table-1", "removeNonTableEntries": True}),
}
TABLE = {"id": "cell-table-1", "title": "Few cells", "columns": [{"type": "obs", "key": "cell_type", "column": ""}],
         "searchText": "cell_019"}
FORMATS = "png,svg,jpeg,webp"


def make_set(scale_export):
    ids, configs = [], {}
    for i, (name, (cls, settings)) in enumerate(ROWS.items(), 1):
        kind = settings.get("type", "cell-plot")
        pid = f"{kind}-{i}"
        ids.append(pid)
        configs[pid] = {"id": pid, "title": name, **UMAP, **{k: v for k, v in settings.items() if k != "type"}, **SIZE,
                        "scaleExport": scale_export}
    configs["cell-table-1"] = dict(TABLE)
    tiles = [{"type": "tile", "id": i} for i in [*ids, "cell-table-1"]]
    return {"name": "exact", "view": {"v": 1, "constants": {"focusedGene": "GENE004"}, "layout": {
        "v": 1, "controlState": {}, "hierarchy": [{"type": "split", "direction": "horizontal",
                                                   "panes": [{"percentage": 100 // len(tiles)}] * len(tiles),
                                                   "children": tiles}], "panelConfigs": configs}}}


def rgba(data):
    from PIL import Image
    return Image.open(io.BytesIO(data)).convert("RGBA").tobytes(), Image.open(io.BytesIO(data)).size


def recipe_of(data, fmt):
    if fmt == "svg":
        return json.loads(export.svg_recipe_text(data.decode("utf-8")))
    if fmt == "png":
        return json.loads(export.png_text(data))
    return None


def run(store, path, out, monkeypatch, scale):
    monkeypatch.setenv("ANNZARRO_EXPORT_PATH", path)
    return export.export_panels(store, make_set(scale_export=False), formats=FORMATS, out=out, scale=scale, timeout=240)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("exact") / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    return path


@pytest.fixture(scope="module")
def runs(store, tmp_path_factory):
    out = {}
    mp = pytest.MonkeyPatch()
    try:
        for scale in (1, 2, 3):
            for path in ("full", "staged"):
                target = tmp_path_factory.mktemp(f"{path}{scale}")
                out[(scale, path)] = (run(store, path, target, mp, scale), target)
    finally:
        mp.undo()
    return out


def rows():
    return [(i, name, cls) for i, (name, (cls, _)) in enumerate(ROWS.items(), 1)]


def files_of(result, target, panel):
    return {w.format: (target / os.path.basename(w.path)).read_bytes() for w in result.written if w.panel == panel}


@pytest.mark.parametrize("scale", [1, 2, 3])
@pytest.mark.parametrize("index,name,cls", rows())
def test_staged_equals_full(runs, scale, index, name, cls):
    kind = ROWS[name][1].get("type", "cell-plot")
    panel = f"{kind}-{index}"
    full, full_dir = runs[(scale, "full")]
    staged, staged_dir = runs[(scale, "staged")]
    drawn = {w.drawn for w in staged.written if w.panel == panel}
    assert drawn == {"once"}, f"{name}: the plot fell back ({[w.why for w in staged.written if w.panel == panel][:1]})"
    assert {w.drawn for w in full.written if w.panel == panel} == {"twice"}
    a, b = files_of(full, full_dir, panel), files_of(staged, staged_dir, panel)
    assert sorted(a) == sorted(b) == ["jpeg", "png", "svg", "webp"]
    assert a["svg"] == b["svg"], f"{name} @{scale}: the SVG differs"
    assert a["jpeg"] == b["jpeg"], f"{name} @{scale}: the JPEG differs"
    for fmt in ("png", "webp"):
        assert rgba(a[fmt]) == rgba(b[fmt]), f"{name} @{scale}: the {fmt} pixels differ"
    for fmt in ("png", "svg"):
        assert recipe_of(a[fmt], fmt) == recipe_of(b[fmt], fmt), f"{name} @{scale}: the {fmt} recipe differs"
