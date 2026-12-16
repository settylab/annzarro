"""A date filter in a table keeps only the matching rows, in a real browser.

A column of ISO dates is typed `date` by DataTables; SearchBuilder's date
conditions (Before, After, Between) then asked for the DataTables DateTime
extension, which no release ships. The box threw while the filter was built,
the table fell back to the unfiltered one, and every row stayed. The date
conditions now take the date typed as text (YYYY-MM-DD), and a filter that
cannot be built says so on the table.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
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

import numpy as np
import pytest
import zarr

from annzarro.tests.zarr_compat import open_group, write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N_CELLS, N_GENES = 40, 20
CELLS = [f"c{i:02d}" for i in range(N_CELLS)]
GENES = [f"g{i:02d}" for i in range(N_GENES)]
DATES = [f"2024-{1 + i // 10:02d}-{1 + (i % 10) * 2:02d}" for i in range(N_CELLS)]   # 2024-01-01 ... 2024-04-19
CUT = "2024-02-10"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    rng = np.random.default_rng(5)
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["sampled"]})
    _encode(write_strings(obs, "_index", CELLS), "string-array")
    _encode(write_strings(obs, "sampled", DATES), "string-array")
    var = _encode(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": []})
    _encode(write_strings(var, "_index", GENES), "string-array")
    _encode(write_array(root, "X", rng.random((N_CELLS, N_GENES), dtype=np.float32)), "array")
    obsm = _encode(root.create_group("obsm"), "dict", "0.1.0")
    _encode(write_array(obsm, "X_umap", rng.random((N_CELLS, 2), dtype=np.float32)), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    data = tmp_path_factory.mktemp("data")
    store = str(data / "dates.zarr")
    _make_store(store)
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


TILE = "cell-table-D"


def _link(root, store, criteria=None):
    cfg = {"id": TILE, "title": "cells", "columns": [{"type": "obs", "key": "sampled", "column": ""}]}
    if criteria:
        cfg["searchBuilderConfig"] = {"criteria": criteria, "logic": "AND"}
    tiles = [{"type": "tile", "id": TILE, "controlsVisible": False}]
    view = {"v": 1, "constants": {"focusedCell": CELLS[0], "focusedGene": GENES[0]},
            "layout": {"v": 1, "hierarchy": tiles, "controlState": {TILE: False},
                       "panelConfigs": {TILE: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={store}#view={enc}"


TAB = f'.tile[data-tile-id="{TILE}"]'
DT = f"jQuery(document.querySelector('{TAB} table[id^=DataTables_Table]')).DataTable()"


def _wait_rows(page):
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} table[id^=DataTables_Table]');"
                           f" return t && {DT}.rows().count() === {N_CELLS}; }}", timeout=90000)


def _count(page, want, secs=30):
    t0, got = time.time(), None
    while time.time() - t0 < secs:
        got = page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).count()")
        if got == want:
            break
        time.sleep(0.2)
    return got


def test_before_a_date_keeps_only_the_earlier_rows(server):
    root, store = server
    want = sum(d < CUT for d in DATES)
    assert 0 < want < N_CELLS
    errors = []
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(_link(root, store))
            _wait_rows(page)
            page.click(f"{TAB} .dtsb-add")
            page.select_option(f"{TAB} select.dtsb-data", label="sampled")
            conditions = page.eval_on_selector(f"{TAB} select.dtsb-condition",
                                               "s => [...s.options].map(o => o.value)")
            assert "<" in conditions and "between" in conditions, conditions
            page.select_option(f"{TAB} select.dtsb-condition", value="<")
            details = f"() => {DT}.searchBuilder.getDetails()"
            for _ in range(50):
                page.wait_for_selector(f"{TAB} input.dtsb-value", state="visible")
                page.fill(f"{TAB} input.dtsb-value", CUT)
                if (page.evaluate(details).get("criteria") or [{}])[0].get("value") == [CUT]:
                    break
                time.sleep(0.2)
            got = _count(page, want)
            assert got == want, json.dumps([got, want, page.evaluate(details), errors])
            assert not [e for e in errors if "dtDateTime" in e or "DateTime" in e], errors
            if os.environ.get("AZ_SHOT_DIR"):
                page.screenshot(path=os.path.join(os.environ["AZ_SHOT_DIR"], "date-filter.png"))
        finally:
            browser.close()


def test_saved_between_filter_is_applied_on_open(server):
    root, store = server
    lo, hi = "2024-01-15", "2024-03-05"
    want = sum(lo <= d <= hi for d in DATES)
    assert 0 < want < N_CELLS
    crit = [{"condition": "between", "data": "sampled", "origData": "sampled",
             "type": "date", "value": [lo, hi]}]
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        try:
            page.goto(_link(root, store, crit))
            _wait_rows(page)
            got = _count(page, want)
            assert got == want, [got, want]
        finally:
            browser.close()


# a saved filter whose value is missing or not a list: building it throws
BAD = [
    {"condition": "<", "data": "sampled", "origData": "sampled", "type": "date", "value": None},
    {"condition": "between", "data": "sampled", "origData": "sampled", "type": "date", "value": "x"},
]


@pytest.mark.parametrize("i", range(len(BAD)))
def test_a_filter_that_cannot_be_built_says_so(server, i):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        try:
            page.goto(_link(root, store, [BAD[i]]))
            _wait_rows(page)
            note = page.query_selector(f"{TAB} .az-filter-failed")
            assert note, "no notice"
            assert "could not be applied" in note.inner_text()
        finally:
            browser.close()
