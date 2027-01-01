"""A view that was not opened (its page ended while it was drawn, or the question about its link was canceled) keeps its place in the tab's history: what the user opens on the start screen is a step of its own.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import shutil
from urllib.parse import unquote

import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import _open, _view
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, _wait, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_link_confirm import MODAL, PLOT as LINKED, _url, _view as _view_of, servers  # noqa: F401  (servers: a fixture)
from annzarro.tests.browser.test_no_step_is_lost import AT, FONT, PLOT, UNDO, WRITTEN, _asked, _changed, _opened, _shows
from annzarro.tests.browser.test_other_cells_that_did_not_come import server  # noqa: F401  (a fixture)
from annzarro.tests.ui_helpers import wait_until_settled

CARDS = ".sessions-list .last-session"
OTHER = "fixture_small.zarr"
STORE = "() => new URL(window.location.href).searchParams.get('dataset_path')"
#: what a page leaves that ends while it draws (out of memory, a tab that is killed): its autosave, and the mark of a view under way. From there on it
#: writes nothing, not that it goes either: a page that is only reloaded takes its mark away
ENDS = """window.ended = false; const saved = window.sessionManager.saveToLocalStorage(); window.sessionManager.beginRestore('switch');
    saved.then(() => { Storage.prototype.setItem = Storage.prototype.removeItem = () => {}; history.pushState = history.replaceState = () => {}; window.ended = true; })"""


def _start_screen(page):  # noqa: F811
    _wait(page, lambda: page.evaluate("() => window.ended !== false"), "the page has saved its view and ended")
    page.reload()
    page.locator(CARDS).first.wait_for(timeout=30000)
    print("OFFERED", page.locator(CARDS).all_inner_texts())
    assert page.evaluate(FONT, C) in (None, "no plot"), "the case: nothing is opened by itself"


def _take(page, card):  # noqa: F811
    card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
    card.locator(".session-load").click()


def _one_step_more(page, at, font, before):  # noqa: F811
    """What was opened stands in an entry of its own, and one Back leads to the view the address held."""
    _shows(page, font, "what the user opened")
    _wait(page, lambda: (page.evaluate(WRITTEN, C) or {}).get("font") == font, "and in the address")
    wait_until_settled(page)
    print("ENTRY", page.evaluate(AT), "before", at, page.get_attribute(UNDO, "title"))
    assert page.evaluate(AT) == at + 1, "AT THE QUESTION: an entry of its own"
    page.evaluate("() => history.back()")
    _shows(page, before, "one Back: the view the address held")


def test_the_last_session_over_the_users_own_view(page, server):  # noqa: F811
    """The address holds 14, the last session has the change to 18 made just before the page ended."""
    _opened(page, server)
    at = page.evaluate(AT)
    _changed(page, 18, ENDS)
    _start_screen(page)
    _take(page, page.locator(CARDS).first)
    _one_step_more(page, at, 18, 14)


def test_an_earlier_session_over_a_link_of_another_dataset(page, server):  # noqa: F811
    page.goto(server[0])
    page.goto(_open(page, server, {C: {**PLOT, "fontSize": 16}}, store=OTHER))
    _shows(page, 16, "the earlier view")
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    _opened(page, server)
    at, store = page.evaluate(AT), page.evaluate(STORE)
    page.evaluate(f"() => {{ {ENDS}; }}")
    _start_screen(page)
    _take(page, page.locator(CARDS).filter(has_text=OTHER.split(".")[0]).first)
    _wait(page, lambda: _asked(page, STORE) not in (None, store), "the other dataset is in the address")
    _one_step_more(page, at, 16, 14)
    assert page.evaluate(STORE) == store, "with its dataset"


def test_a_session_of_a_dataset_of_the_same_name_in_another_folder(page, server):  # noqa: F811
    """Two copies of a dataset under one file name: the held link names the one, the user takes the earlier session of the other from its card."""
    there = f"again-{page.context.browser.browser_type.name}/{OTHER}"
    shutil.copytree(server[1] / OTHER, server[1] / there)
    page.goto(server[0])
    page.goto(_open(page, server, {C: {**PLOT, "fontSize": 16}}, store=there))
    _shows(page, 16, "the earlier view, of the copy")
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    link = _open(page, server, {C: {**PLOT, "fontSize": 14}}, store=OTHER)
    page.goto("about:blank")
    page.goto(link)
    _shows(page, 14, "the view of the link")
    wait_until_settled(page)
    at, store = page.evaluate(AT), page.evaluate(STORE)
    page.evaluate(f"(link) => {{ {ENDS}; history.replaceState(history.state, '', link); }}", link)
    _start_screen(page)
    _take(page, page.locator(CARDS).last)      # after the link and the session of its own page
    _wait(page, lambda: "again-" in (_asked(page, STORE) or ""), "the case: the other folder's dataset is in the address")
    _one_step_more(page, at, 16, 14)
    _wait(page, lambda: _asked(page, STORE) == store, "one Back: the dataset that the held link names")


def test_a_panel_set_opened_there(page, server):  # noqa: F811
    _view(page, server, {C: {**PLOT, "fontSize": 20}})
    name = f"a-set-{page.context.browser.browser_type.name}"
    assert page.evaluate("(n) => window.sessionManager.saveSession(n)", name)["status"] == "success"
    _opened(page, server)
    at = page.evaluate(AT)
    page.evaluate(f"() => {{ {ENDS}; }}")
    _start_screen(page)
    assert page.evaluate("(n) => window.sessionManager.loadSession(n)", name)["status"] == "success"
    _one_step_more(page, at, 20, 14)


def test_the_same_view_taken_from_its_card_is_no_step(page, server):  # noqa: F811
    _opened(page, server)
    at = page.evaluate(AT)
    page.evaluate(f"() => {{ {ENDS}; }}")
    _start_screen(page)
    _take(page, page.locator(CARDS).first)
    _shows(page, 14, "the view again")
    _wait(page, lambda: (page.evaluate(WRITTEN, C) or {}).get("font") == 14, "and in the address")
    wait_until_settled(page)
    assert page.evaluate(AT) == at, "AT THE QUESTION: no entry more"
    page.evaluate("() => history.back()")
    _shows(page, 12, "one Back: the view before it")


def test_a_press_on_the_start_screen_changes_nothing_of_it(page, server):  # noqa: F811
    """The user first presses somewhere on the start screen, and takes the session a while later."""
    _opened(page, server)
    at = page.evaluate(AT)
    _changed(page, 18, ENDS)
    _start_screen(page)
    page.mouse.click(5, 400)
    wait_until_settled(page)
    _take(page, page.locator(CARDS).first)
    _one_step_more(page, at, 18, 14)


@pytest.mark.asks_before_links
def test_a_link_whose_question_was_canceled(page, servers):  # noqa: F811
    """The user has worked on one view, opens a link in the same tab, cancels its question and takes the last session instead."""
    base, _ = servers["ask"]

    def link(font):
        view = json.loads(json.dumps(_view_of("a.zarr", 300)).replace(LINKED, C))
        view["layout"]["panelConfigs"][C]["fontSize"] = font
        return _url(base, view)
    page.goto(link(16))
    page.wait_for_selector(MODAL, timeout=60000)
    page.click("#open-link-open")
    _shows(page, 16, "the user's own view")
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    page.goto("about:blank")
    page.goto(link(14))
    page.wait_for_selector(MODAL, timeout=60000)
    page.click("#open-link-cancel")
    page.locator(CARDS).nth(1).wait_for(timeout=30000)
    print("OFFERED", page.locator(CARDS).all_inner_texts())
    at = page.evaluate(AT)
    _take(page, page.locator(CARDS).filter(has_not_text="Link not opened").first)
    _one_step_more(page, at, 16, 14)


def test_the_start_screen_reloaded_before_anything_is_chosen(page, server):  # noqa: F811
    _opened(page, server)
    at = page.evaluate(AT)
    _changed(page, 18, ENDS)
    _start_screen(page)
    _start_screen(page)
    _take(page, page.locator(CARDS).first)
    _one_step_more(page, at, 18, 14)


@pytest.mark.parametrize("names", ["few settings", "every setting"])
def test_a_link_by_its_full_path_taken_from_its_card_is_no_step(page, server, names):  # noqa: F811
    """The link names its dataset by the full path. The page ended before it had written its own, fuller address over the link's."""
    page.goto(server[0])
    plot = {**PLOT, "color": {**PLOT["color"], "locked": True}}      # drawn as the link names it, whatever gene is focused
    link = _open(page, server, {C: {k: v for k, v in plot.items() if names == "every setting" or k not in ("fontSize", "color")}})
    assert str(server[1]).strip("/") in unquote(link), "the case: the full path"
    page.goto("about:blank")
    page.goto(link)
    _wait(page, lambda: _asked(page, WRITTEN, C) is not None and page.url != link, "the page writes its own address")
    wait_until_settled(page)
    at, length = page.evaluate(AT), page.evaluate("() => history.length")
    page.evaluate(f"(link) => {{ {ENDS}; history.replaceState(history.state, '', link); }}", link)
    _start_screen(page)
    _take(page, page.locator(CARDS).first)
    _wait(page, lambda: _asked(page, WRITTEN, C) is not None and page.url != link, "the view is in the address again")
    wait_until_settled(page)
    assert [page.evaluate(AT), page.evaluate("() => history.length")] == [at, length], "AT THE QUESTION: no entry more"


def test_a_browser_that_refuses_the_held_view_still_does_not_draw_it_by_itself(page, server):  # noqa: F811
    """A browser bounds what a history entry carries: with very many cells named, the view does not fit."""
    _opened(page, server)
    at = page.evaluate(AT)
    _changed(page, 18, ENDS)
    page.add_init_script("""{ const own = History.prototype.replaceState;
        History.prototype.replaceState = function (state, ...rest) { if (state && state.azHeld) { window.refused = true; throw new DOMException('too large', 'DataCloneError'); } return own.call(this, state, ...rest); }; }""")
    _start_screen(page)
    print("REFUSED", page.evaluate("() => !!window.refused"))
    assert "#view=" not in page.url, "AT THE QUESTION: the address holds the view no more"
    _start_screen(page)
    _take(page, page.locator(CARDS).first)
    _shows(page, 18, "the last session")
    assert page.evaluate(AT) == at, "by name: that far the held view is not carried"
