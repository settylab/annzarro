"""H3 against the real routes (M2-CONTRACT 3h item 2, review of 3h-page T1): a real server with agents on, a real grant with the view tick, a page
that opens a link from the address bar. After Cancel `get_view` holds no view of the link; after Open it holds the applied view, never the link's
own text. No mock: the page's `PUT view` goes through the server's own validation and `in_grant`, and the agent's `get_view` through the port for agents.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agent_standin import connected, takes_page  # noqa: E402
from annzarro.tests.browser.agents_parts import show_part  # noqa: E402
from annzarro.tests.browser.test_agent_stage import CONFIG, _owner, agents  # noqa: E402,F401  (fixtures and helper)
from annzarro.tests.browser.test_agents_page import DATA_DIR, _crafted_link  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

PAGE = "a" * 16


def _http(root, method, path, body=None, headers=None):
    request = urllib.request.Request(root + path, method=method, headers={"Content-Type": "application/json", **(headers or {})},
                                     data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read() or b"null")


def _agent_with_the_view_tick(root, state, folder):
    """An agent of the page ``PAGE``, allowed for the fixture dataset with the tick; ``(agent, owner headers, instance)``."""
    headers = _owner(state)
    agent = connected(root, lambda method, path, body: _http(root, method, path, body, headers), folder, "Real route agent", PAGE,
                      [os.path.join(DATA_DIR, "fixture_small.zarr")], see_view=True)
    with open(os.path.join(state["state_dir"], "instance-id")) as handle:
        instance = handle.read().strip()
    return agent, headers, instance


def _no_link_text(shown):
    text = json.dumps(shown)
    return "SYSTEM" not in text and "IMPORTANT" not in text


@pytest.mark.asks_before_links
def test_the_agents_get_view_never_holds_a_cancelled_link_and_holds_the_applied_view_after_open(agents, browser, tmp_path):
    root, state = agents
    agent, headers, instance = _agent_with_the_view_tick(root, state, tmp_path)
    key = f"annzarro-agent-owner:{instance}"
    for number in (1, 2):                      # a Cancel, then (a fresh page) an Open
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(f"if (!localStorage.getItem({json.dumps(key)})) localStorage.setItem({json.dumps(key)}, {json.dumps(headers['X-AnnZarro-Owner'])});")
        takes_page(ctx, instance, PAGE)
        page = ctx.new_page()
        page.goto(root + _crafted_link())
        page.wait_for_selector("#open-link-modal.show", timeout=60000)
        # `get_view` is limited to six calls a minute per agent: the page is given its time on a condition of its own, and the agent asks seldom
        card_gone = lambda: not page.evaluate("() => !!document.querySelector('#open-link-modal.show')")      # noqa: E731
        if number == 1:
            page.click("#open-link-cancel")
            page.wait_for_selector("#open-link-modal.show", state="hidden")
            expect_stays(card_gone, "the page settles after Cancel (its uploader has had its turn)", page=page, seconds=6.0)
            shown = agent.tool("get_view")["structuredContent"]
            assert shown["view"] is None or _no_link_text(shown), "after Cancel the agent holds no view of the link"
        else:
            page.wait_for_function("() => !document.querySelector('#open-link-open').disabled", timeout=60000)
            page.click("#open-link-open")
            page.wait_for_selector("#open-link-modal.show", state="hidden")
            shown = {"view": None}
            for _ in range(4):
                expect_stays(card_gone, "the page opens the dataset and sends what is applied", page=page, seconds=8.0)
                shown = agent.tool("get_view")["structuredContent"]
                if shown["view"] is not None:
                    break
            assert shown["view"] is not None, "after Open the page sends the applied view"
            assert _no_link_text(shown), "the applied view, not the link's own text"
            assert "cell-plot-K" in json.dumps(shown["view"]), "the plot the user opened"
        ctx.close()


def test_activity_names_a_dataset_as_the_button_does_and_shows_no_path(browser, tmp_path_factory, tmp_path):
    """AnnZarro keeps the whole path of a dataset the user gives by its short name. The sentences hold it, cut at 100 characters, and the page
    puts the name in its place: for a path that fits and for one that does not, for what the user did and for what the agent did."""
    data = tmp_path_factory.mktemp("data")
    deep = f"{'project_' * 6}/{'sample_' * 8}/y.zarr"
    for name in ("lab/x.zarr", deep):
        shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), data / name)
    assert len(str(data / deep)) > 100
    root, proc = _serve(tmp_path_factory, CONFIG, data_dir=str(data))
    try:
        home = max(tmp_path_factory.getbasetemp().glob("home*/instance-id"), key=lambda p: p.stat().st_mtime).parent
        headers, instance = _owner({"state_dir": str(home)}), (home / "instance-id").read_text().strip()
        user = lambda method, path, body: _http(root, method, path, body, headers)      # noqa: E731
        agent = connected(root, user, tmp_path, "Reader", PAGE, ["lab/x.zarr"])
        api = "/api/v1/agent"
        row = next(g for g in user("GET", f"{api}/state?page={PAGE}&load={PAGE}", None)["grants"] if g["id"] == agent.grant)
        user("POST", f"{api}/grants/{agent.grant}/scope", {"dataset": deep, "add": True, "version": row["version"]})
        for name in ("lab/x.zarr", deep):
            assert not agent.tool("describe_dataset", dataset=name).get("isError"), name
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        key = json.dumps(f"annzarro-agent-owner:{instance}")
        ctx.add_init_script(f"if (!localStorage.getItem({key})) localStorage.setItem({key}, {json.dumps(next(iter(headers.values())))});")
        takes_page(ctx, instance, PAGE)
        page = ctx.new_page()
        page.goto(root + "/")
        page.wait_for_selector("#btn-agents", timeout=60000)
        page.click("#btn-agents")
        page.wait_for_selector("#agents-panel .agents-row", state="attached", timeout=30000)
        show_part(page, "Activity")
        page.wait_for_function("() => document.querySelectorAll('.agents-activity-list li').length >= 4", timeout=30000)
        lines = page.eval_on_selector_all(".agents-activity-list li", "l => l.map(x => x.textContent)")
        names = page.eval_on_selector_all(".agents-activity-list .agents-dataset", "l => l.map(x => x.textContent)")
        ctx.close()
    finally:
        proc.terminate()
        proc.wait(10)
    text = "\n".join(lines)
    assert str(data) not in text and str(data)[:60] not in text, text
    assert names.count("lab/x.zarr") == 1 and len([n for n in names if n.startswith("project_") and n.endswith("/y.zarr")]) == 2, names
