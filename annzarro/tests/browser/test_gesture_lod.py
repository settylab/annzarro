"""A large plot's level of detail (fork-perf-083 proposal B: the Plotly fork's layout.lod draws it, the app says it), in a real browser.

The committed 200-cell fixture served with ``ui.defaults.large_plot_points`` 100, so all 200 cells draw large. The level of detail's
minimum, budget and settle time are Config's (``LOD_MIN_POINTS`` 100, ``LOD_BUDGET`` 60: stride 4 for about 200 points; a settle of
1.5 s so a test sees the preview), set by the test before the plot is drawn again. Nothing waits a fixed time: every wait is on the state
the app shows in ``data-az-lod``, and every state the plot passes through is recorded as it is set.

1. The open previews (strip "Drawing all points…", badge "Preview: every 4th cell") and then draws the full picture (no tag, no badge).
2. A held pan previews and refines after the release; nothing on the page moves.
3. A one-off edit of a fully drawn plot (a colour in the scene or by a restyle, a point size) holds: ``stale`` then ``full``, never a
   preview, and no strided draw is issued; "Updating…" is in the strip while it holds.
4. Dragging the point size slider previews (``layout.lod.edits`` is 'preview' while the pointer drags it, 'hold' after).
5. A group hidden with the legend goes through ``scene.setHidden``: the group is in ``scene.hidden``, the plot holds, the visible points
   (``total``) lose that group.
6. Every reader of the canvases (exports, copy, camera) draws the full picture first; the badge fades; under the minimum nothing shows.

Retired from B4 (the app's gesture clock, which the fork replaces): a mode bar zoom and a box zoom "never preview" (the operator decided
that zooms preview, proposal-B section 10), and the arming of the preview by pointer and wheel listeners (the fork previews any draw with
a new range; a wheel that moves no view draws nothing, which test 2b still checks).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.test_gl_scene import DRAWN, GD, TILE, _link  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

STRIP = TILE + " .plot-status"
PID = "cell-plot-a"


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
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


# every state the plot passes through, as it is set (a MutationObserver on data-az-lod of the graph div)
WATCH = """(g) => { const gd = document.querySelector(g); window.__lodSeen = [];
    const note = () => window.__lodSeen.push(gd.dataset.azLod || null);
    if (window.__lodWatch) window.__lodWatch.disconnect();
    window.__lodWatch = new MutationObserver(note); window.__lodWatch.observe(gd, { attributes: true, attributeFilter: ['data-az-lod'] }); }"""
SEEN = "() => window.__lodSeen.slice()"
# every state the fork reports from now on, and the strip's text as the app has just set it (the app's listener runs first)
EVENTS = """(g) => { const gd = document.querySelector(g); const strip = gd.closest('.tile').querySelector('.plot-status');
    window.__lodEvents = []; window.__lodStrip = []; window.__lodSaid = [];
    const said = () => Array.from(gd.closest('.tile').querySelectorAll('[aria-live]:not([aria-live="off"])')).map((n) => n.textContent).join(' | ');
    if (!gd.__azEvents) { gd.__azEvents = true;
        gd.on('plotly_lod', (e) => { window.__lodEvents.push(e.state); window.__lodStrip.push([e.state, strip.textContent]);
            window.__lodSaid.push([e.state, said()]); }); } }"""
STATE = "(g) => document.querySelector(g).dataset.azLod"
COUNTERS = """(g) => { const l = document.querySelector(g).__azLod; return l ? { state: l.state, stride: l.stride, total: l.total, shown: l.shown,
    previews: l.previews, stales: l.stales, fullDraws: l.fullDraws } : null; }"""
BOXES = """([g, s]) => { const r = (e) => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; };
    return { plot: r(document.querySelector(g)), strip: r(document.querySelector(s)) }; }"""
BADGE = "(g) => { const b = document.querySelector(g + ' .az-lod-badge'); return b ? { hidden: b.hidden, text: b.textContent } : null; }"
STRIP_TEXT = "(s) => document.querySelector(s).textContent"
# the scene's strided draws (regl-scatter2d drawStride), counted
COUNT_STRIDES = """(g) => { const sc = document.querySelector(g)._fullLayout._plots.xy._scene; const s = sc.scatter2d;
    if (!s.__azCounted) { const f = s.drawStride; s.drawStride = function () { window.__strides = (window.__strides || 0) + 1; return f.apply(this, arguments); }; s.__azCounted = true; }
    window.__strides = 0; }"""


def _open(page, server, minimum=100, budget=60, settle=1500):
    """Open the plot, set the constants and draw it again (the page's first draw used the real ones: 200 points are under 4M)."""
    root, store = server
    page.goto(_link(root, store))
    until(page, DRAWN, [GD, True], timeout=60)
    assert page.evaluate(STATE, GD) == "off", "200 points are under the real minimum"
    page.evaluate(WATCH, GD)
    page.evaluate("""async ([id, min, budget, settle]) => {
        const { Config } = await import('/static/js/config.js');
        Object.assign(Config.DEFAULTS, { LOD_MIN_POINTS: min, LOD_BUDGET: budget, LOD_SETTLE_MS: settle });
        window.__largeDrawn = 0;
        const info = console.info.bind(console);
        console.info = (...a) => { if (String(a[0]).startsWith('Large cell plot:')) window.__largeDrawn += 1; info(...a); };
        await window.PanelManager.getPanel(id).refreshPlot(); }""", [PID, minimum, budget, settle])
    until(page, "() => window.__largeDrawn >= 1", None, timeout=60)
    until(page, DRAWN, [GD, True], timeout=60)


def _full(page):
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'full'", GD, timeout=30)


def _center(page):
    return page.evaluate("(g) => { const b = document.querySelector(g + ' .nsewdrag').getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }", GD)


def test_the_open_previews_then_draws_the_full_picture(page, server):
    _open(page, server)
    c = page.evaluate(COUNTERS, GD)
    assert c["previews"] == 1 and c["stride"] == 4, c
    assert c["total"] >= 200 and c["shown"] == round(c["total"] / 4), c
    if page.evaluate(STATE, GD) == "preview":
        assert "Drawing all points…" in page.evaluate(STRIP_TEXT, STRIP)
        assert page.evaluate(BADGE, GD) == {"hidden": False, "text": "Preview: every 4th cell"}
    _full(page)
    assert page.evaluate(SEEN)[-2:] == ["preview", "full"], page.evaluate(SEEN)
    c = page.evaluate(COUNTERS, GD)
    assert c["fullDraws"] == 1 and c["shown"] == c["total"], c
    assert "Drawing all points…" not in page.evaluate(STRIP_TEXT, STRIP), "the full picture says nothing"
    until(page, "(g) => document.querySelector(g + ' .az-lod-badge').hidden", GD, timeout=30)
    assert page.evaluate("(g) => document.querySelector(g).layout.lod", GD) == {"minpoints": 100, "budget": 60, "maxstride": 64, "settle": 1500, "edits": "hold"}


def test_a_held_pan_previews_and_refines_and_nothing_on_the_page_moves(page, server):
    _open(page, server, settle=300)
    _full(page)
    page.evaluate("async (g) => { await Plotly.relayout(document.querySelector(g), { dragmode: 'pan' }); }", GD)
    _full(page)
    before = page.evaluate(BOXES, [GD, STRIP])
    c0 = page.evaluate(COUNTERS, GD)
    page.evaluate(WATCH, GD)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 40, y + 10, steps=4)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    assert page.evaluate(BADGE, GD) == {"hidden": False, "text": "Preview: every 4th cell"}
    assert page.evaluate(BOXES, [GD, STRIP]) == before, "the plot box and the strip box are those of before the drag"
    page.mouse.up()
    _full(page)
    assert page.evaluate(BOXES, [GD, STRIP]) == before
    c1 = page.evaluate(COUNTERS, GD)
    assert c1["previews"] > c0["previews"] and c1["fullDraws"] > c0["fullDraws"], (c0, c1)
    assert "stale" not in page.evaluate(SEEN), "a drag never holds"


