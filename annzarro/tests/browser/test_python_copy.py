""""Copy Python" copies from the press, in the Export options and under "Drawn for you".

The file has to be asked for first. Safari takes a copy only while the press lasts, so the write is issued at once with the text to
come; on plain http there is no ``navigator.clipboard``, so the text is kept and the next press copies it.

Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import re
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import AgentMock, grant  # noqa: E402
from annzarro.tests.browser.test_agents_page import _link as drawn_link, _open, _panel, on_server  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_cell_gene_panel import served  # noqa: E402,F401  (fixture: the grouping store)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

AGAIN = "The Python code is ready. Press Copy Python again."
PLOT = "cell-plot-P"
NOTE = ".az-pop-python-note"
#: what a plain-http page has: no navigator.clipboard; what execCommand copies is kept for the test
PLAIN_HTTP = """() => {
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true });
    window.__copies = [];
    const exec = document.execCommand.bind(document);
    document.execCommand = (name, ...rest) => { if (name === 'copy') window.__copies.push(document.activeElement.value); return exec(name, ...rest); };
}"""
COPIES = "() => window.__copies"
#: whether each write to the clipboard was issued inside the press, which Safari demands. The WebKit of these tests takes a copy made
#: seconds later too, so that it copies says nothing about Safari: where the write is issued does.
WATCH_WRITES = """() => {
    let pressed = false;
    window.__inPress = [];
    window.addEventListener('click', () => { pressed = true; setTimeout(() => { pressed = false; }, 0); }, true);
    for (const name of ['write', 'writeText']) {
        const real = navigator.clipboard[name].bind(navigator.clipboard);
        Object.defineProperty(navigator.clipboard, name, { configurable: true, value: (what) => { window.__inPress.push(pressed); return real(what); } });
    }
}"""
IN_PRESS = "() => window.__inPress"
SAYS = "([s, t]) => [...document.querySelectorAll(s)].some((n) => n.textContent === t)"


@pytest.fixture(scope="module", params=["chromium", "webkit"])
def engine(request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        try:
            yield browser
        finally:
            browser.close()


def pasted(page):
    """What the clipboard holds, pasted as a user pastes it."""
    page.evaluate("() => { const t = document.createElement('textarea'); t.id = 'pasted'; document.body.prepend(t); t.focus(); }")
    page.keyboard.press("Control+V")
    page.wait_for_function("() => document.getElementById('pasted').value !== ''", timeout=10000)
    text = page.input_value("#pasted")
    page.evaluate("() => document.getElementById('pasted').remove()")
    return text


def plot_page(browser, served):
    root, store = served
    config = {"id": PLOT, "x": {"type": "obs", "key": "depth", "column": ""}, "y": {"type": "obs", "key": "score", "column": ""}, "z": None}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}], "controlState": {PLOT: True},
                               "panelConfigs": {PLOT: config}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    if browser.browser_type.name == "chromium":
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
    page = context.new_page()
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    until(page, "(id) => { const g = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`); return !!(g && g.data && g.data.length)"
                " && JSON.parse(window.annzarroPlotState()).pending === 0; }", PLOT, timeout=180)
    return context, page


def press(page):
    button = page.locator("[data-popover='plot-options'] [data-python='copy']")
    if not button.is_visible():
        page.locator(f".tile[data-tile-id='{PLOT}']").get_by_role("button", name=re.compile("Plot options")).first.click()
    button.click()


def says(page, where, text):
    until(page, SAYS, [where, text], timeout=60)


def test_export_copies_at_one_press_where_the_page_has_a_clipboard(engine, served):
    context, page = plot_page(engine, served)
    page.evaluate(WATCH_WRITES)
    press(page)
    says(page, NOTE, "Python copied.")
    assert page.evaluate(IN_PRESS) == [True]
    assert pasted(page).startswith("# AnnZarro ")
    context.close()


def test_export_on_plain_http_copies_at_the_second_press_and_never_an_older_plot(engine, served):
    context, page = plot_page(engine, served)
    page.evaluate(PLAIN_HTTP)
    press(page)
    says(page, NOTE, AGAIN)
    assert page.evaluate(COPIES) == []
    press(page)
    says(page, NOTE, "Python copied.")
    first, = page.evaluate(COPIES)
    assert first.startswith("# AnnZarro ") and "export_panels(" in first
    # the plot changed: the kept code is of no use
    title = page.locator(f".tile[data-tile-id='{PLOT}'] .tile-title")
    title.fill("Renamed")
    title.press("Enter")
    press(page)
    says(page, NOTE, AGAIN)
    press(page)
    says(page, NOTE, "Python copied.")
    assert "Renamed" in page.evaluate(COPIES)[-1] and "Renamed" not in first
    context.close()


class Mock(AgentMock):
    def answer(self, method, path, headers, body, url):
        headers.pop("if-none-match", None)          # WebKit cannot be given a 304 from a route
        return super().answer(method, path, headers, body, url)


def drawn_page(browser, root, detail):
    mock = Mock()
    mock.grants = [grant("g1")]
    mock.drawn = [{"id": "d1", "agent": "Claude Code", "at": "2026-12-11T14:00:00Z", "description": "x", "dataset": "fixture_small.zarr", "thumb_url": "/x.png",
                   "status": "done", "panels": [{"id": PLOT, "type": "cell-plot", "title": "Drawn", "urls": {"png": "/x.png"}}]}]
    mock.details["d1"] = [{"panel": PLOT, **detail}]
    ctx, page = _open(browser, root, mock, path=drawn_link())
    if browser.browser_type.name == "chromium":
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
    _panel(page)
    page.wait_for_selector(".agents-drawn-plot")
    return ctx, page


FILE = "# AnnZarro drawn\nprint('é')\n"
DRAWN_NOTE = ".agents-drawn [role=status]"


def press_drawn(page):
    page.click(".agents-drawn-plot button:has-text('Copy Python')")


def test_drawn_for_you_fetches_the_file_and_copies_it_at_one_press(engine, on_server):
    ctx, page = drawn_page(engine, on_server[0], {"python": FILE})
    page.evaluate(WATCH_WRITES)
    press_drawn(page)
    says(page, DRAWN_NOTE, "Python copied.")
    assert page.evaluate(IN_PRESS) == [True]
    assert pasted(page) == FILE
    ctx.close()


def test_drawn_for_you_on_plain_http_copies_at_the_second_press(engine, on_server):
    ctx, page = drawn_page(engine, on_server[0], {"python": FILE})
    page.evaluate(PLAIN_HTTP)
    press_drawn(page)
    says(page, DRAWN_NOTE, AGAIN)
    press_drawn(page)
    says(page, DRAWN_NOTE, "Python copied.")
    assert page.evaluate(COPIES) == [FILE]
    ctx.close()


def test_drawn_for_you_says_so_where_no_file_can_be_made(engine, on_server):
    ctx, page = drawn_page(engine, on_server[0], {"python": ""})
    page.evaluate(PLAIN_HTTP)
    press_drawn(page)
    says(page, DRAWN_NOTE, "No Python file: This plot's view cannot be read any more.")
    assert page.evaluate(COPIES) == []
    ctx.close()
