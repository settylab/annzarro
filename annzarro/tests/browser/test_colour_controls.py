"""The numerical colour controls say what they do, in the units the user thinks in.

One headless Chromium session per test opens the committed 200-cell fixture
coloured by a numeric column and checks:

- the Map picker labels which way each sequential map runs, the labels agree
  with the loaded Plotly's own scales, and the swatch beside the picker
  follows Reverse (static/js/utils/color-scales.js);
- under Log, Min and Max are data values (typing 5000 draws up to 5000, not
  10^5000), values with no log10 are explained, the colour bar has 1-2-5
  ticks, saved views store data values and links saved before (log10 under
  Log) open with the range they had, in both drawing paths;
- with Lock Range on, Center at 0 draws [-m, m] (m the larger |locked limit|) and
  Log draws a Min at or below 0 from the floor; both keep the locked limits as
  typed and bring them back when they go off; a 0 to 0 range disables Center;
- a recolour that waits on the server (a remote store: seconds) shows the
  panel's busy state until the new colours are drawn, and the legend keeps
  the old title until then.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import math
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import pytest
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

from annzarro.tests.browser.map_picker import pick_map

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
PID = "cell-plot-a"
TILE = f'.tile[data-tile-id="{PID}"] '


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(home, *extra, data_dir=DATA_DIR):
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    # this checkout's package, not whatever "annzarro" is installed
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", str(data_dir), "--no-browser", "--auth-disabled", *extra],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (_ + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    return proc, root


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    proc, root = _serve(tmp_path_factory.mktemp("home"))
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def large_server(tmp_path_factory):
    """The same fixture drawn by the large-plot path (binned colour traces)."""
    home = tmp_path_factory.mktemp("home-large")
    cfg = home / "large.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n")
    proc, root = _serve(home, "--config", str(cfg))
    yield root
    proc.terminate()
    proc.wait(10)


def _link(root, color=None, **extra):
    plot = {"id": PID,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": color or {"type": "obs", "key": "total_counts", "column": ""}, **extra}
    hierarchy = [{"type": "tile", "id": PID, "controlsVisible": True}]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "panelConfigs": {PID: plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    store = os.path.join(DATA_DIR, "fixture_small.zarr")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"


def _open(browser, url):
    page = browser.new_page(viewport={"width": 1400, "height": 1100})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector(TILE + ".js-plotly-plot", timeout=30000)
    page.wait_for_timeout(800)
    return page, errors


# Plotly's own stops for every map the picker offers, and the luminance of their ends
ENDS = """async (names) => {
    const out = {};
    for (const name of names) {
        const div = document.createElement('div');
        document.body.appendChild(div);
        await Plotly.newPlot(div, [{type: 'scatter', x: [0], y: [0], marker: {color: [0], colorscale: name}}]);
        const stops = div._fullData[0].marker.colorscale;
        Plotly.purge(div); div.remove();
        const rgb = c => c.startsWith('#') ? [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)) : c.match(/\\d+/g).map(Number);
        const lum = c => { const [r, g, b] = rgb(c); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
        out[name] = [lum(stops[0][1]), lum(stops[stops.length - 1][1])];
    }
    return out;
}"""


def test_map_picker_labels_the_direction(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, colorScale="Blues"))
            options = page.evaluate(f"""() => Object.fromEntries([...document.querySelectorAll('#color-scale-{PID} option')]
                .map(o => [o.value, o.textContent.trim()]))""")
            assert options["Blues"] == "Blues (dark → light)"
            assert options["Reds"] == "Reds (light → dark)"
            assert options["Portland"] == "Portland" and options["RdBu"] == "RdBu"

            # every label agrees with the scale Plotly draws: a dark end is the darker one
            ends = page.evaluate(ENDS, list(options))
            for name, text in options.items():
                lo, hi = ends[name]
                if "dark → light" in text:
                    assert lo < hi, (name, lo, hi)
                elif "light → dark" in text:
                    assert lo > hi, (name, lo, hi)
                else:
                    # unlabelled: diverging or rainbow, neither end the pale one by a margin
                    assert name in {"Bluered", "RdBu", "Picnic", "Rainbow", "Portland", "Jet"}, name

            # the swatch shows the map as drawn; Reverse flips it, and its tooltip says so
            swatch = f"#color-scale-button-{PID} .az-map-picker__strip"
            page.wait_for_function(f"() => getComputedStyle(document.querySelector('{swatch}')).backgroundImage.includes('gradient')")
            drawn = page.evaluate(f"() => getComputedStyle(document.querySelector('{swatch}')).backgroundImage")
            assert drawn.startswith("linear-gradient(to right, rgb(5, 10, 172) 0%"), drawn
            assert "now dark → light" in page.get_attribute(f"#reverse-colormap-{PID}", "title")
            page.click(f"#reverse-colormap-{PID}")
            page.wait_for_function(f"() => getComputedStyle(document.querySelector('{swatch}')).backgroundImage"
                                   ".startsWith('linear-gradient(to right, rgb(220, 220, 220) 0%')")
            assert "now light → dark" in page.get_attribute(f"#reverse-colormap-{PID}", "title")
            assert page.locator(swatch).is_visible()

            # a categorical colour has no map: no swatch
            page.select_option(TILE + 'select.axis-key-select[data-axis="color"]', "leiden")
            page.wait_for_timeout(1500)
            assert not page.locator(swatch).is_visible()
            assert not errors, errors
            page.close()
        finally:
            browser.close()


LOG = {"type": "obs", "key": "total_counts", "column": "", "log": True}   # 103 .. 9950

# the trace carrying the colour bar, i.e. the points (one invisible point in large-plot mode)
BAR = f"""() => {{
    const gd = document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot');
    const t = gd.data.find(t => t.marker && t.marker.colorbar && Array.isArray(t.marker.color));
    const cb = t.marker.colorbar;
    return {{ cmin: t.marker.cmin, cmax: t.marker.cmax, tickvals: cb.tickvals || null, ticktext: cb.ticktext || null }};
}}"""


def _type(page, sel, value):
    page.fill(sel, str(value))
    page.locator(sel).dispatch_event("change")
    page.wait_for_timeout(600)


def _notices(page):
    """What the Log scale says about a limit: the hint under the Min/Max boxes (it was a toast)."""
    assert not page.evaluate("() => document.querySelectorAll('.notification').length"), "a toast, not the hint"
    return page.evaluate("() => [...document.querySelectorAll('.color-log-hint:not([hidden])')].map(n => n.textContent.replace(/\\s+/g, ' '))")


def _saved(page):
    return page.evaluate("() => window.PanelManager.saveLayout().panelConfigs['%s']" % PID)


def test_log_limits_are_data_values(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=LOG))
            lo, hi = math.log10(102.97683205853679), math.log10(9949.681746793087)
            bar = page.evaluate(BAR)
            assert (bar["cmin"], bar["cmax"]) == (pytest.approx(lo), pytest.approx(hi))
            assert page.input_value(f"#color-min-{PID}") == "103"
            assert page.input_value(f"#color-max-{PID}") == "9950"
            # 1-2-5 ticks in data units (whole decades gave one tick, 1000, and Plotly's log10 labels)
            assert bar["ticktext"] == ["200", "500", "1000", "2000", "5000"]
            assert [10 ** v for v in bar["tickvals"]] == [pytest.approx(float(t)) for t in bar["ticktext"]]

            # typed values are data values
            _type(page, f"#color-max-{PID}", 5000)
            bar = page.evaluate(BAR)
            assert bar["cmax"] == pytest.approx(math.log10(5000))
            assert page.input_value(f"#color-max-{PID}") == "5000"
            assert bar["ticktext"] == ["200", "500", "1000", "2000", "5000"]
            # what links and panel sets store: data values, marked as such
            cfg = _saved(page)
            assert (cfg["colorMax"], cfg["colorRangeUnits"]) == (5000, "data")
            assert cfg["colorMin"] == pytest.approx(102.97683205853679)

            # at or below 0 there is no log: Min starts at the floor, Max is refused, both say why
            _type(page, f"#color-min-{PID}", 0)
            assert page.evaluate(BAR)["cmin"] == pytest.approx(lo)
            assert page.input_value(f"#color-min-{PID}") == "103"
            assert any("at or below 0" in n and "floor" in n for n in _notices(page)), _notices(page)
            _type(page, f"#color-max-{PID}", -1)
            assert page.evaluate(BAR)["cmax"] == pytest.approx(math.log10(5000)), "Max unchanged"
            assert page.input_value(f"#color-max-{PID}") == "5000"
            assert any("Max must be above 0" in n for n in _notices(page)), _notices(page)

            # a locked range keeps its data values when Log goes off and on again
            page.click(f"#lock-range-{PID}")
            page.click(f"#log-color-{PID}")
            page.wait_for_timeout(1000)
            bar = page.evaluate(BAR)
            assert (bar["cmin"], bar["cmax"]) == (pytest.approx(102.97683205853679), pytest.approx(5000))
            assert page.input_value(f"#color-max-{PID}") == "5000"
            page.click(f"#log-color-{PID}")
            page.wait_for_timeout(1000)
            assert page.evaluate(BAR)["cmax"] == pytest.approx(math.log10(5000))
            assert page.input_value(f"#color-max-{PID}") == "5000"
            assert not errors, errors
            page.close()
        finally:
            browser.close()


@pytest.mark.parametrize("mode", ["regular", "large"])
def test_log_limits_in_old_and_new_links(request, mode):
    """A link saved before 0.4 stored log10 bounds under Log; it opens with the range it had."""
    root = request.getfixturevalue("server" if mode == "regular" else "large_server")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            old = dict(color=LOG, colorMin=2.5, colorMax=3.5, lockColorRange=True)            # no marker: log10
            new = dict(color=LOG, colorMin=316.2277660168379, colorMax=3162.2776601683795,
                       lockColorRange=True, colorRangeUnits="data")
            for extra in (old, new):
                page, errors = _open(browser, _link(root, **extra))
                bar = page.evaluate(BAR)
                assert (bar["cmin"], bar["cmax"]) == (pytest.approx(2.5), pytest.approx(3.5)), (mode, extra)
                assert page.input_value(f"#color-min-{PID}") == "316"
                assert page.input_value(f"#color-max-{PID}") == "3162"
                assert bar["ticktext"] == ["500", "1000", "2000"], bar
                cfg = _saved(page)
                assert (cfg["colorMin"], cfg["colorMax"]) == (pytest.approx(316.2277660168379), pytest.approx(3162.2776601683795))
                assert cfg["colorRangeUnits"] == "data"
                assert not errors, errors
                page.close()
        finally:
            browser.close()


LEGEND = f"""() => {{
    const gd = document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot');
    const busy = [...gd.querySelectorAll('.az-wait[data-state=working]')].filter(e => e.offsetParent !== null).length;
    // the title as named: Plotly's text is indented and followed by a blank line (utils/legend-options.js)
    return {{ title: (gd.layout.legend && gd.layout.legend.title && gd.layout.legend.title.text.replace(/^\\u00a0+|<br>\\u00a0$/g, '')) || null,
              // the colour traces; the focused-cell highlight comes and goes on its own
              names: gd.data.map(t => t.name || '').filter(n => !n.startsWith('Focused')).join('|'), busy }};
}}"""


@pytest.mark.parametrize("slow", ["column", "category colours"])
def test_slow_recolour_shows_busy(server, slow):
    """A remote store answers in seconds; until the new colours are drawn the panel says it is busy."""
    delay_ms = 3000
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 1100})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            if slow == "column":
                def column(route):
                    page.wait_for_timeout(delay_ms)
                    route.continue_()
                page.route(lambda u: "/api/v1/data/obs" in u and "leiden" in u, column)
            else:
                # the store has uns.leiden_colors (the fixture has none); reading them is slow
                def structure(route):
                    body = route.fetch().json()
                    body.setdefault("uns", {}).setdefault("keys", []).append("leiden_colors")
                    route.fulfill(json=body)
                page.route("**/api/v1/data/dataset_structure*", structure)

                def colours(route):
                    page.wait_for_timeout(delay_ms)
                    route.fulfill(json={"data": ["#%02x%02x%02x" % (40 * i % 256, 90, 200 - 9 * i) for i in range(20)],
                                        "uns_key": "leiden_colors"})
                page.route("**/api/v1/data/uns/leiden_colors*", colours)
            page.goto(_link(server, color={"type": "obs", "key": "cell_type", "column": ""}))
            page.wait_for_selector(TILE + ".js-plotly-plot", timeout=30000)
            page.wait_for_function(f"() => !document.querySelector('.tile[data-tile-id=\"{PID}\"] .az-wait[data-state=working]')")
            page.wait_for_timeout(500)
            before = page.evaluate(LEGEND)
            assert before["title"] == "cell_type" and not before["busy"], before

            page.select_option(TILE + 'select.axis-key-select[data-axis="color"]', "leiden")
            page.wait_for_timeout(delay_ms // 2)
            during = page.evaluate(LEGEND)
            assert during["busy"], f"no busy state while the {slow} loads: {during}"
            assert during["title"] == "cell_type" and during["names"] == before["names"], \
                ("the legend changed before the colours arrived", during)

            until(page, f"""() => {{
                const gd = document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot');
                return gd.layout.legend && gd.layout.legend.title && gd.layout.legend.title.text.replace(/^\\u00a0+|<br>\\u00a0$/g, '') === 'leiden'
                    && !gd.querySelector('.az-wait[data-state=working]');
            }}""", timeout=15)
            after = page.evaluate(LEGEND)
            assert after["names"] != before["names"] and not after["busy"], after
            assert not errors, errors
            page.close()
        finally:
            browser.close()


LINEAR = {"type": "obs", "key": "total_counts", "column": ""}
LO, HI = 102.97683205853679, 9949.681746793087   # total_counts, the data range


def _toggle_log(page):
    page.click(f"#log-color-{PID}")
    page.wait_for_timeout(1200)


@pytest.mark.parametrize("mode", ["regular", "large"])
def test_log_toggle_redraws_without_refresh(request, mode):
    """Clicking Log rescales the colours and the colour bar at once (range, 1-2-5 ticks, Min/Max boxes),
    on and off, unlocked: it used to keep the previous units' cmin/cmax until the panel's Refresh."""
    server = request.getfixturevalue("server" if mode == "regular" else "large_server")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=LINEAR))
            bar = page.evaluate(BAR)
            assert (bar["cmin"], bar["cmax"]) == (pytest.approx(LO), pytest.approx(HI))
            assert bar["tickvals"] is None

            _toggle_log(page)
            bar = page.evaluate(BAR)
            assert (bar["cmin"], bar["cmax"]) == (pytest.approx(math.log10(LO)), pytest.approx(math.log10(HI))), bar
            assert bar["ticktext"] == ["200", "500", "1000", "2000", "5000"], bar
            assert [10 ** v for v in bar["tickvals"]] == [pytest.approx(float(t)) for t in bar["ticktext"]]
            assert page.input_value(f"#color-min-{PID}") == "103"
            assert page.input_value(f"#color-max-{PID}") == "9950"
            cfg = _saved(page)
            assert cfg["color"]["log"] is True and cfg["colorRangeUnits"] == "data", cfg
            assert cfg["colorMax"] == pytest.approx(HI)
            if mode == "regular":   # the colours themselves are log10 values
                colours = page.evaluate(f"""() => document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot')
                                            .data[0].marker.color.filter(Number.isFinite)""")
                assert max(colours) == pytest.approx(math.log10(HI))

            # a typed Max under Log, then Log off: back to the linear data range (not locked)
            _toggle_log(page)
            bar = page.evaluate(BAR)
            assert (bar["cmin"], bar["cmax"]) == (pytest.approx(LO), pytest.approx(HI)), bar
            assert bar["tickvals"] is None and bar["ticktext"] is None, bar
            assert page.input_value(f"#color-max-{PID}") == "9950"
            assert _saved(page)["color"].get("log") is False

            # and on again: the same as the first time
            _toggle_log(page)
            bar = page.evaluate(BAR)
            assert bar["cmax"] == pytest.approx(math.log10(HI)), bar
            assert bar["ticktext"] == ["200", "500", "1000", "2000", "5000"], bar

            # a locked range after toggling: a share link built from the saved config opens the same
            _type(page, f"#color-max-{PID}", 5000)
            page.click(f"#lock-range-{PID}")
            _toggle_log(page)                      # off, locked: the same data values, linear
            cfg = _saved(page)
            assert (cfg["colorMax"], cfg["lockColorRange"]) == (pytest.approx(5000), True), cfg
            assert page.evaluate(BAR)["cmax"] == pytest.approx(5000)
            assert not errors, errors
            page.close()

            keep = {k: cfg[k] for k in ("color", "colorMin", "colorMax", "lockColorRange", "colorRangeUnits") if k in cfg}
            page, errors = _open(browser, _link(server, **keep))
            bar = page.evaluate(BAR)
            assert (bar["cmin"], bar["cmax"]) == (pytest.approx(LO), pytest.approx(5000)), bar
            assert page.input_value(f"#color-max-{PID}") == "5000"
            _toggle_log(page)                      # on again from the link: still 5000, in log units
            assert page.evaluate(BAR)["cmax"] == pytest.approx(math.log10(5000))
            assert page.input_value(f"#color-max-{PID}") == "5000"
            assert not errors, errors
            page.close()
        finally:
            browser.close()


@pytest.mark.parametrize("mode", ["regular", "large"])
def test_log_untick_redraws_without_refresh(request, mode):
    """The other direction on its own: a panel opened WITH Log, Log unticked, no Refresh. The colour
    bar goes back to the linear data range with Plotly's own ticks, and the boxes follow."""
    server = request.getfixturevalue("server" if mode == "regular" else "large_server")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=LOG))
            bar = page.evaluate(BAR)
            assert bar["cmax"] == pytest.approx(math.log10(HI)), bar
            assert bar["ticktext"] == ["200", "500", "1000", "2000", "5000"], bar

            _toggle_log(page)
            bar = page.evaluate(BAR)
            assert (bar["cmin"], bar["cmax"]) == (pytest.approx(LO), pytest.approx(HI)), bar
            assert bar["tickvals"] is None and bar["ticktext"] is None, bar
            assert page.input_value(f"#color-min-{PID}") == "103"
            assert page.input_value(f"#color-max-{PID}") == "9950"
            assert _saved(page)["color"].get("log") is False
            if mode == "regular":   # the colours themselves are back to data values
                colours = page.evaluate(f"""() => document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot')
                                            .data[0].marker.color.filter(Number.isFinite)""")
                assert max(colours) == pytest.approx(HI)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


