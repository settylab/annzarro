"""Review probe, round 11, area texts (local only): a real page draws, for an agent without Values, a STORED set whose plot is filtered by a
Cell Table that is closed in the set and whose title holds a cell name. The plot's words (plot-make.js updateTableEntities: the
``table-unresolved`` / ``table-empty`` notices, table-resolver.js describeUnresolved) quote the table's title; told.py pairs only the requested
plots' ids and titles, so get_render hands the title on. Real server, real page, real MCP calls. Synthetic data (fixture_small.zarr copy).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.agent.plotspec.test_review_probe_tool10_scope_browser import _agent  # noqa: E402
from annzarro.tests.browser.test_agent_stage import CONFIG, _owner  # noqa: E402,F401
from annzarro.tests.browser.test_agents_page import DATA_DIR  # noqa: E402
from annzarro.tests.browser.test_agents_real_routes import _http  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402

CELL = "cell_0137"                                   # a cell of fixture_small.zarr (cell_0000..cell_0199)
PLOT = "cell-plot-a"
TABLE = "cell-table-near"
TITLE = f"Cells near {CELL}"


def _stored_doc():
    table = {"id": TABLE, "title": TITLE, "columns": [{"type": "obs", "key": "cell_type"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": {"logic": "AND", "criteria": [{"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main",
                                                                   "type": "string", "value": ["zz_no_such_type"]}]}}
    plot = {"id": PLOT, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None,
            "color": {"type": "obs", "key": "cell_type", "column": ""}, "title": "UMAP", "tableFilter": TABLE}
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}], "controlState": {PLOT: True},
              "panelConfigs": {PLOT: plot, TABLE: table}}
    return {"name": "stored", "view": {"v": 1, "layout": layout}}


@pytest.fixture(scope="module")
def lane(tmp_path_factory):
    from annzarro.core import dataset_panel_sets
    data = tmp_path_factory.mktemp("probe11data")
    store = data / "fixture_small.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    dataset_panel_sets.save_set(str(store), "stored", _stored_doc(), overwrite=True, default=True, state_dir=str(tmp_path_factory.mktemp("probe11state")))
    before = {name: os.environ.get(name) for name in ("ANNZARRO_ELECTRON_MODE", "HOME")}
    os.environ.update(ANNZARRO_ELECTRON_MODE="1", HOME=str(tmp_path_factory.mktemp("apphome11")))
    try:
        root, proc = _serve(tmp_path_factory, CONFIG, data_dir=str(data))
    finally:
        for name, value in before.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
    homes = sorted(tmp_path_factory.getbasetemp().glob("home*"), key=lambda p: p.stat().st_mtime)
    home = next(h for h in reversed(homes) if (h / "instance-id").exists())
    try:
        yield root, {"state_dir": str(home)}, str(store)
    finally:
        proc.terminate()
        proc.wait(10)


def test_defect_get_render_tells_the_title_of_the_closed_table_the_plot_filters_by(lane, browser, tmp_path):
    root, state, store = lane
    call, dataset, owner = _agent(root, state, store, False, tmp_path)
    spec = call("tools/call", {"name": "plot_spec", "arguments": {"dataset": dataset, "set": "stored"}})
    assert CELL not in json.dumps(spec), "control: plot_spec withholds the table's title"
    made = call("tools/call", {"name": "render", "arguments": {"dataset": dataset, "reason": "To look.", "formats": ["png"], "set": "stored"}})["result"]["structuredContent"]
    assert made.get("id") and CELL not in json.dumps(made), made
    _http(root, "POST", f"/api/v1/agent/renders/{made['id']}/consent", {}, owner)
    context = browser.new_context(viewport={"width": 1280, "height": 800}, extra_http_headers=owner)
    try:
        page = context.new_page()
        page.on("dialog", lambda d: d.dismiss())
        with page.expect_response(lambda r: r.url.endswith(f"/renders/{made['id']}/done"), timeout=150000):
            page.goto(root + "/agent/lane")
    finally:
        context.close()
    got = call("tools/call", {"name": "get_render", "arguments": {"id": made["id"]}})["result"]["structuredContent"]
    result = got["results"][0]
    words = {k: result.get(k) for k in ("state", "ok", "message", "reason", "notices", "coverage")}
    print("\nPROBE11-BROWSER " + json.dumps({"status": got.get("status"), "status_why": got.get("status_why"), **words})[:3000])
    assert "near" in json.dumps(words), f"precondition: the page's words name the table: {words}"
    assert CELL not in json.dumps(got), f"get_render tells the closed table's title: {json.dumps(words)[:1500]}"
