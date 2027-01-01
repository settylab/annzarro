"""Undo, Redo, Back, Forward and a reload lose nothing that the user did, and each press of them does something the user sees.

Each row says how the user comes there. Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import re
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import WAITS, _canceled, _held, _press, _view
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, KINDS, _wait, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_other_cells_that_did_not_come import ASKS, HEAD, VALUES, _choose, _press_cancel, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.test_link_confirm import CARD, MODAL, PLOT as LINKED, Session, _url, _view as _view_of, servers  # noqa: F401  (servers: a fixture)
from annzarro.tests.browser.test_plot_options import _change, _menu
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

PLOT = {**KINDS[C], "fontSize": 12}
AT = "() => (history.state && history.state.azIdx) || 0"
FONT = "(id) => { const one = window.PanelManager.getPanel(id); return one ? one.getConfig().fontSize ?? null : 'no plot'; }"
#: the entry on screen as a reload would open it: its font size, its focused gene and the number of its cells
WRITTEN = """async (id) => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
    if (!link || !link.payload) return null;
    const view = await deep.decodeViewPayload(link.payload);
    return { font: (view.layout.panelConfigs[id] || {}).fontSize ?? null, gene: (view.constants || {}).focusedGene || null, cells: view.subset ? view.subset.n : null }; }"""
UNDO, REDO = "#view-undo", "#view-redo"
#: the user takes a while: the same box used again at once is one gesture and one entry
LATER = "() => { const now = Date.now; Date.now = () => now.call(Date) + 5000; }"
CHANGE = """(id, value) => { const box = document.getElementById('font-size-' + id); box.value = value;
        box.dispatchEvent(new Event('input', { bubbles: true })); box.dispatchEvent(new Event('change', { bubbles: true })); }"""
MARK = "() => (JSON.parse(localStorage.getItem('annzarro_autosave:' + sessionStorage.getItem('annzarro_window')) || '{}')).beyond || null"


def _size(page, value, settle=True):  # noqa: F811
    """The plot's font size by its own menu; `settle`: until the address has it, as an entry of its own."""
    page.evaluate(LATER)
    at = page.evaluate(AT)
    _menu(page, C, "text")
    _change(page, f"#font-size-{C}", value)
    if settle:
        _wait(page, lambda: page.evaluate(AT) == at + 1 and page.evaluate(WRITTEN, C)["font"] == value, f"{value}: an entry of its own")


def _wait_still(page, condition, what, timeout=30.0):  # noqa: F811
    """As _wait, for a page that may be loaded anew meanwhile."""
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, what
        _asked(page, "() => new Promise((done) => requestAnimationFrame(done))")


def _wait_for(page, what):  # noqa: F811
    said = []
    _wait_still(page, lambda: said.append(_asked(page, what)) or said[-1] is not None, "the page answers")
    return said[-1]


def _asked(page, what, arg=None):  # noqa: F811
    """What the page answers; None while it is being loaded anew."""
    try:
        return page.evaluate(what, arg)
    except playwright.Error:
        return None


def _shows(page, value, what):  # noqa: F811
    _wait_still(page, lambda: _asked(page, FONT, C) == value or print(what, "| ON SCREEN", _asked(page, FONT, C), "ADDRESS", _asked(page, WRITTEN, C), "ENTRY", _asked(page, AT)), what)
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(FONT, C) == value, f"{what}: it stays so, whatever arrives late", page=page)


def _stepped_back(page, at):  # noqa: F811
    """One press on Undo, until its view stands in the entry `at`."""
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(AT) == at, "one press, one entry back")
    wait_until_settled(page)


def _opened(page, server, plot=PLOT):  # noqa: F811
    """A plot drawn, and an entry after the first view: 14."""
    _view(page, server, {C: plot})
    _wait(page, lambda: page.evaluate(WRITTEN, C) is not None, "the address holds the view")
    _size(page, 14)


@pytest.mark.parametrize("by", ["Back", "Undo"])
def test_a_change_taken_back_at_once_can_be_had_again(page, server, by):  # noqa: F811
    """The step comes within the moment in which the address has not taken the change yet."""
    _opened(page, server)
    page.evaluate(LATER)
    _menu(page, C, "text")
    page.evaluate("""([id, by]) => { const box = document.getElementById('font-size-' + id); box.value = '18';
        box.dispatchEvent(new Event('input', { bubbles: true })); box.dispatchEvent(new Event('change', { bubbles: true }));
        if (by === 'Back') history.back(); else document.getElementById('view-undo').click(); }""", [C, by])
    _shows(page, 14, f"{by}: the view before the change")
    _wait(page, lambda: page.locator(REDO).is_enabled(), "AT THE QUESTION: Redo is offered")
    page.click(REDO)
    _shows(page, 18, "Redo: the change")
    page.click(UNDO)
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click(UNDO)
    _shows(page, 12, "two Undos: the first view")


def _changed(page, value, then="null"):  # noqa: F811
    """The change, and `then` in the same task: the address cannot have taken it yet."""
    page.evaluate(LATER)
    _menu(page, C, "text")
    page.evaluate(f"([id, value]) => {{ ({CHANGE})(id, value); {then}; }}", [C, str(value)])


def _setting(page, **ui):  # noqa: F811
    """The server's settings for the page, some of them other ones."""
    def answer(route):
        reply = route.fetch()
        config = reply.json()
        for name, values in ui.items():
            config.setdefault("ui", {}).setdefault(name, {}).update(values)
        route.fulfill(response=reply, json=config)
    page.route("**/api/v1/config", answer)


def _again(page):  # noqa: F811
    page.reload()
    _wait(page, lambda: page.evaluate("() => !!(window.PanelManager && window.PanelManager.getPanel)"), "the page is there again")