SIGNED = {"type": "obsm", "key": "X_umap", "column": "0"}   # about -3.9 .. 2.4: both signs

ORDER = f"""() => {{
    const gd = document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot');
    // large-plot mode: one single-colour trace per colour step, drawn in trace order
    const lum = c => {{ const m = c.match(/[\\d.]+/g).map(Number); return 0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]; }};
    const steps = gd.data.filter(t => t.meta === 'az-points' && typeof t.marker.color === 'string'
                                      && t.marker.color.startsWith('rgb'));
    if (steps.length) return {{ lums: steps.map(t => lum(t.marker.color)) }};
    const t = gd.data.find(t => t.marker && Array.isArray(t.marker.color) && t.marker.colorscale !== undefined);
    return {{ values: t.marker.color }};
}}"""


@pytest.mark.parametrize("mode", ["regular", "large"])
def test_strong_on_top_follows_a_sequential_map(request, mode):
    """Blues with Reverse (pale = low), Min 0.3 locked: values far below 0.3 are clamped to the pale end
    and are drawn underneath; the strong blue ones (high) are on top. |value| put them over the blue."""
    server = request.getfixturevalue("server" if mode == "regular" else "large_server")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            # large-plot mode bins over [Min, Max]: a Min below 0 puts pale bins on both sides of 0,
            # where |bin centre| drew the palest ones (near Min) over the middle ones
            page, errors = _open(browser, _link(server, color=SIGNED, colorScale="Blues", colorReversed=True,
                                                colorMin=0.3 if mode == "regular" else -2, colorMax=2.4,
                                                lockColorRange=True))
            got = page.evaluate(ORDER)
            if mode == "regular":
                v = [x for x in got["values"] if x is not None]
                below = [i for i, x in enumerate(v) if x <= 0.3]
                above = [i for i, x in enumerate(v) if x > 0.3]
                assert below and above and max(below) < min(above), "pale (clamped) points first, strong blue last"
                assert [v[i] for i in above] == sorted(v[i] for i in above)
                assert min(v) < -1 and v.index(min(v)) < min(above), "the most negative value is underneath"
            else:
                lums = got["lums"]
                assert len(lums) > 2 and all(a >= b - 1e-9 for a, b in zip(lums, lums[1:])), lums
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_strong_on_top_centred_is_unchanged(server):
    """Center at 0: still |value| ascending (the strongest of either sign on top)."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=SIGNED, colorScale="RdBu", centeringActive=True))
            v = [x for x in page.evaluate(ORDER)["values"] if x is not None]
            assert [abs(x) for x in v] == sorted(abs(x) for x in v)
            pick_map(page, PID, "Blues")                         # a sequential map, still centred: |value|
            page.wait_for_timeout(1000)
            v = [x for x in page.evaluate(ORDER)["values"] if x is not None]
            assert [abs(x) for x in v] == sorted(abs(x) for x in v)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


@pytest.fixture(scope="module")
def volcano_server(tmp_path_factory):
    """The fixture with two gene-by-gene matrices (varp), so a gene plot can be the issue's volcano:
    GENE000's rows of spearman_smoothed (x) and spearman_fold_change (y, and the colour)."""
    import shutil
    import numpy as np
    import zarr
    data = tmp_path_factory.mktemp("volcano-data")
    store = data / "fixture_small.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    g = zarr.open_group(str(store), mode="r+")
    n = g["var"]["_index"].shape[0]
    rng = np.random.default_rng(7)
    fold = rng.uniform(-0.95, 0.95, size=(n, n)).astype("float32")
    fold[0, :4] = [-0.9, -0.6, 0.95, 0.4]          # strongly anti-correlated and strongly correlated partners
    for name, values in (("spearman_fold_change", fold), ("spearman_smoothed", fold * 0.8)):
        arr = g["varp"].create_array(name, shape=values.shape, dtype="float32")
        arr[:] = values
        arr.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(str(store))
    home = tmp_path_factory.mktemp("home-volcano")
    proc, root = _serve(home, data_dir=data)
    yield root, str(store)
    proc.terminate()
    proc.wait(10)


