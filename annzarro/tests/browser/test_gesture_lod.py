"""The gesture-time preview of a large plot (plotly-explore-083.md section 8, B4), in a real browser.

The committed 200-cell fixture served with ``ui.defaults.large_plot_points`` 100, so all 200 cells draw large. The preview's minimum and
budget are Config's (``LOD_MIN_POINTS`` 100, ``LOD_BUDGET`` 50: stride 4 for 200 points), set by the test, which binds the preview to the
drawn plot. Nothing waits a fixed time: every wait is on the state in ``data-az-lod``.

1. A held pan is a preview: the state is ``preview`` and the badge says so while the button is down; the plot box, the strip box and the
   strip's HTML are the same before, during and after it, and after release the plot draws in full once (``fullDraws`` up by one).
2. A wheel tick previews and settles; a mode bar zoom and a box zoom never preview.
3. An export started mid-drag draws in full first; the preview's strip tag stands the whole time.
4. Under the minimum there is no tag and no preview; with the scene's hooks missing the plot still pans and has no tag.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.test_gl_scene import DRAWN, GD, TILE, _link  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

STRIP = TILE + " .plot-status"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, config="ui:\n  defaults:\n    large_plot_points: 100\n")
    yield root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


def _bind(page, server, minimum=100, budget=60):
    """Open the plot, set the constants, bind the preview (the page's own binding ran with the real ones and found 200 points under 4M)."""
    root, store = server
    page.goto(_link(root, store))
    until(page, DRAWN, [GD, True], timeout=60)
    assert page.evaluate("(g) => document.querySelector(g).dataset.azLod", GD) == "off", "200 points are under the real minimum"
    return page.evaluate("""async ([g, min, budget]) => {
        const { Config } = await import('/static/js/config.js');
        Config.DEFAULTS.LOD_MIN_POINTS = min; Config.DEFAULTS.LOD_BUDGET = budget;
        const host = await import('/static/js/panels/plot-utilities/gesture-lod-host.js');
        const gd = document.querySelector(g);
        await Plotly.relayout(gd, { dragmode: 'pan' });
        return !!host.attachGestureLod(gd);
    }""", [GD, minimum, budget])


STATE = "(g) => document.querySelector(g).dataset.azLod"
COUNTERS = "(g) => { const l = document.querySelector(g).__azLod; return l ? { stride: l.stride, previews: l.previews, fullDraws: l.fullDraws, total: l.total } : null; }"
BOXES = """([g, s]) => { const r = (e) => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; };
    return { plot: r(document.querySelector(g)), strip: r(document.querySelector(s)), html: document.querySelector(s).innerHTML }; }"""
BADGE = "(g) => { const b = document.querySelector(g + ' .az-lod-badge'); return b ? { hidden: b.hidden, text: b.textContent } : null; }"


def _center(page):
    return page.evaluate("(g) => { const b = document.querySelector(g + ' .nsewdrag').getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }", GD)


def test_a_held_pan_is_a_preview_and_nothing_on_the_page_moves(page, server):
    assert _bind(page, server)
    assert page.evaluate(STATE, GD) == "ready"
    before = page.evaluate(BOXES, [GD, STRIP])
    c0 = page.evaluate(COUNTERS, GD)
    assert c0["stride"] == 4 and c0["total"] == 203, c0      # 200 cells and the legend's three one-point traces
    assert page.evaluate(BADGE, GD)["hidden"] is True
    assert "Preview while moving" in before["html"], "the strip's tag stands from the draw on"
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 40, y + 10, steps=4)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    badge = page.evaluate(BADGE, GD)
    assert badge == {"hidden": False, "text": "Preview: every 4th cell"}, badge
    during = page.evaluate(BOXES, [GD, STRIP])
    assert during == before, "the plot box, the strip box and the strip's HTML are those of before the drag"
    page.mouse.up()
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'ready'", GD, timeout=30)
    after = page.evaluate(BOXES, [GD, STRIP])
    assert after == before
    c1 = page.evaluate(COUNTERS, GD)
    assert c1["previews"] == c0["previews"] + 1 and c1["fullDraws"] == c0["fullDraws"] + 1, (c0, c1)
    # the badge is fading (still there, class set), then hidden after its 200 ms
    until(page, "(g) => document.querySelector(g + ' .az-lod-badge').hidden", GD, timeout=30)
    assert page.evaluate(BADGE, GD)["hidden"] is True


def _badge_after_settle(page):
    """Settle a preview and report, per animation frame, the badge's classes and opacity until it is hidden."""
    return page.evaluate("""async (g) => {
        const gd = document.querySelector(g);
        const badge = gd.querySelector('.az-lod-badge');
        gd.__azLod.settle();
        const t0 = performance.now();
        const seen = [];
        while (!badge.hidden && performance.now() - t0 < 3000) {
            seen.push({ out: badge.classList.contains('az-lod-badge--out'), opacity: Number(getComputedStyle(badge).opacity) });
            await new Promise((r) => requestAnimationFrame(r));
        }
        return { seen, ms: performance.now() - t0, hidden: badge.hidden, out: badge.classList.contains('az-lod-badge--out') };
    }""", GD)