def _there(page):  # noqa: F811
    """The page shows its view again; or its start screen, where a view that did not finish loading is offered, and the user presses the first one offered."""
    first = "() => { const offer = document.querySelector('.sessions-list .last-session'); return (offer && offer.checkVisibility() && offer.innerText) || null; }"      # seen: the list is in the page while a view opens, too
    try:
        _wait_still(page, lambda: _asked(page, FONT, C) not in (None, "no plot") or _asked(page, first), "the page shows the view, or offers one", timeout=60)
    finally:
        print("THE PAGE", _asked(page, "(id) => [!!(window.PanelManager && window.PanelManager.getPanel && window.PanelManager.getPanel(id)), document.body.innerText.replace(/\\s+/g, ' ').slice(0, 700)]", C))
    if _asked(page, FONT, C) in (None, "no plot"):
        print("OFFERED FIRST", page.evaluate(first), "| KEPT", page.evaluate("(id) => window.sessionManager.lastSessions().map(({ session }) => (((session.view || {}).layout || {}).panelConfigs || {})[id]?.fontSize)", C))
        offer = page.locator(".sessions-list .last-session").first
        offer.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
        offer.locator(".session-load").click()


@pytest.mark.parametrize("reloads, saves", [(1, True), (2, True), (1, False)], ids=["one reload", "two reloads", "autosave turned off"])
def test_a_change_just_before_a_reload_is_kept(page, server, reloads, saves):  # noqa: F811
    """The user changes the plot and reloads the page at once; or once more, before the view stands; or on a site whose settings turn the autosave off."""
    if not saves:
        _setting(page, autosave={"enabled": False})
    _opened(page, server)
    _changed(page, 18)
    if reloads == 2:
        release, asked = _held(page, r"/data/(obsm|layer|obs\?)")
        page.reload(wait_until="commit")
        _wait(page, lambda: asked, "the case: the view opens")
        page.unroute_all(behavior="ignoreErrors")
    _again(page)
    _there(page)
    _shows(page, 18, "AT THE QUESTION: the change is on the page")
    _wait(page, lambda: (page.evaluate(WRITTEN, C) or {}).get("font") == 18, "and in its address")
    assert page.evaluate(MARK) is None, "the address has it: the autosave goes beyond nothing"
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click(UNDO)
    _shows(page, 14, "Undo: the view before it")
    _again(page)
    _shows(page, 14, "a reload there does not bring the change back")


def test_an_axis_turned_by_hand_just_before_a_reload_stays_turned(page, server):  # noqa: F811
    """The user ticks Flip y with the mouse and reloads the page at once. A press on Undo turns the axis back."""
    turned = "(id) => { const one = window.PanelManager.getPanel(id); return one ? !!one.getConfig().flipY : 'no plot'; }"
    _opened(page, server)
    page.evaluate(LATER)
    _menu(page, C, "axes")
    page.check(f"#flip-y-{C}")
    _again(page)
    _there(page)
    _wait_still(page, lambda: _asked(page, turned, C) != "no plot", "the plot is there")
    wait_until_settled(page)
    assert page.evaluate(turned, C) is True, "AT THE QUESTION: the axis is still turned"
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click(UNDO)
    _wait_still(page, lambda: _asked(page, turned, C) is False, "Undo: the axis as it was")
    _shows(page, 14, "and the view before it")


def test_each_tab_keeps_its_own_change_and_a_link_opened_anew_shows_the_link(page, server):  # noqa: F811
    """The same address in two tabs, another change in each, both reloaded at once; then the address is opened in a third."""
    _opened(page, server)
    link = page.url
    other = page.context.new_page()
    other.goto(link)
    _shows(other, 14, "the other tab: the link's view")
    _changed(page, 18)
    _changed(other, 20)
    third = page.context.new_page()
    third.goto(link)
    _shows(third, 14, "AT THE QUESTION: the link, opened anew")
    page.reload(), other.reload()
    for one, value in ((page, 18), (other, 20)):
        _wait(one, lambda: one.evaluate("() => !!(window.PanelManager && window.PanelManager.getPanel)"), "the page is there again")
        _shows(one, value, "AT THE QUESTION: its own change")


def test_the_mark_of_a_change_goes_when_the_address_has_it(page, server):  # noqa: F811
    """The autosave is written between the change and the address. Later the user steps back and reloads, and the page goes without another autosave."""
    _opened(page, server)
    _changed(page, 18, "window.sessionManager.saveToLocalStorage()")
    assert page.evaluate(MARK) or page.evaluate(WRITTEN, C)["font"] == 18, "the case: the autosave goes beyond the address"
    _wait(page, lambda: page.evaluate(WRITTEN, C)["font"] == 18, "the address has the change")
    assert page.evaluate(MARK) is None, "AT THE QUESTION: the mark is gone"
    page.go_back()
    _shows(page, 14, "Back")
    page.evaluate("() => { window.sessionManager.saveToLocalStorage = async () => ({ status: 'skipped' }); }")
    _again(page)
    _shows(page, 14, "the entry's own view")


