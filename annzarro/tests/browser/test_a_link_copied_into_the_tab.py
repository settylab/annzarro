"""A link copied from another tab and opened in this one, which shows another view of the same dataset, opens its view.

Only the part behind the "#" differs then, so the browser loads nothing itself: the page is told and reloads. Not every browser tells its
Navigation API of an address opened from outside the page; all of them send hashchange (app/link-navigation.js).

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import os

import pytest

from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.browser.waits import _wait, expect_stays

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

A, B = "cell-plot-A", "gene-plot-B"
PRESS = """(url) => { const a = Object.assign(document.createElement('a'), { href: url, id: 'link-from-a-page', textContent: 'link' });
    a.style.cssText = 'position:fixed;left:2px;top:2px;z-index:99999'; document.body.append(a); }"""


# The browser changes the address first and tells the page later. By itself the time between is short; here it is 2.5 s, in a browser that
# tells by hashchange alone.
TOLD_LATE = """
    delete window.navigation; Object.defineProperty(window, 'navigation', { value: undefined });
    window.late = 0;
    addEventListener('hashchange', (event) => {
        if (event.late) return;
        event.stopImmediatePropagation();
        const again = new HashChangeEvent('hashchange', { oldURL: event.oldURL, newURL: event.newURL });
        again.late = true;
        setTimeout(() => { window.late += 1; dispatchEvent(again); }, 2500);
    }, true);"""
# The page's program has begun and asks the browser for its window's lock; its entry is marked after that.
FIRST_MOMENT = """
    if (!navigator.locks) Object.defineProperty(navigator, 'locks', { value: {      // a browser that gives this address none
        request: async (name, ...of) => of.at(-1)({ name }), query: async () => ({ held: [], pending: [] }) } });
    const own = typeof LockManager === 'function' && navigator.locks instanceof LockManager;      // WebKit forgets what is set on the object itself
    const at = own ? LockManager.prototype : navigator.locks, real = at.request, open = new Promise((go) => { window.goOn = go; });
    at.request = async function (...of) { window.begun = true; await open; return real.apply(this, of); };"""
FOCUS = "async (gene) => { (await import('/static/js/data-manager.js')).DataManager.setFocusedGene(gene); }"
GENE = "() => window.sessionManager.captureView().constants?.focusedGene || null"
VIEW = "() => location.hash.includes('view=z1.')"
RENAME = """([id, name]) => { const i = document.querySelector(`.tile[data-tile-id="${id}"] .tile-title`); i.value = name;
    i.dispatchEvent(new Event('change', { bubbles: true })); }"""


def _shows(page, tile):
    """The view of `tile` stands, and the address is the page's own spelling of it."""
    page.locator(f'.tile[data-tile-id="{tile}"]').wait_for()
    page.wait_for_function("() => location.hash.startsWith('#view=z1.') && window.sessionManager && !(window.sessionManager.restoreMarker()?.hold)")
    assert page.evaluate("() => [...document.querySelectorAll('.tile')].map((e) => e.dataset.tileId)") == [tile]


@pytest.fixture(scope="module")
def context(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            made = browser.new_context(viewport={"width": 1400, "height": 950})
            made.set_default_timeout(30000)
            made.add_init_script("try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch (e) {}")
            made.links = {}
            for tile in (A, B):      # as a user copies them: the address of a tab that shows the view
                tab = made.new_page()
                tab.goto(make_link(root, data / "fixture_small.zarr", (tile,)))
                _shows(tab, tile)
                made.links[tile] = tab.url
                tab.close()
            assert made.links[A].split("#")[0] == made.links[B].split("#")[0], "the case: only the part behind the # differs"
            yield made
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)


@pytest.fixture
def page(context):
    page = context.new_page()
    page.links, page.loads = context.links, []
    # not the empty page of a tab that has just opened: Firefox can tell of it late, after the link
    page.on("domcontentloaded", lambda _: page.url != "about:blank" and page.loads.append(page.url))
    yield page
    page.close()