def test_a_wheel_that_moves_no_view_draws_no_preview(page, server):
    # the app's plots have no scroll zoom (Plotly's default for a cartesian plot): a wheel tick moves no view and draws nothing
    _open(page, server, settle=300)
    _full(page)
    c0 = page.evaluate(COUNTERS, GD)
    x, y = _center(page)
    page.mouse.move(x, y)
    page.mouse.wheel(0, -120)
    waits.expect_stays(lambda: page.evaluate(COUNTERS, GD)["previews"] == c0["previews"], "no scroll zoom: no view moved, so no preview", page=page)


# a one-off edit: a group's colour in the scene (as the grouping's colour edit does), by a restyle, and a point size set with
# the size slider's keys (an input event without a pointer drag)
EDITS = """async ([g, edit, pid]) => { const gd = document.querySelector(g);
    const at = gd.data.findIndex((t) => t.meta === 'az-points');
    if (edit === 'scene colour') { const S = await import('/static/js/utils/gl-scene.js'); if (!S.setGlColors(gd, [at], ['#123456'])) throw new Error('not in the scene'); }
    else if (edit === 'restyle colour') await Plotly.restyle(gd, { 'marker.color': '#123456' }, [at]);
    else { const el = document.getElementById('point-size-' + pid); el.value = String(Number(el.value) + 40); el.dispatchEvent(new Event('input', { bubbles: true })); } }"""


