"""Export at the size on screen (operator, 2026-12-10): "Use the size on screen", Copy at the size on screen, and Copy at export size.

1.  "Use the size on screen" writes Width and Height once, from the whole figure the panel draws (CSS px), as one undo step; a later resize leaves the
    numbers alone. A plot in a stretched resize is read once its fit has settled.
2.  Copy (the button and Ctrl/Cmd+C) is made at the size on screen, Copy at export size at Width x Height; both take Export's Scale.
3.  Scale only raises the resolution: the same copy at Scale 1 and 2 has the same layout (axis ranges, legend place) and the 2x image, scaled
    down, is the 1x image.
4.  An export at the size on screen has the live plot's axis ranges and legend place.

Run for the Cell Plot, the Count Plot and the Cell-Gene Plot, flat and in 3D.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_plot_options as po  # noqa: E402
from annzarro.tests.browser.plot_parity import PANELS  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import server  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_render_drift import browser, served  # noqa: E402,F401  (fixtures)

TOTAL = {"type": "obs", "key": "total_counts", "column": ""}

# the clipboard write is taken into the page (the image as a blob), and every figure an export hands to Plotly's toSVG is described as it stands then
HOOKS = """() => {
  window.__clips = [];
  navigator.clipboard.write = async (items) => { window.__clips.push(await items[0].getType('image/png')); };
  window.__figs = [];
  const S = window.Plotly.Snapshot, orig = S.toSVG;
  S.toSVG = function (gd) { window.__figs.push(window.__describe(gd)); return orig.apply(this, arguments); };
  window.__describe = (gd) => {
    const L = gd._fullLayout, box = gd.getBoundingClientRect();
    const axes = {};
    for (const [k, v] of Object.entries(L)) if (/^[xy]axis\\d*$/.test(k) && v && v.range) axes[k] = v.range.slice();
    if (L.scene) for (const a of ['xaxis', 'yaxis', 'zaxis']) if (L.scene[a] && L.scene[a].range) axes['scene.' + a] = L.scene[a].range.slice();
    const lg = gd.querySelector('.legend');
    const r = lg ? lg.getBoundingClientRect() : null;
    const one = (v) => (Array.isArray(v) ? (v.length ? v[0] : null) : (ArrayBuffer.isView(v) ? v[0] : v));
    const marks = (gd.data || []).map((t) => [t.type, one(t.marker && t.marker.size), one(t.marker && t.marker.opacity), t.opacity === undefined ? null : t.opacity]);
    return { width: L.width, height: L.height, axes, marks, legend: r ? { x: r.x - box.x, y: r.y - box.y, w: r.width, h: r.height } : null };
  };
}"""

DIFF = """async () => {
  const small = window.__one, big = window.__clips[0];
  const bitmap = async (b) => createImageBitmap(b);
  const a = await bitmap(small), b = await bitmap(big);
  const draw = (img, w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0, w, h); return g.getImageData(0, 0, w, h).data; };
  const x = draw(a, a.width, a.height), y = draw(b, a.width, a.height);
  let sum = 0, far = 0;
  for (let i = 0; i < x.length; i += 4) {
    const d = (Math.abs(x[i] - y[i]) + Math.abs(x[i + 1] - y[i + 1]) + Math.abs(x[i + 2] - y[i + 2])) / 3;
    sum += d; if (d > 96) far++;
  }
  return { small: [a.width, a.height], big: [b.width, b.height], mean: sum / (x.length / 4), far: far / (x.length / 4) };
}"""


class Case:
    """One plot to run the tests on: how it opens, where its graph and options button are, and its panel's id."""

    def __init__(self, name, kind, fixture, opener, plot, button, pid, undo):
        self.name, self.kind, self.fixture, self.opener, self.plot, self.button, self.pid, self.undo = name, kind, fixture, opener, plot, button, pid, undo

    def open(self, page, request, **fields):
        self.opener(page, request.getfixturevalue(self.fixture), fields)
        page.evaluate(HOOKS)

    def options(self, page):
        if page.locator(f"{POP} .az-pop-section").count():
            return
        page.click(self.button)
        page.wait_for_selector("[data-popover='plot-options'] .az-pop-section", state="attached")

    def config(self, page):
        return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", self.pid)

    def size(self, page):
        return page.evaluate("(s) => { const L = document.querySelector(s)._fullLayout; return [Math.round(L.width), Math.round(L.height)]; }", self.plot)

    def drawn(self, page):
        until(page, "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && !!g._fullLayout.width && !!g.data && g.data.length > 0; }", self.plot, timeout=60)


