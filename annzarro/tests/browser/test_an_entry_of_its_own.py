"""Close all, a session default style and the address as a page is left are the user's acts: right after an Undo, or within a second of another change,
each still has an entry of its own, and the view reached before stays in its own.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.entry_helpers import A, B, CAN, T, _begin, _font, _made, _menu, _press
from annzarro.tests.browser.test_plot_options import _close_menu, page, server  # noqa: F401  (`page` and `server` are fixtures)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

#: [the panels open, font size of A, font size of B, the session default style] in each entry of the tab, and the entry the page stands on
ENTRIES = """async ([a, b]) => { const deep = await import('/static/js/utils/deeplink.js'), views = [];
    for (const e of navigation.entries()) {
        const link = deep.parseDeepLinkLocation(new URL(e.url)), view = link && link.payload ? await deep.decodeViewPayload(link.payload) : {}, layout = view.layout || {}, c = layout.panelConfigs || {};
        views.push([deep.collectTileIds(layout.hierarchy || []).length, (c[a] || {}).fontSize ?? null, (c[b] || {}).fontSize ?? null, view.sessionStyles ? JSON.stringify(view.sessionStyles) : null]); }
    return [views, navigation.currentEntry.index]; }"""
OPEN = "() => document.querySelectorAll('.tile[data-tile-id]').length"


def _entries(page):  # noqa: F811
    return page.evaluate(ENTRIES, [A, B])


def _after(page, server, after):  # noqa: F811
    """Two changes with their entries; then an Undo, a change a moment ago, or neither. The entries, and the one the page stands on, once that has landed."""
    _begin(page, server)
    for pid, size in ((A, 14), (B, 16)):
        _made(page, lambda: _font(page, pid, size))
        _close_menu(page, pid)
    if after == "an Undo":
        _press(page, "Undo")
        page.wait_for_function(CAN, arg="view-redo", timeout=20000)
        _wait(page, lambda: _entries(page)[0][_entries(page)[1]][2] != 16, "the Undo has landed")
    elif after == "a change":
        n = page.evaluate("() => navigation.entries().length")
        page.click(f".tile[data-tile-id='{T}'] .tile-close")
        page.wait_for_function("(n) => navigation.entries().length === n + 1", arg=n, timeout=20000)      # and at once on: the next act comes within a second
    return _entries(page)


@pytest.mark.parametrize("after", ["an Undo", "a change", "neither"])
def test_close_all_has_its_entry_and_one_undo_brings_the_plots_back(page, server, after):  # noqa: F811
    before, at = _after(page, server, after)
    page.click("#btn-close-all")
    page.get_by_role("button", name="Close all", exact=True).last.click()
    want = [*before[:at + 1], [0, *before[at][1:]]]      # no panel is open; the closed ones are listed with their settings
    _wait(page, lambda: _entries(page) == [want, at + 1], "every view before is in its entry, and the empty page has its own")
    expect_stays(lambda: _entries(page) == [want, at + 1], "nothing is written over them", page=page, seconds=2.0)
    for back in (at, at - 1):
        _press(page, "Undo")
        _wait(page, lambda: _entries(page) == [want, back] and page.evaluate(OPEN) == before[back][0], "one Undo brings the plots back, one more the view before")
        wait_until_settled(page)


def _default(page):  # noqa: F811
    _menu(page, A, "apply")
    page.click(f"#session-style-set-{A}")


@pytest.mark.parametrize("after", ["an Undo", "a change", "neither"])
def test_a_default_style_has_its_entry(page, server, after):  # noqa: F811
    before, at = _after(page, server, after)
    _default(page)
    _wait(page, lambda: _entries(page)[1] == at + 1, "the style has an entry")
    views, now = _entries(page)
    assert views[:at + 1] == before[:at + 1], "every view before is in its own"
    assert len(views) == at + 2 and views[now][3] and views[now][:3] == before[at][:3]
    expect_stays(lambda: _entries(page) == [views, now], "the act has one entry, none comes later", page=page, seconds=2.0)
    page.keyboard.press("Escape")      # the open menu may lie over Undo
    page.wait_for_selector(f"details[data-panel='{A}']", state="detached")
    _press(page, "Undo")
    # a view that says nothing of a default style leaves the page's as it is (viewStyleChange), and its entry then names it: no entry more, and Redo stays
    plots = [view[:3] for view in views]
    same = lambda where: [[view[:3] for view in _entries(page)[0]], _entries(page)[1]] == [plots, where]  # noqa: E731
    _wait(page, lambda: same(at), "a step onto the view before makes no entry")
    expect_stays(lambda: same(at), "a step writes no entry later on", page=page, seconds=2.0)
    _press(page, "Redo")
    _wait(page, lambda: same(now) and _entries(page)[0][now] == views[now], "Redo is still there, and brings the entry with the style")
    wait_until_settled(page)
    _menu(page, A, "apply")
    page.click(f"#session-style-reset-{A}")
    _wait(page, lambda: _entries(page)[1] == now + 1, "and the way back to the built-in look, right after that step, has its own")
    assert [_entries(page)[0][now], _entries(page)[0][now + 1]] == [views[now], [views[now][0], 12, views[now][2], None]], "a plot whose style was made the default goes back to the built-in one with it"


def test_a_change_after_an_undo_has_one_entry_as_the_page_is_asked_for_its_address(page, server):  # noqa: F811
    """What the desktop app asks before it copies a link or closes the window."""
    before, at = _after(page, server, "an Undo")
    _menu(page, A, "text")
    page.fill(f"#font-size-{A}", "19")
    page.evaluate("""async ([id, a]) => { const field = document.getElementById(id); field.dispatchEvent(new Event('input', { bubbles: true })); field.dispatchEvent(new Event('change', { bubbles: true }));
        if (window.PanelManager.getPanel(a).getConfig().fontSize !== 19) throw new Error('not set');
        await window.annzarro.viewUrl(); }""", [f"font-size-{A}", A])
    _wait(page, lambda: _entries(page)[1] == at + 1, "the change has an entry")
    views, now = _entries(page)
    assert views[:at + 1] == before[:at + 1] and len(views) == at + 2 and views[now][1] == 19
    expect_stays(lambda: _entries(page) == [views, now], "the change has one entry, none comes later", page=page, seconds=2.0)


#: the view on screen with another size of A and a default style of its own, as a panel set or as a link
WITH_STYLE = """async ([a, how]) => { const built = (await window.sessionManager.buildPanelSet('with a style')).sessionData, view = built.view;
    view.layout.panelConfigs[a].fontSize = 20; view.sessionStyles = { 'cell-plot': { fontSize: 18 } };
    if (how === 'a panel set') { await window.sessionManager.loadSessionDocument(built); return null; }
    const deep = await import('/static/js/utils/deeplink.js');
    return deep.buildDeepLinkUrl(location.href.split('#')[0].split('?')[0], new URL(location.href).searchParams.get('dataset_path'), await deep.encodeViewPayload(view)); }"""


@pytest.mark.parametrize("how", ["a panel set", "a link"])
def test_what_is_opened_with_a_style_of_its_own_has_one_entry(page, server, how):  # noqa: F811
    """The style comes with the view and is no act beside it. Holds what is right already."""
    before, at = _after(page, server, "neither")
    link = page.evaluate(WITH_STYLE, [A, how])
    if link:
        page.click("#btn-open-link")
        page.fill("#open-link-field", link)
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)
        page.click("#open-link-open")
    _wait(page, lambda: _entries(page)[1] == at + 1 and _entries(page)[0][-1][1] == 20 and _entries(page)[0][-1][3], "it is open, with its style")
    wait_until_settled(page)
    views, now = _entries(page)
    assert views[:at + 1] == before[:at + 1] and len(views) == at + 2
    expect_stays(lambda: _entries(page) == [views, now], "the act has one entry, none comes later", page=page, seconds=2.0)