def test_strong_on_top_volcano_blues_reverse_min_locked(volcano_server):
    """The issue's setup: a volcano coloured by a gene's spearman_fold_change row, Blues with Reverse
    (pale = low), Min 0.3 and Lock Range. The strongly positive partners (the bar's top end) are drawn
    last; the strongly anti-correlated ones, clamped to the pale bottom of the bar, stay underneath.
    On 0.4.0 |value| drew them on top of the blue ones."""
    root, store = volcano_server
    gid = "gene-plot-v"
    row = lambda key: {"type": "varp", "key": key, "column": "GENE000", "locked": False}
    plot = {"id": gid, "x": row("spearman_smoothed"), "y": row("spearman_fold_change"), "z": None,
            "color": row("spearman_fold_change"), "colorScale": "Blues", "colorReversed": True,
            "colorMin": 0.3, "colorMax": 0.95, "lockColorRange": True}
    view = {"v": 1, "constants": {"focusedGene": "GENE000"},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": gid, "controlsVisible": False}],
                       "panelConfigs": {gid: plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    url = f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 1100})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.wait_for_selector(f'.tile[data-tile-id="{gid}"] .js-plotly-plot', timeout=30000)
            page.wait_for_timeout(1000)
            got = page.evaluate("""(gid) => { const gd = document.querySelector('.tile[data-tile-id="' + gid + '"] .js-plotly-plot');
                const t = gd.data.find(t => t.marker && Array.isArray(t.marker.color) && t.marker.colorscale !== undefined);
                return { type: t.type, values: t.marker.color, reversed: !!t.marker.reversescale, cmin: t.marker.cmin }; }""", gid)
            assert got["type"] == "scattergl" and got["reversed"] and got["cmin"] == pytest.approx(0.3), got
            v = [x for x in got["values"] if x is not None]
            above = [i for i, x in enumerate(v) if x > 0.3]
            anti = [i for i, x in enumerate(v) if x < -0.3]
            assert above and anti
            assert max(anti) < min(above), "anti-correlated (pale, clamped) genes are drawn under the strong blue ones"
            assert [v[i] for i in above] == sorted(v[i] for i in above), "and the strongest blue last"
            assert v[-1] == pytest.approx(max(v))
            assert not errors, errors
            page.close()
        finally:
            browser.close()


