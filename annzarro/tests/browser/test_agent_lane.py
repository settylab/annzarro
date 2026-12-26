"""The desktop app's lane-host document (M3-CONTRACT 10.3): a page with no interface that, loaded as the top document of a hidden window,
claims a queued drawing, draws it in the stage frame and uploads it. The app adds the owner header to its requests; here the test does.

The M2 tests of the stage run once more with the lane host as the stage's parent.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import urllib.error
import urllib.parse
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.headless.recipe import read_recipe  # noqa: E402
from annzarro.server.agent import owner  # noqa: E402
from annzarro.tests.browser.test_agent_stage import (  # noqa: E402,F401  (helpers, and the tests run again below)
    CONFIG, INSTRUMENT, _owner,
    test_a_drawing_in_the_stage_frame_leaves_the_view_untouched,
    test_a_request_that_saves_never_leaves_the_frame,
    test_a_set_whose_filter_this_dataset_cannot_apply_is_drawn_on_the_default_and_says_so,
    test_a_tab_that_runs_no_animation_frames_still_draws,
    test_drawing_a_set_with_a_filter_leaves_the_kept_filter_byte_identical,
    test_the_frame_can_neither_swap_its_storage_back_nor_write_the_address,
    test_without_a_kept_filter_a_filtered_set_leaves_none_behind_and_the_frame_is_the_pages_own_origin,
)
from annzarro.tests.browser.test_agents_proposals import _wait  # noqa: E402
from annzarro.tests.browser.test_agents_real_routes import _agent_with_the_view_tick, _http  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_headless_api import _doc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402


@pytest.fixture(scope="module")
def agents(tmp_path_factory):
    """The same server as test_agent_stage.py's, as the desktop app's own (its endpoint file goes under a home of the test's)."""
    before = {name: os.environ.get(name) for name in ("ANNZARRO_ELECTRON_MODE", "HOME")}
    os.environ.update(ANNZARRO_ELECTRON_MODE="1", HOME=str(tmp_path_factory.mktemp("apphome")))
    try:
        root, proc = _serve(tmp_path_factory, CONFIG)
    finally:
        for name, value in before.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
    homes = sorted(tmp_path_factory.getbasetemp().glob("home*"), key=lambda p: p.stat().st_mtime)
    home = next(h for h in reversed(homes) if (h / "instance-id").exists())
    try:
        yield root, {"state_dir": str(home)}
    finally:
        proc.terminate()
        proc.wait(10)


@pytest.fixture
def page(browser, agents):
    root, state = agents
    owner = _owner(state)
    context = browser.new_context(viewport={"width": 1280, "height": 800}, extra_http_headers=owner)
    context.add_init_script(INSTRUMENT)
    page = context.new_page()
    page.owner, page.root, page.parent, page.requests = owner, root, "/agent/lane", []
    page.on("request", lambda r: page.requests.append((r.method, r.url, r.frame.url[:20] if r.frame else "")))
    page.on("dialog", lambda d: d.dismiss())
    try:
        yield page
    finally:
        context.close()


def test_the_lane_document_is_locked_without_the_header_and_may_not_be_framed(agents):
    root, state = agents
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(root + "/agent/lane", timeout=10)
    assert refused.value.code == 403
    with urllib.request.urlopen(urllib.request.Request(root + "/agent/lane", headers=_owner(state)), timeout=10) as reply:
        policy = reply.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in policy and "connect-src 'self'" in policy


def test_the_lane_host_claims_a_queued_drawing_draws_it_and_uploads(page, agents, tmp_path):
    root, state = agents
    agent, owner, _ = _agent_with_the_view_tick(root, state, tmp_path)

    def tool(name, args):
        return agent.tool(name, **args)["structuredContent"]

    state_now = _http(root, "GET", "/api/v1/agent/state", headers=owner)
    dataset = next(g for g in state_now["grants"] if g["status"] == "allowed")["datasets"][0]
    made = tool("render", {"dataset": dataset if isinstance(dataset, str) else dataset["path"], "set": _doc()})
    assert made.get("id"), made
    _http(root, "POST", f"/api/v1/agent/renders/{made['id']}/consent", {}, owner)
    # the lane host's own last step is the condition waited on: it says the request is done
    with page.expect_response(lambda r: r.url.endswith(f"/renders/{made['id']}/done"), timeout=150000):
        page.goto(root + "/agent/lane")
    got = tool("get_render", {"id": made["id"]})
    assert got["status"] == "done", got
    assert (got["done"], got["ok"], got["total"]) == (2, 2, 2), got
    # "embedded" is a claim about the image: the recipe is read back from each one the server holds
    for result in got["results"]:
        url = f"{root}/api/v1/agent/renders/{made['id']}/panels/{result['panel']}/png"
        with urllib.request.urlopen(urllib.request.Request(url, headers=owner), timeout=20) as reply:
            figure = tmp_path / f"{result['panel']}.png"
            figure.write_bytes(reply.read())
        recipe = read_recipe(str(figure))
        assert recipe["panel"] == result["panel"] and result["panel"] in recipe["panel_set"]["view"]["layout"]["panelConfigs"], recipe
    assert page.evaluate("() => document.body.innerText.trim()") == "", "a window nobody sees has no interface"


def test_an_agents_drawing_carries_the_set_as_the_agent_sent_it(page, agents, tmp_path):
    """Nothing the page looked up or holds goes into the recipe of an agent's drawing: no focus of its own, no row of a
    cell, so a name that exists and one that does not give the same recipe."""
    root, state = agents
    agent, owner, _ = _agent_with_the_view_tick(root, state, tmp_path)
    now = _http(root, "GET", "/api/v1/agent/state", headers=owner)
    dataset = next(g for g in now["grants"] if g["status"] == "allowed")["datasets"][0]
    dataset = dataset if isinstance(dataset, str) else dataset["path"]
    grant = [g for g in now["grants"] if g["status"] == "allowed"][-1]
    # a set that names a single cell needs Values
    _http(root, "POST", f"/api/v1/agent/grants/{grant['id']}/scope", {"dataset": dataset, "values": True, "version": grant["version"]}, owner)
    seen = []
    for sent in ({}, {"focusedCell": "cell_0011"}, {"focusedCell": "no_such_cell"}):
        doc = _doc()
        doc["view"]["constants"] = dict(sent)
        made = agent.tool("render", dataset=dataset, set=doc)["structuredContent"]
        assert made.get("id"), made
        _http(root, "POST", f"/api/v1/agent/renders/{made['id']}/consent", {}, owner)
        with page.expect_response(lambda r: r.url.endswith(f"/renders/{made['id']}/done"), timeout=150000):
            page.goto(root + "/agent/lane")
        got = agent.tool("get_render", id=made["id"])["structuredContent"]
        assert got["ok"] == got["total"], got
        first = got["results"][0]["panel"]
        url = f"{root}/api/v1/agent/renders/{made['id']}/panels/{first}/png"
        with urllib.request.urlopen(urllib.request.Request(url, headers=owner), timeout=20) as reply:
            figure = tmp_path / "drawn.png"
            figure.write_bytes(reply.read())
        constants = read_recipe(str(figure))["panel_set"]["view"].get("constants") or {}
        assert "cellRows" not in constants and "focusedGene" not in constants, (sent, constants)
        assert set(constants.items()) <= set(sent.items()), (sent, constants)
        seen.append(set(constants))
    assert seen[1] == seen[2], "a cell that exists and one that does not give the same recipe"


@pytest.fixture(scope="module")
def sampled_agents(tmp_path_factory):
    """As `agents`, with the dataset (200 cells) above the size limit, so a view that names no cells draws the default sample."""
    before = {name: os.environ.get(name) for name in ("ANNZARRO_ELECTRON_MODE", "HOME")}
    os.environ.update(ANNZARRO_ELECTRON_MODE="1", HOME=str(tmp_path_factory.mktemp("sampledhome")))
    config = CONFIG + "  defaults:\n    subset_threshold: 100\n    subset_size: 50\n"
    try:
        root, proc = _serve(tmp_path_factory, config)
    finally:
        for name, value in before.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
    home = next(h for h in tmp_path_factory.getbasetemp().glob("home*") if (h / "config.yaml").read_text() == config)
    try:
        yield root, {"state_dir": str(home)}
    finally:
        proc.terminate()
        proc.wait(10)


def test_an_agents_drawing_records_the_sample_that_was_drawn(browser, sampled_agents, tmp_path):
    """A set that names no cells, on a dataset above the limit: the figure says which cells are in it, as the page's own does."""
    root, state = sampled_agents
    agent, owner_header, _ = _agent_with_the_view_tick(root, state, tmp_path)
    now = _http(root, "GET", "/api/v1/agent/state", headers=owner_header)
    dataset = next(g for g in now["grants"] if g["status"] == "allowed")["datasets"][0]
    dataset = dataset if isinstance(dataset, str) else dataset["path"]
    context = browser.new_context(viewport={"width": 1280, "height": 800}, extra_http_headers=owner_header)
    context.add_init_script(INSTRUMENT)
    try:
        page = context.new_page()

        def drawn_with(doc):
            """The view in the figure of the agent's drawing of this set."""
            made = agent.tool("render", dataset=dataset, set=doc)["structuredContent"]
            assert made.get("id"), made
            _http(root, "POST", f"/api/v1/agent/renders/{made['id']}/consent", {}, owner_header)
            with page.expect_response(lambda r: r.url.endswith(f"/renders/{made['id']}/done"), timeout=150000):
                page.goto(root + "/agent/lane")
            got = agent.tool("get_render", id=made["id"])["structuredContent"]
            assert got["ok"] == got["total"], got
            url = f"{root}/api/v1/agent/renders/{made['id']}/panels/{got['results'][0]['panel']}/png"
            with urllib.request.urlopen(urllib.request.Request(url, headers=owner_header), timeout=20) as reply:
                (tmp_path / "drawn.png").write_bytes(reply.read())
            return read_recipe(str(tmp_path / "drawn.png"))["panel_set"]["view"]

        every = drawn_with(_doc())               # _doc sends `subset: null`: every cell, and the figure says so
        assert "subset" in every and every["subset"] is None, every
        doc = _doc()
        del doc["view"]["subset"]                # nothing asked about the cells: the sample is drawn
        view = drawn_with(doc)
        # what the page itself records for this dataset when no cells are named
        own = context.new_page()
        own.goto(f"{root}/?dataset_path={urllib.parse.quote(dataset, safe='/')}")
        read = "async () => (await import('/static/js/data-manager.js')).DataManager.getSubsetForView() ?? null"
        _wait(own, lambda: own.evaluate(read), "the page has its own sample")
        shown = own.evaluate(read)
        assert view.get("subset") == shown and shown, (view.get("subset"), shown)
    finally:
        context.close()


#: what the app's preload does to the page (desktop/electron/preload.js markRoot)
AS_THE_APP = """
(() => {
    const mark = () => document.documentElement && (document.documentElement.setAttribute('data-desktop', ''), true);
    if (!mark()) new MutationObserver((_, watch) => mark() && watch.disconnect()).observe(document, { childList: true });
})();
"""


def test_the_apps_page_keeps_no_owner_token_and_sends_no_header_of_its_own(browser, agents):
    """10.2: the app adds the header; a `#owner=` address in its window is not exchanged and nothing goes into page storage."""
    root, state = agents
    key = owner.make_unlock_key(state)[0]
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.add_init_script(AS_THE_APP)
    page = context.new_page()
    sent = []
    page.on("request", lambda r: sent.append((r.url, r.headers.get("x-annzarro-owner"))) if "/api/v1/agent/" in r.url else None)
    try:
        with page.expect_response(lambda r: r.url.partition("?")[0].endswith("/api/v1/agent/state"), timeout=60000):
            page.goto(f"{root}/#owner={key}")
        assert [url for url, header in sent if header] == [] and not [url for url, _ in sent if url.endswith("/api/v1/agent/owner")], sent
        assert page.evaluate("() => Object.keys(localStorage).concat(Object.keys(sessionStorage)).filter((k) => k.includes('agent-owner'))") == []
        assert "owner=" not in page.url
    finally:
        context.close()