def test_the_badge_fades_out_in_200_ms(page, server):
    assert _bind(page, server)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 40, y + 10, steps=4)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    until(page, "(g) => Number(getComputedStyle(document.querySelector(g + ' .az-lod-badge')).opacity) > 0.8", GD, timeout=30)
    got = _badge_after_settle(page)
    assert got["hidden"] and not got["out"]
    assert got["seen"] and all(s["out"] for s in got["seen"]), "while it fades the badge carries the out class"
    assert 150 <= got["ms"] <= 600, got["ms"]
    assert min(s["opacity"] for s in got["seen"]) < 0.85, "the opacity moved while it faded"
    page.mouse.up()


def test_a_preview_that_starts_again_keeps_the_fading_badge(page, server):
    assert _bind(page, server)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 40, y + 10, steps=4)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    page.evaluate("(g) => document.querySelector(g).__azLod.settle()", GD)
    page.mouse.move(x + 60, y + 20, steps=4)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    # the pan goes on for longer than the fade: the earlier timer must not hide the badge of the preview that began after it
    t0 = page.evaluate("() => performance.now()")
    k = 0
    while page.evaluate("(t) => performance.now() - t", t0) < 450:
        k += 1
        page.mouse.move(x + 60 + (k % 40), y + 20 + (k % 7), steps=2)
        b = page.evaluate("(g) => { const b = document.querySelector(g + ' .az-lod-badge'); return { hidden: b.hidden, out: b.classList.contains('az-lod-badge--out') }; }", GD)
        assert b == {"hidden": False, "out": False}, (k, b)
    assert k > 3
    page.mouse.up()


def test_under_reduced_motion_the_badge_goes_at_once(page, server):
    page.emulate_media(reduced_motion="reduce")
    assert _bind(page, server)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 40, y + 10, steps=4)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    page.evaluate("(g) => document.querySelector(g).__azLod.settle()", GD)
    assert page.evaluate(BADGE, GD)["hidden"] is True, "no fade: hidden in the same turn the preview ends"
    page.mouse.up()


def test_a_wheel_tick_previews_only_where_the_wheel_zooms(page, server):
    # the app's plots have no scroll zoom (Plotly's default for a cartesian plot): a wheel tick moves no view, so it is no preview;
    # with scroll zoom on (a plot a later version zooms by the wheel) the same range updates arm it, which this test turns on
    assert _bind(page, server)
    x, y = _center(page)
    page.mouse.move(x, y)
    c0 = page.evaluate(COUNTERS, GD)
    page.mouse.wheel(0, -120)
    waits.expect_stays(lambda: page.evaluate(COUNTERS, GD)["previews"] == c0["previews"], "no scroll zoom: no view moved, so no preview", page=page)
    page.evaluate("(g) => { document.querySelector(g)._context._scrollZoom = { cartesian: true }; }", GD)
    before = page.evaluate(BOXES, [GD, STRIP])
    page.mouse.wheel(0, -120)
    until(page, "(g) => { const l = document.querySelector(g).__azLod; return l.previews === %d && l.fullDraws === %d; }" % (c0["previews"] + 1, c0["fullDraws"] + 1), GD, timeout=30)
    assert page.evaluate(STATE, GD) == "ready"
    assert page.evaluate(BOXES, [GD, STRIP]) == before


def test_a_mode_bar_zoom_and_a_box_zoom_never_preview(page, server):
    assert _bind(page, server)
    c0 = page.evaluate(COUNTERS, GD)
    # the mode bar's zoom in
    page.hover(GD)
    page.click(f"{GD} .modebar-btn[data-attr='zoom'][data-val='in']")
    # a box zoom: the drag draws a box and changes no range until it is released
    page.evaluate("async (g) => { await Plotly.relayout(document.querySelector(g), { dragmode: 'zoom' }); }", GD)
    x, y = _center(page)
    page.mouse.move(x - 30, y - 30)
    page.mouse.down()
    page.mouse.move(x + 30, y + 30, steps=4)
    assert page.evaluate(STATE, GD) == "ready", "a box zoom is not a preview while it is dragged"
    page.mouse.up()
    until(page, "(g) => document.querySelector(g)._fullLayout.xaxis.range[0] > -1e9", GD, timeout=30)
    assert page.evaluate(STATE, GD) == "ready"
    assert page.evaluate(COUNTERS, GD)["previews"] == c0["previews"]