def _open(page, tile, how="by its address"):
    if how == "by its address":
        page.goto(page.links[tile], wait_until="commit")
    else:
        page.evaluate(PRESS, page.links[tile])
        page.click("#link-from-a-page")


@pytest.mark.parametrize("how", ["by its address", "pressed in the page"])
@pytest.mark.parametrize("when", ["the first view stands", "the first view still loads"])
def test_a_second_link_opens_its_view(page, when, how):
    _open(page, A)
    page.locator(f'.tile[data-tile-id="{A}"]').wait_for()
    if when == "the first view stands":
        _shows(page, A)
        assert len(page.loads) == 1, "the page's own writing of its address loads nothing"
    _open(page, B, how)
    _shows(page, B)
    expect_stays(lambda: len(page.loads) == 2, "one link, one load of the page", page=page, seconds=1.5)
    _shows(page, B)


def test_the_link_shown_opened_once_more_keeps_its_view(page):
    _open(page, A)
    _shows(page, A)
    _open(page, A)
    expect_stays(lambda: len(page.loads) <= 2, "at most one load of the page", page=page, seconds=1.5)
    _shows(page, A)


def test_back_and_forward_between_two_links(page):
    _open(page, A)
    _shows(page, A)
    _open(page, B)
    _shows(page, B)
    for go, tile in ((page.go_back, A), (page.go_forward, B)):
        before = len(page.loads)
        go(wait_until="commit")
        _wait(page, lambda: page.locator(f'.tile[data-tile-id="{tile}"]').count() == 1, f"the view of {tile}")
        _shows(page, tile)
        expect_stays(lambda: len(page.loads) <= before + 1, "never loaded twice", page=page, seconds=1.0)
        print("LOADS", go.__name__, len(page.loads) - before)
        _shows(page, tile)


def test_the_second_link_opens_again_after_back(page):
    _open(page, A)
    _shows(page, A)
    _open(page, B)
    _shows(page, B)
    page.go_back(wait_until="commit")
    _shows(page, A)
    _open(page, B)
    _shows(page, B)
    expect_stays(lambda: page.locator(f'.tile[data-tile-id="{B}"]').count() == 1, "the link's view stands", page=page, seconds=1.0)


@pytest.mark.parametrize("told", ["by the browser", "late"])
def test_a_link_opened_right_after_a_change_opens_its_view(page, told):
    """The change is not in the address yet when the link comes, and is written before the page is told of the link."""
    if told == "late":
        page.add_init_script(TOLD_LATE)
    _open(page, A)
    _shows(page, A)
    before = page.url
    page.evaluate(RENAME, [A, "Renamed"])
    print("WRITTEN BEFORE THE LINK", page.url != before)
    _open(page, B)
    _shows(page, B)
    expect_stays(lambda: page.locator(f'.tile[data-tile-id="{B}"]').count() == 1, "the link's view stands", page=page, seconds=1.5)
    assert len(page.loads) == 2, "one link, one load of the page"


def test_a_link_opened_while_the_first_view_loads_is_told_late(page):
    page.add_init_script(TOLD_LATE)
    _open(page, A)
    page.wait_for_function("() => history.state && history.state.azPage")
    print("THE FIRST VIEW STANDS", page.locator(f'.tile[data-tile-id="{A}"]').count())
    _open(page, B)
    _shows(page, B)
    expect_stays(lambda: page.locator(f'.tile[data-tile-id="{B}"]').count() == 1, "the link's view stands", page=page, seconds=1.5)


