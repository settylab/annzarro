"""A setting changed soon after other cells were chosen is a step of its own: one Undo takes back the setting alone, the next one the cells.
A choice whose cells did not come: the address names the cells that are on screen.

The user chooses cells and changes a text size a moment later, once every plot is right.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import re

import pytest

from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import _held, _view
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, KINDS, _wait, page  # noqa: F401  (page: a fixture, one for each engine)
from annzarro.tests.browser.test_no_step_is_lost import AT, FONT, REDO, UNDO, WRITTEN, _setting
from annzarro.tests.browser.test_other_cells_that_did_not_come import ASKS, HEAD, PLAIN, T, VALUES, _choose, _dialog, _press_cancel, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.test_nested_split_links import _share_link
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open, wait_until_settled

SET = "([id, size]) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ fontSize: size }); }"
#: presses Apply of the open dialog, or Back, in the moment in which the page tells of the refusal
AS_IT_IS_TOLD = """(press) => { window.__pressed = false; const seen = new MutationObserver(() => {
    if (window.__pressed || ![...document.querySelectorAll('.notification')].some((e) => e.textContent.includes('Cell subset not changed'))) return;
    window.__pressed = true; seen.disconnect(); if (press === 'Back') history.back(); else document.getElementById('subset-apply').click(); }); seen.observe(document.body, { childList: true, subtree: true }); }"""
QUIET = "() => !(window.sessionManager.restoreMarker() || {}).hold"


def _begin(page, server, views):  # noqa: F811
    _view(page, server, views)
    _wait(page, lambda: page.evaluate("() => /#view=/.test(location.hash) && !!(history.state || {}).azPage"), "the address follows the view")
    return page.evaluate(AT), page.evaluate(FONT, C), page.evaluate(HEAD)


@pytest.mark.parametrize("views", [{C: KINDS[C]}, {C: KINDS[C], T: PLAIN}], ids=["one plot", "plot and table"])
def test_a_setting_right_after_other_cells_is_a_step_of_its_own(page, server, views):  # noqa: F811
    at, font, head = _begin(page, server, views)
    _choose(page, 60)
    _wait(page, lambda: "60" in page.evaluate(HEAD), "the case: the cells are there")
    wait_until_settled(page)
    _wait(page, lambda: page.evaluate(QUIET), "every panel is drawn")
    few = page.evaluate(HEAD)
    expect_stays(lambda: page.evaluate(AT) == at + 1, "the case: the user looks at the plot for a second, and the choice is one step", page=page, seconds=1.0)
    print("BEFORE THE SETTING entry", page.evaluate(AT), page.get_attribute(UNDO, "title"))
    page.evaluate(SET, [C, 21])
    _wait(page, lambda: page.evaluate(AT) == at + 2, "AT THE QUESTION: the setting is a step of its own")
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(FONT, C) == font, "one Undo takes the setting back")
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(HEAD) == few, "and leaves the cells", page=page)
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(HEAD) == head, "the next Undo takes back the cells")


def test_two_choices_in_quick_order_and_a_setting(page, server):  # noqa: F811
    """The second choice comes before the first one's plots stand: each Undo leads to a view that the user had asked for."""
    at, font, head = _begin(page, server, {C: KINDS[C]})
    _choose(page, 60)
    _wait(page, lambda: "60" in page.evaluate(HEAD), "the first cells are there")
    _choose(page, 90)
    _wait(page, lambda: "90" in page.evaluate(HEAD), "the second cells are there")
    wait_until_settled(page)
    _wait(page, lambda: page.evaluate(QUIET), "every panel is drawn")
    before = page.evaluate(AT)
    page.evaluate(SET, [C, 21])
    _wait(page, lambda: page.evaluate(AT) == before + 1, "AT THE QUESTION: the setting is a step of its own")
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(FONT, C) == font and "90" in page.evaluate(HEAD), "one Undo takes the setting back alone")
    assert page.locator(REDO).is_enabled()


def test_a_click_that_changes_nothing_while_the_plots_load_is_no_step(page, server):  # noqa: F811
    """The user chooses cells, clicks on an empty place of the page while the plots still read, and the plots come."""
    at, _, head = _begin(page, server, {C: KINDS[C]})
    release, asked = _held(page, VALUES)
    _choose(page, 60)
    _wait(page, lambda: asked and "60" in page.evaluate(HEAD), "the case: the cells are there, their values are not")
    page.locator("#tile-container").click(position={"x": 3, "y": 3}, force=True)
    release()
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(AT) == at + 1, "AT THE QUESTION: the choice is one step", page=page, seconds=2.0)
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(HEAD) == head, "one Undo takes back the cells")


