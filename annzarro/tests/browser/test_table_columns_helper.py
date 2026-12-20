"""The shared helper for adding and removing table columns (table_columns.py), driven for the sources the other tests do not.

Gene-score, group-stat, a ticked cell grouping and a plain tick are the set-up of the tests that use them. Here, in both tables: a layer
column, a tick removed and ticked again, two ticks taken with one press of Apply Changes, and the wait.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.table_columns import add_column, apply_columns, remove_column, wait_table_ready
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_table_layers_tab import BOTH, KINDS, _columns, _open, page, served  # noqa: F401

HEADS = "(id) => document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`).length"
SAVED = "(id) => window.PanelManager.getPanel(id).getConfig().columns.map(c => c.type + ':' + c.key + ':' + c.column)"


@BOTH
def test_a_layer_column_is_added(page, served, kind):  # noqa: F811
    k = KINDS[kind]
    item = k["items"][1]
    _open(page, served, kind, [], focus=item)
    add_column(page, k["tid"], "layer", item, layer="logged")
    until(page, "([id, c]) => window.PanelManager.getPanel(id).getConfig().columns.some(x => x.type === 'layer' && x.column === c)", [k["tid"], item])
    assert [x for x in _columns(page, k) if x["type"] == "layer"] == [{"type": "layer", "key": "logged", "column": item}]
    wait_table_ready(page, k["tid"])


@BOTH
def test_a_tick_is_removed_and_added_again_and_two_go_in_with_one_apply(page, served, kind):  # noqa: F811
    k = KINDS[kind]
    tid, first = k["tid"], k["first"]
    key = f"{first['type']}:{first['key']}:"
    _open(page, served, kind, [], focus=k["items"][0])
    assert key in page.evaluate(SAVED, tid)
    until(page, "([id, n]) => document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`).length === n", [tid, 2])
    remove_column(page, tid, first["key"], type=first["type"])
    until(page, "([id, n]) => document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`).length === n", [tid, 1])
    add_column(page, tid, "layer", k["items"][0], apply=False, layer="X")
    add_column(page, tid, "tick", first["key"], apply=False, type=first["type"])
    assert page.evaluate(HEADS, tid) == 1, "the table does not change before the press"
    apply_columns(page, tid)
    until(page, "([id, n]) => document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`).length === n", [tid, 3])
    assert sorted(page.evaluate(SAVED, tid)) == sorted([key, "layer:X:" + k["items"][0]])
    wait_table_ready(page, tid)
    with pytest.raises(TypeError):
        add_column(page, tid, "tick", first["key"], apply=False, nonsense=1)