@pytest.mark.parametrize("presses", [1, 2])
def test_back_while_the_page_still_opens_is_not_lost(page, server, presses):  # noqa: F811
    """The user reloads the page and presses Back before the first view stands: the values take their time. Two presses are a third of a second apart, as by hand."""
    _opened(page, server)
    _size(page, 16)
    release, asked = _held(page, r"/data/(obsm|layer|obs\?)")
    page.reload(wait_until="commit")
    _wait(page, lambda: asked, "the case: the view opens, its values are asked for")
    for one in range(presses):
        at = _wait_for(page, AT)
        if one:
            expect_stays(lambda: _asked(page, AT) in (at, None), "the user's hand: the next press comes a moment after the one before", seconds=0.3)
        page.evaluate("() => { history.back(); }")
        _wait_still(page, lambda: _asked(page, AT) == at - 1, "the browser stands on the entry before")
    release()
    want = 14 if presses == 1 else 12
    try:
        _shows(page, want, "AT THE QUESTION: the entry's view is on screen")
    finally:
        print("THE PAGE", _asked(page, "() => [(history.state || {}).azIdx, location.href.length, document.body.innerText.replace(/\\s+/g, ' ')]"))
    assert page.evaluate(WRITTEN, C)["font"] == want, "the entry was not written over"
    page.wait_for_function("() => !document.getElementById('view-undo').disabled || history.state.azIdx === 0")
    page.go_forward()
    _shows(page, want + 2, "Forward: the later view")


def test_two_backs_in_one_task_while_the_page_still_opens(page, server):  # noqa: F811
    _opened(page, server)
    _size(page, 16)
    release, asked = _held(page, r"/data/(obsm|layer|obs\?)")
    page.reload(wait_until="commit")
    _wait(page, lambda: asked, "the case: the view opens, its values are asked for")
    page.evaluate("() => { history.back(); history.back(); }")
    release()
    _wait_still(page, lambda: _asked(page, "(id) => !!(window.PanelManager && window.PanelManager.getPanel(id))", C), "the page is there again")
    wait_until_settled(page)
    written = page.evaluate(WRITTEN, C)["font"]
    print("TWO BACKS LED TO", written)
    assert written in (12, 14), "AT THE QUESTION: an entry before is open (a browser may take two presses in one task as one)"
    _shows(page, written, "the screen shows what the address names")


@pytest.mark.parametrize("both", ["a second choice, canceled", "a setting meanwhile, then canceled"])
def test_after_a_choice_that_did_not_come_the_address_names_what_is_on_screen(page, server, both):  # noqa: F811
    """The user chooses cells and, before they come, chooses others or changes the plot; then they cancel."""
    _opened(page, server)
    before, stood, at = page.evaluate(HEAD), page.evaluate(WRITTEN, C), page.evaluate(AT)
    release, asked = _held(page, ASKS)
    _choose(page, 100)
    _wait(page, lambda: asked, "the cells are asked for")
    setting = both.startswith("a setting")
    if setting:
        _changed(page, 18)
    else:
        first = len(asked)
        _choose(page, 120)
        _wait(page, lambda: len(asked) > first, "the other cells are asked for")
    _press_cancel(page)
    release()
    wait_until_settled(page)
    value = 18 if setting else 14
    _shows(page, value, "the plot as the user left it")
    _wait(page, lambda: page.evaluate(WRITTEN, C) == {**stood, "font": value} or print("ADDRESS", page.evaluate(WRITTEN, C), "due", value, stood, "ENTRY", page.evaluate(AT), "of", at), "AT THE QUESTION: the address names the cells and the setting on screen")
    assert page.evaluate(HEAD) == before and page.evaluate(AT) == at + (1 if setting else 2), "each choice has its step, and the setting made meanwhile is part of it"
    page.unroute_all(behavior="ignoreErrors")
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    if setting:
        page.click(UNDO)
        _shows(page, 14, "one Undo")
    else:
        _stepped_back(page, at + 1)
        assert "100" in page.evaluate(HEAD) and page.evaluate(WRITTEN, C)["cells"] == 100, "one Undo: the choice before"
        _stepped_back(page, at)
        assert page.evaluate(HEAD) == before and page.evaluate(WRITTEN, C) == stood, "two Undos: the cells of before"
        page.click(UNDO)
        _shows(page, 12, "three Undos: the text size")
    assert page.evaluate(HEAD) == before


@pytest.mark.parametrize("ends", ["canceled", "refused"])
def test_undo_after_a_choice_of_cells_that_did_not_come(page, server, ends):  # noqa: F811
    """The user changes the plot, chooses other cells, and that choice is canceled or refused: it has a step, and the Undo after that takes the change back."""
    _opened(page, server)
    before, at = page.evaluate(HEAD), page.evaluate(AT)
    if ends == "refused":
        page.route(re.compile(ASKS), lambda route: route.fulfill(status=500, json={"error": "made up"}))
        _choose(page, 100)
        page.wait_for_selector(".notification:has-text('Cell subset not changed')", timeout=30000)
    else:
        release, asked = _held(page, ASKS)
        _choose(page, 100)
        _wait(page, lambda: asked, "the cells are asked for")
        _press_cancel(page)
        release()
    wait_until_settled(page)
    assert page.evaluate(HEAD) == before
    page.unroute_all(behavior="ignoreErrors")
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    _stepped_back(page, at)
    _shows(page, 14, "one Undo: the change stands")
    assert page.evaluate(HEAD) == before
    page.click(UNDO)
    _shows(page, 12, "AT THE QUESTION: two Undos")
    page.click(REDO)
    _shows(page, 14, "one Redo")
    assert page.evaluate(HEAD) == before


