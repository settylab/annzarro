"""Another program writes the dataset's file anew, its cells in another order, and nobody presses Refresh. Then the user opens a panel that has not read
anything yet: of every kind. It shows no value, the page says that the dataset has changed, and after its Refresh the panel is that of a page opened anew.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import json

import pytest

from annzarro.tests.browser.test_a_file_written_anew_is_noticed import SAYS
from annzarro.tests.browser.test_carry_closed_panels import _from_link
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_nested_split_links import _share_link
from annzarro.tests.browser.test_refresh_reads_the_file_again import (  # noqa: F401  (grouped, scored: fixtures)
    FIGURES, KINDS_OF_PANEL, _at_rest, _by_a_group, _cells_turned, _first_cell, _of_a_score, grouped, scored)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

OF_A_GROUP = ["the mean of a group colors a Gene Plot", "it colors a Cell Plot", "it splits the bars of a Cell Count",
              "it is a table's column", "a table is filtered by it", "a plot takes a table's filter on it"]
LIST = "gene-signature-Z"      # a panel that reads nothing of the cells
OPEN = "async (ids) => { for (const id of ids) await window.PanelManager.reopenClosedPanel(id); }"
WORDS = "() => [...document.querySelectorAll('.tile')].map((t) => t.innerText.replace(/\\s+/g, ' ').slice(-400))"


def _apart(a, b, at=""):
    """Where two documents differ, as paths. A key that is missing is not one that is null, but for a plot's zoom: the drawing writes that null."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [path for key in sorted({*a, *b}) for path in _apart(*(one.get(key, None if key == "viewport2D" else "no such key") for one in (a, b)), f"{at}/{key}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [path for i, (one, other) in enumerate(zip(a, b)) for path in _apart(one, other, f"{at}/{i}")]
    return [] if a == b else [(at, str(a)[:120], str(b)[:120])]


def _refused(page, request, kind, height=3000):  # noqa: F811
    """The panel of ``kind`` opened after the change, told so. What is opened, and the settings of the panels in the share link."""
    root, store = request.getfixturevalue("scored" if "table" in kind and kind in KINDS_OF_PANEL or "scores" in kind else "grouped")
    opened, panels = (_by_a_group if kind in OF_A_GROUP else _of_a_score)(kind)
    constants = {"constants": {"focusedCell": _first_cell(store)}}
    page.set_viewport_size({"width": page.viewport_size["width"], "height": height})      # every panel in view: one that is not computes nothing
    page.goto(_url((root, store), [LIST], {**panels, LIST: {"id": LIST, "title": "A list", "genes": []}}, **constants))
    page.wait_for_function("() => /[0-9]/.test(document.getElementById('cell-count').textContent)")
    wait_until_settled(page)
    _cells_turned(store)
    page.evaluate(OPEN, opened)
    _wait(page, lambda: page.evaluate(SAYS), "the page says that the dataset has changed")
    wait_until_settled(page)
    page.evaluate("() => { window.__read = []; document.addEventListener('datasetChanged', () => window.__read.push(1)); }")
    return opened, _settings(page)[0]


def _settings(page):  # noqa: F811
    """The settings of the panels in the page's share link, and the link. The button is pressed from inside the page: the notice may lie over it."""
    with_mouse, page.click = page.click, lambda selector: page.evaluate("(at) => document.querySelector(at).click()", selector)
    try:
        address = _share_link(page)
    finally:
        page.click = with_mouse
    page.keyboard.press("Escape")
    return _from_link(address)["layout"]["panelConfigs"], address