@pytest.mark.parametrize("edit", ["scene colour", "restyle colour", "point size"])
def test_an_edit_of_the_full_picture_holds_it_and_never_shows_a_thinner_one(page, server, edit):
    _open(page, server, settle=300)
    _full(page)
    page.evaluate(COUNT_STRIDES, GD)
    page.evaluate(EVENTS, GD)
    page.evaluate(EDITS, [GD, edit, PID])
    until(page, "() => window.__lodEvents.includes('stale')", None, timeout=30)
    _full(page)
    events = page.evaluate("() => window.__lodEvents")
    assert events[0] == "stale" and events[-1] == "full" and "preview" not in events, (edit, events)
    assert page.evaluate("() => window.__strides") == 0, "no strided (thinner) draw was issued"


def test_an_edit_says_updating_while_it_holds(page, server):
    _open(page, server, settle=300)
    _full(page)
    page.evaluate(EVENTS, GD)
    page.evaluate(EDITS, [GD, "restyle colour", PID])
    until(page, "() => window.__lodEvents.includes('full')", None, timeout=30)
    strip = dict(page.evaluate("() => window.__lodStrip"))
    assert "Updating…" in strip["stale"], strip
    assert "Updating…" not in strip["full"] and "Drawing all points" not in strip["full"], strip


def test_dragging_the_point_size_slider_previews_and_refines_after(page, server):
    _open(page, server, settle=300)
    _full(page)
    page.evaluate(WATCH, GD)
    sel = f"#point-size-{PID}"
    page.wait_for_selector(sel, state="visible")
    box = page.locator(sel).bounding_box()
    x, y = box["x"] + box["width"] * 0.3, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    assert page.evaluate("(g) => document.querySelector(g)._fullLayout.lod.edits", GD) == "preview"
    page.mouse.move(x + 40, y, steps=6)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    page.mouse.up()
    assert page.evaluate("(g) => document.querySelector(g)._fullLayout.lod.edits", GD) == "hold", "held again once let go"
    _full(page)
    seen = page.evaluate(SEEN)
    assert "preview" in seen and seen[-1] == "full", seen


def test_a_group_hidden_with_the_legend_goes_through_the_scene(page, server):
    _open(page, server, settle=300)
    _full(page)
    # a view of its own (fixed ranges): Plotly refits autoranged axes on a visibility change, which the scene path leaves to a restyle
    page.evaluate("""async (g) => { const gd = document.querySelector(g); const fl = gd._fullLayout;
        await Plotly.relayout(gd, { 'xaxis.range': fl.xaxis.range.slice(), 'yaxis.range': fl.yaxis.range.slice() }); }""", GD)
    _full(page)
    page.evaluate("""(g) => { const sc = document.querySelector(g)._fullLayout._plots.xy._scene; window.__setHidden = [];
        const f = sc.setHidden; sc.setHidden = function (m) { window.__setHidden.push(JSON.parse(JSON.stringify(m))); return f.apply(this, arguments); }; }""", GD)
    page.evaluate(COUNT_STRIDES, GD)
    page.evaluate(EVENTS, GD)
    c0 = page.evaluate(COUNTERS, GD)
    entry = page.evaluate("""(g) => { const gd = document.querySelector(g); const t = gd.data.find((d) => d.meta === 'az-points');
        return { name: t.name, n: t.x.length }; }""", GD)
    # a click on the entry, as a user does (legend-levels.js waits Plotly's double-click delay, then hides)
    page.evaluate("""([g, name]) => { const item = Array.from(document.querySelector(g).querySelectorAll('.legend .traces')).find(n => n.textContent.trim() === name);
        item.querySelector('.legendtoggle').dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }""", [GD, entry["name"]])
    until(page, "() => window.__setHidden.length > 0", None, timeout=30)
    _full(page)
    calls = page.evaluate("() => window.__setHidden")
    hidden = page.evaluate("""([g, name]) => { const gd = document.querySelector(g); const sc = gd._fullLayout._plots.xy._scene;
        const cd = gd.calcdata.find((c) => c[0].trace.meta === 'az-points' && c[0].trace.name === name); return !!sc.hidden[cd[0].t.index]; }""", [GD, entry["name"]])
    assert hidden, calls
    assert any(any(v is True for v in c.values()) for c in calls), calls
    c1 = page.evaluate(COUNTERS, GD)
    # the group's points and its legend entry's one (empty) point, the traces the click hid
    gone = page.evaluate("(g) => document.querySelector(g).data.reduce((s, t) => s + (t.visible === 'legendonly' ? t.x.length : 0), 0)", GD)
    assert gone >= entry["n"] and c1["total"] == c0["total"] - gone, "the visible points lose the hidden group (%s, %s, %s)" % (c0, c1, gone)
    events = page.evaluate("() => window.__lodEvents")
    assert "stale" in events and "preview" not in events and page.evaluate("() => window.__strides") == 0, events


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
    _open(page, server, settle=60000)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    until(page, "(g) => Number(getComputedStyle(document.querySelector(g + ' .az-lod-badge')).opacity) > 0.8", GD, timeout=30)
    got = _badge_after_settle(page)
    assert got["hidden"] and not got["out"]
    assert got["seen"] and all(s["out"] for s in got["seen"]), "while it fades the badge carries the out class"
    assert 150 <= got["ms"] <= 600, got["ms"]
    assert min(s["opacity"] for s in got["seen"]) < 0.85, "the opacity moved while it faded"
    assert page.evaluate(STATE, GD) == "full"