def test_a_gene_focused_while_a_step_loads_is_in_the_address(page, server):  # noqa: F811
    """The user presses Undo, and searches a gene while the values of that view are still read."""
    _opened(page, server)
    page.evaluate("""(id) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ color: { type: 'obs', key: 'cell_type', column: '' } }); }""", C)
    _wait(page, lambda: page.evaluate(AT) >= 2, "another color, an entry of its own")
    wait_until_settled(page)
    page.evaluate("async () => { const m = await import('/static/js/data-manager.js'); m.DataManager.clearCache(); }")
    release, asked = _held(page, r"/data/layer")
    page.click(UNDO)
    _wait(page, lambda: asked, "the case: the view of the step is read")
    page.evaluate("async () => { document.dispatchEvent(new Event('change', { bubbles: true })); (await import('/static/js/data-manager.js')).DataManager.setFocusedGene('GENE007'); }")      # the search box's own call, behind the act below
    print("WHILE", page.evaluate("() => window.sessionManager.restoreMarker()"))
    release()
    wait_until_settled(page)
    _wait(page, lambda: (page.evaluate(WRITTEN, C) or {}).get("gene") == "GENE007", "AT THE QUESTION: the address names the gene")


def test_a_change_made_before_the_browser_has_stepped_is_what_undo_takes_back(page, server):  # noqa: F811
    """The user presses Undo and changes the plot at once, on a busy page: Undo takes back the newest change, and Redo has it."""
    _opened(page, server)
    _size(page, 16)
    page.evaluate("""(id) => { document.getElementById('view-undo').click(); document.dispatchEvent(new Event('change', { bubbles: true }));
        window.PanelManager.getPanel(id).updateConfig({ pointSize: 5.43, autoPointSize: false }); }""", C)
    size = "(id) => window.PanelManager.getPanel(id).getConfig().pointSize"
    _wait(page, lambda: page.evaluate(size, C) != 5.43, "Undo took the newest change back")
    _shows(page, 16, "and nothing else")
    _wait(page, lambda: page.locator(REDO).is_enabled(), "Redo is offered")
    page.click(REDO)
    _wait(page, lambda: page.evaluate(size, C) == 5.43, "AT THE QUESTION: Redo has the change")
    _shows(page, 16, "with the rest as it was")


@pytest.mark.parametrize("wait", [50, 150, 300, 800])
def test_a_change_right_after_an_undo_is_kept(page, server, wait):  # noqa: F811
    """The user presses Undo and types another point size into the plot's own box, so many milliseconds later: while the plot is built again, or just after."""
    _opened(page, server)
    _size(page, 16)
    typed = page.evaluate("""([id, wait]) => new Promise((done) => { const old = window.PanelManager.getPanel(id), start = performance.now();
        document.getElementById('view-undo').click();
        const look = () => { const box = document.getElementById('point-size-input-' + id);
            if (performance.now() - start < wait || !box || box.disabled) return requestAnimationFrame(look);
            const auto = window.PanelManager.getPanel(id).getConfig().pointSize, said = { auto, ms: Math.round(performance.now() - start), before: window.PanelManager.getPanel(id) === old, entry: history.state.azIdx };
            box.focus(); box.value = '9';
            box.dispatchEvent(new Event('input', { bubbles: true })); box.dispatchEvent(new Event('change', { bubbles: true }));
            done({ ...said, size: window.PanelManager.getPanel(id).getConfig().pointSize }); };
        look(); })""", [C, wait])
    print("TYPED", typed)
    assert typed["size"] != typed["auto"], "the case: the box takes the size (the nearest one that is drawn)"
    _shows(page, 14, "the step has come")
    size = "(id) => window.PanelManager.getPanel(id).getConfig().pointSize"
    assert page.evaluate(size, C) == typed["size"], "AT THE QUESTION: the change stands"
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(size, C) != typed["size"], "one Undo takes it back")
    _shows(page, 14, "and nothing else")


@pytest.mark.asks_before_links
def test_a_link_that_was_left_asks_again_when_it_is_pasted_again(servers):  # noqa: F811
    """A link asks before it opens; the user presses Cancel, thinks better of it and puts the same link into the address once more."""
    link = _url(servers["ask"][0], _view_of("a.zarr", 300))
    session = Session(servers["ask"][0], width=1300, height=900)
    page = session.page
    try:
        page.goto(link)
        _wait(page, lambda: page.locator(MODAL).count() or print("NO QUESTION YET:", page.url[:80], page.inner_text("body")[:300], session.errors), "the link asks", timeout=60)
        page.click("#open-link-cancel")
        page.wait_for_function("() => !document.querySelector('#open-link-modal.show') && /Link not opened/.test(document.body.innerText)", timeout=30_000)
        page.evaluate("(link) => { location.href = link; }", link)
        page.wait_for_selector(MODAL, timeout=20_000)      # AT THE QUESTION
        page.wait_for_selector(f"{CARD} .session-card-title", timeout=30_000)
        page.click("#open-link-open")
        page.wait_for_selector(f".tile[data-tile-id='{LINKED}'] .js-plotly-plot", timeout=60_000)
    finally:
        session.close()


@pytest.mark.parametrize("changed", [True, False])
def test_back_in_the_middle_of_the_history_takes_what_is_ahead_only_where_something_was_changed(page, server, changed):  # noqa: F811
    """Two steps ahead of the first, one Back: Forward is there. A change taken back at once takes its place; a plain Back leaves it."""
    _opened(page, server)
    _size(page, 16)
    page.go_back()
    _shows(page, 14, "the case: in the middle")
    if changed:
        _changed(page, 18, "history.back()")
        _shows(page, 14, "Back takes the change back")
    else:
        page.go_back()
        _shows(page, 12, "Back: the first view")
    _wait(page, lambda: page.locator(REDO).is_enabled(), "Redo is offered")
    page.click(REDO)
    _shows(page, 18 if changed else 14, "AT THE QUESTION: Redo brings the change, or the entry that was ahead")
    if not changed:
        page.wait_for_function("() => !document.getElementById('view-redo').disabled")
        page.click(REDO)
        _shows(page, 16, "and the one after it")