def _cell_plot(three_d):
    def opener(page, server, fields):
        cfgs = po._cfgs(extra_a={"exportWidth": 600, "exportHeight": 400, **({"z": TOTAL} if three_d else {}), **fields})
        if not three_d:
            po._open(page, server, cfgs)
            return
        page.goto(po._link(server, cfgs))
        until(page, "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && !!g._fullLayout.scene && g.data.length > 0; }", f".tile[data-tile-id='{po.A}'] .js-plotly-plot", timeout=60)
    return Case(f"cell-plot-{'3d' if three_d else '2d'}", "cell-plot", "server", opener, f".tile[data-tile-id='{po.A}'] .js-plotly-plot",
                f"#aesthetics-menu-btn-{po.A}", po.A, f"#plot-undo-{po.A}")


def _panel(name, view, three_d):
    p = PANELS[name]

    def opener(page, served, fields):
        p.open(page, served, view, three_d=three_d, **fields)
        p.wait_ready(page)
    return Case(f"{name}-{view}-{'3d' if three_d else '2d'}", p.kind, "served", opener, p.plot, f"{p.tile} {p.options_button}", p.pid, p.undo_button)


CASES = [_cell_plot(False), _cell_plot(True), _panel("cell-count", "bar+color", False), _panel("cell-count", "heatmap", True),
         _panel("cell-gene", "dots", False), _panel("cell-gene", "heatmap", True)]
IDS = [c.name for c in CASES]
POP = "[data-popover='plot-options']"
USE = f"{POP} .az-pop-use-screen-size"
COPY = f"{POP} .az-pop-copy-btn >> text=/^Copy at size on screen$/"
COPY_AT = f"{POP} .az-pop-copy-btn >> text=/^Copy at export size$/"


@pytest.fixture
def page(browser):
    leave = {"permissions": ["clipboard-read", "clipboard-write"]} if browser.browser_type.name == "chromium" else {}      # no other engine knows these names, and the page keeps the copies itself
    ctx = browser.new_context(viewport={"width": 1500, "height": 1000}, **leave)
    ctx.set_default_timeout(60000)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    yield page
    ctx.close()
    assert not page.errors, page.errors


def _clips(page):
    return page.evaluate("() => window.__clips.length")


def _copy(page, selector, case, scale):
    page.evaluate("() => { window.__clips.length = 0; window.__figs.length = 0; }")
    page.click(selector)
    until(page, "() => window.__clips.length === 1 && window.__figs.length >= 1", None, timeout=60)
    return page.evaluate("() => ({ fig: window.__figs[window.__figs.length - 1] })")


SET_FIELD = """async ([id, kind, ids, values]) => { const S = await import('/static/js/panels/plot-utilities/options-schema.js');
    const p = window.PanelManager.getPanel(id); let config = JSON.parse(JSON.stringify(p.getConfig()));
    ids.forEach((fid, i) => { const f = S.fieldOf(kind, fid); config = f ? S.writeField(config, f, values[i], kind) : { ...config, [fid]: values[i] }; });
    p.updateConfig(config); }"""


def _scale(page, case, on):
    case.options(page)
    page.set_checked(f"{POP} [data-option='export2x'], {POP} [data-option='scaleExport']", on)


def _export_size(page, case, w, h):
    page.evaluate(SET_FIELD, [case.pid, case.kind, ["exportWidth", "exportHeight"], [w, h]])


def _export_now(page, case):
    cfg = case.config(page)
    cfg = cfg.get("look") or cfg
    return cfg.get("exportWidth"), cfg.get("exportHeight")


# ------------------------------------------------------------------ 1. Use the size on screen

@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_use_the_size_on_screen_writes_the_size_once_in_one_undo_step(page, request, case):
    case.open(page, request)
    case.drawn(page)
    before = case.config(page)
    case.options(page)
    page.click(USE)
    w, h = case.size(page)
    until(page, "([id, w, h]) => { const c = window.PanelManager.getPanel(id).getConfig(); const g = (c.look || c); return g.exportWidth === w && g.exportHeight === h; }", [case.pid, w, h])
    assert (w, h) == tuple(round(v) for v in page.evaluate("(s) => { const L = document.querySelector(s)._fullLayout; return [L.width, L.height]; }", case.plot)), "the whole figure, in whole CSS px"
    # an action, not a mode: the numbers stay when the plot is resized afterwards
    page.set_viewport_size({"width": 1100, "height": 760})
    until(page, "([s, w]) => Math.round(document.querySelector(s)._fullLayout.width) !== w", [case.plot, w])
    now = case.config(page)
    assert (now.get("look") or now)["exportWidth"] == w, "the size stays fixed after a later resize"
    # one undo step takes both numbers back
    page.click(case.undo)
    until(page, "([id, w]) => { const c = window.PanelManager.getPanel(id).getConfig(); return (c.look || c).exportWidth !== w; }", [case.pid, w])
    back = case.config(page)
    assert ((back.get("look") or back).get("exportWidth"), (back.get("look") or back).get("exportHeight")) == ((before.get("look") or before).get("exportWidth"), (before.get("look") or before).get("exportHeight"))