@pytest.mark.parametrize("how", ["refused", "canceled"])
def test_after_a_choice_that_did_not_come_the_link_opens_the_cells_on_screen(page, server, how):  # noqa: F811
    """The user looks at a plot at rest and chooses other cells, which the server refuses or the user cancels; then they copy the address, or reload.
    This moment comes about by itself when they do so before the next autosave, which comes every ten seconds and writes the address as well: here it is kept away."""
    _setting(page, autosave={"interval_ms": 3600000})
    at, font, head = _begin(page, server, {C: KINDS[C]})
    assert page.evaluate("async () => (await import('/static/js/config.js')).Config.AUTOSAVE.INTERVAL") == 3600000, "the case: no autosave comes meanwhile"
    page.evaluate(SET, [C, font + 3])
    _wait(page, lambda: page.evaluate(AT) == at + 1 and page.evaluate(WRITTEN, C)["font"] == font + 3, "the case: the user has worked in the view")
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(AT) == at + 1 and page.evaluate(QUIET), "the case: the view is at rest, no write of the address is still to come", page=page, seconds=2.0)
    if how == "refused":
        page.route(re.compile(ASKS), lambda route: route.fulfill(status=500, json={"error": "made up"}))
        _choose(page, 60)
        page.wait_for_selector(".notification:has-text('Cell subset not changed')", timeout=30000)
        page.locator(".notification").evaluate_all("all => all.forEach((one) => one.remove())")      # read by the user: it lies over the buttons
    else:
        release, asked = _held(page, ASKS)
        _choose(page, 60)
        _wait(page, lambda: asked, "the case: the cells are asked for")
        _press_cancel(page)
        release()
    wait_until_settled(page)
    assert page.evaluate(HEAD) == head, "the case: the cells of before are on screen"
    page.unroute_all(behavior="ignoreErrors")
    _wait(page, lambda: page.evaluate(WRITTEN, C)["cells"] is None, "AT THE QUESTION: the address names the cells on screen")
    copied, address = _share_link(page), page.evaluate("() => location.href")
    page.reload()
    _wait(page, lambda: page.evaluate(FONT, C) not in (None, "no plot") and page.evaluate(HEAD) == head, "a reload opens the cells that were on screen")
    for link in (copied, address):
        page.goto("about:blank")
        page.goto(link)
        _wait(page, lambda: page.evaluate(FONT, C) not in (None, "no plot") and page.evaluate(HEAD) == head, "the link opens the cells that were on screen")


@pytest.mark.parametrize("then", ["another choice", "another dataset", "Back"])
def test_a_choice_that_ends_as_something_else_begins_writes_nothing_over_it(page, server, then):  # noqa: F811
    """The user chooses cells and, before they come, chooses others, opens another dataset or presses Back: the first choice ends by that, and the entry that is on top is the later one's."""
    at, font, head = _begin(page, server, {C: KINDS[C]})
    page.evaluate(SET, [C, font + 3])
    _wait(page, lambda: page.evaluate(AT) == at + 1, "the case: a step to go back over")
    wait_until_settled(page)
    release, asked = _held(page, ASKS)
    _choose(page, 60)
    _wait(page, lambda: asked, "the case: the first cells are asked for")
    first = len(asked)
    if then == "another choice":
        _choose(page, 90)
        _wait(page, lambda: len(asked) > first, "the case: the second cells are asked for")
        expect_stays(lambda: (page.evaluate(AT), page.evaluate(WRITTEN, C)["cells"]) == (at + 3, 90), "AT THE QUESTION: the entry names the second choice while it loads", page=page, seconds=2.0)
        release()
        _wait(page, lambda: "90" in page.evaluate(HEAD), "the second cells are there")
        wait_until_settled(page)
        expect_stays(lambda: (page.evaluate(AT), page.evaluate(WRITTEN, C)["cells"]) == (at + 3, 90), "and once it is there", page=page, seconds=2.0)
    elif then == "another dataset":
        start_open_dataset(page, str(server[1] / "fixture_small.zarr"))
        release()
        wait_for_open(page, "fixture_small.zarr")
        wait_until_settled(page)
        shown = page.evaluate(HEAD)
        expect_stays(lambda: "fixture_small.zarr" in page.url and page.evaluate(HEAD) == shown, "AT THE QUESTION: the address names the dataset that is open", page=page, seconds=2.0)
        cells = page.evaluate(WRITTEN, C)["cells"]
        assert shown.strip().startswith(str(cells)) if cells else " of " not in shown, "and the cells on screen"
    else:
        page.evaluate("() => history.back()")
        release()
        _wait(page, lambda: page.evaluate(AT) == at + 1 and page.evaluate(HEAD) == head, "one Back takes the choice back")
        wait_until_settled(page)
        expect_stays(lambda: (page.evaluate(AT), page.evaluate(FONT, C), page.evaluate(WRITTEN, C)["font"], page.evaluate(WRITTEN, C)["cells"], page.evaluate(HEAD)) == (at + 1, font + 3, font + 3, None, head),
                     "AT THE QUESTION: the entry gone back to is as it was", page=page, seconds=2.0)