D = "cell-plot-D"
BOTH = "([c, d]) => [c, d].map((id) => { const one = window.PanelManager.getPanel(id); return one ? [one.getConfig().fontSize ?? null, (one.getConfig().color || {}).key || ''] : null; })"


def test_a_reload_within_a_step_opens_the_entry_and_no_half_of_two(page, server):  # noqa: F811
    """One action changed two plots. The user presses Undo and reloads the page before both follow: the values take their time."""
    _view(page, server, {C: PLOT, D: PLOT})
    _wait(page, lambda: page.evaluate(WRITTEN, C) is not None, "the address holds the view")
    first, at = page.evaluate(BOTH, [C, D]), page.evaluate(AT)
    page.evaluate("""([c, d]) => { document.dispatchEvent(new Event('change', { bubbles: true }));
        window.PanelManager.getPanel(c).updateConfig({ color: { type: 'obs', key: 'cell_type', column: '' } }); window.PanelManager.getPanel(d).updateConfig({ fontSize: 18 }); }""", [C, D])
    _wait(page, lambda: page.evaluate(AT) == at + 1, "one entry for both")
    wait_until_settled(page)
    assert page.evaluate(BOTH, [C, D]) != first, "the case: both plots are other ones"
    page.evaluate("async () => { const m = await import('/static/js/data-manager.js'); m.DataManager.clearCache(); }")
    release, asked = _held(page, r"/data/(obsm|layer|obs\?)")
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(AT) == at, "the browser stands on the entry before")
    print("HALF WAY", page.evaluate(BOTH, [C, D]), "values asked for:", len(asked))
    page.unroute_all(behavior="ignoreErrors")
    _again(page)
    _wait(page, lambda: page.evaluate(BOTH, [C, D]) == first, "AT THE QUESTION: the entry's view, whole")
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(BOTH, [C, D]) == first, "and it stays", page=page)


def test_a_change_is_there_when_the_dataset_opens_at_the_second_try(page, server):  # noqa: F811
    """The user changes the plot and reloads; the server does not read the dataset the first time, and the page is loaded again."""
    _opened(page, server)
    _changed(page, 18)
    page.route("**/data/dataset_structure**", lambda route: route.fulfill(status=503, json={"error": "made up"}))
    page.reload()
    _wait(page, lambda: "not opened" in page.inner_text("body"), "the case: the dataset did not open")
    page.unroute_all(behavior="ignoreErrors")
    _again(page)
    _shows(page, 18, "AT THE QUESTION: the change is on the page")


def test_a_change_while_the_first_plots_still_draw_can_be_had_again_after_back(page, server):  # noqa: F811
    """The user reloads, changes the plot while its values are still read, and presses Back at once."""
    _opened(page, server)
    _size(page, 16)
    release, asked = _held(page, r"/data/(obsm|layer|obs\?)")
    page.reload(wait_until="commit")
    _wait(page, lambda: asked and page.evaluate("(id) => !!(window.PanelManager && window.PanelManager.getPanel(id))", C), "the case: the plot is there, its values are not")
    at, began = page.evaluate(AT), page.evaluate("() => performance.timeOrigin")
    page.evaluate("(id) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ fontSize: 18 }); history.back(); }", C)
    release()
    wait_until_settled(page)
    print("AFTER BACK", page.evaluate(FONT, C), "entry", page.evaluate(AT), "of", at, "| loaded anew:", page.evaluate("() => performance.timeOrigin") != began, "| entries", page.evaluate("() => history.length"))
    _wait(page, lambda: page.locator(REDO).is_enabled(), "Redo is offered")
    page.click(REDO)
    _shows(page, 18, "AT THE QUESTION: Redo brings the change")


#: the browser's own step is kept back as `window.onItsWay`, until the test lets it go; a change made in the same task as the Back is on no entry
KEPT_BACK = """(name) => { const step = history[name].bind(history); history[name] = (...by) => { window.onItsWay = () => { history[name] = step; step(...by); }; }; }"""
CHANGED = "(id) => { document.dispatchEvent(new Event('change', { bubbles: true })); window.PanelManager.getPanel(id).updateConfig({ fontSize: 18 }); }"


def _while_it_opens(page, server, act):  # noqa: F811
    """Entries 12, 14 and 16, and a reload; `act` while the plot's values are still read. Then they come and the page's start-up ends. Returns the entry of 16."""
    _opened(page, server)
    _size(page, 16)
    release, asked = _held(page, r"/data/(obsm|layer|obs\?)")
    started = []
    page.on("console", lambda message: started.append(1) if message.text.startswith("Autosave enabled") else None)
    page.reload(wait_until="commit")
    _wait(page, lambda: asked and page.evaluate("(id) => !!(window.PanelManager && window.PanelManager.getPanel(id))", C), "the case: the plot is there, its values are not")
    at = page.evaluate(AT)
    assert not started, "the case: the page still opens"
    act(at)
    release()
    _wait_still(page, lambda: started, "the case: the page has started")       # after a Back without a change it is loaded anew
    return at


def _kept_and_left(page):  # noqa: F811
    _wait(page, lambda: page.locator(REDO).is_enabled(), "AT THE QUESTION: Redo is offered")
    _shows(page, 16, "Back shows the view before the change")
    page.click(REDO)
    _shows(page, 18, "Redo brings the change")


