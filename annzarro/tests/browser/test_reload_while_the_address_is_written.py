"""A reload that begins before a change is in the address: the page writes it while the browser waits for the server's answer, and the page that comes then has
an older address and no history state. It stands on its own place in the history all the same: Undo is there and goes one view back.

It comes about by itself when a user changes something, reloads within some 0.4 s and the server answers late. The answer is held by the browser here until the
page has written; the second and third row rewrite the entry from a script, for a rewrite of the page's own does not fall into that moment every time.
"""
import pytest

from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, _link, _menu, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_for_late_errors, wait_until_settled

playwright = pytest.importorskip("playwright.sync_api")

PLAIN = {"type": "none", "key": "", "column": ""}
CHANGE = """([id, size]) => { window.PanelManager.getPanel(id).updateConfig({ fontSize: size }); document.dispatchEvent(new Event('change', { bubbles: true })); return window.PanelManager.getPanel(id).refreshPlot(); }"""
STANDS = """(id) => ({ number: (history.state || {}).azIdx ?? null, place: window.navigation ? navigation.currentEntry.index : null, size: window.PanelManager.getPanel(id)?.getConfig().fontSize,
    undo: document.getElementById('view-undo').getAttribute('aria-disabled') !== 'true' })"""
NO_LIST = "Object.defineProperty(window, 'navigation', { value: undefined, configurable: true });"
#: the entry on screen has another address each time, as long as the page stands
REWRITTEN = """() => { const own = location.hash; let n = 0; const one = () => { n += 1; history.replaceState(history.state, '', `${own}&n=${n}`); if (n < 60) setTimeout(one, 10); }; setTimeout(one, 30); }"""


@pytest.fixture
def page(server):  # noqa: F811
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            # WebKit names each request that a reload cuts off as an error of the page
            cut = "due to access control checks" if _engine(page) == "webkit" else None
            errors = [e for e in errors if not (cut and cut in e)]
            assert not errors, errors
        finally:
            browser.close()


def _engine(page):
    return page.context.browser.browser_type.name


def _stands(page):
    return page.evaluate(STANDS, A)


def _drawn(page):
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    page.wait_for_function("() => (history.state || {}).azPage", timeout=30000)
    wait_until_settled(page)


def _three_views(page, server):  # noqa: F811
    """A plot whose text has size 11, 17, 21: the places 0, 1, 2."""
    page.goto(_link(server, _cfgs({"color": PLAIN, "fontSize": 11}, {"color": PLAIN})))
    _drawn(page)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    for number, size in ((1, 17), (2, 21)):
        page.evaluate(CHANGE, [A, size])
        _wait(page, lambda: _stands(page)["number"] == number, "the change has its entry")
        wait_until_settled(page)


def _reloaded(page, act):
    """`act`, then a reload whose answer comes once the address on screen is another one, or after 3 s: some browsers let no page write then."""
    held = []
    page.route(lambda url: "dataset_path=" in url, lambda route: held.append(route) if route.request.is_navigation_request() else route.continue_())
    act()
    with page.expect_request(lambda request: request.is_navigation_request()):
        page.evaluate("() => { window.__old = true; setTimeout(() => location.reload(), 0); }")
    # from here on nothing is asked of the page: it is being left
    asked_at = page.url
    try:
        page.wait_for_url(lambda url: url != asked_at, wait_until="commit", timeout=3000)
    except playwright.TimeoutError:
        pass
    held[0].continue_()
    page.unroute_all(behavior="ignoreErrors")
    page.wait_for_function("() => !window.__old", timeout=60000)
    _drawn(page)


def test_a_change_typed_just_before_a_reload_leaves_the_page_at_its_place(page, server):  # noqa: F811
    """How the user came there: the size typed into its own field, Enter, and the reload at once."""
    _three_views(page, server)
    _menu(page, A, "text")

    def typed():
        page.fill(f"#font-size-{A}", "26")
        page.press(f"#font-size-{A}", "Enter")
    _reloaded(page, typed)
    stands = _stands(page)
    assert stands["number"] == stands["place"] and stands["undo"], stands
    page.click("#view-undo")
    _wait(page, lambda: _stands(page)["place"] == stands["place"] - 1, "Undo goes one entry back")
    assert _stands(page)["number"] == stands["number"] - 1


@pytest.mark.parametrize("has_list", [True, False], ids=["as the browser is", "without the Navigation API"])
def test_an_entry_rewritten_while_the_page_is_reloaded_keeps_its_number(page, server, has_list):  # noqa: F811
    if not has_list:
        page.add_init_script(NO_LIST)
    _three_views(page, server)
    _reloaded(page, lambda: page.evaluate(REWRITTEN))
    stands = _stands(page)
    assert (stands["number"], stands["size"]) == (2, 21), stands
    # WebKit takes the entries before this one for another document's from then on: a step onto them changes the address and not the plot
    if not has_list and _engine(page) != "webkit":
        assert stands["undo"], "the two views before it are there"
        page.click("#view-undo")
        _wait(page, lambda: page.evaluate("() => !!window.PanelManager") and _stands(page)["size"] == 17, "Undo shows the view before")
