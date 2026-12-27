"""Back pressed while a change is still being written: the page steps forward again to undo that change, and the browser may take long for the step.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: E402,F401
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.loading_helpers import make_link, start_server  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.ui_helpers import wait_for_open  # noqa: E402

SIZE, OPACITY = "#point-size-input-cell-plot-A", "#point-opacity-input-cell-plot-A"
#: [size, opacity] of the Cell Plot in each entry of the tab, and the entry the page stands on
ENTRIES = """async () => { const { decodeViewPayload } = await import('/static/js/utils/deeplink.js'); const views = [];
    for (const e of navigation.entries()) { const v = await decodeViewPayload(new URL(e.url).hash.slice(6)); const c = v.layout.panelConfigs['cell-plot-A'];
        views.push([c.pointSize ?? null, c.pointOpacity ?? null]); }
    return [views, navigation.currentEntry.index]; }"""
#: the page's next step forward comes after `ms` (null: never); the compression of what is written waits for __open
HELD = """(ms) => { const real = history.forward.bind(history);
    history.forward = () => { window.__forward = 'asked'; history.forward = real; if (ms !== null) setTimeout(() => { real(); window.__forward = 'taken'; }, ms); };
    const Own = window.CompressionStream, gate = new Promise((r) => { window.__open = r; });
    window.CompressionStream = function (f) { window.__writing = true; const c = new Own(f);
        return { writable: c.writable, readable: c.readable.pipeThrough(new TransformStream({ async transform(chunk, to) { await gate; to.enqueue(chunk); } })) }; }; }"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


def _set(page, field, value):
    n = len(page.evaluate(ENTRIES)[0])
    page.locator(field).fill(value)
    page.locator(field).press("Enter")
    until(page, "(n) => navigation.entries().length > n", n, timeout=20)


@pytest.mark.parametrize("ms", [3000, None], ids=["late", "never"])
def test_a_late_step_forward_writes_over_no_entry(browser, server, ms):  # noqa: F811
    """The change is an entry of its own after the one the page stands on. The entry that was ahead is gone, as after any change made after a step back."""
    root, data = server
    page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    until(page, "() => location.hash.startsWith('#view=z1.')", timeout=30)
    _set(page, OPACITY, "0.5")
    _set(page, SIZE, "8")
    (*before, (eight, _)), at = page.evaluate(ENTRIES)
    assert at == len(before)
    page.evaluate(HELD, ms)
    page.locator(SIZE).fill("12")
    page.locator(SIZE).press("Enter")
    until(page, "() => window.__writing", timeout=20)
    page.evaluate("() => { history.back(); setTimeout(window.__open, 200); }")
    until(page, "() => window.__forward === 'asked'", timeout=20)
    if ms is not None:
        until(page, "() => window.__forward === 'taken'", timeout=20)
    until(page, "(at) => navigation.currentEntry.index === at", at, timeout=20)
    after = page.evaluate(ENTRIES)
    twelve = after[0][-1][0]
    assert after == [[*before, [twelve, 0.5]], at] and twelve > eight, (before, after)
    expect_stays(lambda: page.evaluate(ENTRIES) == after, "nothing is written over it later", page=page, seconds=3.0)
    # the step is over for the page too, and said to nobody: Undo goes on from here
    assert page.locator("#view-undo").get_attribute("aria-disabled") != "true" and not page.get_by_text("View not restored").count()
    page.go_back()
    until(page, "(size) => window.PanelManager.getPanel('cell-plot-A').getConfig().pointSize === size", before[-1][0], timeout=20)
    assert page.evaluate(ENTRIES)[0][:len(before)] == before


