"""The color map menu of the Cell Plot's and Gene Plot's control strip (static/js/ui/map-picker.js).

A listbox with one strip per map replaces the visible <select>; the select stays, hidden, as the value holder.
Pinned here (design note values-popover-sliders-082, cases 21 to 23 and 26):

- every strip, in the button and in the list, for every map and both directions, is the gradient of the colors
  the plot drew with (the trace's own resolved color scale and reversescale);
- the listbox has its roles and names, and answers Arrow keys, Home, End, type-ahead, Enter and Escape, and focus
  returns to the button;
- after any choice the button, the selected option and the hidden select agree, and the panel heard exactly one
  `change`;
- opening the list changes no size of the panel.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

from annzarro.tests.browser.map_picker import button, listbox, pick_map
from annzarro.tests.browser.test_colour_controls import DATA_DIR, playwright, server  # noqa: F401

PANELS = ["cell-plot-a", "gene-plot-a"]
COLOR = {"type": "obs", "key": "total_counts", "column": ""}


def _link(root, pid, **extra):
    plot = {"id": pid,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": COLOR, **extra}
    hierarchy = [{"type": "tile", "id": pid, "controlsVisible": True}]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "panelConfigs": {pid: plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    store = os.path.join(DATA_DIR, "fixture_small.zarr")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"


@pytest.fixture
def opened(server, request):  # noqa: F811
    pid = request.param
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 1100})
            page.errors = []
            page.on("pageerror", lambda e: page.errors.append(str(e)))
            page.goto(_link(server, pid, colorScale="Blues"))
            page.wait_for_selector(f'.tile[data-tile-id="{pid}"] .js-plotly-plot', timeout=30000)
            page.wait_for_selector(button(pid), state="visible", timeout=30000)
            yield page, pid
            assert not page.errors, page.errors
        finally:
            browser.close()


def panels(fn):
    return pytest.mark.parametrize("opened", PANELS, indirect=True)(fn)


# What the trace drew: its resolved stops and direction as a CSS gradient, and each strip's own, both read through the
# browser's own normalization of colors so that "#440154" and "rgb(68, 1, 84)" compare equal.
GRADIENTS = """async ([pid, mapName]) => {
    const { scaleGradient } = await import('/static/js/utils/color-scales.js');
    const gd = document.querySelector(`.tile[data-tile-id="${pid}"] .js-plotly-plot`);
    const t = gd._fullData.find(t => t.marker && Array.isArray(t.marker.color) && t.marker.colorscale !== undefined);
    const norm = (css) => { const d = document.createElement('div'); d.style.backgroundImage = css;
                            document.body.appendChild(d); const v = getComputedStyle(d).backgroundImage; d.remove(); return v; };
    const bg = (el) => getComputedStyle(el).backgroundImage;
    const button = document.querySelector(`#color-scale-button-${pid} .az-map-picker__strip`);
    return { drawn: norm(scaleGradient(t.marker.colorscale, !!t.marker.reversescale)), button: bg(button),
             reversed: !!t.marker.reversescale };
}"""

OPTION_STRIPS = """([pid]) => Object.fromEntries([...document.querySelectorAll(
    '.az-popover[data-popover="color-map-' + pid + '"] [role=option]')]
    .map(o => [o.dataset.map, getComputedStyle(o.querySelector('.az-map-picker__option-strip')).backgroundImage]))"""


@panels
def test_every_strip_is_the_gradient_the_plot_drew(opened):
    """Case 21: for every map and both directions the button's strip and the list's strip equal the drawn colors."""
    page, pid = opened
    page.click(button(pid))
    names = page.evaluate(f"() => [...document.querySelectorAll('{listbox(pid)} [role=option]')].map(o => o.dataset.map)")
    page.keyboard.press("Escape")
    assert len(names) >= 20
    for reverse in (False, True):
        if reverse != (page.get_attribute(f"#reverse-colormap-{pid}", "aria-pressed") == "true"):
            page.click(f"#reverse-colormap-{pid}")
        for name in names:
            pick_map(page, pid, name)
            page.wait_for_function(
                """([pid, name]) => { const gd = document.querySelector(`.tile[data-tile-id="${pid}"] .js-plotly-plot`);
                    return document.querySelector('#color-scale-' + pid).value === name
                        && gd._fullData.some(t => t.marker && Array.isArray(t.marker.color) && t.marker.colorscale !== undefined); }""",
                arg=[pid, name])
            got = page.evaluate(GRADIENTS, [pid, name])
            assert got["reversed"] == reverse
            assert got["button"] == got["drawn"], (name, reverse, got)
        # every strip of the open list at once, for the map the plot now draws, then the other maps' own stops
        page.click(button(pid))
        strips = page.evaluate(OPTION_STRIPS, [pid])
        stops = page.evaluate("""async ([names, reverse]) => {
            const { scaleGradient, scaleStops } = await import('/static/js/utils/color-scales.js');
            const norm = (css) => { const d = document.createElement('div'); d.style.backgroundImage = css;
                                    document.body.appendChild(d); const v = getComputedStyle(d).backgroundImage; d.remove(); return v; };
            return Object.fromEntries(names.map(n => [n, norm(scaleGradient(scaleStops(n), reverse))])); }""", [names, reverse])
        assert strips == stops
        page.keyboard.press("Escape")


@panels
def test_listbox_roles_names_and_keys(opened):
    """Case 22: roles and names; Arrow keys, Home, End, type-ahead; Enter commits; Escape closes with no change;
    focus returns to the button."""
    page, pid = opened
    b = button(pid)
    assert page.get_attribute(b, "aria-haspopup") == "listbox"
    assert page.get_attribute(b, "aria-expanded") == "false"
    assert page.get_attribute(b, "aria-label") == "Color map: Blues"
    page.click(b)
    assert page.get_attribute(b, "aria-expanded") == "true"
    lb = listbox(pid)
    assert page.get_attribute(lb, "aria-label") == "Color map"
    groups = page.eval_on_selector_all(f'{lb} [role=group]', "els => els.map(e => e.getAttribute('aria-label'))")
    assert groups == ["Sequential", "Diverging", "Other"]
    selected = page.eval_on_selector_all(f'{lb} [role=option][aria-selected=true]', "els => els.map(e => e.dataset.map)")
    assert selected == ["Blues"]
    focused = lambda: page.evaluate("() => document.activeElement.dataset.map")  # noqa: E731
    assert focused() == "Blues"                      # the open list starts on the current map

    page.keyboard.press("Home")
    first = focused()
    assert first == page.eval_on_selector(f'{lb} [role=option]', "e => e.dataset.map")
    page.keyboard.press("End")
    assert page.evaluate("() => document.activeElement.hasAttribute('data-az-link')"), "End reaches the link to the guide at the foot"
    page.keyboard.press("ArrowUp")
    last = focused()
    assert last == page.eval_on_selector_all(f'{lb} [role=option]', "els => els[els.length - 1].dataset.map")
    page.keyboard.press("Home")
    page.keyboard.press("ArrowDown")
    second = focused()
    assert second != first
    page.keyboard.press("ArrowUp")
    assert focused() == first
    page.keyboard.type("vir")
    assert focused() == "Viridis"

    # Escape: no change, closed, focus on the button
    page.keyboard.press("Escape")
    page.wait_for_selector(lb, state="detached")
    assert page.input_value(f"#color-scale-{pid}") == "Blues"
    assert page.evaluate("() => document.activeElement.id") == f"color-scale-button-{pid}"

    # Enter commits the highlighted map
    page.focus(b)
    page.keyboard.press("Enter")
    page.wait_for_selector(lb)
    page.keyboard.type("magma")
    page.keyboard.press("Enter")
    page.wait_for_selector(lb, state="detached")
    assert page.input_value(f"#color-scale-{pid}") == "Magma"
    assert page.get_attribute(b, "aria-label") == "Color map: Magma"
    assert page.evaluate("() => document.activeElement.id") == f"color-scale-button-{pid}"

    # Tab commits nothing and leaves
    page.keyboard.press("Enter")
    page.wait_for_selector(lb)
    page.keyboard.press("Home")
    page.keyboard.press("Tab")
    page.wait_for_selector(lb, state="detached")
    assert page.input_value(f"#color-scale-{pid}") == "Magma"


@panels
def test_one_value_and_one_change(opened):
    """Case 23: the button, the selected option and the hidden select agree after any choice, and the panel heard
    exactly one `change` (the select's)."""
    page, pid = opened
    page.evaluate("""(pid) => { window.__changes = [];
        document.querySelector('#color-scale-' + pid).addEventListener('change', (e) => window.__changes.push(e.target.value)); }""", pid)
    for name in ["RdBu", "Inferno", "RdBu"]:
        pick_map(page, pid, name)
        assert page.input_value(f"#color-scale-{pid}") == name
        assert page.get_attribute(button(pid), "aria-label") == f"Color map: {name}"
        assert page.inner_text(f"{button(pid)} .az-map-picker__name") == name
        page.click(button(pid))
        selected = page.eval_on_selector_all(f'{listbox(pid)} [role=option][aria-selected=true]', "els => els.map(e => e.dataset.map)")
        assert selected == [name]
        page.keyboard.press("Escape")
    assert page.evaluate("() => window.__changes") == ["RdBu", "Inferno", "RdBu"]
    # choosing the map already chosen is no change
    page.click(button(pid))
    page.click(f'{listbox(pid)} [role=option][data-map="RdBu"]')
    assert page.evaluate("() => window.__changes.length") == 3
    # the select is never shown or reached by Tab
    assert page.evaluate("(pid) => { const s = document.querySelector('#color-scale-' + pid);"
                         " return [s.getClientRects().length, s.tabIndex, s.getAttribute('aria-hidden')]; }", pid) == [0, -1, "true"]


@panels
def test_the_list_changes_no_size(opened):
    """Case 26: popover mode leaves the panel alone."""
    page, pid = opened
    sizes = """(pid) => { const t = document.querySelector(`.tile[data-tile-id="${pid}"]`);
        const c = t.querySelector('.plot-controls'); const g = t.querySelector('.js-plotly-plot');
        const r = (e) => { const b = e.getBoundingClientRect(); return [b.width, b.height]; };
        return [r(t), r(c), r(g)]; }"""
    before = page.evaluate(sizes, pid)
    page.click(button(pid))
    page.wait_for_selector(listbox(pid))
    assert page.evaluate(sizes, pid) == before
    # the list is a pop-over in the layer, not in the panel
    assert page.evaluate("(pid) => !document.querySelector(`.tile[data-tile-id=\"${pid}\"]`).querySelector('[role=listbox]')", pid)
    page.keyboard.press("Escape")
    page.wait_for_selector(listbox(pid), state="detached")
    assert page.evaluate(sizes, pid) == before


ENDS = """([pid]) => {
    const rgb = (css) => { const d = document.createElement('div'); d.style.color = css; document.body.appendChild(d);
                           const v = getComputedStyle(d).color; d.remove(); return v; };
    const gd = document.querySelector(`.tile[data-tile-id="${pid}"] .js-plotly-plot`);
    const t = gd._fullData.find(t => t.marker && Array.isArray(t.marker.color) && t.marker.colorscale !== undefined);
    const stops = t.marker.colorscale.map(s => s[1]);
    const low = rgb(stops[t.marker.reversescale ? stops.length - 1 : 0]);
    const high = rgb(stops[t.marker.reversescale ? 0 : stops.length - 1]);
    const bg = getComputedStyle(document.querySelector(`#color-scale-button-${pid} .az-map-picker__strip`)).backgroundImage;
    const colours = bg.match(/rgb\\(\\d+, \\d+, \\d+\\)/g);
    const lum = (c) => { const [r, g, b] = c.match(/\\d+/g).map(Number); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    return { low, high, stripLow: colours[0], stripHigh: colours[colours.length - 1], lumLow: lum(low), lumHigh: lum(high) };
}"""


@panels
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("name", ["Reds", "Greys", "Viridis", "RdBu"])
def test_strip_ends_and_direction_are_what_the_plot_draws(opened, name, reverse):
    """The strip's left and right ends are the colors at the bottom and top of the drawn color bar, and the direction
    text says which of the two ends is the darker one (Plotly's Reds runs the other way round from Greys)."""
    page, pid = opened
    if reverse != (page.get_attribute(f"#reverse-colormap-{pid}", "aria-pressed") == "true"):
        page.click(f"#reverse-colormap-{pid}")
    pick_map(page, pid, name)
    # the plot has drawn this map in this direction: its trace's stops are the map's own (a sync predicate: an async one
    # returns a promise, which is truthy at once)
    page.evaluate("async () => { window.__scaleStops = (await import('/static/js/utils/color-scales.js')).scaleStops; }")
    page.wait_for_function(
        """([pid, name, rev]) => {
            const scaleStops = window.__scaleStops;
            const rgb = (css) => { const d = document.createElement('div'); d.style.color = css; document.body.appendChild(d);
                                   const v = getComputedStyle(d).color; d.remove(); return v; };
            const gd = document.querySelector(`.tile[data-tile-id="${pid}"] .js-plotly-plot`);
            const t = gd._fullData.find(t => t.marker && Array.isArray(t.marker.color) && t.marker.colorscale !== undefined);
            const want = scaleStops(name).map(s => rgb(s[1]));
            const have = t.marker.colorscale.map(s => rgb(s[1]));
            return !!t.marker.reversescale === rev && have[0] === want[0] && have[have.length - 1] === want[want.length - 1]; }""",
        arg=[pid, name, reverse])
    got = page.evaluate(ENDS, [pid])
    assert got["stripLow"] == got["low"] and got["stripHigh"] == got["high"], got
    page.click(button(pid))
    text = page.inner_text(f'{listbox(pid)} [role=option][data-map="{name}"] .az-map-picker__direction')
    page.keyboard.press("Escape")
    if name != "RdBu":
        assert text == ("dark → light" if got["lumLow"] < got["lumHigh"] else "light → dark"), (text, got)
    else:
        assert text == ""
