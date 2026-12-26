"""A name given to a set or a bar of a Cell Count, or to a table's column of one group's numbers, stays with the dataset it was given on.

The two datasets of test_names_of_another_dataset.py: the same cluster names, other cells in them."""
import copy
import json

import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_names_of_another_dataset import NOTICE, _load, _open, _save, page, served  # noqa: E402,F401
from annzarro.tests.ui_helpers import open_dataset  # noqa: E402

COUNT, TABLE, GROUPING = "cell-count-V", "gene-table-T", "cell-grouping-G"
GIVEN = "Given name"
LEIDEN = {"type": "obs", "key": "leiden", "column": ""}
BOTH = {"x": {"source": LEIDEN, "labels": {"c:1": GIVEN}, "colors": {"overrides": {"c:1": "#ff0000"}}}}
KEY = 'group-stat_cell-grouping-G_\u241e5b\u241e"c:1"\u241e5d\u241e__of_X__as_mean'      # utils/column-key.js of STAT
STAT = {"type": "group-stat", "key": GROUPING, "column": '["c:1"]', "stat": "mean", "layer": "X", "groupWas": ["1"], "label": "Types"}
MEAN = {"type": "var", "key": "mean", "column": ""}


def _panels(configs, tiles):
    children = [{"type": "tile", "id": i} for i in tiles]
    tree = children if len(children) == 1 else [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": children}]
    return {"v": 1, "constants": {}, "layout": {"v": 1, "controlState": {}, "panelConfigs": configs, "hierarchy": tree}}


def _count(**settings):
    return COUNT, _panels({COUNT: {"id": COUNT, "title": "Counts", "version": 1, **settings}}, [COUNT])


def _sets(mode):
    def one(level, **more):
        return {"source": LEIDEN, "member": {"levels": [level]}, **more}
    return _count(mode=mode, sets=[one("c:1", name=GIVEN), one("c:2")], names=True)


def _table(columns, **more):
    grouping = {"id": GROUPING, "title": "Types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "leiden"}}]}
    return TABLE, _panels({TABLE: {"id": TABLE, "title": "Genes", "columns": columns, **more}, GROUPING: grouping}, [TABLE, GROUPING])


def _formula(text):
    return {"type": "derived", "key": "f", "column": "", "formula": {"f": "$0 * 2", "of": [{"col": KEY}], "text": text}}


CASES = {
    "venn": _sets("venn"),
    "upset": _sets("upset"),
    "bars": _count(mode="bars", **BOTH),
    "column": _table([{**STAT, "name": GIVEN}]),
    "formula": _table([STAT, _formula(f"[{GIVEN}] * 2")]),
    "line": _table([{"type": "derived", "key": f"{GIVEN} \u2212 2\u00b7mean", "column": "", "expr": {"y": STAT, "x": MEAN, "m": 2}}]),
}

SHOWS = """([id, text]) => {
    const tile = document.querySelector(`.tile[data-tile-id="${id}"]`), plot = tile && tile.querySelector('.js-plotly-plot');
    if (!tile || document.body.hasAttribute('data-az-busy')) return null;
    const heads = [...tile.querySelectorAll('.dataTables_scrollHead th')].map((h) => h.textContent);
    if (!plot && heads.length < 2) return null;
    const words = plot ? [...plot.querySelectorAll('svg text')].map((t) => t.textContent) : heads;
    return words.length ? words.some((w) => w.includes(text)) : null; }"""


def _wait(page, panel, there):
    page.wait_for_function(f"([id, text, there]) => ({SHOWS})([id, text]) === there", arg=[panel, GIVEN, there], timeout=30000)


def _config(page, panel):
    return page.evaluate("(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig()))", panel)


def _in_use(page, panel):
    config = _config(page, panel)
    config.pop("namesOf", None)
    if panel == TABLE:       # a drawn line's key is what the filter finds it by: it is not shown
        config["columns"] = [{**c, "key": ""} if c.get("name") else c for c in config["columns"]]
    return GIVEN in json.dumps(config)


def _undo(page, panel):
    if panel == TABLE:
        page.locator(f'.tile[data-tile-id="{panel}"] .table-undo').click()
    else:
        page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", panel)


@pytest.mark.parametrize("case", CASES)
def test_a_switch_leaves_the_name_behind_offers_it_and_brings_it_back(page, served, case):
    base, a, b = served
    panel, view = CASES[case]
    _open(page, base, a, view)
    _wait(page, panel, True)
    assert page.locator(NOTICE).count() == 0
    open_dataset(page, b)
    notice = page.locator(NOTICE)
    notice.wait_for(timeout=30000)
    assert 'came along from "a.zarr"' in notice.inner_text() and GIVEN in notice.inner_text() and notice.count() == 1
    _wait(page, panel, False)
    assert not _in_use(page, panel)
    notice.get_by_role("button", name="Use them here too").click()
    _wait(page, panel, True)
    _undo(page, panel)
    _wait(page, panel, False)
    open_dataset(page, a)
    _wait(page, panel, True)
    assert "namesOf" not in _config(page, panel)


@pytest.mark.parametrize("case", CASES)
def test_a_link_over_another_dataset_brings_no_name(page, served, case):
    base, _, b = served
    panel, view = CASES[case]
    _open(page, base, b, {**view, "store": {"path": "a.zarr", "name": "a.zarr"}})
    page.locator(NOTICE).wait_for(timeout=30000)
    _wait(page, panel, False)
    assert not _in_use(page, panel)


@pytest.mark.parametrize("case", ["venn", "column"])
def test_a_panel_set_over_another_dataset_and_over_its_own(page, served, case):
    base, a, b = served
    panel, view = CASES[case]
    _open(page, base, a, view)
    _wait(page, panel, True)
    _save(page, f"names-{case}")
    open_dataset(page, b, base=base)
    _load(page, f"names-{case}", "current")
    page.locator(NOTICE).wait_for(timeout=30000)
    _wait(page, panel, False)
    open_dataset(page, a, base=base)
    _load(page, f"names-{case}", "current")
    _wait(page, panel, True)
    assert page.locator(NOTICE).count() == 0


def test_a_column_named_over_the_second_dataset_leaves_the_first_ones_name(page, served):
    base, a, b = served
    panel, view = CASES["column"]
    _open(page, base, a, view)
    _wait(page, panel, True)
    open_dataset(page, b)
    _wait(page, panel, False)
    page.locator(f'.tile[data-tile-id="{TABLE}"] .dataTables_scrollHead th').last.wait_for()
    named = """([id, name]) => { const c = window.PanelManager.getPanel(id).getConfig();
        window.PanelManager.getPanel(id).updateConfig({ columns: c.columns.map((x) => ({ ...x, name })), namesOf: c.namesOf }); }"""
    page.evaluate(named, [TABLE, "Name on b"])
    open_dataset(page, a)
    _wait(page, panel, True)
    kept = _config(page, TABLE)["namesOf"]["kept"]
    assert [n["name"] for k, v in kept.items() if k.startswith("b.zarr#") for n in v["columns"]] == ["Name on b"]


def test_a_filter_of_an_older_release_still_finds_its_renamed_column(page, served):
    """It names the column by its title alone."""
    base, a, b = served
    _, view = _table([MEAN, {**STAT, "name": GIVEN}], searchBuilderConfig={"logic": "AND", "criteria": [
        {"condition": ">", "data": GIVEN, "origData": "an_older_key", "type": "num", "value": ["5"]}]})
    empty = """(id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"]`);
        return !!t && t.querySelectorAll('.dataTables_scrollHead th').length > 2 && !!t.querySelector('.dataTables_scrollBody td.dataTables_empty'); }"""
    _open(page, base, a, copy.deepcopy(view))
    page.wait_for_function(empty, arg=TABLE, timeout=30000)           # every mean is 1
    _open(page, base, b, {**view, "store": {"path": "a.zarr", "name": "a.zarr"}})
    _wait(page, TABLE, False)
    page.wait_for_function(empty, arg=TABLE, timeout=30000)
    waits.expect_stays(lambda: page.evaluate(empty, TABLE), "the filter holds, so there is no event to wait for", page=page, seconds=1)


@pytest.mark.parametrize("case", ["venn", "column"])
def test_the_notice_goes_with_the_dataset_it_was_said_on(page, served, case):
    base, a, b = served
    panel, view = CASES[case]
    _open(page, base, a, view)
    _wait(page, panel, True)
    open_dataset(page, b)
    page.locator(NOTICE).wait_for(timeout=30000)
    open_dataset(page, a)
    _wait(page, panel, True)
    page.locator(NOTICE).wait_for(state="detached", timeout=5000)         # it fades first
    waits.expect_stays(lambda: page.locator(NOTICE).count() == 0, "no notice is expected, so there is no event to wait for", page=page, seconds=1)
    open_dataset(page, b)
    page.locator(NOTICE).wait_for(timeout=30000)
    assert page.locator(NOTICE).count() == 1
