"""A link or a panel set the user opened asks whether to open it although its dataset differs, and they go on with Undo or Back instead of answering: the
question is gone with its view, and what they change then has its entry in the history, as always. So it is when they left while the dataset was still looked for.

It comes about by itself with every such question that is left unanswered, and where the folder of a dataset answers slowly. The user pastes the link, or the text
of the set, into "Open link" of the page.
"""
import base64
import json

import pytest

from annzarro.tests.browser.test_memory_guard import _serve
from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, _link, page, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_view_undo import Park, _paste_link
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

SEEN = "(id) => { const p = window.PanelManager.getPanel(id); return [(history.state || {}).azIdx || 0, p ? p.getConfig().fontSize ?? null : null]; }"
CHANGE = """([id, size]) => { window.PanelManager.getPanel(id).updateConfig({ fontSize: size }); document.dispatchEvent(new Event('change', { bubbles: true })); return window.PanelManager.getPanel(id).refreshPlot(); }"""
ASKED = ".notification-ask [data-action='open']"


def _seen(page):  # noqa: F811
    return page.evaluate(SEEN, A)


def _change(page, size):  # noqa: F811
    at = _seen(page)[0]
    page.keyboard.press("Shift")
    page.evaluate(CHANGE, [A, size])
    _wait(page, lambda: _seen(page) == [at + 1, size], f"the change to {size} has its entry", timeout=15)


def _start(page, server):  # noqa: F811
    """Two views: the text of the first plot at 11, then at 17. Returns the place of the second."""
    page.goto(_link(server, _cfgs({"fontSize": 11})))
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    wait_until_settled(page)
    _change(page, 17)
    return _seen(page)[0]


def _saved_elsewhere(page):  # noqa: F811
    """The view on screen with a text of 25, as saved on a dataset of one cell more."""
    _wait(page, lambda: page.evaluate("() => !!((window.sessionManager.captureView().store || {}).fp || {}).n_obs"), "the page knows its dataset")
    view = page.evaluate("() => window.sessionManager.captureView()")
    view["store"]["fp"]["n_obs"] += 1
    view["layout"]["panelConfigs"][A]["fontSize"] = 25
    return view


def _bring(page, server, what, view):  # noqa: F811
    """The user pastes it and opens it."""
    head = _link(server, _cfgs()).split("#view=")[0]
    if what == "link":
        _paste_link(page, f"{head}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}")
        page.click("#open-link-open")
        return
    _paste_link(page, json.dumps({"name": "pasted", "timestamp": 1, "dataset": view["store"]["path"], "view": view}))
    page.click("#open-link-open")
    page.click("#upload-card .session-load", timeout=30000)


def _goes_on(page, at, size):  # noqa: F811
    """The view at `at` stands, no question with it, and a change of the user's is kept."""
    _wait(page, lambda: _seen(page) == [at, size], "the view they went to stands", timeout=15)
    _wait(page, lambda: page.locator(ASKED).count() == 0, "the question is gone with its view", timeout=5)
    wait_until_settled(page)
    _change(page, 19)
    page.click("#view-undo")
    _wait(page, lambda: _seen(page) == [at, size], "Undo takes the change back")
    page.click("#view-redo")
    _wait(page, lambda: _seen(page) == [at + 1, 19], "and Redo brings it back")
    expect_stays(lambda: _seen(page) == [at + 1, 19], "what was left changes nothing any more", page=page, seconds=3.0, interval=0.25)


@pytest.mark.parametrize("way", ["Undo", "Back"])
@pytest.mark.parametrize("what", ["link", "panel set"])
def test_a_change_after_a_question_was_left_has_its_entry(page, server, what, way):  # noqa: F811
    at = _start(page, server)
    _bring(page, server, what, _saved_elsewhere(page))
    page.locator(ASKED).wait_for(timeout=30000)
    page.click("#view-undo") if way == "Undo" else page.evaluate("() => history.back()")
    _goes_on(page, at, 17)


def test_a_view_that_was_left_at_its_question_asks_again_after_a_reload(page, server):  # noqa: F811
    at = _start(page, server)
    _bring(page, server, "link", _saved_elsewhere(page))
    page.locator(ASKED).wait_for(timeout=30000)
    page.click("#view-undo")
    _wait(page, lambda: _seen(page) == [at, 17] and page.locator(ASKED).count() == 0, "the view before the link", timeout=15)
    wait_until_settled(page)
    page.reload()
    page.wait_for_function(DRAWN, arg=A, timeout=60000)
    _wait(page, lambda: _seen(page) == [at, 17], "it stands again")
    wait_until_settled(page)
    page.evaluate("() => history.forward()")      # the button does not know after a reload what lies ahead, in every browser
    page.locator(ASKED).wait_for(timeout=30000)
    page.click(ASKED)
    page.wait_for_function(DRAWN, arg=A, timeout=60000)
    _wait(page, lambda: _seen(page) == [at + 1, 25], "opened now that they said so")


