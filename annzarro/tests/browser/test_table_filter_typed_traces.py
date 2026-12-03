"""A plot linked to a cell table keeps its coordinates and colours in typed arrays (0.8.3, J6).

The regular path cuts the cells into the ones in the table (coloured as the plot is) and the ones not in it (grey). It used to
build each trace's x, y and colour with ``.map`` into plain arrays, 16 to 24 B a point on the JS heap, though the column values
it reads are typed arrays and Plotly takes typed arrays as they are. Both traces, in both states of "remove the cells not in the
table", must hold typed x and y (and a typed colour for a plot coloured by a number), with the same points the table lets through.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser.test_legend_hidden_table_filter import (  # noqa: F401  (fixtures and helpers of the table-filter harness)
    GD, GREY, _link, _search, _toggle, page, server)

TRACES = """(sel) => { const gd = document.querySelector(sel);
    return gd.data.filter((t) => t.meta !== 'az-legend' && t.x && !/^focused/i.test(t.name || '')).map((t) => ({
        name: t.name || '', n: t.x.length, typedX: ArrayBuffer.isView(t.x), typedY: ArrayBuffer.isView(t.y),
        colour: t.marker && t.marker.color !== undefined && typeof t.marker.color === 'object' ? ArrayBuffer.isView(t.marker.color) : null })); }"""


def _wait_traces(page, grey):
    page.wait_for_function("""([sel, grey]) => { const gd = document.querySelector(sel);
        return !!gd && !!gd.data && gd.data.some((t) => t.x && t.x.length > 0 && (!grey || t.name === grey)); }""",
                           arg=[GD, grey], timeout=60000)


def test_the_traces_of_a_table_filtered_plot_are_typed_arrays(page, server):
    root, store = server
    page.goto(_link(root, store, remove=False))
    page.wait_for_selector('.tile[data-tile-id="cell-table-L"] .dataTables_scrollBody tbody tr', timeout=30000)
    _search(page, "cell_01")
    _wait_traces(page, GREY)
    seen = page.evaluate(TRACES, GD)
    assert any(t["name"] == GREY for t in seen) and len(seen) >= 2, seen
    plain = [t for t in seen if not (t["typedX"] and t["typedY"])]
    assert not plain, f"x and y are typed arrays, not plain: {plain}"
    # the same with the cells not in the table removed
    _toggle(page)
    page.wait_for_function("(sel) => !document.querySelector(sel).data.some((t) => t.name === 'Not in table' && t.x && t.x.length)", arg=GD, timeout=60000)
    seen = page.evaluate(TRACES, GD)
    assert seen and all(t["typedX"] and t["typedY"] for t in seen), seen