COUNTS = {"type": "obs", "key": "total_counts", "column": ""}

DRAWN_SCALE = f"""() => {{
    const gd = document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot');
    const i = gd.data.findIndex(t => t.marker && Array.isArray(t.marker.color) && t.marker.colorscale !== undefined);
    return {{ stops: gd._fullData[i].marker.colorscale,
              steps: gd.data.filter(t => t.meta === 'az-points' && typeof t.marker.color === 'string').map(t => t.marker.color),
              swatch: (document.querySelector('.tile[data-tile-id="{PID}"] .color-scale-swatch, .tile[data-tile-id="{PID}"] [id^=color-scale-swatch]') || {{}}).style?.backgroundImage || '' }};
}}"""


def _pick_map(page, name):
    pick_map(page, PID, name)
    page.wait_for_timeout(700)


def test_every_map_draws_its_own_colours(server):
    """Each map the picker offers reaches Plotly as itself. Inferno, Magma and Plasma are not Plotly
    names: passed by name they silently drew Plotly's default (RdBu's stops)."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=COUNTS))
            names = page.evaluate(f"() => [...document.querySelectorAll('#color-scale-{PID} option')].map(o => o.value)")
            assert {"Inferno", "Magma", "Plasma", "RdBu", "Viridis"} <= set(names), names
            drawn = {}
            for name in names:
                _pick_map(page, name)
                drawn[name] = json.dumps(page.evaluate(DRAWN_SCALE)["stops"])
            same = {}
            for name, stops in drawn.items():
                same.setdefault(stops, []).append(name)
            assert all(len(v) == 1 for v in same.values()), [v for v in same.values() if len(v) > 1]
            ends = {n: json.loads(drawn[n]) for n in ("Inferno", "Magma", "Plasma")}
            assert (ends["Inferno"][0][1], ends["Inferno"][-1][1]) == ("#000004", "#fcffa4")
            assert (ends["Magma"][0][1], ends["Magma"][-1][1]) == ("#000004", "#fcfdbf")
            assert (ends["Plasma"][0][1], ends["Plasma"][-1][1]) == ("#0d0887", "#f0f921")
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_large_plot_maps_draw_their_own_colours(large_server):
    """Large-plot mode colours its steps from the resolved stops: Inferno's are not RdBu's."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(large_server, color=COUNTS, colorScale="RdBu"))
            rdbu = page.evaluate(DRAWN_SCALE)["steps"]
            _pick_map(page, "Inferno")
            page.wait_for_timeout(800)
            inferno = page.evaluate(DRAWN_SCALE)["steps"]
            assert rdbu and inferno and set(rdbu) != set(inferno)
            # Inferno runs black -> pale yellow: its darkest step is near black
            lum = lambda c: sum(w * float(x) for w, x in zip((0.2126, 0.7152, 0.0722), c[c.index("(") + 1:-1].split(",")[:3]))
            assert min(lum(c) for c in inferno) < 40, inferno
            assert not errors, errors
            page.close()
        finally:
            browser.close()


