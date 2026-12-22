"""One width per column (table-widths.js): header and body in step in every state, and the width kept over paging, sorting,
filtering and scrolling; a text longer than its column is cut and whole in the title. Chromium and WebKit.
"""
import base64
import json

import numpy as np
import pytest

playwright = pytest.importorskip("playwright.sync_api")
zarr = pytest.importorskip("zarr")

from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.table_columns import add_column, apply_columns, remove_column  # noqa: E402

TID = "cell-table-W"
BOX = f"#table-container-{TID}"
TILE = f'.tile[data-tile-id="{TID}"]'
N = 600
NAME = "c599-a-name-past-the-ceiling-" + "that-goes-on-" * 6      # the last cell: not one of the rows sampled
LONG = "a very long cell type name that no sampled row comes near to, and that goes on"

# [left, width] of each header cell and of the first row's cells under it
EDGES = """(box) => { const at = (sel) => [...document.querySelectorAll(box + sel)].map(e => { const r = e.getBoundingClientRect(); return [r.left, r.width]; });
    return [at(' .dataTables_scrollHead thead th'), at(' .dataTables_scrollBody tbody tr:first-child td')]; }"""
WIDTHS = "(box) => [...document.querySelectorAll(box + ' .dataTables_scrollHead thead th')].map(t => Math.round(t.getBoundingClientRect().width))"


def _store(path):
    rng = np.random.default_rng(0)
    g = zarr.open_group(str(path), mode="w")
    g.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    string = {"encoding-type": "string-array", "encoding-version": "0.2.0"}
    array = {"encoding-type": "array", "encoding-version": "0.2.0"}

    def strings(group, name, values):
        a = group.create_array(name, shape=(len(values),), dtype=str)
        a[:] = np.array(values, dtype=object)
        a.attrs.update(string)

    def frame(name, index, columns):
        group = g.create_group(name)
        group.attrs.update({"_index": "_index", "column-order": columns, "encoding-type": "dataframe", "encoding-version": "0.2.0"})
        strings(group, "_index", index)
        return group

    obs = frame("obs", [f"c{i:03d}" for i in range(N - 1)] + [NAME], ["kind", "label", "score"])
    for name, cats, codes in (("kind", ["B", "T", "NK"], rng.integers(0, 3, N)),
                              ("label", ["x", "y", LONG], np.where(np.arange(N) == 599, 2, rng.integers(0, 2, N)))):
        cat = obs.create_group(name)
        cat.attrs.update({"ordered": False, "encoding-type": "categorical", "encoding-version": "0.2.0"})
        strings(cat, "categories", cats)
        c = cat.create_array("codes", shape=(N,), dtype="int8")
        c[:] = codes.astype("int8")
        c.attrs.update(array)
    score = obs.create_array("score", shape=(N,), dtype="float64")
    values = rng.normal(0, 3, N)
    values[598] = -123456.7891                                            # the widest number, far down
    score[:] = values
    score.attrs.update(array)
    frame("var", ["G"], [])
    x = g.create_array("X", shape=(N, 1), dtype="float32")
    x[:] = 0
    x.attrs.update(array)
    for name in ("obsm", "layers", "obsp", "uns", "varm", "varp"):
        g.create_group(name).attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    zarr.consolidate_metadata(str(path))


