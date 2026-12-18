"""Review probe, round 10, area scope (local only): the images the page draws for an agent carry their recipe (main.js _figureRecipe ->
utils/plot-export.js embedRecipe, a PNG tEXt chunk / SVG <metadata>), and ``read_resource`` hands those bytes to the agent. For a STORED set
drawn without Values (ruling J4b-r2) the recipe must not hold the set's cell names: the raw tile id (``recipe.panel``, the layout's ids) or
the subset typed on ``_index``. Real server, real page (the desktop lane host draws), real MCP calls. Synthetic data only (a copy of the
fixture store, a set stored in it by the test).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.headless.recipe import png_text, svg_recipe_text  # noqa: E402
from annzarro.tests.browser.test_agent_stage import CONFIG, _owner  # noqa: E402
from annzarro.tests.browser.test_agents_page import DATA_DIR  # noqa: E402
from annzarro.tests.browser.test_agents_real_routes import _http  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402

CELL = "cell_0137"                                   # a cell of fixture_small.zarr (cell_0000..cell_0199)
PID = f"cell-plot-at_{CELL}"
NEAR = [CELL] + [f"cell_{i:04d}" for i in range(140, 180)]


def _stored_doc():
    cfg = {"id": PID, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None,
           "color": {"type": "obs", "key": "cell_type", "column": ""}, "title": f"Around {CELL}"}
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}], "controlState": {PID: True}, "panelConfigs": {PID: cfg}}
    return {"name": "stored", "view": {"v": 1, "subset": {"where": [{"col": "_index", "op": "in", "values": NEAR}]}, "layout": layout}}


@pytest.fixture(scope="module")
def lane(tmp_path_factory):
    """A server with agents on over a data directory of its own: a copy of the fixture store whose default set is ``_stored_doc``."""
    from annzarro.core import dataset_panel_sets
    data = tmp_path_factory.mktemp("probe10data")
    store = data / "fixture_small.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    dataset_panel_sets.save_set(str(store), "stored", _stored_doc(), overwrite=True, default=True, state_dir=str(tmp_path_factory.mktemp("probe10state")))
    before = {name: os.environ.get(name) for name in ("ANNZARRO_ELECTRON_MODE", "HOME")}
    os.environ.update(ANNZARRO_ELECTRON_MODE="1", HOME=str(tmp_path_factory.mktemp("apphome10")))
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


def _agent(root, state, store, values):
    headers = _owner(state)
    code = _http(root, "POST", "/api/v1/agent/pairing", {}, headers)["code"]
    paired = _http(root, "POST", "/api/v1/agent/pair", {"code": code, "name": f"Probe agent {values}"})
    _http(root, "POST", f"/api/v1/agent/grants/{paired['grant']}/allow", {"datasets": [store], "see_view": False}, headers)
    grant = next(g for g in _http(root, "GET", "/api/v1/agent/state", headers=headers)["grants"] if g["id"] == paired["grant"])
    dataset = grant["datasets"][0] if isinstance(grant["datasets"][0], str) else grant["datasets"][0]["path"]
    if values:
        _http(root, "POST", f"/api/v1/agent/grants/{paired['grant']}/scope", {"dataset": dataset, "values": True}, headers)
    token = paired["token"]

    def call(method, params):
        return _http(root, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, {"Authorization": f"Bearer {token}"})
    return call, dataset, headers


def _draw_and_read(browser, root, state, store, *, values, set_value, formats):
    """Ask for a drawing as the agent, let the lane host draw it, and read every image back as the agent does: ``(get_render, [bytes])``."""
    call, dataset, owner = _agent(root, state, store, values)
    args = {"dataset": dataset, "reason": "To look.", "formats": formats, **({"set": set_value} if set_value is not None else {})}
    made = call("tools/call", {"name": "render", "arguments": args})["result"]["structuredContent"]
    assert made.get("id"), made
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
    assert got["status"] == "done" and got["ok"] == 1, got
    images = []
    for result in got["results"]:
        for image in result["images"]:
            read = call("resources/read", {"uri": image["uri"]})
            assert "result" in read, read
            images.append((image["format"], base64.b64decode(read["result"]["contents"][0]["blob"])))
    return made, got, images


def _recipe(fmt, data):
    text = png_text(data) if fmt == "png" else svg_recipe_text(data.decode("utf-8"))
    return json.loads(text) if text else None


@pytest.mark.parametrize("set_value", [None, "stored"], ids=["default", "by_name"])
def test_defect_the_image_an_agent_reads_holds_no_cell_name_of_a_stored_set(lane, browser, set_value):
    root, state, store = lane
    made, got, images = _draw_and_read(browser, root, state, store, values=False, set_value=set_value, formats=["png"])
    assert CELL not in json.dumps(made) and CELL not in json.dumps(got), "control: the replies themselves are redacted"
    assert images, "control: an image was read"
    assert all(_recipe(f, d) is None for f, d in images), "an image of a stored set without Values carries no recipe"
    for fmt, data in images:
        recipe = _recipe(fmt, data)
        where = [k for k in ("panel", "panel_set") if CELL in json.dumps(recipe.get(k))]
        assert CELL.encode() not in data, (f"read_resource ({fmt}) returns an image whose embedded recipe holds the cell name in {where}: "
                                           f"panel={recipe.get('panel')!r}, subset={json.dumps((recipe['panel_set']['view'] or {}).get('subset'))[:200]}")


def test_control_with_values_the_image_keeps_its_whole_recipe(lane, browser):
    root, state, store = lane
    _, got, images = _draw_and_read(browser, root, state, store, values=True, set_value="stored", formats=["png", "svg"])
    assert sorted(f for f, _ in images) == ["png", "svg"], got
    for fmt, data in images:
        recipe = _recipe(fmt, data)
        assert recipe["panel"] == PID and PID in recipe["panel_set"]["view"]["layout"]["panelConfigs"], (fmt, recipe.get("panel"))