def test_quick_steps_told_late_load_nothing(page):
    """Two steps back before the page is told of the first, and the address goes on taking the changes after them."""
    page.add_init_script(TOLD_LATE)
    _open(page, A)
    _shows(page, A)
    name = page.locator(f'.tile[data-tile-id="{A}"] .tile-title')
    first, gene = name.input_value(), page.evaluate(GENE)
    at = page.evaluate("() => history.length")
    for act, new in ((RENAME, [A, "One"]), (FOCUS, "GENE007")):      # two actions, so two entries
        before = page.url
        page.evaluate(act, new)
        _wait(page, lambda: page.url != before, f"{new} is in the address")
    assert page.evaluate("() => history.length") == at + 2, "the case: an entry for each"
    page.evaluate("() => { history.back(); setTimeout(() => history.back(), 150); }")
    _wait(page, lambda: name.input_value() == first and page.evaluate(GENE) == gene, "both changes are taken back")
    _wait(page, lambda: page.evaluate("() => window.late") >= 2, "the page was told of the steps")
    expect_stays(lambda: name.input_value() == first and len(page.loads) == 1, "the view stands, nothing is loaded anew", page=page, seconds=1.0)
    before = page.url
    page.evaluate(RENAME, [A, "Three"])
    _wait(page, lambda: page.url != before, "the next change is in the address")


@pytest.mark.parametrize("told", ["by the browser", "late"])
def test_a_change_beside_a_fragment_that_is_no_link_gets_its_entry(page, told):
    if told == "late":
        page.add_init_script(TOLD_LATE)
    _open(page, A)
    _shows(page, A)
    held = "() => import('/static/js/utils/deeplink.js').then((m) => m.decodeViewPayload(m.parseDeepLinkLocation(location).payload)).then((v) => JSON.stringify(v))"
    name = page.locator(f'.tile[data-tile-id="{A}"] .tile-title')
    first, gene = name.input_value(), page.evaluate(GENE)
    page.evaluate("() => { location.hash = 'notes'; }")
    page.evaluate(RENAME, [A, "Renamed"])
    page.wait_for_function(VIEW)
    _wait(page, lambda: "Renamed" in page.evaluate(held), "the change is in the address")
    before = page.url
    page.evaluate(FOCUS, "GENE007")
    _wait(page, lambda: page.url != before, "the next change is in the address")
    for press, title, focus in (("#view-undo", "Renamed", gene), ("#view-undo", first, gene), ("#view-redo", "Renamed", gene), ("#view-redo", "Renamed", "GENE007")):
        page.wait_for_function("(id) => !document.querySelector(id).disabled", arg=press)
        page.locator(press).click()
        _wait(page, lambda: name.input_value() == title and page.evaluate(GENE) == focus, f"{press} shows its view")
        _wait(page, lambda: ("Renamed" in page.evaluate(held)) == (title == "Renamed") and ("GENE007" in page.evaluate(held)) == (focus == "GENE007"), "and the address names it")
    page.evaluate("() => history.back()")
    _wait(page, lambda: name.input_value() == "Renamed" and page.evaluate(GENE) == gene, "Back shows the view of its entry")
    expect_stays(lambda: name.input_value() == "Renamed" and (len(page.loads) == 1 or pytest.fail(f"loaded: {page.loads}")), "nothing is loaded anew",
                 page=page, seconds=3.0)


@pytest.mark.parametrize("told", ["by the browser", "late"])
def test_an_address_changed_before_the_page_listens_does_not_stop_its_writing(page, told):
    """In the first moment of the page: its program has begun, its history does not listen yet."""
    if told == "late":
        page.add_init_script(TOLD_LATE)
    page.add_init_script(FIRST_MOMENT)
    _open(page, A)
    page.wait_for_function("() => window.begun")
    assert page.evaluate("() => !(history.state && history.state.azPage)"), "the case: its entry has no mark yet"
    page.evaluate("() => { location.hash = 'notes'; }")
    page.evaluate("() => window.goOn()")
    page.locator(f'.tile[data-tile-id="{A}"]').wait_for()
    page.wait_for_function(VIEW)
    tile = A
    assert page.evaluate("() => history.state.azIdx || 0") == 0, "the page's first entry"
    if page.locator("#view-undo").is_enabled():      # a browser that lists the entries of the tab: the link itself stands before the fragment
        page.locator("#view-undo").click()
        _wait(page, lambda: page.url == page.links[A], "Undo leads to the link, never out of the page")
        _shows(page, A)
    before = page.url
    page.evaluate(RENAME, [tile, "Renamed"])
    _wait(page, lambda: page.url != before, "the change is in the address")