def _opened_anew(page, before, looks=None):  # noqa: F811
    """What a page of its own shows by this page's share link: the panels as they lie here, for a dot's size goes by the size of its tile."""
    _wait(page, lambda: page.evaluate("() => window.__read.length") and not page.evaluate(SAYS), "the Refresh has read the dataset, and its notice is gone", timeout=60)
    if not looks:                       # a plot out of sight is not final before the user has looked at it
        wait_until_settled(page)
    settings, address = _settings(page)
    assert _apart(before, settings) == [], "the link has the settings that it had before the Refresh"
    beside = page.context.browser.new_context(viewport=page.viewport_size)
    try:
        other = beside.new_page()
        other.goto(address)
        if not looks:
            return _at_rest(other)
        other.wait_for_function("() => document.querySelectorAll('.tile').length > 1 && /[0-9]/.test(document.getElementById('cell-count').textContent)")
        return looks(other)
    finally:
        beside.close()


@pytest.mark.parametrize("kind", [*KINDS_OF_PANEL, *OF_A_GROUP])
def test_a_panel_opened_after_the_change_shows_nothing_of_it_till_the_refresh(page, request, kind):  # noqa: F811
    _opened, before = _refused(page, request, kind)
    shown = json.loads(page.evaluate(FIGURES))
    print("SHOWN", kind, json.dumps(shown)[:700], page.evaluate(WORDS))
    values = [one for trace in shown if trace[1] != "rows" for part in trace[4:] if isinstance(part, list) for one in part if one is not None and one != []]
    assert not values, "no plot shows a value"
    page.click(".notification .notification-action:text('Refresh')")
    due = _opened_anew(page, before)
    try:
        _wait(page, lambda: page.evaluate(FIGURES) == due, "after its Refresh the panel is that of a page opened anew", timeout=60)
    except AssertionError:
        seen = json.loads(page.evaluate(FIGURES))
        print("AFTER", kind, len(seen), len(json.loads(due)), page.evaluate(WORDS))
        for one, other in zip(seen, json.loads(due)):
            for i, (a, b) in enumerate(zip(one, other)):
                if a != b:
                    print("APART", i, json.dumps(a)[:300], "DUE", json.dumps(b)[:300])
        raise


COMPUTED = ["a Cell Plot by scores", "it colors a Cell Plot", "a Cell Count of a gene's mean"]
ASKED = "**/data/genes*"
TILE_WORDS = "(id) => document.querySelector(`.tile[data-tile-id=\"${id}\"]`).innerText.replace(/\\s+/g, ' ')"


def _held_refresh(page):  # noqa: F811
    """A Refresh whose reading of the genes is held: the routes held, and the list to empty when no more are to be."""
    held, hold = [], [True]
    page.route(ASKED, lambda route: held.append(route) if hold else route.continue_())
    page.click("#refresh-dataset")
    _wait(page, lambda: held, "the Refresh reads the dataset")
    return held, hold


@pytest.mark.parametrize("kind", COMPUTED)
def test_what_waits_in_a_refresh_that_fails_goes_on_and_says_why(page, request, kind):  # noqa: F811
    opened, _before = _refused(page, request, kind)
    held, hold = _held_refresh(page)
    hold.clear()
    held[0].fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}')
    _wait(page, lambda: "Dataset not opened" in page.evaluate("() => document.getElementById('notification-container').innerText"), "the case: the Refresh failed")
    wait_until_settled(page)
    words = page.evaluate(TILE_WORDS, opened[0])
    print("FAILED REFRESH", kind, words[-300:])
    assert "The dataset has changed" in words, "the panel says why it shows nothing"
    page.click("#refresh-dataset")
    _wait(page, lambda: len(json.loads(page.evaluate(FIGURES))) and "The dataset has changed" not in page.evaluate(TILE_WORDS, opened[0]), "the next Refresh leads out", timeout=60)