CENTER = f"""() => {{ const b = document.querySelector('#center-colormap-{PID}');
    return {{ on: b.getAttribute('aria-pressed') === 'true', disabled: b.disabled, title: b.title,
             boxTitle: document.querySelector('#color-max-{PID}').title }}; }}"""


def _click(page, what):
    page.click(f"#{what}-{PID}")
    page.wait_for_timeout(1000)


def _range(page):
    bar = page.evaluate(BAR)
    return (bar["cmin"], bar["cmax"]), (page.input_value(f"#color-min-{PID}"), page.input_value(f"#color-max-{PID}"))


@pytest.mark.parametrize("mode,lo,hi,m", [("regular", -1, 2, 2), ("regular", 0.5, 2, 2), ("regular", -3, -1, 3),
                                          ("large", -1, 2, 2)])
def test_center_on_a_locked_range(request, mode, lo, hi, m):
    """Center at 0 with Lock Range on draws [-m, m], m the larger |locked limit|; the boxes show it, the
    button and boxes name the locked limits, and Center off brings them back. It used to keep the locked
    limits with Center lit: [0.5, 2] "centred" was drawn 0.5 to 2."""
    root = request.getfixturevalue("server" if mode == "regular" else "large_server")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(root, color=SIGNED, colorScale="RdBu",
                                                colorMin=lo, colorMax=hi, lockColorRange=True))
            assert _range(page) == ((lo, hi), (str(lo), str(hi)))
            _click(page, "center-colormap")
            assert _range(page) == ((-m, m), (str(-m), str(m)))
            c = page.evaluate(CENTER)
            assert c["on"] and not c["disabled"], c
            assert f"locked limits {lo} to {hi} come back when Center at 0 is off" in c["title"], c
            assert f"Drawn {-m} to {m}" in c["boxTitle"], c
            cfg = _saved(page)
            assert cfg["colorLockedLimits"] == [lo, hi] and (cfg["colorMin"], cfg["colorMax"]) == (-m, m), cfg

            # a link saved like this opens the same, and Center off there brings the limits back
            keep = {k: cfg[k] for k in ("color", "colorScale", "colorMin", "colorMax", "lockColorRange",
                                        "centeringActive", "colorLockedLimits", "colorRangeUnits")}
            linked, errors2 = _open(browser, _link(root, **keep))
            assert _range(linked) == ((-m, m), (str(-m), str(m)))
            _click(linked, "center-colormap")
            assert _range(linked) == ((lo, hi), (str(lo), str(hi)))
            assert not errors2, errors2
            linked.close()

            _click(page, "center-colormap")
            assert _range(page) == ((lo, hi), (str(lo), str(hi)))
            c = page.evaluate(CENTER)
            assert not c["on"] and c["boxTitle"] == "", c
            assert "colorLockedLimits" not in _saved(page)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_center_on_a_locked_range_old_link(server):
    """A link saved before (Center at 0 and Lock Range on, limits 0.5 to 2, no kept limits) opens centred
    on +-2 and keeps 0.5 to 2 for when Center goes off."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=SIGNED, colorMin=0.5, colorMax=2,
                                                lockColorRange=True, centeringActive=True))
            assert _range(page) == ((-2, 2), ("-2", "2"))
            _click(page, "center-colormap")
            assert _range(page) == ((0.5, 2), ("0.5", "2"))
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_center_then_lock_and_unlock(server):
    """Centred first, then locked: the symmetric range is the locked one (Center off keeps it). Unlocking
    while centred on kept limits recentres on the data at once, not after a Refresh."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=SIGNED))
            _click(page, "center-colormap")
            (cmin, cmax), _ = _range(page)
            assert cmin == -cmax and 3.5 < cmax < 4.5
            _click(page, "lock-range")
            _type(page, f"#color-max-{PID}", 1)              # centred: Min mirrors
            assert _range(page) == ((-1, 1), ("-1", "1"))
            _click(page, "center-colormap")
            assert _range(page) == ((-1, 1), ("-1", "1")), "typed while centred: that is the locked range"
            assert "colorLockedLimits" not in _saved(page)

            _type(page, f"#color-min-{PID}", 0.5)            # [0.5, 1]
            _click(page, "center-colormap")
            assert _range(page)[0] == (-1, 1)
            _click(page, "lock-range")                       # unlocked, centred: the data's symmetric range
            assert _range(page)[0] == (pytest.approx(-cmax), pytest.approx(cmax))
            assert "colorLockedLimits" not in _saved(page)
            assert page.evaluate(CENTER)["boxTitle"] == ""
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_center_disabled_on_a_zero_locked_range(server):
    """A locked range of 0 to 0 has nothing to centre: the button is disabled and says why."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=SIGNED, colorMin=0, colorMax=0, lockColorRange=True))
            c = page.evaluate(CENTER)
            assert c["disabled"] and "Nothing to centre" in c["title"], c
            _click(page, "lock-range")                       # unlocked: centring means the data's range again
            assert not page.evaluate(CENTER)["disabled"]
            _click(page, "lock-range")
            _type(page, f"#color-max-{PID}", 2)              # a range again
            assert not page.evaluate(CENTER)["disabled"]
            assert not errors, errors
            page.close()
        finally:
            browser.close()


@pytest.mark.parametrize("mode,lo", [("regular", 500), ("regular", 0), ("regular", -5), ("large", -5)])
def test_log_on_a_locked_range(request, mode, lo):
    """Log with Lock Range on: a locked Min above 0 is drawn as is; at or below 0 (no log) from the floor,
    the smallest positive value, as Log draws such values unlocked, and it says so. Log off brings the
    typed Min back; it used to stay at the floor (103)."""
    root = request.getfixturevalue("server" if mode == "regular" else "large_server")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(root, color=LINEAR, colorMin=lo, colorMax=5000, lockColorRange=True))
            _toggle_log(page)
            drawn = lo if lo > 0 else LO
            assert _range(page) == ((pytest.approx(math.log10(drawn)), pytest.approx(math.log10(5000))),
                                    (str(round(drawn)), "5000"))
            if lo <= 0:
                assert any(f"Min {lo} is at or below 0" in n and "come back when Log is off" in n
                           for n in _notices(page)), _notices(page)
                assert f"locked limits {lo} to 5000 come back when Log is off" in page.evaluate(CENTER)["boxTitle"]
                assert _saved(page)["colorLockedLimits"] == [lo, 5000]
            else:
                assert "colorLockedLimits" not in _saved(page)
            _toggle_log(page)
            assert _range(page) == ((lo, 5000), (str(lo), "5000"))
            assert "colorLockedLimits" not in _saved(page)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_log_on_a_locked_negative_range(server):
    """Locked -5 to -1 on a positive column: under Log Min starts at the floor, Max (no log) at the top,
    both said; Log off brings -5 to -1 back."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=LINEAR, colorMin=-5, colorMax=-1, lockColorRange=True))
            _toggle_log(page)
            assert _range(page)[0] == (pytest.approx(math.log10(LO)), pytest.approx(math.log10(HI)))
            said = _notices(page)
            assert any("Max must be above 0" in n and "Min -5 is at or below 0" in n for n in said), said
            _toggle_log(page)
            assert _range(page) == ((-5, -1), ("-5", "-1"))
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_log_then_lock_then_center(server):
    """Log on, then locked: Lock keeps what is drawn; Center at 0 under Log centres log10 values (decades
    around 1) and says so; with the locked limits kept for Center off."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=dict(LINEAR, log=True)))
            _click(page, "lock-range")
            assert _range(page)[0] == (pytest.approx(math.log10(LO)), pytest.approx(math.log10(HI)))
            assert "decades around 1" in page.evaluate(CENTER)["title"]
            _click(page, "center-colormap")
            m = math.log10(HI)
            assert _range(page)[0] == (pytest.approx(-m), pytest.approx(m))
            c = page.evaluate(CENTER)
            assert "Centred on the locked range" in c["title"] and "decades around 1" in c["title"], c
            _click(page, "center-colormap")
            assert _range(page) == ((pytest.approx(math.log10(LO)), pytest.approx(m)), ("103", "9950"))
            assert not errors, errors
            page.close()
        finally:
            browser.close()
