"""Refresh after a Back over two datasets reads the dataset that the user went back to, not the one they left.

How a user comes there: two datasets were opened one after the other; Back is pressed, and then Refresh, at once or later.

Chromium and WebKit. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.loading_helpers import view_shown
from annzarro.tests.browser.test_back_ends_the_load import MINE, STATUS, _Held, _start, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_back_past_an_ended_load import server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.test_back_then_another_dataset import ON, OPEN
from annzarro.tests.browser.test_no_step_is_lost import _asked, _wait_still
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

HELD = {"while its store is looked for": "/fingerprint", "while its cells are read": "/data/cells"}


@pytest.mark.parametrize("when", [*HELD, "at rest"])
def test_refresh_reads_the_dataset_gone_back_to(page, server, when):  # noqa: F811
    _start(page, server)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    page.wait_for_function(ON, arg="goes_small.zarr", timeout=30000)
    wait_until_settled(page)
    page.wait_for_function("() => location.search.includes('goes_small') && location.hash.startsWith('#view=z1.')", timeout=30000)
    held = _Held(page)
    if when in HELD:
        held.hold("back", lambda url: HELD[when] in url and "fixture_small" in url)
    page.evaluate("() => history.back()")
    if when in HELD:
        held.wait("back")
    else:
        page.wait_for_function(ON, arg="fixture_small.zarr", timeout=30000)
        wait_until_settled(page)
    page.evaluate("() => document.getElementById('refresh-dataset').click()")
    if when in HELD:
        held.release("back")
    page.wait_for_function(f"() => ({STATUS})() === 'open'", timeout=30000)
    wait_until_settled(page)
    print("STANDS", page.evaluate("() => [window.annzarro.getDataset().path, location.search, document.getElementById('cell-count').textContent]"))
    expect_stays(lambda: page.evaluate("() => window.annzarro.getDataset().path").endswith("fixture_small.zarr") and "fixture_small" in page.evaluate("() => location.search"),
                 "AT THE QUESTION: the dataset gone back to is open, and the address names it", page=page, seconds=2.0)
    view_shown(page, MINE)


@pytest.mark.parametrize("slow", ["the dataset left", "both datasets"])
def test_back_at_the_start_of_the_page_opens_the_other_dataset_once(page, server, slow):  # noqa: F811
    """A dataset, then another; the page is reloaded, and Back is pressed while it still opens: the first one opens, by one more load of the page."""
    _start(page, server)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    page.wait_for_function(ON, arg="goes_small.zarr", timeout=30000)
    wait_until_settled(page)
    page.wait_for_function("() => location.search.includes('goes_small') && location.hash.startsWith('#view=z1.')", timeout=30000)
    loads = []
    page.on("request", lambda one: loads.append(one.url) if one.is_navigation_request() and one.frame == page.main_frame else None)
    held = _Held(page)
    held.hold("left", lambda url: "/data/dataset_structure" in url and "goes_small" in url)
    if slow == "both datasets":
        held.hold("back", lambda url: "/data/dataset_structure" in url and "fixture_small" in url)
    page.reload(wait_until="commit")
    _wait_still(page, lambda: held.routes["left"], "the case: the dataset left is read")
    page.evaluate("() => { history.back(); }")
    if slow == "both datasets":
        _wait_still(page, lambda: held.routes["back"], "the case: the page is loaded anew and reads the dataset gone back to")
        held.release("back")
    _wait_still(page, lambda: _asked(page, ON, "fixture_small.zarr"), "the dataset gone back to is open", timeout=60)
    held.release("left")
    wait_until_settled(page)
    view_shown(page, MINE)
    expect_stays(lambda: "fixture_small" in page.evaluate("() => location.search") and page.evaluate("() => window.annzarro.getDataset().path").endswith("fixture_small.zarr"),
                 "AT THE QUESTION: the dataset of the entry before stands", page=page, seconds=2.0)
    assert len(loads) == 2, f"the user's reload and one more, never a circle: {loads}"


def test_an_undo_to_a_dataset_that_does_not_open_leaves_the_entries_alone(page, server):  # noqa: F811
    """Two datasets and a gene searched in the second; one Undo, so that Forward is there; the next Undo leads to the first dataset, which cannot be read now."""
    _start(page, server)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    page.wait_for_function(ON, arg="goes_small.zarr", timeout=30000)
    wait_until_settled(page)
    page.wait_for_function("() => location.search.includes('goes_small') && location.hash.startsWith('#view=z1.')", timeout=30000)
    state = "() => [history.state.azIdx, history.length, location.href]"
    here = page.evaluate(state)
    page.evaluate("""async () => { document.dispatchEvent(new Event('change', { bubbles: true }));
        const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene(DataManager.getGenes()[1]); }""")
    page.wait_for_function("(at) => history.state.azIdx === at + 1", arg=here[0], timeout=30000)
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click("#view-undo")
    page.wait_for_function("(at) => history.state.azIdx === at", arg=here[0], timeout=30000)
    wait_until_settled(page)
    stands = page.evaluate(state)
    page.route("**/data/dataset_structure**", lambda route: route.fulfill(status=503, json={"error": "made up"}))
    page.wait_for_function("() => !document.getElementById('view-undo').disabled")
    page.click("#view-undo")
    page.wait_for_function("() => document.body.innerText.includes('not opened')", timeout=30000)
    page.wait_for_function("(at) => history.state.azIdx === at", arg=here[0], timeout=30000)
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(state) == stands, "AT THE QUESTION: no entry more, and the address is the same", page=page, seconds=2.0)
    assert page.locator("#view-redo").is_enabled(), "Forward is still there"


#: whether the store in the address is named with its cells
WHOLE = """async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
    return !!(link && link.payload && ((await deep.decodeViewPayload(link.payload)).store?.fp?.cells)); }"""


def test_an_opening_canceled_by_its_button_leaves_no_entry(page, server):  # noqa: F811
    """The user chooses another dataset, thinks better of it and presses Cancel in the dataset bar, and nothing else."""
    _start(page, server)
    page.wait_for_function("() => history.state && history.state.azPage")
    # The user has copied a link and then changed a setting. The names' mark is known from the first and written with the second; else the row
    # would take the mark, which the page adds by itself at its next question, for a change of the entry.
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js');
        await (await import('/static/js/utils/store-identity.js')).settleStore(DataManager.getCurrentDataset(), 5000); }""")
    at = page.evaluate("() => history.state.azIdx || 0")
    page.evaluate("""() => { document.dispatchEvent(new Event('change', { bubbles: true }));
        const plot = window.PanelManager.getActivePanels().find((one) => one.getId().startsWith('cell-plot')); plot.updateConfig({ fontSize: 18 }); }""")
    page.wait_for_function("(at) => history.state.azIdx === at + 1", arg=at, timeout=30000)      # the setting has its entry
    _wait_still(page, lambda: _asked(page, WHOLE), "the case: the address has all that the page adds to it by itself, the fingerprint of the cells' names last")
    held, state = _Held(page), "() => [history.state.azIdx || 0, location.href]"
    held.hold("other", lambda url: "/api/" in url and "goes_small" in url)      # the dataset is being looked at: the bar's line has its Cancel then
    stands = page.evaluate(state)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    held.wait("other")
    print("LINE", page.evaluate("() => document.getElementById('load-progress').innerText"))
    page.locator("#load-progress .az-wait button").click()
    page.wait_for_function(ON, arg="fixture_small.zarr", timeout=30000)
    held.release("other")
    wait_until_settled(page)
    expect_stays(lambda: page.evaluate(state) == stands, "AT THE QUESTION: the entry on screen, its address as before, and no entry more", page=page, seconds=2.0)
    print("REDO", page.locator("#view-redo").get_attribute("title"))
    view_shown(page, MINE)


