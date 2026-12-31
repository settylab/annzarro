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


#: a change that is not written yet, Back, and `saves` looks at the view, each with a write of its own, before the page's step forward goes. `then`: it "lands";
#: a "click" of the user's or a "change" comes before it; or it goes "never". The page's limit of two seconds for it is put off otherwise: no clock decides
SAVES = """async ([saves, then, id]) => { const { Config } = await import('/static/js/config.js'), { SessionManager } = await import('/static/js/session-manager.js');
    const real = history.forward.bind(history), later = window.setTimeout.bind(window), Own = window.CompressionStream; let begun = 0;
    const set = (config) => { window.PanelManager.getPanel(id).updateConfig(config); document.dispatchEvent(new Event('change', { bubbles: true })); };
    const land = () => { real(); window.__forward = 'taken'; };
    const next = { lands: land, never() {}, click() { document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); land(); },
        change() { set({ pointOpacity: 0.37, autoPointOpacity: false }); later(land, 1500); } }[then];
    if (then !== 'never') window.setTimeout = (run, ms, ...more) => later(run, ms === 2000 ? 60000 : ms, ...more);
    history.forward = () => { history.forward = real; Config.AUTOSAVE.INTERVAL = 500; SessionManager.startAutosave(); if (then === 'never') window.__forward = 'taken';
        window.CompressionStream = function (format) { const own = new Own(format);      // a write makes one more than it uses, to see whether it can
            return { writable: own.writable, get readable() { begun += 1; if (begun === saves) later(() => { window.__begun = begun; next(); }, 50); return own.readable; } }; }; };
    set({ pointSize: 12, autoPointSize: false }); history.back(); }"""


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


@pytest.mark.parametrize("saves, then", [(1, "lands"), (2, "lands"), (3, "lands"), (2, "click"), (2, "change"), (2, "never")])
def test_a_save_while_the_step_forward_is_on_its_way_does_not_bring_the_change_back(browser, server, saves, then):  # noqa: F811
    """The view is looked at every few seconds, also between the two steps, when the change Back takes away is still on screen; each further write waits
    behind the one before. A click just before the step lands makes none of them the user's. What the user changes meanwhile is kept, and where the step
    never comes, the change is."""
    root, data = server
    page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    until(page, "() => location.hash.startsWith('#view=z1.')", timeout=30)
    _set(page, SIZE, "8")
    before, at = page.evaluate(ENTRIES)
    page.evaluate(SAVES, [saves, then, "cell-plot-A"])
    until(page, "() => window.__forward === 'taken'", timeout=20)
    shown = "() => { const c = window.PanelManager.getPanel('cell-plot-A').getConfig(); return [c.pointSize ?? null, c.pointOpacity ?? null]; }"
    if then in ("lands", "click"):
        until(page, "([at, size]) => navigation.currentEntry.index === at && window.PanelManager.getPanel('cell-plot-A').getConfig().pointSize === size", [at, before[at][0]], timeout=20)
        expect_stays(lambda: page.evaluate(ENTRIES) == [before, at], "the change is in no entry", page=page, seconds=3.0)
        return

    def kept():
        views, on = page.evaluate(ENTRIES)
        return views[on] == page.evaluate(shown) and (views[on][1] == 0.37 if then == "change" else [views[:on], on] == [before[:at], at] and views[on][0] == 12)
    until(page, f"([field, value]) => ({ENTRIES})().then(([views, on]) => views[on][field] === value)", [1, 0.37] if then == "change" else [0, 12], timeout=20)
    expect_stays(kept, "on screen and in the entry", page=page, seconds=3.0)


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


#: a change, and `way` pressed `age` ms after it by the page's own clock; __written: whether the change had an entry at the press
QUICK = """([way, age, id]) => { const n = navigation.entries().length;
    window.PanelManager.getPanel(id).updateConfig({ pointOpacity: 0.37, autoPointOpacity: false }); document.dispatchEvent(new Event('change', { bubbles: true }));
    setTimeout(() => { window.__written = navigation.entries().length > n;
        if (way === 'the button') document.getElementById('view-undo').click();
        else if (way === 'Ctrl+Z') document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', code: 'KeyZ', ctrlKey: true, bubbles: true, cancelable: true }));
        else history.back(); }, age); }"""
SHOWN = "(o) => window.PanelManager.getPanel('cell-plot-A').getConfig().pointOpacity === o"
CAN_REDO = "() => document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true'"


@pytest.mark.parametrize("age", [100, 300])
@pytest.mark.parametrize("way", ["the button", "Ctrl+Z", "the browser's Back"])
def test_undo_right_after_a_change_keeps_it_for_redo_and_the_browsers_back_does_not(browser, server, way, age):  # noqa: F811
    """As the user guide says it (share links)."""
    root, data = server
    page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    until(page, "() => location.hash.startsWith('#view=z1.')", timeout=30)
    _set(page, OPACITY, "0.5")
    page.locator(OPACITY).blur()        # in a text field Ctrl+Z is the field's own
    before, at = page.evaluate(ENTRIES)
    page.evaluate(QUICK, [way, age, "cell-plot-A"])
    until(page, "() => window.__written !== undefined")
    assert page.evaluate("() => window.__written") is False, "the change has no entry yet at the press"
    until(page, SHOWN, 0.5, timeout=20)
    if way == "the browser's Back":
        expect_stays(lambda: not page.evaluate(CAN_REDO), "nothing is there to redo", page=page, seconds=1.5)
        assert page.evaluate(ENTRIES) == [before, at]
        return
    until(page, CAN_REDO, timeout=20)
    views, now = page.evaluate(ENTRIES)
    assert now == at and views[:at + 1] == before and [v[1] for v in views[at + 1:]] == [0.37]
    page.click("#view-redo")
    until(page, SHOWN, 0.37, timeout=20)