def test_an_export_started_in_a_drag_draws_in_full_first(page, server):
    assert _bind(page, server)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 30, y + 5, steps=3)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    full = page.evaluate(COUNTERS, GD)["fullDraws"]
    page.evaluate("async (g) => { const m = await import('/static/js/utils/panel-surface.js'); await m.exportWithCoverage(document.querySelector(g), async () => 'x'); }", GD)
    assert page.evaluate(COUNTERS, GD)["fullDraws"] == full + 1, "the export drew the plot in full before it read it"
    assert page.evaluate(STATE, GD) == "ready"
    page.mouse.up()


def test_under_the_minimum_there_is_no_preview_and_no_tag(page, server):
    assert not _bind(page, server, minimum=1000)
    assert page.evaluate(STATE, GD) == "off"
    assert "Preview while moving" not in page.evaluate("(s) => document.querySelector(s).innerHTML", STRIP)
    page.evaluate("""async (g) => { const { Config } = await import('/static/js/config.js'); Config.DEFAULTS.LOD_MIN_POINTS = 0;
        const host = await import('/static/js/panels/plot-utilities/gesture-lod-host.js');
        return !!host.attachGestureLod(document.querySelector(g)); }""", GD)
    assert page.evaluate(STATE, GD) == "off", "a minimum of 0 is the administrator's off switch"


def test_without_the_scenes_hooks_the_plot_still_pans_and_has_no_tag(page, server):
    root, store = server
    page.goto(_link(root, store))
    until(page, DRAWN, [GD, True], timeout=60)
    bound = page.evaluate("""async (g) => {
        const { Config } = await import('/static/js/config.js'); Config.DEFAULTS.LOD_MIN_POINTS = 100; Config.DEFAULTS.LOD_BUDGET = 50;
        const gd = document.querySelector(g);
        await Plotly.relayout(gd, { dragmode: 'pan' });
        const host = await import('/static/js/panels/plot-utilities/gesture-lod-host.js');
        // the scene is not what utils/gl-scene.js needs (it asks for Plotly's restyle): the preview is off
        const restyle = Plotly.restyle;
        Plotly.restyle = undefined;
        try { return !!host.attachGestureLod(gd); } finally { Plotly.restyle = restyle; }
    }""", GD)
    assert bound is False
    assert page.evaluate(STATE, GD) == "off"
    assert "Preview while moving" not in page.evaluate("(s) => document.querySelector(s).innerHTML", STRIP)
    was = page.evaluate("(g) => document.querySelector(g)._fullLayout.xaxis.range.slice()", GD)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y, steps=4)
    page.mouse.up()
    until(page, "([g, was]) => document.querySelector(g)._fullLayout.xaxis.range[0] !== was[0]", [GD, was], timeout=30)
    assert page.evaluate(STATE, GD) == "off"


# every reader of a plot's canvases, as the page runs it: the Export menu and the API (exportImageData, shown and full), the
# modebar camera, copy to the clipboard, and the SVG of the plot as shown. The page has no thumbnails of plots (a saved panel
# set and the autosave hold configuration only), so these are all of them. Each is a function of (graph, plot-export, plot menu).
READERS = ["export_shown", "export_full", "snapshot_svg", "camera", "clipboard"]
RUN = """{
    export_shown: (gd, m) => m.exportImageData(gd, 'shown', { format: 'png' }),
    export_full: (gd, m) => m.exportImageData(gd, 'full', { format: 'svg', width: 400, height: 300 }),
    snapshot_svg: (gd, m) => m.snapshotSvg(gd),
    camera: (gd) => { const b = gd.querySelector('.modebar-btn[data-title="Download plot as a png"]'); if (!b) throw new Error('no camera button'); b.click(); },
    clipboard: (gd, m, a) => a.copyPlotToClipboard(gd, {}),
}"""


@pytest.mark.parametrize("reader", READERS)
def test_every_reader_of_the_canvases_draws_in_full_first(page, server, reader):
    assert _bind(page, server)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 30, y + 5, steps=3)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    # only microtasks pass between the reader and the look: the clock's own 150 ms settle cannot be what is seen
    seen = page.evaluate("""async ([g, name]) => {
        const readers = %s;
        const m = await import('/static/js/utils/plot-export.js');
        const a = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js');
        const gd = document.querySelector(g);
        const l = () => gd.__azLod;
        if (l().stride < 2 || gd.dataset.azLod !== 'preview') return { drawn: -1, state: gd.dataset.azLod };
        const before = l().fullDraws;
        const run = readers[name](gd, m, a);
        for (let i = 0; i < 30; i++) await Promise.resolve();
        const during = { drawn: l().fullDraws - before, state: gd.dataset.azLod };
        try { await run; } catch (e) { /* a download or the clipboard may be refused here; the draw is what is tested */ }
        return during;
    }""" % RUN, [GD, reader])
    assert seen == {"drawn": 1, "state": "ready"}, "%s read the canvases while they held a preview frame (%s)" % (reader, seen)
    page.mouse.up()