def test_refresh_within_an_undo_of_the_same_dataset_does_not_wait_for_its_plots(page, server):  # noqa: F811
    """The user presses Undo, a plot's values do not come, and they press Refresh: what the button is for."""
    _start(page, server)
    page.wait_for_function("() => history.state && history.state.azPage")
    at = page.evaluate("() => history.state.azIdx || 0")
    page.evaluate("""() => { document.dispatchEvent(new Event('change', { bubbles: true }));
        const plot = window.PanelManager.getActivePanels().find((one) => one.getId().startsWith('cell-plot')); plot.updateConfig({ fontSize: 18 }); }""")
    page.wait_for_function("(at) => history.state.azIdx === at + 1", arg=at, timeout=30000)
    wait_until_settled(page)
    page.evaluate("async () => { (await import('/static/js/data-manager.js')).DataManager.clearCache(); }")
    held = _Held(page)
    held.hold("values", lambda url: "/data/obsm" in url or "/data/layer" in url or "/data/obs?" in url)
    page.click("#view-undo")
    held.wait("values")
    asked = []
    page.on("request", lambda one: asked.append(one.url) if one.method == "POST" or "dataset_structure" in one.url else None)
    page.evaluate("() => document.getElementById('refresh-dataset').click()")
    page.wait_for_function("() => document.getElementById('cell-count').textContent.trim() === '-' || document.body.innerText.includes('Refresh waits')", timeout=10000)
    assert "Refresh waits" not in page.inner_text("body"), "AT THE QUESTION: the dataset on screen is read again at once"
    _until(page, lambda: asked, "the server is asked to read the dataset again, the plot's values still held")
    held.release("values")
    wait_until_settled(page)
    view_shown(page, MINE)


def test_refresh_says_that_it_waits_when_the_dataset_gone_back_to_is_not_found(page, server):  # noqa: F811
    """Back over two datasets, the look for the first one hangs, and the user presses Refresh. No file goes out while it waits; once it has given up, files go out as before."""
    waits = "async () => (await import('/static/js/utils/settle-bus.js')).workUnderWay().includes('the Refresh')"
    _start(page, server)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    page.wait_for_function(ON, arg="goes_small.zarr", timeout=30000)
    wait_until_settled(page)
    page.wait_for_function("() => location.search.includes('goes_small') && location.hash.startsWith('#view=z1.')", timeout=30000)
    held = _Held(page)
    held.hold("back", lambda url: "/fingerprint" in url and "fixture_small" in url)
    page.evaluate("() => history.back()")
    held.wait("back")
    page.evaluate("() => document.getElementById('refresh-dataset').click()")
    page.wait_for_selector(".notification:has-text('Refresh waits')", timeout=5000)
    assert page.evaluate(waits), "a Refresh that waits is under way: Export, Copy and the CSV files are refused"
    page.wait_for_selector(".notification:has-text('Not refreshed')", timeout=45000)
    page.wait_for_selector(".notification:has-text('Refresh waits')", state="detached", timeout=5000)
    assert page.evaluate("() => window.annzarro.getDataset().path").endswith("goes_small.zarr"), "the dataset on screen stands"
    assert not page.evaluate(waits), "a Refresh that has given up holds no file back"
    held.release("back")
    page.wait_for_function(ON, arg="fixture_small.zarr", timeout=30000)
    wait_until_settled(page)
    view_shown(page, MINE)


def _until(page, condition, what):  # noqa: F811
    for _ in range(600):
        if condition():
            return
        page.evaluate("() => new Promise((done) => requestAnimationFrame(done))")
    raise AssertionError(what)