def test_a_plot_in_a_stretched_resize_is_read_once_it_has_settled(page, request):
    case = CASES[0]
    case.open(page, request)
    case.drawn(page)
    case.options(page)
    # the picture is stretched to a box the graph has not been laid out at: its figure still has the old size, and the fit comes later
    page.evaluate("""async (s) => { const R = await import('/static/js/panels/plot-utilities/resize-stretch.js'); const gd = document.querySelector(s);
        R.stretch(gd);
        setTimeout(() => { R.unstretch(gd); gd._fullLayout.width = 777; gd._fullLayout.height = 444; }, 400); }""", case.plot)
    page.click(USE)
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return (c.look || c).exportWidth === 777 && (c.look || c).exportHeight === 444; }", case.pid)


# ------------------------------------------------------------------ 2. Copy at the size on screen, Copy at export size

@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_copy_is_at_the_size_on_screen_and_copy_at_export_size_at_width_and_height(page, request, case):
    case.open(page, request)
    case.drawn(page)
    _scale(page, case, False)
    case.options(page)
    w, h = case.size(page)
    got = _copy(page, COPY, case, 1)
    assert (round(got["fig"]["width"]), round(got["fig"]["height"])) == (w, h), "Copy is made at the size on screen"
    assert page.evaluate("async () => { const b = await createImageBitmap(window.__clips[0]); return [b.width, b.height]; }") == [w, h]
    _export_size(page, case, 640, 480)
    got = _copy(page, COPY_AT, case, 1)
    assert (got["fig"]["width"], got["fig"]["height"]) == (640, 480), "Copy at export size is made at Width x Height"
    assert page.evaluate("async () => { const b = await createImageBitmap(window.__clips[0]); return [b.width, b.height]; }") == [640, 480]
    got = _copy(page, COPY, case, 1)
    assert (round(got["fig"]["width"]), round(got["fig"]["height"])) == (w, h), "and Copy is still the size on screen"


@pytest.mark.parametrize("case", CASES[:1], ids=IDS[:1])
def test_the_copy_key_is_the_size_on_screen_and_the_buttons_say_so(page, request, case):
    case.open(page, request)
    case.drawn(page)
    _scale(page, case, False)
    w, h = case.size(page)
    box = page.locator(case.plot).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.evaluate("() => { window.__clips.length = 0; }")
    page.keyboard.press("ControlOrMeta+c")
    until(page, "() => window.__clips.length === 1", None, timeout=60)
    assert page.evaluate("async () => { const b = await createImageBitmap(window.__clips[0]); return [b.width, b.height]; }") == [w, h]
    case.options(page)
    assert "as big as it is on screen" in page.get_attribute(COPY, "title")


# ------------------------------------------------------------------ 3. Scale only raises the resolution

@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_scale_2_is_the_same_figure_with_more_pixels(page, request, case):
    case.open(page, request)
    case.drawn(page)
    case.options(page)
    _scale(page, case, False)
    one = _copy(page, COPY, case, 1)
    page.evaluate("() => { window.__one = window.__clips[0]; }")
    _scale(page, case, True)
    two = _copy(page, COPY, case, 2)
    assert two["fig"]["width"] == one["fig"]["width"] and two["fig"]["height"] == one["fig"]["height"], "the layout is made at the same size"
    for k, a in one["fig"]["axes"].items():
        b = two["fig"]["axes"][k]
        assert all(abs(x - y) <= 1e-9 * max(1, abs(x)) for x, y in zip(a, b)), (k, a, b)
    assert one["fig"]["marks"] == two["fig"]["marks"], "automatic point size and opacity are made for the layout size, not for the scaled pixels"
    if one["fig"]["legend"]:
        assert all(abs(one["fig"]["legend"][k] - two["fig"]["legend"][k]) < 0.5 for k in "xywh"), (one["fig"]["legend"], two["fig"]["legend"])
    d = page.evaluate(DIFF)
    assert d["big"] == [2 * d["small"][0], 2 * d["small"][1]], d
    assert d["mean"] < 6 and d["far"] < 0.03, f"the 2x image, scaled down, is the 1x image: {d}"


# ------------------------------------------------------------------ 4. An export at the size on screen looks like the screen

@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_an_export_at_the_size_on_screen_has_the_live_plots_ranges_and_legend_place(page, request, case):
    case.open(page, request)
    case.drawn(page)
    case.options(page)
    live = page.evaluate("(s) => window.__describe(document.querySelector(s))", case.plot)
    got = _copy(page, COPY, case, 1)["fig"]
    assert (got["width"], got["height"]) == (round(live["width"]), round(live["height"])), "the size on screen, in whole CSS px"
    for k, a in live["axes"].items():
        b = got["axes"][k]
        span = abs(a[1] - a[0]) or 1
        assert all(abs(x - y) <= 1e-3 * span for x, y in zip(a, b)), f"{k}: live {a}, export {b}"
    if live["legend"]:
        assert got["legend"], "the legend is in the export"
        assert all(abs(live["legend"][k] - got["legend"][k]) <= 3 for k in "xywh"), (live["legend"], got["legend"])