@pytest.mark.parametrize("backs", [1, 2])
def test_a_change_before_back_is_kept_where_the_page_starts_while_the_browser_is_on_its_way_to_its_entry(page, server, backs):  # noqa: F811
    """The page steps forward again, onto the entry of the change; its first view stands before the browser is there."""
    def act(at):
        page.evaluate(KEPT_BACK, "go")
        page.evaluate(CHANGED[:-1] + "history.back(); }", C)
        page.wait_for_function("() => !!window.onItsWay")
        if backs == 2:
            page.evaluate("() => { window.onItsWay = null; history.back(); }")
            page.wait_for_function("() => !!window.onItsWay")
        assert page.evaluate(AT) == at - backs, "the case: the browser is not on the entry of the change"
    at = _while_it_opens(page, server, act)
    assert page.evaluate(AT) == at - backs, "the case: it still is not"
    page.evaluate("() => window.onItsWay()")
    _kept_and_left(page)


def test_a_change_before_back_is_kept_where_the_page_starts_before_that_back_has_landed(page, server):  # noqa: F811
    def act(at):
        page.evaluate(KEPT_BACK, "back")
        page.evaluate(CHANGED[:-1] + "history.back(); }", C)
    at = _while_it_opens(page, server, act)
    assert page.evaluate(AT) == at, "the case: Back is pressed and has not landed"
    page.evaluate("() => window.onItsWay()")
    _kept_and_left(page)


@pytest.mark.parametrize("lands", ["never", "late"])
def test_the_address_follows_the_page_where_the_browser_does_not_come_back_to_the_entry_of_a_change(page, server, lands):  # noqa: F811
    def act(at):
        page.evaluate(KEPT_BACK, "go")
        page.evaluate(CHANGED[:-1] + "history.back(); }", C)
        page.wait_for_function("() => !!window.onItsWay")
    _while_it_opens(page, server, act)
    _wait(page, lambda: page.evaluate(WRITTEN, C)["font"] == 18, "AT THE QUESTION: the address holds the change")
    if lands == "late":
        page.evaluate("() => window.onItsWay()")
    _shows(page, 18, "the change is on the page")
    print("LANDS", lands, "| entry", page.evaluate(AT), "redo", page.locator(REDO).is_enabled(), "undo", page.locator(UNDO).is_enabled())
    page.click(UNDO)
    wait_until_settled(page)
    print("LANDS", lands, "| one Undo shows", page.evaluate(FONT, C))
    page.click(REDO)
    _shows(page, 18, "Redo brings the change")


def test_back_without_a_change_while_the_page_opens_shows_the_entry_before(page, server):  # noqa: F811
    _while_it_opens(page, server, lambda at: page.evaluate("() => { setTimeout(() => history.back(), 0); }"))
    _shows(page, 14, "Back shows the entry before")


def test_a_change_made_while_the_plots_still_load_is_written_when_the_next_choice_is_refused(page, server):  # noqa: F811
    """Other cells are there and their values are read; the user changes the font and chooses other cells again, which the server refuses. They press nothing more."""
    _opened(page, server)
    stood = page.evaluate(WRITTEN, C)
    release, asked = _held(page, VALUES)
    _choose(page, 100)
    _wait(page, lambda: asked and "100" in page.evaluate(HEAD), "the case: the cells are there, their values are not")
    _changed(page, 18)
    page.route(re.compile(ASKS), lambda route: route.fulfill(status=500, json={"error": "made up"}))
    _choose(page, 120)
    page.wait_for_selector(".notification:has-text('Cell subset not changed')", timeout=30000)
    release()
    wait_until_settled(page)
    _shows(page, 18, "the plot as the user left it")
    print("STOOD", stood, "NOW", page.evaluate(WRITTEN, C), "ENTRY", page.evaluate(AT), "HEAD", page.evaluate(HEAD))
    _wait(page, lambda: page.evaluate(WRITTEN, C) == {**stood, "font": 18, "cells": 100}, "AT THE QUESTION: the address has the font and the cells on screen")


def test_undo_in_a_view_opened_by_a_link_keeps_the_links_own_focus(page, server):  # noqa: F811
    """A link that names a gene is opened in a new tab; the user changes the plot and presses Undo."""
    _opened(page, server)
    page.evaluate("async () => { document.dispatchEvent(new Event('change', { bubbles: true })); (await import('/static/js/data-manager.js')).DataManager.setFocusedGene('GENE007'); }")      # the search box's own call, behind the act
    _wait(page, lambda: (page.evaluate(WRITTEN, C) or {}).get("gene") == "GENE007", "the case: the address names the gene")
    link, focused = page.evaluate("() => location.href"), "async () => (await import('/static/js/data-manager.js')).DataManager.getFocusedGene()"
    page.goto("about:blank")
    page.goto(link)
    _shows(page, 14, "the link's view")
    assert page.evaluate(focused) == "GENE007", "the case: the link's gene is focused"
    _size(page, 16)
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click(UNDO)
    _shows(page, 14, "one Undo takes the size back")
    assert page.evaluate(focused) == "GENE007" and page.evaluate(WRITTEN, C)["gene"] == "GENE007", "AT THE QUESTION: the link's gene stays, on the page and in the address"
    assert page.locator(REDO).is_enabled(), "Redo has the size, and no entry of the page's own came over it"


#: the entry on screen as a link that names no focused gene or cell has it
NO_FOCUS = """async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location), view = await deep.decodeViewPayload(link.payload);
    const { focusedGene, focusedCell, cellRows, ...constants } = view.constants || {};
    const url = window.location.href.replace(link.payload, await deep.encodeViewPayload({ ...view, constants }));
    window.history.replaceState(window.history.state, '', url); return [focusedGene || null, url.includes('#view=')]; }"""
#: one press that changes nothing, at the first moment the plot's controls can be used
PRESS = """(id) => { const look = () => { if (window.PanelManager && window.PanelManager.getPanel && window.PanelManager.getPanel(id) && !document.querySelector('[data-axis-controls="loading"]')) {
        window.__pressed = window.sessionManager.captureView().constants || {}; document.dispatchEvent(new Event('change', { bubbles: true })); } else requestAnimationFrame(look); }; look(); }"""


