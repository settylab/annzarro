"""``render_check`` (``panel-sets check --render``) on a real server and browser: one panel set with a panel for each end state.

The fixture is the small store of the other export tests. One set holds a panel for each way a tile can end; the site
configuration decides the three that depend on a limit, so the same set is opened four times:

default   ready, mostly hidden (10 of 200 cells), one cell (a colour scale of zero width), empty (no cell passes the filter), a
          colour column the dataset lacks, a layer it lacks, two tables
levels    a grouping over a lowered level limit (`limits.groups: 2`): refused, `too_many_levels`
ask       computations that wait for the user's go-ahead (`ask_first_s: 0`): `question`, `asks_first`
refused   the same computations over a refuse limit of 0: refused by cost

Each record's JSON is asserted, and each tile image is a PNG of the stated size that is not one colour. State is read from
the app's kinds, never its words, except where a test names the app's sentence on purpose. Needs a browser; skipped without
one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.agent.render import FINDINGS, findings_of, parse_window, render_check  # noqa: E402
from annzarro.headless.errors import InputError  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")
UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
CAT = {"type": "obs", "key": "cell_type", "column": ""}
GENE = {"type": "layer", "key": "X", "column": "GENE004"}
SIGNATURE = {"id": "gene-signature-S1", "title": "Markers", "genes": ["GENE004", "GENE005", "GENE006"]}

CONFIGS = {
    "default": None,
    "levels": "limits:\n  groups: 2\n",
    "ask": "limits:\n  live_update_s: 0\n  ask_first_s: 0\n",
    "refused": "limits:\n  live_update_s: 0\n  ask_first_s: 0\n  refuse_s: 0\n",
}
#: the panels the Cell-Gene Plot adds do not draw while the level limit is 2 (their cell axis has 3 levels), so that run leaves them out
NEEDS_LEVELS_OK = ("cell-gene-ready", "cell-gene-nolayer")


def plot(pid, **kw):
    return {"id": pid, "title": pid, **UMAP, **kw}


def cell_gene(pid, layer):
    return {"id": pid, "title": pid, "version": 1, "mode": "dots", "sections": [{"source": "gene-signature-S1", "rows": "genes"}],
            "cellAxis": {"type": "obs", "key": "cell_type"}, "color": {"stat": "mean", "layer": layer},
            "size": {"stat": "fraction_of_cells", "layer": layer}}


def table(pid, text):
    return {"id": pid, "title": pid, "columns": [CAT], "searchText": text}


def fixture_set(left_out=()):
    cfg = {
        "cell-plot-ready": plot("cell-plot-ready", color=CAT),
        "cell-plot-few": plot("cell-plot-few", color=CAT, tableFilter="cell-table-few", removeNonTableEntries=True),
        "cell-plot-one": plot("cell-plot-one", color=GENE, tableFilter="cell-table-one", removeNonTableEntries=True),
        "cell-plot-empty": plot("cell-plot-empty", color=CAT, tableFilter="cell-table-none", removeNonTableEntries=True),
        "cell-plot-missing": plot("cell-plot-missing", color={"type": "obs", "key": "no_such_column", "column": ""}),
        "cell-plot-grouped": plot("cell-plot-grouped", color={"type": "cell-group", "key": "cell-grouping-1", "label": "G"}),
        "cell-gene-ready": cell_gene("cell-gene-ready", "X"),
        "cell-gene-nolayer": cell_gene("cell-gene-nolayer", "nolayer"),
        "cell-table-few": table("cell-table-few", "cell_019"),
        "cell-table-one": table("cell-table-one", "cell_0011"),
        "cell-table-none": table("cell-table-none", "zzzz-no-such"),
    }
    open_ids = [k for k in cfg if k not in left_out]
    cfg["gene-signature-S1"] = SIGNATURE
    cfg["cell-grouping-1"] = {"id": "cell-grouping-1", "title": "Groups", "version": 1, "partitionings": [{"source": CAT}]}
    rows = [open_ids[i:i + 4] for i in range(0, len(open_ids), 4)]
    row_nodes = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 // len(r)}] * len(r),
                  "children": [{"type": "tile", "id": i} for i in r]} for r in rows]
    return {"name": "render states", "view": {"v": 1, "constants": {"focusedGene": "GENE004"}, "layout": {
        "v": 1, "controlState": {}, "hierarchy": [{"type": "split", "direction": "vertical",
                                                   "panes": [{"percentage": 100 // len(rows)}] * len(rows), "children": row_nodes}],
        "panelConfigs": cfg}}}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("render") / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    return path


@pytest.fixture(scope="module")
def runs(store, tmp_path_factory):
    cache = {}

    def get(name, window="1600x1000"):
        key = (name, window)
        if key not in cache:
            conf = None
            if CONFIGS[name]:
                conf = tmp_path_factory.mktemp("conf") / "site.yaml"
                conf.write_text(CONFIGS[name])
            out = tmp_path_factory.mktemp(f"out-{name}")
            doc = fixture_set(NEEDS_LEVELS_OK if name == "levels" else ())
            cache[key] = (render_check(store, doc, out, window=window, timeout=180, config=str(conf) if conf else None), out)
        return cache[key]
    return get


def by_id(result):
    return {p["panel"]: p for p in result["panels"]}


def real(record):
    """The findings other than the window-dependent one (the tiles' heights depend on the fonts)."""
    return [f for f in record["findings"] if f != "not_in_view"]


def png_size(path):
    from PIL import Image
    with Image.open(path) as image:
        return list(image.size)


def is_blank(path):
    from PIL import Image
    with Image.open(path) as image:
        return len(image.convert("RGB").getcolors(maxcolors=1 << 24) or range(2)) < 2


def test_every_open_tile_has_an_image_of_its_stated_size_that_is_not_blank(runs):
    result, out = runs("default")
    assert result["window"] == [1600, 1000] and len(result["panels"]) == 11
    assert png_size(result["layout"]) == [1600, 1000] and not is_blank(result["layout"])
    for record in result["panels"]:
        assert record["image"] == str(out / f"{record['panel']}.png")
        assert png_size(record["image"]) == record["image_rect"][2:], record["panel"]
        x, y, w, h = record["image_rect"]
        assert x >= 0 and y >= 0 and x + w <= 1600 and y + h <= 1000, record["panel"]
        assert not is_blank(record["image"]), record["panel"]
    assert sorted(p.name for p in out.iterdir()) == sorted(["layout.png"] + [f"{p['panel']}.png" for p in result["panels"]])
    json.dumps(result)


def test_a_plot_that_is_ready_says_what_it_shows(runs):
    r = by_id(runs("default")[0])["cell-plot-ready"]
    assert (r["type"], r["state"], r["message"]) == ("cell-plot", "ready", "")
    assert r["coverage"] == {"shown": 200, "total": 200, "unit": "cells", "role": "restricts", "gaps": [], "complete": True,
                             "headline": "", "lines": []}
    assert r["notices"] == [] and r["problems"] == [] and real(r) == []
    assert r["drawn"]["mode"] == "normal" and r["drawn"]["legend_entries"] == 3 and r["drawn"]["points"] >= 200
    assert r["drawn"]["x_range"][0] < r["drawn"]["x_range"][1] and r["drawn"]["color_range"] is None
    colour = [i for i in r["inputs"] if i["label"] == "Color by"]
    assert len(colour) == 1 and colour[0]["value"] == "cell_type" and not colour[0].get("missing"), r["inputs"]      # review L4: the value, exactly


def test_a_filter_that_hides_most_cells_is_mostly_hidden_and_one_cell_has_a_colour_scale_of_no_width(runs):
    few = by_id(runs("default")[0])["cell-plot-few"]
    assert few["state"] == "ready" and few["coverage"]["shown"] == 10 and few["coverage"]["total"] == 200
    assert few["coverage"]["complete"] is False and few["coverage"]["headline"].startswith("10 of 200")
    assert [(n["origin"], n["kind"]) for n in few["notices"]] == [("gap", "table")]
    assert real(few) == ["mostly_hidden"]
    one = by_id(runs("default")[0])["cell-plot-one"]
    assert one["coverage"]["shown"] == 1 and one["drawn"]["color_range"][0] == one["drawn"]["color_range"][1]
    assert real(one) == ["mostly_hidden", "single_colour"]


def test_a_filter_that_no_cell_passes_is_an_empty_plot_with_the_apps_words(runs):
    r = by_id(runs("default")[0])["cell-plot-empty"]
    assert r["coverage"]["shown"] == 0 and r["drawn"] is None
    assert "No cells pass" in r["message"] and "No cells pass" in r["coverage"]["headline"]
    assert real(r) == ["empty_plot"]


def test_a_column_the_dataset_lacks_is_a_notice_of_kind_unavailable(runs):
    r = by_id(runs("default")[0])["cell-plot-missing"]
    assert r["state"] == "ready"
    assert {"kind": "unavailable", "origin": "gap", "reason": "unavailable"}.items() <= next(n for n in r["notices"] if n["kind"] == "unavailable").items()
    assert real(r) == []


def test_a_layer_the_dataset_lacks_ends_the_panel_in_error_with_the_apps_sentence(runs):
    r = by_id(runs("default")[0])["cell-gene-nolayer"]
    assert r["state"] == "error" and "nolayer" in r["message"] and r["drawn"] is None
    ok = by_id(runs("default")[0])["cell-gene-ready"]
    assert ok["state"] == "ready" and ok["drawn"]["points"] and ok["problems"] == []


def test_tables_are_open_tiles_too(runs):
    result, _ = runs("default")
    tables = [p for p in result["panels"] if p["type"] == "cell-table"]
    assert len(tables) == 3 and all(t["state"] == "ready" and t["drawn"] is None and t["image"] for t in tables)


def test_a_grouping_over_the_level_limit_is_refused_with_its_reason(runs):
    result, _ = runs("levels")
    r = by_id(result)["cell-plot-grouped"]
    assert r["state"] == "refused" and r["drawn"] is None
    source = next(n for n in r["notices"] if n["origin"] == "source")
    assert (source["kind"], source["reason"]) == ("refused", "too_many_levels")
    assert "too_many_levels" in r["findings"]
    assert "too_many_levels" not in by_id(result)["cell-plot-ready"]["findings"]


def test_a_computation_that_waits_for_a_go_ahead_is_a_question_and_nothing_is_answered(runs):
    result, _ = runs("ask")
    for pid in ("cell-plot-grouped", "cell-gene-ready"):
        r = by_id(result)[pid]
        assert r["state"] == "question" and r["drawn"] is None and "asks_first" in r["findings"], pid
        assert r["message"], pid
    assert "asks_first" not in by_id(result)["cell-plot-ready"]["findings"]


def test_a_computation_over_the_refuse_limit_is_refused(runs):
    result, _ = runs("refused")
    for pid in ("cell-plot-grouped", "cell-gene-ready"):
        r = by_id(result)[pid]
        assert r["state"] == "refused" and r["drawn"] is None and "asks_first" not in r["findings"], pid
    assert not any(n["reason"] == "too_many_levels" for n in by_id(result)["cell-plot-grouped"]["notices"] if n["origin"] == "source")


def test_a_window_too_small_for_the_tiles_marks_them_not_in_view(runs):
    result, _ = runs("default", "800x500")
    assert result["window"] == [800, 500]
    for r in result["panels"]:
        if r["rect"][2] and r["rect"][3]:
            beyond = r["rect"][1] + r["rect"][3] > 500 or r["rect"][0] + r["rect"][2] > 800
            assert ("not_in_view" in r["findings"]) == beyond, r["panel"]
    assert any("not_in_view" in r["findings"] for r in result["panels"])


def test_a_tile_scrolled_to_in_a_small_window_has_an_image_of_its_stated_size_and_its_own_content(runs):
    """Review lead (reveal): the clip must be the tile's, in the page's own coordinates, also for tiles below the first screen."""
    import hashlib
    result, _ = runs("default", "800x500")
    seen = {}
    for r in result["panels"]:
        if not r["image"]:
            continue
        assert png_size(r["image"]) == r["image_rect"][2:], r["panel"]
        assert not is_blank(r["image"]), r["panel"]
        seen.setdefault(hashlib.sha256(open(r["image"], "rb").read()).hexdigest(), []).append(r["panel"])
    assert len(seen) > 1 and all(len(v) < len(result["panels"]) for v in seen.values()), seen      # not one picture of the top, saved for every tile


def test_every_finding_the_records_carry_is_a_known_one(runs):
    result, _ = runs("default")
    assert {f["finding"] for f in result["findings"]} <= set(FINDINGS)
    assert len(result["findings"]) == sum(len(p["findings"]) for p in result["panels"])


def test_findings_of_reads_facts_only():
    window = (1000, 800)
    base = {"state": "ready", "coverage": {"shown": 5, "total": 100}, "notices": [], "drawn": {}, "rect": [0, 0, 100, 100]}
    assert findings_of(base, window) == ["mostly_hidden"]
    assert findings_of({**base, "coverage": {"shown": 10, "total": 100}}, window) == []
    assert findings_of({**base, "coverage": {"shown": 0, "total": 100}}, window) == ["empty_plot"]
    assert findings_of({**base, "coverage": {"shown": 100, "total": 100}, "rect": [0, 750, 100, 100]}, window) == ["not_in_view"]
    assert findings_of({**base, "coverage": None, "drawn": {"points": 0}}, window) == ["empty_plot"]
    assert findings_of({**base, "coverage": None, "drawn": {"color_range": [3, 3]}}, window) == ["single_colour"]
    assert findings_of({**base, "coverage": None, "state": "question"}, window) == ["asks_first"]
    assert findings_of({**base, "coverage": None, "notices": [{"kind": "levels", "origin": "gap"}]}, window) == ["too_many_levels"]
    assert findings_of({**base, "coverage": None, "state": "error", "rect": [0, 0, 0, 0]}, window) == []


def test_the_window_is_parsed_and_a_bad_one_is_an_input_error():
    assert parse_window("1440x900") == (1440, 900) and parse_window((800, 600)) == (800, 600) and parse_window(None) == (1440, 900)
    for bad in ("big", "100x100", "1440", "9000x900"):
        with pytest.raises(InputError):
            parse_window(bad)


def test_export_json_carries_the_coverage_the_strip_states(store, tmp_path):
    """`export --json` had `coverage: null` for every file (the settle verdict never carried it); now it is the strip's value."""
    from annzarro import export
    result = export.export_panels(store, fixture_set(), panels="cell-plot-ready,cell-plot-few", out=tmp_path, timeout=180)
    assert result.ok
    got = {w["panel"]: w["coverage"] for w in result.as_dict()["written"]}
    assert got["cell-plot-ready"]["shown"] == 200 and got["cell-plot-ready"]["complete"] is True
    assert got["cell-plot-few"]["shown"] == 10 and got["cell-plot-few"]["total"] == 200 and got["cell-plot-few"]["complete"] is False
    assert got["cell-plot-few"]["gaps"][0]["kind"] == "table"