@pytest.mark.parametrize("press", ["Retry", "the notice's Refresh", "nothing"])
@pytest.mark.parametrize("kind", COMPUTED)
def test_a_refused_panel_says_updating_while_a_refresh_reads_and_then_shows_the_file(page, request, kind, press):  # noqa: F811
    """No button of the page ends a Refresh. The panel that was refused says "Updating", its Retry asks nothing by the old mark, and it is right by itself at the end.
    A plot whose own values were refused beside its color draws twice and may end with their words alone, which name the Refresh and no Retry: the notice's
    Refresh is pressed then."""
    opened, before = _refused(page, request, kind)
    refused = []
    page.on("response", lambda response: refused.append(response.url) if response.status == 409 else None)
    held, hold = _held_refresh(page)
    _wait(page, lambda: "Updating" in page.evaluate(TILE_WORDS, opened[0]), "the panel says that it is on its way")
    retry = page.locator(f".tile[data-tile-id='{opened[0]}'] button:visible", has_text="Retry")
    if press == "Retry" and kind == "it colors a Cell Plot" and not retry.count():
        press = "the notice's Refresh"
    if press == "Retry":
        retry.first.click()
    elif press == "the notice's Refresh":
        page.click(".notification .notification-action:text('Refresh')")
    print("WAITS", kind, press, page.evaluate(TILE_WORDS, opened[0])[-300:])
    hold.clear()
    for route in held:
        route.continue_()
    due = _opened_anew(page, before)
    _wait(page, lambda: page.evaluate(FIGURES) == due, "the panel is that of a page opened anew", timeout=60)
    words = page.evaluate(TILE_WORDS, opened[0])
    print("AND THEN", kind, press, "| refused", len(refused), "|", words[-300:])
    assert "has changed" not in words and not page.evaluate(SAYS), "nothing is left of the refusal"
    assert not refused, "nothing was asked by the mark of the cells of before"
    read = []
    page.on("request", lambda request: read.append(request.url) if "/data/genes" in request.url else None)
    expect_stays(lambda: not read, "the dataset is read: no Refresh begins anew by itself, and nothing tells that it does not", page=page, seconds=2)


BELOW = """(ids) => ids.filter((id) => document.querySelector(`.tile[data-tile-id="${id}"]`).getBoundingClientRect().top >= window.innerHeight)"""


def _scrolled_through(page, ids):  # noqa: F811
    """The user looks at one panel after the other, each until the page counts it as final."""
    waiting = "async () => ((await window.annzarroHeadless.settled(window.annzarroPlots(), { timeoutMs: 500 })).waiting || []).map((one) => one.panel)"
    for one in ids:
        page.locator(f".tile[data-tile-id='{one}']").scroll_into_view_if_needed()
        _wait(page, lambda one=one: one not in page.evaluate(waiting), f"{one} is final once it is looked at", timeout=60)
    wait_until_settled(page)
    return page.evaluate(FIGURES)


@pytest.mark.parametrize("kind", ["a plot that takes a table's filter on a score", "it colors a Cell Plot", "a Cell-Gene Plot of genes by a grouping"])
def test_a_panel_below_the_window_is_that_of_the_new_file_once_scrolled_to(page, request, kind):  # noqa: F811
    """The user presses Refresh and scrolls down: nothing else is pressed."""
    opened, before = _refused(page, request, kind, height=900)
    page.evaluate("() => document.querySelector('.tile').scrollIntoView()")
    below = page.evaluate(BELOW, opened)
    assert below, "the case: a panel lies below the window"
    page.click(".notification .notification-action:text('Refresh')")
    due = _opened_anew(page, before, lambda other: _scrolled_through(other, opened))
    points = sum(len(x or []) for _, what, _, _, x, *_ in (one for one in json.loads(due) if one[1] != "rows"))
    assert points > 20, ("the case: the page opened anew has drawn its plot", points)
    print("BELOW", kind, points, page.evaluate(BELOW, opened), [page.evaluate(TILE_WORDS, one)[-160:] for one in below])
    assert page.evaluate(BELOW, opened) == below, "the case: it lies there still"
    _scrolled_through(page, opened)
    _wait(page, lambda: page.evaluate(FIGURES) == due, "it is that of a page opened anew", timeout=60)
    print("SEEN", kind, [page.evaluate(TILE_WORDS, one)[-160:] for one in below])