def test_back_before_the_first_view_stands_is_not_held_by_a_focus_of_the_pages_own(page, server):  # noqa: F811
    """A guard. A view whose link names no gene is reloaded; the user presses something that changes nothing, and Back, while the values are still read."""
    _opened(page, server, {**PLOT, "color": {**PLOT["color"], "locked": True}})      # a gene that follows the focus would be focused by the link
    print("LINK", page.evaluate(NO_FOCUS))
    release, asked = _held(page, r"/data/(obsm|layer|obs\?)")
    page.reload(wait_until="commit")
    _wait_still(page, lambda: _asked(page, PRESS, C) is None and _asked(page, "() => window.__pressed || null"), "the case: a press while the view opens")
    _wait_still(page, lambda: asked, "the case: the values are asked for")
    print("AT THE PRESS", page.evaluate("() => window.__pressed"), "NOW", page.evaluate("() => window.sessionManager.captureView().constants"), "ENTRY", page.evaluate(AT))
    page.evaluate("() => { setTimeout(() => window.history.back(), 0); }")
    release()
    _wait_still(page, lambda: _asked(page, AT) == 0, "AT THE QUESTION: one Back leads to the entry before")
    _shows(page, 12, "AT THE QUESTION: its view is on screen")


@pytest.mark.parametrize("whose", ["the change's, as the cells land", "the plot's, while it reads"])
def test_a_cancel_once_the_cells_are_there_keeps_their_entry(page, server, whose):  # noqa: F811
    """Other cells are on screen and their values are still read; the user presses Cancel: the cells stay, so their step does, and one Undo takes them back."""
    _opened(page, server)
    stood, head, at = page.evaluate(WRITTEN, C), page.evaluate(HEAD), page.evaluate(AT)
    if whose.startswith("the change's"):
        release = _canceled(page, C, 100)
    else:
        release, asked = _held(page, VALUES)
        _choose(page, 100)
        _wait(page, lambda: asked and "100" in page.evaluate(HEAD), "the case: the cells are there, their values are not")
        page.locator(f".tile[data-tile-id='{C}'] {WAITS}").filter(visible=True).first.click()
        over = page.locator(".ps-pop[data-pop='wait']").filter(visible=True).first
        assert "Reading" in over.inner_text(), "the case: it is the plot's own load"
        _press(page, over.locator("button").filter(has_text="Cancel").first)
    release()
    wait_until_settled(page)
    _wait(page, lambda: page.evaluate(WRITTEN, C) == {**stood, "cells": 100}, "AT THE QUESTION: the address names the cells on screen")
    expect_stays(lambda: (page.evaluate(AT), "100" in page.evaluate(HEAD)) == (at + 1, True), "one entry more, and the cells stay", page=page, seconds=2)
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(HEAD) == head, "AT THE QUESTION: one Undo brings the cells of before")


def test_a_change_between_two_refused_choices_is_written_and_is_a_step(page, server):  # noqa: F811
    """Other cells are there and their values are read; a second choice is refused, the user changes the font, and a third choice is refused as well."""
    _opened(page, server)
    stood = page.evaluate(WRITTEN, C)
    release, asked = _held(page, VALUES)
    _choose(page, 100)
    _wait(page, lambda: asked and "100" in page.evaluate(HEAD), "the case: the cells are there, their values are not")
    page.route(re.compile(ASKS), lambda route: route.fulfill(status=500, json={"error": "made up"}))
    _choose(page, 120)
    page.wait_for_selector(".notification:has-text('Cell subset not changed')", timeout=30000)
    page.locator(".notification").evaluate_all("all => all.forEach((one) => one.remove())")
    _changed(page, 18)
    _choose(page, 130)
    page.wait_for_selector(".notification:has-text('Cell subset not changed')", timeout=30000)
    release()
    wait_until_settled(page)
    _wait(page, lambda: page.evaluate(WRITTEN, C) == {**stood, "font": 18, "cells": 100}, "AT THE QUESTION: the address has the font and the cells on screen")
    page.unroute_all(behavior="ignoreErrors")
    page.click(UNDO)
    _shows(page, 14, "AT THE QUESTION: one Undo takes the font back")
    _wait(page, lambda: page.evaluate(HEAD).strip().startswith(str(page.evaluate(WRITTEN, C)["cells"])), "and the address names the cells on screen")


def test_undo_while_the_plots_of_a_choice_of_cells_still_load(page, server):  # noqa: F811
    """Other cells are there and their values are still read; the user presses Undo, and later Redo."""
    _opened(page, server)
    stood, head = page.evaluate(WRITTEN, C), page.evaluate(HEAD)
    release, asked = _held(page, VALUES)
    _choose(page, 100)
    _wait(page, lambda: asked and "100" in page.evaluate(HEAD), "the case: the cells are there, their values are not")
    page.click(UNDO)
    release()
    _wait(page, lambda: page.evaluate(HEAD) == head and page.evaluate(WRITTEN, C) == stood, "AT THE QUESTION: the cells of before, on the page and in the address")
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(HEAD) == head and page.evaluate(WRITTEN, C) == stood, "and they stay", page=page, seconds=2)
    page.click(REDO)
    _wait(page, lambda: "100" in page.evaluate(HEAD) and page.evaluate(WRITTEN, C)["cells"] == 100, "AT THE QUESTION: Redo has the choice")


