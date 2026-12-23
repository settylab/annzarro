"""The bar of a table and the line under it: one row of controls at the widths a panel is given, the header right below,
and a saved search shown in the Filter pop-over's field and in the line.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")
from annzarro.tests.browser.table_filter import close_filter, open_filter  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
N_CELLS, N_GENES = 200, 20


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    data = tmp_path_factory.mktemp("data")
    store = str(data / "fixture_small.zarr")
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    (home / "c.yaml").write_text("ui: {}\n")
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)(
            "annzarro console script not found")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(home / "c.yaml"), "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", str(data), "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (_ + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root, store
    proc.terminate()
    proc.wait(10)


TWO_CONDITIONS = {
    "cell-table-C": {"logic": "AND", "criteria": [
        {"data": "cell_type", "origData": "obs_cell_type_main", "condition": "!=", "type": "string",
         "value": ["Kupffer"]},
        {"data": "total_counts", "origData": "obs_total_counts_main", "condition": ">", "type": "num",
         "value": ["0"]}]},
    "gene-table-G": {"logic": "AND", "criteria": [
        {"data": "gene_name", "origData": "var_gene_name_main", "condition": "!null", "type": "string",
         "value": []},
        {"data": "gene_name", "origData": "var_gene_name_main", "condition": "starts", "type": "string",
         "value": ["G"]}]},
}


def _link(root, store, conditions, search_text, only=None):
    configs = {
        "cell-table-C": {"id": "cell-table-C", "title": "cells",
                         "columns": [{"type": "obs", "key": "cell_type", "column": ""},
                                     {"type": "obs", "key": "total_counts", "column": ""}]},
        "gene-table-G": {"id": "gene-table-G", "title": "genes",
                         "columns": [{"type": "var", "key": "gene_name", "column": ""}]},
    }
    for tid, cfg in configs.items():
        if conditions:
            cfg["searchBuilderConfig"] = TWO_CONDITIONS[tid]
        if search_text:
            cfg["searchText"] = search_text[tid]
    configs = {tid: cfg for tid, cfg in configs.items() if only in (None, tid)}
    tiles = [{"type": "tile", "id": tid, "controlsVisible": False} for tid in configs]
    hierarchy = [{"type": "split", "direction": "horizontal",
                  "panes": [{"percentage": 100 // len(tiles)} for _ in tiles], "children": tiles}]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy,
                               "controlState": {t["id"]: False for t in tiles}, "panelConfigs": configs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={store}#view={enc}"


GEOM = """(tab) => {
  const t = document.querySelector(`.tile[data-tile-id="${tab}"]`);
  const box = e => e.getBoundingClientRect();
  const bar = t.querySelector('.az-table-bar'), line = t.querySelector('.az-filter-line');
  const buttons = [...bar.querySelectorAll('button')].filter(b => b.offsetParent !== null).map(box);
  const dt = jQuery(t.querySelector('table[id^=DataTables_Table]')).DataTable();
  return { tile: box(t).width, barHeight: box(bar).height, tops: [...new Set(buttons.map(b => Math.round(b.top)))],
           right: Math.max(...buttons.map(b => b.right)) - box(t).right,
           above: box(t.querySelector('.dataTables_scrollHead')).top - box(line.hidden ? bar : line).bottom,
           line: line.hidden ? null : { text: line.querySelector('.az-filter-line__text').title, height: box(line).height },
           count: t.querySelector('.az-filter-count').textContent,
           rows: dt.rows({search: 'applied'}).count(), total: dt.rows().count() };
}"""


@pytest.mark.parametrize("conditions", [False, True], ids=["no-filter", "two-conditions"])
@pytest.mark.parametrize("tab, width", [("cell-table-C", 401), ("cell-table-C", 1400), ("gene-table-G", 539), ("gene-table-G", 600), ("gene-table-G", 626), ("gene-table-G", 708), ("gene-table-G", 812), ("gene-table-G", 1400), ("cell-table-C", 489), ("cell-table-C", 526), ("cell-table-C", 592)])
def test_the_bar_is_one_row_and_the_header_follows_it(server, tab, width, conditions):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        try:
            page.goto(_link(root, store, conditions, None, only=tab))
            sel = f'.tile[data-tile-id="{tab}"]'
            page.wait_for_selector(f"{sel} .dataTables_scrollBody tbody tr", timeout=60000)
            page.click(f"{sel} .tile-toggle-controls")
            page.wait_for_selector(f"{sel} .az-filter-btn", state="visible")
            g = page.evaluate(GEOM, tab)
            assert max(g["tops"]) - min(g["tops"]) < 12 and g["barHeight"] <= 40, ("the bar is one row", g)
            assert g["right"] <= 0, ("the bar stays inside the panel", g)
            assert 0 <= g["above"] < 16, ("the header follows the bar, and the line under it", g)
            if conditions:
                assert g["line"] and g["line"]["height"] <= 30 and g["count"] == "2" and g["rows"] <= g["total"], g
            else:
                assert g["line"] is None and g["count"] == "" and g["rows"] == g["total"], g
        finally:
            browser.close()


# the bar at every width from `first` on: the page's own font, and Open Sans (wider letters, as a Linux browser may show)
SWEEP = """async ([tab, first]) => {
  const frame = () => new Promise(r => requestAnimationFrame(r));
  const tile = document.querySelector(`.tile[data-tile-id="${tab}"]`), bar = tile.querySelector('.az-table-bar');
  const box = tile.querySelector('.table-controls'), outer = tile.clientWidth - box.clientWidth;
  tile.querySelector('.az-filter-count').textContent = '12';
  await document.fonts.load('14px "Open Sans"');
  const wrapped = [];
  for (const font of ['', '"Open Sans"']) {
    for (const b of bar.querySelectorAll('button')) b.style.fontFamily = font;
    for (let w = first; w <= 1000; w += 3) {
      box.style.width = `${w - outer}px`;
      await frame();
      if (bar.getBoundingClientRect().height > 40) wrapped.push([font || 'own', w]);
    }
  }
  return wrapped;
}"""


@pytest.mark.parametrize("tab, first", [("cell-table-C", 401), ("gene-table-G", 539)])
def test_the_bar_is_one_row_at_every_width_in_two_fonts(server, tab, first):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900})
        try:
            page.goto(_link(root, store, True, None, only=tab))
            sel = f'.tile[data-tile-id="{tab}"]'
            page.wait_for_selector(f"{sel} .dataTables_scrollBody tbody tr", timeout=60000)
            page.click(f"{sel} .tile-toggle-controls")
            page.wait_for_selector(f"{sel} .az-filter-btn", state="visible")
            assert page.evaluate(SWEEP, [tab, first]) == [], "the bar takes two rows"
        finally:
            browser.close()


def test_saved_search_text_comes_back_in_the_field_and_in_the_line(server):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        try:
            page.goto(_link(root, store, True, {"cell-table-C": "cell_01", "gene-table-G": "GENE01"}))
            for tab, text, want in (("cell-table-C", "cell_01", None), ("gene-table-G", "GENE01", 10)):
                sel = f'.tile[data-tile-id="{tab}"]'
                page.wait_for_selector(f"{sel} .dataTables_scrollBody tbody tr", timeout=60000)
                page.click(f"{sel} .tile-toggle-controls")
                g = page.evaluate(GEOM, tab)
                assert f'search "{text}"' in g["line"]["text"] and g["count"] == "3", g
                assert 0 < g["rows"] < g["total"]
                if want is not None:
                    assert g["rows"] == want
                assert page.input_value(f"{open_filter(page, tab)} .az-filter-search input") == text
                close_filter(page, tab)
        finally:
            browser.close()