def test_under_reduced_motion_the_badge_goes_at_once(page, server):
    page.emulate_media(reduced_motion="reduce")
    _open(page, server, settle=60000)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    page.evaluate("(g) => document.querySelector(g).__azLod.settle()", GD)
    assert page.evaluate(BADGE, GD)["hidden"] is True, "no fade: hidden in the same turn the preview ends"


def test_under_the_minimum_there_is_no_preview_and_no_tag(page, server):
    _open(page, server, minimum=1000)
    assert page.evaluate(STATE, GD) in ("off",), page.evaluate(SEEN)
    assert "Drawing all points" not in page.evaluate(STRIP_TEXT, STRIP)
    assert "preview" not in page.evaluate(SEEN)
    _open(page, server, minimum=0)
    assert page.evaluate(STATE, GD) == "off", "a minimum of 0 is the administrator's off switch"
    assert page.evaluate("(g) => document.querySelector(g).layout.lod === undefined", GD), "no layout.lod at all"


# every reader of a plot's canvases, as the page runs it: the Export menu and the API (exportImageData, shown and full), the
# modebar camera, copy to the clipboard, and the SVG of the plot as shown. Each is a function of (graph, plot-export, plot menu).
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
    _open(page, server, settle=60000)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    # only microtasks pass between the reader and the look: the fork's own settle (a minute here) cannot be what is seen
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
    assert seen == {"drawn": 1, "state": "full"}, "%s read the canvases while they held a preview frame (%s)" % (reader, seen)


# the strip's live regions near the plot (role status / aria-live, not off) and what each says, and where the LOD tag sits
LIVE = """(g) => { const tile = document.querySelector(g).closest('.tile');
    const live = Array.from(tile.querySelectorAll('[aria-live]:not([aria-live="off"])'));
    const tag = tile.querySelector('.plot-status .ps-tag[data-tag="lod"]');
    return { said: live.map((n) => n.textContent), tag: tag ? tag.textContent : null,
             tagInLive: !!(tag && tag.closest('[aria-live]:not([aria-live="off"])')),
             stripLive: !!tile.querySelector('.plot-status').closest('[aria-live]:not([aria-live="off"])') }; }"""


def test_the_preview_and_hold_words_are_shown_but_not_announced(page, server):
    """The strip is not a live region; a live region beside it says the strip's state (the count, the Large plot tag) but not the
    level-of-detail tag, which changes on every pan and would be read aloud each time (lead's decision)."""
    _open(page, server, settle=60000)
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", GD, timeout=30)
    got = page.evaluate(LIVE, GD)
    assert got["tag"] == "Drawing all points…", got
    assert not got["tagInLive"] and not got["stripLive"], "the strip, and the tag in it, are outside every live region: %s" % got
    assert got["said"] and not any("Drawing all points" in t for t in got["said"]), got
    assert any("Large plot" in t for t in got["said"]), "a real state (large-plot mode) is still said: %s" % got
    said_before = got["said"]
    # the full picture and a hold change the strip's tag, not what the live region says
    page.evaluate("(g) => document.querySelector(g).__azLod.settle()", GD)
    _full(page)
    assert page.evaluate(LIVE, GD)["said"] == said_before
    page.evaluate(EVENTS, GD)
    page.evaluate(EDITS, [GD, "restyle colour", PID])
    until(page, "() => window.__lodEvents.includes('full')", None, timeout=30)
    strip = dict(page.evaluate("() => window.__lodStrip"))
    assert "Updating…" in strip["stale"], strip
    said = dict(page.evaluate("() => window.__lodSaid"))
    assert "Updating" not in said["stale"] and said["stale"] == " | ".join(said_before), "the hold is not said: %s" % said