@pytest.mark.parametrize("ends", ["refused", "canceled", "comes"])
def test_the_first_choices_cells_land_while_the_second_still_looks_for_the_focused_cell(page, server, ends):  # noqa: F811
    """A part of the cells is open. The user chooses another, focuses a cell and chooses once more. This comes about by itself where the look for that
    cell's row takes longer than the first choice's cells, which are then on screen when the second is refused or canceled."""
    _opened(page, server)
    _choose(page, 100)
    _wait(page, lambda: page.evaluate(WRITTEN, C)["cells"] == 100, "the case: a part is open, so a row has to be asked for")
    wait_until_settled(page)
    stood, at = page.evaluate(WRITTEN, C), page.evaluate(AT)
    kept, asked, does = {"cells": [], "row": []}, {"cells": 0, "row": 0}, {"cells": "hold", "row": "hold"}

    def on(kind):
        def handler(route):
            asked[kind] += 1
            if does[kind] == "hold":
                kept[kind].append(route)
            elif does[kind] == "refuse":
                route.fulfill(status=500, json={"error": "made up"})
            else:
                route.continue_()
        return handler

    def let_go(kind, then="go"):
        does[kind] = then
        while kept[kind]:
            kept[kind].pop(0).continue_()

    page.route(re.compile(ASKS), on("cells"))
    page.route(re.compile(r"/data/subset/locate"), on("row"))
    cells = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells().map(String)"
    _choose(page, 50)
    _wait(page, lambda: kept["cells"], "the case: the first choice is asked for")
    page.evaluate("async (cell) => { (await import('/static/js/data-manager.js')).DataManager.setFocusedCell(cell); }", page.evaluate(cells)[7])
    _wait(page, lambda: kept["row"], "the case: the row of the focused cell is asked for")
    before = asked["cells"]
    _choose(page, 20)
    expect_stays(lambda: asked["cells"] == before, "the case: the second choice waits for that row", page=page, seconds=1)
    let_go("cells")
    _wait(page, lambda: len(page.evaluate(cells)) == 50, "the case: the first choice's cells are there")      # the header names those asked for last
    before = asked["cells"]
    does["cells"] = {"refused": "refuse", "canceled": "hold", "comes": "go"}[ends]
    let_go("row")
    _wait(page, lambda: asked["cells"] > before, "the case: now the second choice is asked for")
    if ends == "canceled":
        _press_cancel(page)
        let_go("cells")
    n = 20 if ends == "comes" else 50
    _wait(page, lambda: page.evaluate(HEAD).strip().startswith(str(n)) and len(page.evaluate(cells)) == n, f"the case: {n} cells are on screen")
    wait_until_settled(page)
    _wait(page, lambda: page.evaluate(WRITTEN, C)["cells"] == n and page.evaluate(AT) == at + 2, "AT THE QUESTION: the address names the cells on screen; each choice has its step")
    does["cells"] = "go"      # the refusal was for the second choice alone: Undo asks the server for its own cells
    _stepped_back(page, at + 1)
    _wait(page, lambda: page.evaluate(HEAD).strip().startswith("50") and page.evaluate(WRITTEN, C)["cells"] == 50, "one Undo leads to the first choice")
    page.click(UNDO)
    _wait(page, lambda: page.evaluate(HEAD).strip().startswith("100") and page.evaluate(WRITTEN, C) == stood, "AT THE QUESTION: two Undos lead to the view before both choices")


@pytest.mark.parametrize("ends", ["refused", "comes"])
def test_two_choices_while_the_view_of_an_undo_still_loads(page, server, ends):  # noqa: F811
    """The user presses Undo and chooses cells before that view stands, and others once these are there. This comes about by itself where the plots' values take
    longer than the user's next press."""
    _opened(page, server)
    stood, at = page.evaluate(WRITTEN, C), page.evaluate(AT)
    _choose(page, 100)
    _wait(page, lambda: page.evaluate(WRITTEN, C)["cells"] == 100, "the case: a step to take back")
    wait_until_settled(page)
    release, asked = _held(page, VALUES)
    page.evaluate("async () => { const m = await import('/static/js/data-manager.js'); if (m.DataManager.clearCache) m.DataManager.clearCache(); }")
    page.click(UNDO)
    _wait(page, lambda: asked and page.evaluate(AT) == at and "100" not in page.evaluate(HEAD), "the case: the view of the Undo is on its way")
    _choose(page, 50)
    _wait(page, lambda: page.evaluate(HEAD).strip().startswith("50"), "the case: the first choice's cells are there, their values are not")
    if ends == "refused":
        page.route(re.compile(ASKS), lambda route: route.fulfill(status=500, json={"error": "made up"}))
    _choose(page, 20)
    if ends == "refused":
        page.wait_for_selector(".notification:has-text('Cell subset not changed')", timeout=30000)
    else:
        _wait(page, lambda: page.evaluate(HEAD).strip().startswith("20"), "the case: the second choice's cells are there")
    release()
    wait_until_settled(page)
    shown = 50 if ends == "refused" else 20
    _wait(page, lambda: page.evaluate(WRITTEN, C) == {**stood, "cells": shown}, "AT THE QUESTION: the address names the cells on screen")
    expect_stays(lambda: page.evaluate(WRITTEN, C)["cells"] == shown, "and they stay", page=page, seconds=2)
    page.unroute_all(behavior="ignoreErrors")
    page.click(UNDO)
    _wait(page, lambda: not page.evaluate(HEAD).strip().startswith(str(shown)), "AT THE QUESTION: one Undo takes the cells back, no press goes without effect")
    _wait(page, lambda: page.evaluate(WRITTEN, C) == stood and page.evaluate(AT) == at, "AT THE QUESTION: one Undo leads to the view before both choices")
