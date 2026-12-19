"""H3 against the real routes (M2-CONTRACT 3h item 2, review of 3h-page T1): a real server with agents on, a real grant with the view tick, a page
that opens a link from the address bar. After Cancel `get_view` holds no view of the link; after Open it holds the applied view, never the link's
own text. No mock: the page's `PUT view` goes through the server's own validation and `in_grant`, and the agent's `get_view` through its own MCP route.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agent_stage import _owner, agents  # noqa: E402,F401  (fixtures and helper)
from annzarro.tests.browser.test_agents_page import DATA_DIR, _crafted_link  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.waits import expect_stays  # noqa: E402


def _http(root, method, path, body=None, headers=None):
    request = urllib.request.Request(root + path, method=method, headers={"Content-Type": "application/json", **(headers or {})},
                                     data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read() or b"null")


def _agent_with_the_view_tick(root, state):
    """A real grant: made through a pairing code, allowed for the fixture dataset with the tick; ``(agent token, owner headers, instance)``."""
    headers = _owner(state)
    code = _http(root, "POST", "/api/v1/agent/pairing", {}, headers)["code"]
    paired = _http(root, "POST", "/api/v1/agent/pair", {"code": code, "name": "Real route agent"})
    dataset = os.path.join(DATA_DIR, "fixture_small.zarr")
    seen = next(g for g in _http(root, "GET", "/api/v1/agent/state", headers=headers)["grants"] if g["id"] == paired["grant"])
    _http(root, "POST", f"/api/v1/agent/grants/{paired['grant']}/allow", {"datasets": [dataset], "see_view": True, "version": seen["version"]}, headers)
    with open(os.path.join(state["state_dir"], "instance-id")) as handle:
        instance = handle.read().strip()
    return paired["token"], headers, instance


def _get_view(root, token):
    reply = _http(root, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_view", "arguments": {}}},
                  {"Authorization": f"Bearer {token}"})
    return reply["result"]["structuredContent"]


def _no_link_text(shown):
    text = json.dumps(shown)
    return "SYSTEM" not in text and "IMPORTANT" not in text


@pytest.mark.asks_before_links
def test_the_agents_get_view_never_holds_a_cancelled_link_and_holds_the_applied_view_after_open(agents, browser):
    root, state = agents
    token, headers, instance = _agent_with_the_view_tick(root, state)
    key = f"annzarro-agent-owner:{instance}"
    for number in (1, 2):                      # a Cancel, then (a fresh page) an Open
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(f"if (!localStorage.getItem({json.dumps(key)})) localStorage.setItem({json.dumps(key)}, {json.dumps(headers['X-AnnZarro-Owner'])});")
        page = ctx.new_page()
        page.goto(root + _crafted_link())
        page.wait_for_selector("#open-link-modal.show", timeout=60000)
        # `get_view` is limited to six calls a minute per agent: the page is given its time on a condition of its own, and the agent asks seldom
        card_gone = lambda: not page.evaluate("() => !!document.querySelector('#open-link-modal.show')")      # noqa: E731
        if number == 1:
            page.click("#open-link-cancel")
            page.wait_for_selector("#open-link-modal.show", state="hidden")
            expect_stays(card_gone, "the page settles after Cancel (its uploader has had its turn)", page=page, seconds=6.0)
            shown = _get_view(root, token)
            assert shown["view"] is None or _no_link_text(shown), "after Cancel the agent holds no view of the link"
        else:
            page.wait_for_function("() => !document.querySelector('#open-link-open').disabled", timeout=60000)
            page.click("#open-link-open")
            page.wait_for_selector("#open-link-modal.show", state="hidden")
            shown = {"view": None}
            for _ in range(4):
                expect_stays(card_gone, "the page opens the dataset and sends what is applied", page=page, seconds=8.0)
                shown = _get_view(root, token)
                if shown["view"] is not None:
                    break
            assert shown["view"] is not None, "after Open the page sends the applied view"
            assert _no_link_text(shown), "the applied view, not the link's own text"
            assert "cell-plot-K" in json.dumps(shown["view"]), "the plot the user opened"
        ctx.close()
