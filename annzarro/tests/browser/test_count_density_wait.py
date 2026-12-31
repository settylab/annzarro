"""A Count Plot that has all its inputs never says "Choose Y" while the server is slow (0.9.4).

The operator chose Y for a 2D density over an obsp row on a big dataset and the panel kept "Choose Y to count cells." with
no sign of work: the edit from an empty plan was held behind the estimate request, and the panel showed the plan it
had before. Once a choice is made the panel acknowledges it at once: it shows its busy state while anything is
pending, and the error when the request fails, never the old empty prompt.

Each test holds the server's reply with a route the test releases (no clock): the grid's requests go out and wait.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

from annzarro.tests.browser import loading_helpers as lh  # noqa: E402
from annzarro.tests.browser import test_cell_count_panel as cc
from annzarro.tests.core import grouping_store as gstore

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
CHOOSE_Y = "Choose Y to count cells."


def _open_without_y(page, served):
    name = str(gstore.make_data().obs.index[0])
    x = {"source": {"type": "obsp", "key": "connectivities", "column": name}}
    cc._open(page, served, {CC: cc._count(mode="density2d", x=x)})
    page.wait_for_function("(s) => { const b = document.querySelector(s + ' .ccnt-state'); return b && !b.hidden && b.dataset.state === 'empty'; }", arg=S)
    assert page.inner_text(f"{S} .ccnt-state") == CHOOSE_Y


def _hold_grid_replies(page):
    """Hold every cell_groups request until the test settles it; a later request goes through."""
    class Held(list):
        pass

    held = Held()
    open_gate = []
    page.route("**/data/cell_groups*", lambda route: route.continue_() if open_gate else held.append(route))
    held.open_gate = open_gate
    return held


def _choose_y(page):
    row = f"{S} [data-row='y']"
    page.select_option(f"{row} select.axis-type-select", "obsm")
    page.select_option(f"{row} select.axis-key-select", "X_wide")
    page.wait_for_function("() => !!window.PanelManager.getPanel('cell-count-A').getConfig().y")


def _said(page):
    return page.evaluate("""(s) => { const b = document.querySelector(s + ' .ccnt-state');
        return { prompt: !b.hidden ? b.textContent : null, panel: document.querySelector(s + ' .ccnt-panel').dataset.state }; }""", S)


def test_a_y_chosen_while_the_server_is_slow_is_acknowledged_with_the_busy_state_and_draws_when_the_reply_comes(page, served):
    _open_without_y(page, served)
    held = _hold_grid_replies(page)
    _choose_y(page)
    # a request is out and held; until it is answered the panel is busy, not asking for a Y the config has
    page.wait_for_function("(s) => document.querySelector(s + ' .ccnt-panel').dataset.state !== 'empty'", arg=S)
    assert held, "the held request is what the panel waits on"
    said = _said(page)
    assert said["prompt"] != CHOOSE_Y and said["panel"] != "empty", said
    assert said["panel"] in ("estimating", "computing", "queued", "updating"), said
    # the reply comes: the plot is drawn
    held.open_gate.append(True)
    for route in held:
        route.continue_()
    cc._drawn(page, "density2d")
    assert _said(page)["prompt"] is None


def test_a_held_reply_that_then_fails_shows_the_error_and_not_the_empty_prompt(page, served):
    _open_without_y(page, served)
    held = _hold_grid_replies(page)
    _choose_y(page)
    page.wait_for_function("(s) => document.querySelector(s + ' .ccnt-panel').dataset.state !== 'empty'", arg=S)
    assert held
    held.open_gate.append(True)
    for route in held:
        route.fulfill(status=500, content_type="application/json", body='{"detail": "the server broke"}')
    page.wait_for_function("(s) => document.querySelector(s + ' .ccnt-panel').dataset.state === 'failed'", arg=S)
    said = _said(page)
    assert said["prompt"] != CHOOSE_Y, said
    page.wait_for_selector(f"{S} .ccnt-plot > .score-notice[data-state='failed']", timeout=30000)      # the failure is stated with its way out


def test_the_first_draw_after_choosing_y_still_asks_first_when_the_estimate_says_so(page, served):
    # applying the edit at once skips the waiting, never the asking: the store's estimate gate decides whether the grid is sent
    _open_without_y(page, served)
    estimates, sent, answered = [], [], []

    # choosing the type applies its first key at once, a Y of its own; the Y chosen here is applied after the edit pause. The first
    # one's request is never answered, so that the Y chosen is the first draw
    chosen = lambda request: "cell_groups" in request.url and '"X_wide"' in (request.post_data or "")   # noqa: E731

    def handler(route):
        if not chosen(route.request):
            return None
        body = json.loads(route.request.post_data)
        if body.get("estimate_only") and not answered:
            estimates.append(route)
            return None
        sent.append(body)
        return route.continue_()
    page.route("**/data/cell_groups*", handler)
    with page.expect_request(chosen):
        _choose_y(page)
    page.wait_for_function("(s) => document.querySelector(s + ' .ccnt-panel').dataset.state === 'estimating'", arg=S)
    assert estimates and not sent, "the estimate is out and held, and nothing else has been asked"
    answered.append(True)
    for route in estimates:
        reply = route.fetch().json()
        reply["estimate"] = {**reply.get("estimate", {}), "seconds": 600, "tier": "confirm"}
        route.fulfill(status=200, body=json.dumps(reply), headers={"Content-Type": "application/json"})
    page.wait_for_function("(s) => document.querySelector(s + ' .ccnt-panel').dataset.state === 'awaiting'", arg=S)
    asked = lh.any_notice(page, S)
    assert asked and "score-compute|Compute" in asked["actions"], asked
    assert not sent, "no grid request before the user confirms"
    lh.press(page, S, "score-compute")
    cc._drawn(page, "density2d")
    assert sent, "the grid is sent once confirmed"