def test_a_save_while_the_step_forward_is_on_its_way_does_not_bring_the_change_back(browser, server):  # noqa: F811
    """The view is looked at every few seconds, also between the two steps, when the change Back takes away is still on screen."""
    root, data = server
    page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    until(page, "() => location.hash.startsWith('#view=z1.')", timeout=30)
    _set(page, SIZE, "8")
    before = page.evaluate(ENTRIES)
    eight = before[0][-1][0]
    # the look comes half a second after Back, the step forward after 1.4 s: within the two seconds the page waits for it
    page.evaluate("""async () => { const { Config } = await import('/static/js/config.js'), { SessionManager } = await import('/static/js/session-manager.js');
        Config.AUTOSAVE.INTERVAL = 500; const real = history.forward.bind(history);
        history.forward = () => { history.forward = real; SessionManager.startAutosave(); setTimeout(() => { real(); window.__forward = 'taken'; }, 1400); };
        window.PanelManager.getPanel('cell-plot-A').updateConfig({ pointSize: 12, autoPointSize: false });
        document.dispatchEvent(new Event('change', { bubbles: true })); history.back(); }""")
    until(page, "() => window.__forward === 'taken'", timeout=20)
    until(page, "([at, size]) => navigation.currentEntry.index === at && window.PanelManager.getPanel('cell-plot-A').getConfig().pointSize === size", [before[1], eight], timeout=20)
    expect_stays(lambda: page.evaluate(ENTRIES) == before, "the change is in no entry", page=page, seconds=3.0)


def test_what_the_user_changes_while_the_step_forward_is_on_its_way_is_kept(browser, server):  # noqa: F811
    """A change half a second after Back, the step landing 1.4 s after that. (One made less than 0.4 s before the landing, its write not begun, goes with the step.)"""
    root, data = server
    page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    until(page, "() => location.hash.startsWith('#view=z1.')", timeout=30)
    _set(page, SIZE, "8")
    page.evaluate("""() => { const real = history.forward.bind(history);
        const set = (config) => { window.PanelManager.getPanel('cell-plot-A').updateConfig(config); document.dispatchEvent(new Event('change', { bubbles: true })); };
        history.forward = () => { history.forward = real; setTimeout(() => set({ pointOpacity: 0.37, autoPointOpacity: false }), 500); setTimeout(() => { real(); window.__forward = 'taken'; }, 1900); };
        set({ pointSize: 12, autoPointSize: false }); history.back(); }""")
    until(page, "() => window.__forward === 'taken'", timeout=20)
    kept = f"({ENTRIES})().then(([views, at]) => views[at][1] === 0.37 && window.PanelManager.getPanel('cell-plot-A').getConfig().pointOpacity === 0.37)"
    until(page, f"() => {kept}", timeout=20)
    expect_stays(lambda: page.evaluate(f"() => {kept}"), "on screen and in the address", page=page, seconds=3.0)
    page.reload()
    wait_for_open(page)
    until(page, "() => window.PanelManager.getPanel('cell-plot-A').getConfig().pointOpacity === 0.37", timeout=30)


@pytest.mark.parametrize("ms", [1000, None], ids=["late", "never"])
def test_a_second_back_while_the_step_forward_is_on_its_way_keeps_every_entry(browser, server, ms):  # noqa: F811
    """The second Back lands where the page asked for no step: it is the user's own, and the change the first took away is written nowhere."""
    root, data = server
    page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    until(page, "() => location.hash.startsWith('#view=z1.')", timeout=30)
    _set(page, OPACITY, "0.5")
    _set(page, SIZE, "8")
    before, at = page.evaluate(ENTRIES)
    page.evaluate(HELD, ms)
    page.locator(SIZE).fill("12")
    page.locator(SIZE).press("Enter")
    until(page, "() => window.__writing", timeout=20)
    page.evaluate("() => { history.back(); }")
    until(page, "() => window.__forward === 'asked'", timeout=20)
    page.evaluate("() => { history.back(); }")
    until(page, "(at) => navigation.currentEntry.index === at", at - 2, timeout=20)
    page.evaluate("() => window.__open()")
    # where the step comes after all, the page stands one entry on: at the view before the change, less one, as two Backs mean it
    ends = at - 2 if ms is None else at - 1
    shown = "([size, opacity]) => { const c = window.PanelManager.getPanel('cell-plot-A').getConfig(); return (c.pointSize ?? null) === size && (c.pointOpacity ?? null) === opacity; }"
    until(page, "(at) => navigation.currentEntry.index === at", ends, timeout=20)
    until(page, shown, before[ends], timeout=20)
    expect_stays(lambda: page.evaluate(ENTRIES) == [before, ends], "every entry is as it was", page=page, seconds=3.0)
    page.locator("#view-redo").click()
    until(page, shown, before[ends + 1], timeout=20)
    assert page.evaluate(ENTRIES) == [before, ends + 1]