def _barcodes(path):
    """Barcode-like names, all of one length: which is widest is down to their letters, and a sample does not hold it."""
    _store(path)
    rng = np.random.default_rng(1)
    letters = ["".join(rng.choice(list("ACGT"), 16)) for _ in range(N)]
    heavy = max(sum(c in "GC" for c in letters[i]) for i in range(0, N, N // 200))     # of the rows a sample of names reads
    letters[598] = "G" * (heavy + 3) + "T" * (13 - heavy)                              # a few px wider, in a row it does not read
    names = [f"Mature_Young_2#{x}-1" for x in letters]
    a = zarr.open_group(str(path), mode="r+")["obs/_index"]
    a[:] = np.array(names, dtype=object)
    zarr.consolidate_metadata(str(path))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    def both(d):
        _store(d / "widths.zarr")
        _barcodes(d / "barcodes.zarr")

    root, proc, data = start_server(tmp_path_factory, prepare=both)
    yield root, str(data / "widths.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture(params=["chromium", "webkit"])
def engine(request):
    with playwright.sync_playwright() as pw:
        browser = getattr(pw, request.param).launch()
        yield browser
        browser.close()


def _open(browser, server, width):
    root, store = server
    cfg = {"id": TID, "title": "cells", "columns": [{"type": "obs", "key": k, "column": ""} for k in ("kind", "label", "score")]}
    tile = {"type": "tile", "id": TID, "controlsVisible": True}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [tile], "controlState": {TID: True}, "panelConfigs": {TID: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.add_init_script("try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch { }")
    page.goto(f"{root}/?dataset_path={store}#view={enc}")
    _ready(page, 4)
    return page


def _ready(page, heads):
    page.wait_for_function("""([box, n]) => { const th = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')];
        return th.length === n && th.slice(1).every(t => t.dataset.scoreState === 'ready') && !!document.querySelector(box + ' .az-strut'); }""",
                           arg=[BOX, heads], timeout=30_000)


def _in_step(page, state):
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => setTimeout(done, 120)))")
    head, body = page.evaluate(EDGES, BOX)
    assert len(head) == len(body), state
    off = max(max(abs(h[0] - b[0]), abs(h[1] - b[1])) for h, b in zip(head, body))
    assert off <= 1, (state, off, head, body)
    return page.evaluate(WIDTHS, BOX)


@pytest.mark.parametrize("width", [500, 1400])
def test_header_and_rows_stay_in_step_and_each_column_keeps_its_one_width(engine, server, width):
    page = _open(engine, server, width)
    first = _in_step(page, "open")
    api = f"jQuery(document.querySelector('{BOX} .dataTables_scrollBody table')).DataTable()"
    page.evaluate(f"() => {api}.page('last').draw(false)")
    assert _in_step(page, "paged to the end") == first
    last = page.locator(f"{BOX} .dataTables_scrollBody tbody tr").last                             # the long name and the long label
    name = last.locator("td").nth(0)
    assert name.evaluate("td => [td.textContent, td.scrollWidth > td.clientWidth]") == [NAME, True], "cut"
    name.hover()
    assert name.get_attribute("title") == NAME
    label = last.locator("td").nth(2)
    if width == 500:                                                                                # wider panels may have room
        assert label.evaluate("td => [td.textContent, td.scrollWidth > td.clientWidth]") == [LONG, True], "cut at the ceiling"
        label.hover()
        assert label.get_attribute("title") == LONG
    number = page.locator(f"{BOX} .dataTables_scrollBody tbody tr").nth(-2).locator("td").nth(3)
    assert number.evaluate("td => [td.textContent, td.scrollWidth > td.clientWidth]") == ["-123456.7891", False], "a number is never cut"
    page.evaluate(f"() => {api}.order([3, 'desc']).page(0).draw()")
    assert _in_step(page, "sorted") == first
    page.fill(f"{BOX} .dataTables_filter input", "NK")
    assert _in_step(page, "filtered") == first
    page.fill(f"{BOX} .dataTables_filter input", "no row holds this")
    empty = page.locator(f"{BOX} .dataTables_scrollBody td.dataTables_empty")
    assert empty.evaluate("td => td.scrollWidth <= td.clientWidth"), "the empty table says it in full"
    page.fill(f"{BOX} .dataTables_filter input", "")
    page.evaluate(f"() => document.querySelector('{BOX} .dataTables_scrollBody').scrollLeft = 10000")
    assert _in_step(page, "scrolled sideways") == first
    add_column(page, TID, "layer", "G", layer="X")
    apply_columns(page, TID)
    _ready(page, 5)
    assert len(_in_step(page, "a column added")) == 5
    remove_column(page, TID, "label")
    _ready(page, 4)
    assert len(_in_step(page, "a column removed")) == 4


@pytest.mark.parametrize("width", [500, 1400])
def test_no_id_of_a_column_of_barcodes_is_cut_or_wraps(engine, server, width):
    root, store = server
    page = _open(engine, (root, store.replace("widths.zarr", "barcodes.zarr")), width)
    first = _in_step(page, "open")
    page.evaluate(f"() => jQuery(document.querySelector('{BOX} .dataTables_scrollBody table')).DataTable().page.len(-1).draw()")
    rows, cut, heights = page.evaluate("""(box) => { const tr = [...document.querySelectorAll(box + ' .dataTables_scrollBody tbody tr')];
        return [tr.length, tr.filter(r => r.cells[0].scrollWidth > r.cells[0].clientWidth).length, [...new Set(tr.map(r => Math.round(r.getBoundingClientRect().height)))]]; }""", BOX)
    assert (rows, cut) == (N, 0)
    assert len(heights) == 1 and heights[0] < 45, heights                                             # one line each
    assert _in_step(page, "every row shown")[0] == first[0], "the first page had already given the column its width"


def test_a_sideways_wheel_over_the_header_scrolls_the_table_to_its_end_and_back(engine, server):
    page = _open(engine, server, 500)
    height = page.evaluate(f"() => document.querySelector('{BOX} .dataTables_scrollHead').getBoundingClientRect().height")
    at = f"() => ['Head', 'Body'].map(p => Math.round(document.querySelector('{BOX} .dataTables_scroll' + p).scrollLeft))"
    most = page.evaluate(f"() => {{ const b = document.querySelector('{BOX} .dataTables_scrollBody'); return b.scrollWidth - b.clientWidth; }}")
    assert most > 100, "the columns do not fit"
    head = page.locator(f"{BOX} .dataTables_scrollHead")
    for delta, end in ((60, 60), (5000, most), (-60, most - 60), (-5000, 0)):
        head.hover()
        page.mouse.wheel(delta, 0)
        page.wait_for_function(f"(x) => Math.abs(({at})()[1] - x) <= 1", arg=end, timeout=5_000)
        _in_step(page, f"wheel {delta} over the header")
        assert abs(page.evaluate(at)[0] - end) <= 1
    assert page.evaluate(f"() => document.querySelector('{BOX} .dataTables_scrollHead').getBoundingClientRect().height") == height
    head.hover()
    page.mouse.wheel(5000, 0)
    page.wait_for_function(f"(x) => Math.abs(({at})()[1] - x) <= 1", arg=most, timeout=5_000)
    th = page.locator(f"{BOX} .dataTables_scrollHead th").last
    th.locator(".az-col-more").click()                                        # the menu, then a sort, where the header now stands
    page.locator("[data-popover='column-menu']").wait_for()
    page.keyboard.press("Escape")
    th.click(position={"x": 8, "y": 8})
    page.wait_for_function(f"(box) => jQuery(document.querySelector(box + ' .dataTables_scrollBody table')).DataTable().order()[0][0] === 3", arg=BOX)
    _in_step(page, "sorted at the right end")