def test_a_choice_made_as_the_one_before_is_refused_keeps_its_own_entry(page, server):  # noqa: F811
    """The user has the dialog open again while the first cells are asked for, and presses Apply just as the page says that they could not be had."""
    at, _, _ = _begin(page, server, {C: KINDS[C]})
    held = []
    page.route(re.compile(ASKS), lambda route: held.append(route) if not held else route.continue_())
    _choose(page, 60)
    _wait(page, lambda: held, "the case: the first cells are asked for")
    _dialog(page, 90)
    page.evaluate(AS_IT_IS_TOLD, "Apply")
    held[0].fulfill(status=500, json={"error": "made up"})
    _wait(page, lambda: page.evaluate("() => window.__pressed"), "the case: Apply is pressed as the refusal is told")
    _wait(page, lambda: "90" in page.evaluate(HEAD), "the second cells are there")
    wait_until_settled(page)
    expect_stays(lambda: (page.evaluate(AT), page.evaluate(WRITTEN, C)["cells"]) == (at + 2, 90), "AT THE QUESTION: one entry each, and the second names its own cells", page=page, seconds=2.0)


@pytest.mark.parametrize("when", ["before the refusal", "as the refusal is told"])
def test_back_over_a_choice_that_is_refused_leaves_the_entry_before_as_it_was(page, server, when):  # noqa: F811
    """The user thinks better of the cells and presses Back; the server refuses them just after, or has just refused them."""
    at, font, head = _begin(page, server, {C: KINDS[C]})
    page.evaluate(SET, [C, font + 3])
    _wait(page, lambda: page.evaluate(AT) == at + 1, "the case: a step to go back over")
    wait_until_settled(page)
    held = []
    page.route(re.compile(ASKS), lambda route: held.append(route) if not held else route.continue_())
    _choose(page, 60)
    _wait(page, lambda: held and page.evaluate(AT) == at + 2, "the case: the cells are asked for, in an entry of their own")
    if when == "before the refusal":
        page.evaluate("() => history.back()")
        _wait(page, lambda: page.evaluate(AT) == at + 1, "the case: Back is pressed")
    else:
        page.evaluate(AS_IT_IS_TOLD, "Back")
    held[0].fulfill(status=500, json={"error": "made up"})
    if when != "before the refusal":
        _wait(page, lambda: page.evaluate("() => window.__pressed"), "the case: Back is pressed as the refusal is told")
    _wait(page, lambda: page.evaluate(AT) == at + 1 and page.evaluate(HEAD) == head, "one Back takes the choice back")
    wait_until_settled(page)
    expect_stays(lambda: (page.evaluate(AT), page.evaluate(FONT, C), page.evaluate(WRITTEN, C)["font"], page.evaluate(WRITTEN, C)["cells"], page.evaluate(HEAD)) == (at + 1, font + 3, font + 3, None, head),
                 "AT THE QUESTION: the entry gone back to is as it was", page=page, seconds=2.0)
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(FONT, C) == font and page.evaluate(AT) == at, "and the step before it is there")


def test_a_choice_refused_after_a_back_leaves_the_view_gone_back_to(page, server):  # noqa: F811
    """The user goes one step back, with a later step still ahead, and chooses cells which the server refuses: Undo leads to the view that Back had led to."""
    at, font, head = _begin(page, server, {C: KINDS[C]})
    for n in (1, 2):
        page.evaluate(SET, [C, font + 3 * n])
        _wait(page, lambda n=n: page.evaluate(AT) == at + n, "the case: two steps")
        wait_until_settled(page)
    page.evaluate("() => history.back()")
    _wait(page, lambda: page.evaluate(AT) == at + 1 and page.evaluate(FONT, C) == font + 3, "the case: one Back")
    wait_until_settled(page)
    page.route(re.compile(ASKS), lambda route: route.fulfill(status=500, json={"error": "made up"}))
    _choose(page, 60)
    page.wait_for_selector(".notification:has-text('Cell subset not changed')", timeout=30000)
    page.unroute_all(behavior="ignoreErrors")
    wait_until_settled(page)
    _wait(page, lambda: (page.evaluate(AT), page.evaluate(WRITTEN, C)["font"], page.evaluate(WRITTEN, C)["cells"], page.evaluate(HEAD)) == (at + 2, font + 3, None, head), "AT THE QUESTION: the address names the cells on screen")
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(AT) == at + 1, "one Undo")
    wait_until_settled(page)
    expect_stays(lambda: (page.evaluate(FONT, C), page.evaluate(WRITTEN, C)["font"], page.evaluate(HEAD)) == (font + 3, font + 3, head), "AT THE QUESTION: the view that Back had led to", page=page)
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(AT) == at and page.evaluate(FONT, C) == font, "and the step before it")