@pytest.mark.parametrize("way", ["Undo", "Back"])
def test_a_step_onto_the_view_that_asks_is_left_by_another(page, server, way):  # noqa: F811
    """They went back, and Redo brings the link again, with its question: there too they go on instead of answering."""
    at = _start(page, server)
    _bring(page, server, "link", _saved_elsewhere(page))
    page.locator(ASKED).wait_for(timeout=30000)
    page.click("#view-undo")
    _wait(page, lambda: _seen(page) == [at, 17] and page.locator(ASKED).count() == 0, "the view before the link, and no question", timeout=15)
    wait_until_settled(page)
    page.click("#view-redo")
    page.locator(ASKED).wait_for(timeout=30000)
    page.click("#view-undo") if way == "Undo" else page.evaluate("() => history.back()")
    _goes_on(page, at, 17)


def test_a_view_kept_without_data_asks_again_when_a_step_comes_back_to_it(page, server):  # noqa: F811
    at = _start(page, server)
    _bring(page, server, "link", _saved_elsewhere(page))
    page.locator(ASKED).wait_for(timeout=30000)
    page.click(".notification-ask [data-action='none']")
    _wait(page, lambda: page.locator(ASKED).count() == 0, "answered")
    page.click("#view-undo")
    _wait(page, lambda: _seen(page) == [at, 17], "the view before the link", timeout=15)
    wait_until_settled(page)
    page.click("#view-redo")
    page.locator(ASKED).wait_for(timeout=30000)
    page.click(ASKED)
    page.wait_for_function(DRAWN, arg=A, timeout=60000)
    _wait(page, lambda: _seen(page) == [at + 1, 25], "opened now that they said so")
    wait_until_settled(page)
    page.click("#view-undo")
    _wait(page, lambda: _seen(page) == [at, 17], "back once more")
    wait_until_settled(page)
    page.click("#view-redo")
    _wait(page, lambda: _seen(page) == [at + 1, 25], "and forward")
    expect_stays(lambda: page.locator(ASKED).count() == 0, "an answered question is not asked again", page=page, seconds=3.0, interval=0.25)


GRANTED = "async () => (await import('/static/js/utils/memory-guard-ui.js')).loadGranted(100)"


@pytest.fixture(scope="module")
def asks_early(tmp_path_factory):
    """A server that asks about any view of more than 50 cells."""
    root, proc = _serve(tmp_path_factory, "ui:\n  defaults:\n    subset_threshold: 50\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("left", ["while the dataset is looked for", "at the question"])
def test_the_leave_for_a_large_load_goes_with_the_link(page, asks_early, left):  # noqa: F811
    """The link would take more memory than the page has, and they open it all the same: that yes is for this link alone, not for what is opened after it."""
    at = _start(page, asks_early)
    view = _saved_elsewhere(page)
    if left != "at the question":
        view["store"]["fp"]["n_obs"] -= 1
    page.evaluate("async () => { const { Config } = await import('/static/js/config.js'); Config.DEFAULTS.MEMORY = { heap_gb: 0.004 }; }")
    head = _link(asks_early, _cfgs()).split("#view=")[0]
    _paste_link(page, f"{head}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}")
    _wait(page, lambda: "The tab may stop responding" in page.locator("#open-link-card").text_content(), "the case: the card says that it is too much")
    if left == "at the question":
        page.click("#open-link-open")
        page.locator(ASKED).wait_for(timeout=30000)
        page.click("#view-undo")
        _wait(page, lambda: _seen(page) == [at, 17], "the view before stands", timeout=15)
    else:
        park = Park(page, lambda url: "fingerprint" in url)
        page.click("#open-link-open")
        _wait(page, lambda: park.seen, "the dataset is looked for", timeout=15)
        page.evaluate("() => history.back()")
        _wait(page, lambda: _seen(page) == [at - 1, 11], "the view before stands")
        park.release()
    expect_stays(lambda: page.evaluate(GRANTED) is False, "no leave is left over", page=page, seconds=3.0, interval=0.25)


def test_an_answer_in_the_moment_of_the_undo_opens_nothing(page, server):  # noqa: F811
    at = _start(page, server)
    _bring(page, server, "link", _saved_elsewhere(page))
    page.locator(ASKED).wait_for(timeout=30000)
    page.evaluate("(asked) => { const open = document.querySelector(asked); document.getElementById('view-undo').click(); addEventListener('popstate', () => open.click(), { once: true }); open.click(); }", ASKED)
    _goes_on(page, at, 17)


@pytest.mark.parametrize("what", ["link", "panel set"])
def test_what_was_still_looked_for_does_not_open_over_the_view_the_user_went_back_to(page, server, what):  # noqa: F811
    at = _start(page, server)
    view = _saved_elsewhere(page)
    view["store"]["fp"]["n_obs"] -= 1
    head = _link(server, _cfgs()).split("#view=")[0]
    if what == "link":
        _paste_link(page, f"{head}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}")
        opens = "#open-link-open"
    else:
        _paste_link(page, json.dumps({"name": "pasted", "timestamp": 1, "dataset": view["store"]["path"], "view": view}))
        page.click("#open-link-open")
        opens = "#upload-card .session-load"
        page.locator(opens).wait_for(timeout=30000)
    park = Park(page, lambda url: "fingerprint" in url)
    page.click(opens)
    _wait(page, lambda: park.seen, "the dataset is looked for", timeout=15)
    page.evaluate("() => history.back()")      # a dialog may still fade out over the button
    _wait(page, lambda: _seen(page) == [at - 1, 11], "the view before stands")
    park.release()
    expect_stays(lambda: _seen(page) == [at - 1, 11], "nothing opens over it", page=page, seconds=5.0, interval=0.25)
