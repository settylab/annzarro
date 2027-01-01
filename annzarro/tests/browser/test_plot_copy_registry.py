"""Export's Copy reaches the clipboard inside the gesture, and is registered for the panel (utils/plot-copy.js).

The write is issued with the image still to come (Safari refuses a write that starts after the render); the registered Copy is the
one the button runs, one copy at a time. Cell Plot here; the Cell Count Plot in the second test.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402
from annzarro.tests.browser.test_plot_options import A, _cfgs, _open, _settings  # noqa: E402,F401
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1500, "height": 1000}).new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


#: A clipboard that records, at the call, whether the image was still to come and how many writes there were.
STUB = """() => {
  window.ClipboardItem = class { constructor(items) { this.items = items; } };
  window.__writes = [];
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { write: async (items) => {
    const v = items[0].items['image/png'];
    window.__writes.push({ promised: v && typeof v.then === 'function', blob: v });
    await v;
  } } });
}"""

COPY = """async (id) => {
  const { plotCopyOf } = await import('/static/js/utils/plot-copy.js');
  const copy = plotCopyOf(document.querySelector(`.tile[data-tile-id="${id}"]`));
  if (!copy) return { registered: false };
  const first = copy();
  const second = copy();
  const writesAtReturn = window.__writes.length;
  const ok = await first;
  const blob = await window.__writes[0].blob;
  const bmp = await createImageBitmap(blob);
  return { registered: true, same: first === second, writesAtReturn, writes: window.__writes.length, ok,
           promised: window.__writes[0].promised, type: blob.type, w: bmp.width, h: bmp.height };
}"""


def test_the_cell_plots_registered_copy_writes_inside_the_call_with_the_image_still_to_come(page, server):
    _open(page, server, _cfgs(extra_a={"exportWidth": 600, "exportHeight": 400, "scaleExport": False}))
    page.evaluate(STUB)
    r = page.evaluate(COPY, A)
    assert r["registered"]
    assert r["writesAtReturn"] == 1, "the write was issued before the call returned: inside the gesture"
    assert r["promised"], "its image was still to come when the write was issued"
    assert r["same"] and r["writes"] == 1, "a second call while one runs starts no second copy"
    assert r["ok"] is True and r["type"] == "image/png"
    shown = page.evaluate("(id) => { const L = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)._fullLayout; return [Math.round(L.width), Math.round(L.height)]; }", A)
    assert [r["w"], r["h"]] == shown, "the image is the size on screen at scale 1 (operator, 2026-12-10)"
    assert page.evaluate("(id) => document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`).__exportOptions().width", A) == 600


served = cc.served


def test_the_cell_count_plot_registers_its_copy_and_it_writes_once_drawn(page, served):
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION)})
    cc._drawn(page, "bar")
    page.evaluate(STUB)
    r = page.evaluate(COPY, cc.CC)
    assert r["registered"] and r["ok"] is True
    assert r["writesAtReturn"] == 1 and r["promised"] and r["type"] == "image/png"


#: Before the page's own scripts: whether each clipboard write was issued while the key's event was still being dispatched (a flag cleared
#: by a timer, so it spans the whole dispatch and its microtasks, not a render that is awaited first).
SPY = """() => {
  window.__keyTask = false; window.__writes = [];
  addEventListener('keydown', () => { window.__keyTask = true; setTimeout(() => { window.__keyTask = false; }, 0); }, true);
  const original = navigator.clipboard && navigator.clipboard.write ? navigator.clipboard.write.bind(navigator.clipboard) : null;
  if (!navigator.clipboard) return;
  navigator.clipboard.write = (items) => {
    const item = items[0];
    const one = { inKeydown: window.__keyTask, types: item.types, item, error: null };
    window.__writes.push(one);
    return original ? original(items).catch((e) => { one.error = String(e); throw e; }) : Promise.resolve();
  };
}"""

SIZE = """async () => {
  const w = window.__writes[0];
  const bmp = await createImageBitmap(await w.item.getType('image/png'));
  return { count: window.__writes.length, inKeydown: w.inKeydown, types: w.types, w: bmp.width, h: bmp.height };
}"""


def _by_key(page, plot):
    """Ctrl/Cmd+C with the pointer over the plot, as soon as it stands."""
    box = page.locator(f'.tile[data-tile-id="{plot}"] .js-plotly-plot').bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.keyboard.press("ControlOrMeta+c")
    page.wait_for_function("() => window.__writes.length > 0", timeout=30000)


@pytest.mark.parametrize("engine", ["chromium", "webkit", "firefox"])
def test_the_key_issues_the_clipboard_write_inside_the_keydown_with_the_image_still_to_come(server, served, engine):
    """Firefox copies a Cell Count Plot, which is drawn without WebGL: the browser of a test machine may have no graphics (the next test)."""
    plot = cc.CC if engine == "firefox" else A
    with playwright.sync_playwright() as p:
        try:
            browser = getattr(p, engine).launch()
        except Exception as exc:                     # pragma: no cover - the engine is not installed here
            pytest.skip(f"{engine} is not installed: {exc}")
        try:
            page = browser.new_context(viewport={"width": 1500, "height": 1000}).new_page()
            page.add_init_script(f"({SPY})()")
            if plot == A:
                _open(page, server, _cfgs(extra_a={"exportWidth": 600, "exportHeight": 400, "scaleExport": False}))
            else:
                cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION, look={"exportWidth": 600, "exportHeight": 400, "export2x": False})})
                cc._drawn(page, "bar")
            _by_key(page, plot)
            got = page.evaluate(SIZE)
            assert got["count"] == 1 and got["types"] == ["image/png"]
            assert got["inKeydown"], "the write was issued inside the key's own task, as Safari requires"
            shown = page.evaluate("(id) => { const L = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)._fullLayout; return [Math.round(L.width), Math.round(L.height)]; }", plot)
            assert [got["w"], got["h"]] == shown, "the size on screen at scale 1"
        finally:
            browser.close()


def test_a_browser_without_graphics_copies_no_plot_of_points_and_says_why(server):
    """The user presses Ctrl+C over a Cell Plot in a Firefox whose graphics are off: a picture would have its axes and no points."""
    with playwright.sync_playwright() as p:
        try:
            browser = p.firefox.launch(firefox_user_prefs={"webgl.disabled": True})
        except Exception as exc:                     # pragma: no cover - the engine is not installed here
            pytest.skip(f"firefox is not installed: {exc}")
        try:
            page = browser.new_context(viewport={"width": 1500, "height": 1000}).new_page()
            page.add_init_script(f"({SPY})()")
            _open(page, server, _cfgs())
            assert page.evaluate("() => document.createElement('canvas').getContext('webgl') === null"), "the case: this browser draws no points"
            _by_key(page, A)
            page.wait_for_function("""(id) => { const s = document.querySelector(`.tile[data-tile-id="${id}"] .plot-status`);
                return !!s && s.textContent.includes('Not copied') && s.textContent.includes('This browser draws no points now: graphics (WebGL) are off for this page.'); }""", arg=A, timeout=30000)
            write = page.evaluate("() => ({ count: window.__writes.length, inKeydown: window.__writes[0].inKeydown, error: window.__writes[0].error })")
            assert write["count"] == 1 and write["inKeydown"] and write["error"], f"one write, within the key, and nothing on the clipboard: {write}"
            assert not page.evaluate("() => [...document.querySelectorAll('.notification')].some((one) => one.textContent.includes('Plot copied'))"), "nobody is told that it was copied"
        finally:
            browser.close()
