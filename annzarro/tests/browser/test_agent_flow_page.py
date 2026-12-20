"""The agent interface as a user meets it, as one L1 test against a real server: a locked page, unlock with the key the CLI prints, an agent
pairs, the user Allows it, the agent reads the dataset and asks for a drawing, the page draws it, the user Locks.

It stands in L1 for the page tests of unlock, of Allow without a dataset and of Lock that run against the mocked routes (they stay in the full
suite), and it is the only L1 test in which a drawing goes the whole way: the agent's set, the real dataset, the page's plots, the PNG the
agent is given.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.headless.recipe import read_recipe  # noqa: E402
from annzarro.server.agent import owner as owner_proof  # noqa: E402
from annzarro.tests.browser.test_agent_stage import agents  # noqa: E402,F401  (fixture: a server with agents on)
from annzarro.tests.browser.test_agents_page import DATA_DIR, REPO  # noqa: E402
from annzarro.tests.browser.test_agents_real_routes import _http  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_headless_api import _doc  # noqa: E402

DATASET = os.path.join(DATA_DIR, "fixture_small.zarr")


def _unlock_key(state):
    """The key as the user gets it: from ``annzarro agent unlock``, which proves it is the server's own user."""
    out = subprocess.run([sys.executable, "-m", "annzarro.cli", "agent", "unlock", "--state-dir", state["state_dir"]], cwd=REPO,
                         env=dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", "")),
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return re.search(r"\b([0-9a-f]{32})\b", out.stdout).group(1)


def _path(request):
    """A decision names the page in its query."""
    return request.url.partition("?")[0]


def _state_status(root, token):
    try:
        with urllib.request.urlopen(urllib.request.Request(root + "/api/v1/agent/state", headers={"X-AnnZarro-Owner": token}), timeout=20) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code


def _wait_state(page, name):
    page.wait_for_function("(n) => document.querySelector('#btn-agents').dataset.state === n", arg=name, timeout=15000)


def _open_panel(page):
    """Open the Agents panel, unless it is open already: the button toggles it."""
    if page.query_selector("#agents-panel:not([hidden])") is None:
        page.click("#btn-agents")
    page.wait_for_selector("#agents-panel:not([hidden])")
    # the ways from before the request code are folded: the tests of this file use them
    page.evaluate("() => { document.querySelector('#agents-panel .agents-older').open = true; }")


def test_unlock_allow_read_draw_and_lock(agents, browser, tmp_path):
    root, state = agents
    with open(os.path.join(state["state_dir"], "instance-id")) as handle:
        storage_key = f"annzarro-agent-owner:{handle.read().strip()}"
    stored = f"localStorage.getItem({json.dumps(storage_key)})"
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    second_context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    sent = []
    page.on("request", lambda r: sent.append(r) if "/api/v1/agent/" in r.url else None)
    try:
        # -- locked: a lock and nothing else; wrong keys do not count; the CLI's key unlocks; the token is page storage and a header
        page.goto(root + "/")
        page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
        assert page.get_attribute("#btn-agents", "data-state") == "locked"
        assert "locked" in page.get_attribute("#btn-agents", "aria-label").lower()
        assert page.query_selector("#agents-panel:not([hidden])") is None
        page.click("#btn-agents")
        page.wait_for_selector(".agents-dialog.show")
        text = page.inner_text(".agents-dialog")
        assert "Agents are locked on this page." in text and "annzarro agent unlock" in text
        for n in range(12):
            page.fill("#agents-unlock-key", f"{n:032x}")
            with page.expect_response(lambda r: r.url.endswith("/api/v1/agent/owner")) as answered:
                page.click(".agents-dialog .btn-primary")
            assert (answered.value.status, answered.value.json()) == (403, {"error": "invalid_key"}), f"wrong key {n + 1}"
        page.wait_for_function("() => document.querySelector('.agents-dialog [role=alert]').textContent.includes('did not work')")
        assert "Too many" not in page.inner_text(".agents-dialog")
        assert page.evaluate(stored) is None and page.get_attribute("#btn-agents", "data-state") == "locked"
        page.fill("#agents-unlock-key", f"  {_unlock_key(state)}\n")
        page.click(".agents-dialog .btn-primary")
        _wait_state(page, "idle")
        page.wait_for_selector(".agents-dialog", state="hidden")
        owner = page.evaluate(stored)
        assert owner and len([r for r in sent if r.method == "POST" and r.url.endswith("/owner")]) == 13
        assert page.evaluate("document.cookie") == "" and context.cookies() == [], "the owner token is never a cookie"
        proof = {"X-AnnZarro-Owner": owner}
        unlocked_from = len(sent)                    # what a locked page asks carries no proof: it has none

        # -- an agent pairs; with no dataset open the user cannot Allow it
        code = _http(root, "POST", "/api/v1/agent/pairing", {}, proof)["code"]
        paired = _http(root, "POST", "/api/v1/agent/pair", {"code": code, "name": "Flow agent"})
        token, grant_id = paired["token"], paired["grant"]

        def tool(name, **arguments):
            reply = _http(root, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
                          {"Authorization": f"Bearer {token}"})
            return reply["result"]["structuredContent"]

        _open_panel(page)
        page.click("button:has-text('Review…')")
        page.wait_for_selector(".agents-dialog.show")
        assert page.is_disabled(".agents-dialog .btn-primary:has-text('Allow')")
        assert "Open a dataset first" in page.inner_text(".agents-dialog")
        assert [r for r in sent if _path(r).endswith("/allow")] == []

        # -- with the dataset open: Allow, with the view; the page then sends its view
        page.goto(root + "/?dataset_path=" + DATASET)
        page.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
        page.wait_for_selector("#btn-agents:not([hidden])")
        _open_panel(page)
        page.click("button:has-text('Review…')")
        page.wait_for_selector(".agents-dialog.show")
        dialog = page.inner_text(".agents-dialog")
        assert "Let this agent see my current view" in dialog and "never the values" in dialog
        assert page.is_checked("#agents-allow-view") is False
        page.check("#agents-allow-view")
        with page.expect_response(lambda r: r.url.endswith("/api/v1/agent/view") and r.request.method == "PUT", timeout=60000):
            page.click(".agents-dialog .btn-primary")
        page.wait_for_selector(".agents-row[data-status=allowed]")
        posted = [r for r in sent if _path(r).endswith(f"grants/{grant_id}/allow")]
        assert len(posted) == 1 and posted[0].post_data_json["see_view"] is True and len(posted[0].post_data_json["datasets"]) == 1

        # -- the agent reads: who it is, the dataset, the checker, the view
        me = tool("whoami")
        assert me["status"] == "allowed" and len(me["datasets"]) == 1
        name = me["datasets"][0]
        described = tool("describe_dataset", dataset=name)
        assert described["n_obs"] > 0 and described["n_vars"] > 0 and "cell_type" in json.dumps(described["obs"])
        assert "findings" in tool("check_panel_set", dataset=name, set=_doc())
        assert tool("get_view")["dataset"] == name

        # -- the agent asks for a drawing; the user says Draw; the page draws it from the real data; the agent gets the images
        made = tool("render", dataset=name, set=_doc())
        assert made.get("id"), made
        if page.query_selector("#agents-panel:not([hidden])") is not None:
            page.click("#agents-panel .btn-close")
        _open_panel(page)                                           # opening the panel asks at once
        page.wait_for_selector(f".agents-card[data-render='{made['id']}']", timeout=30000)
        with page.expect_response(lambda r: r.url.endswith(f"/renders/{made['id']}/done"), timeout=150000):
            page.click(f".agents-card[data-render='{made['id']}'] button:has-text('Draw')")
        got = tool("get_render", id=made["id"])
        assert got["status"] == "done" and (got["done"], got["ok"], got["total"]) == (2, 2, 2), got
        for result in got["results"]:
            url = f"{root}/api/v1/agent/renders/{made['id']}/panels/{result['panel']}/png"
            with urllib.request.urlopen(urllib.request.Request(url, headers=proof), timeout=20) as reply:
                figure = tmp_path / f"{result['panel']}.png"
                figure.write_bytes(reply.read())
            assert figure.stat().st_size > 5000, "a plot, not a blank"
            assert result["recipe"] == "embedded", result            # a claim about the image, so read the recipe back from it
            recipe = read_recipe(str(figure))
            assert recipe["panel"] == result["panel"] and result["panel"] in recipe["panel_set"]["view"]["layout"]["panelConfigs"], recipe

        # -- the header is the only proof the page ever sends
        before_lock = [r for r in sent[unlocked_from:] if not r.url.endswith(("/agent/hello", "/agent/owner"))]
        assert any(r.method == "GET" and "/agent/state" in r.url for r in before_lock)
        assert [(r.method, r.url) for r in before_lock if r.headers.get("x-annzarro-owner") != owner] == []
        assert all("authorization" not in r.headers for r in sent)
        assert [c for c in context.cookies() if "owner" in c["name"].lower() or "agent" in c["name"].lower()] == []

        # -- a second browser, unlocked with a token of its own (the unlock dialog is walked above); Lock in the first ends both
        other = owner_proof.issue_token(state)
        second_context.add_init_script(f"localStorage.setItem({json.dumps(storage_key)}, {json.dumps(other)});")
        second = second_context.new_page()
        second.goto(root + "/")
        second.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
        assert other != owner and second.evaluate(stored) == other
        assert _state_status(root, owner) == 200 and _state_status(root, other) == 200
        _open_panel(second)
        _open_panel(page)
        page.click(".agents-panel-head button:has-text('Lock')")
        _wait_state(page, "locked")
        deleted = [r for r in sent if r.method == "DELETE" and r.url.endswith("/owner")]
        assert len(deleted) == 1 and deleted[0].headers["x-annzarro-owner"] == owner
        assert _state_status(root, owner) == 403 and _state_status(root, other) == 403, "the server ended every page's token"
        assert page.evaluate(stored) is None
        # its panel is open: it asks again by itself, is answered `locked`, and closes the panel (no click here: a click would close it)
        second.wait_for_function("() => document.querySelector('#btn-agents').dataset.state === 'locked'", timeout=40000)
        second.wait_for_selector("#agents-panel", state="hidden")
        assert second.evaluate(stored) is None
    finally:
        second_context.close()
        context.close()
