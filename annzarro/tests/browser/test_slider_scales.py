"""The plot sliders give fine control at the low end, and the boxes beside them edit the plot.

Point size and opacity move on log tracks and colour min/max in quantile
space (static/js/utils/slider-scales.js), so the bottom of each track is the
low range a large plot needs. One headless Chromium session opens the
committed 200-cell fixture coloured by ``total_counts`` and:

- clicks each slider at 10% of its track and checks the value lands in the
  low range (size about 0.3 px, opacity about 0.004, colour about the 2nd
  percentile of the plotted values: the colour tracks are finer towards both ends) and reaches the plot;
- types into each number box and checks the plot takes the typed value;
- opens a link with values from the old linear tracks (size 0.1, below the
  log track) and checks they are drawn unchanged.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import pytest
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402  (retries a read of a figure that is not there yet)
from annzarro.tests.browser.test_cell_gene_plot_options import open_point_size  # noqa: E402  (the point size is in Plot options since WP-5b)

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_render_drift as drift  # noqa: E402
from annzarro.tests.browser.test_render_drift import browser  # noqa: E402,F401 (the fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
PID = "cell-plot-a"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(home, *extra):
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    # this checkout's package, not whatever "annzarro" is installed
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", DATA_DIR, "--no-browser", "--auth-disabled", *extra],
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
    """The same fixture drawn by the large-plot path (typed arrays, binned colour traces)."""
    home = tmp_path_factory.mktemp("home-large")
    cfg = home / "large.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n")
    proc, root = _serve(home, "--config", str(cfg))
    yield root
    proc.terminate()
    proc.wait(10)


def _link(root, **extra):
    plot = {"id": PID,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": {"type": "obs", "key": "total_counts", "column": ""}, **extra}
    hierarchy = [{"type": "tile", "id": PID, "controlsVisible": True}]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "panelConfigs": {PID: plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    store = os.path.join(DATA_DIR, "fixture_small.zarr")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"


# the trace carrying the colour bar, i.e. the points
MARKER = f"""() => {{
    const gd = document.querySelector('#plot-container-{PID} .js-plotly-plot')
        || document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot');
    const t = gd.data.find(t => t.marker && t.marker.colorbar && Array.isArray(t.marker.color));
    return {{ size: t.marker.size, opacity: t.marker.opacity, cmin: t.marker.cmin, cmax: t.marker.cmax,
              colors: t.marker.color.filter(Number.isFinite) }};
}}"""


def _open(browser, url):
    page = browser.new_page(viewport={"width": 1400, "height": 1100})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    drift.count_due(page)
    page.goto(url)
    page.wait_for_selector(f'.tile[data-tile-id="{PID}"] .js-plotly-plot', timeout=30000)
    drift.quiet(page)
    return page, errors


def _click_track(page, sel, fraction):
    """Click a range input at `fraction` of its thumb's travel."""
    box = page.locator(sel).bounding_box()
    thumb = 16  # Bootstrap's form-range thumb; the thumb centre travels width - thumb
    x = box["x"] + thumb / 2 + fraction * (box["width"] - thumb)
    page.mouse.click(x, box["y"] + box["height"] / 2)
    drift.quiet(page)


def _marker(page):
    drift.quiet(page)
    return page.evaluate(MARKER)


def _type(page, sel, value):
    page.fill(sel, str(value))
    page.locator(sel).dispatch_event("change")
    drift.quiet(page)


def test_sliders_low_end_and_number_boxes(browser, server):
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))

            # --- size: 10% of the log track is about 0.3 px, not 2 px
            open_point_size(page, PID)
            _click_track(page, f"#point-size-{PID}", 0.10)
            size = float(page.input_value(f"#point-size-input-{PID}"))
            assert size == 0.392, size                     # the smallest size scattergl draws
            assert _marker(page)["size"] == pytest.approx(size)

            # --- opacity: 10% of the log track is about 0.004, not 0.1
            _click_track(page, f"#point-opacity-{PID}", 0.10)
            opacity = float(page.input_value(f"#point-opacity-input-{PID}"))
            assert 0.002 <= opacity <= 0.006, opacity
            assert _marker(page)["opacity"] == pytest.approx(opacity)

            # --- opacity 1.0 is reachable exactly (the right end of the track)
            _click_track(page, f"#point-opacity-{PID}", 1.0)
            page.locator(f"#point-opacity-{PID}").press("End")
            drift.quiet(page)
            assert page.input_value(f"#point-opacity-input-{PID}") == "1"
            assert _marker(page)["opacity"] == 1

            # --- colour: the track is eased towards both ends, so 10% of it is the 2nd percentile of the values
            colors = sorted(_marker(page)["colors"])
            n = len(colors)
            # half way is the median: on this column a linear track gives 5026,
            # below the 46th percentile
            _click_track(page, f"#color-max-slider-{PID}", 0.5)
            value = float(page.input_value(f"#color-max-{PID}"))
            assert colors[int(0.46 * (n - 1))] <= value <= colors[int(0.54 * (n - 1))], value
            for which in ("max", "min"):
                _click_track(page, f"#color-{which}-slider-{PID}", 0.10)
                value = float(page.input_value(f"#color-{which}-{PID}"))
                lo, hi = colors[int(0.01 * (n - 1))], colors[int(0.03 * (n - 1))]
                assert lo <= value <= hi, (which, value, lo, hi)
                drawn = _marker(page)["c" + which]
                assert drawn == value, (which, drawn, value)      # the box and the plot hold the same number

            # --- the number boxes edit the plot, also off the tracks' range
            open_point_size(page, PID)
            _type(page, f"#point-size-input-{PID}", 1.7)
            assert _marker(page)["size"] == 1.57          # snapped: 4 steps of 100/255 px
            assert page.input_value(f"#point-size-input-{PID}") == "1.57"
            _type(page, f"#point-opacity-input-{PID}", 0.003)
            assert _marker(page)["opacity"] == 0.003
            _type(page, f"#color-max-{PID}", 20000)
            assert _marker(page)["cmax"] == 20000
            assert page.input_value(f"#color-max-slider-{PID}") == "1000"   # pinned to the end
            open_point_size(page, PID)
            _type(page, f"#point-size-input-{PID}", 0.1)                     # below one step
            assert _marker(page)["size"] == 0.392
            assert page.input_value(f"#point-size-{PID}") == "0"
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_old_linear_link_values_are_drawn_unchanged(browser, server):
    """A link saved with the linear tracks opens with the same size, opacity and colour range."""
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            url = _link(server, pointSize=0.1, pointOpacity=0.37, colorMin=1000, colorMax=4321.5)
            page, errors = _open(browser, url)
            m = _marker(page)
            assert m["size"] == 0.1
            assert m["opacity"] == 0.37
            assert (m["cmin"], m["cmax"]) == (1000, 4321.5)
            open_point_size(page, PID)                     # the size is in Plot options, drawn when it is open
            assert page.input_value(f"#point-size-input-{PID}") == "0.1"
            assert page.input_value(f"#point-opacity-input-{PID}") == "0.37"
            assert "is-auto" not in page.get_attribute(f"#point-size-input-{PID}", "class")
            assert "is-auto" not in page.get_attribute(f"#point-opacity-input-{PID}", "class")
            assert page.input_value(f"#color-min-{PID}") == "1000"
            assert page.input_value(f"#color-max-{PID}") == "4321.5"       # the box shows the value as stored
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_large_plot_mode_sliders(browser, large_server):
    """Large-plot mode keeps typed arrays; its colour sliders are quantile tracks as well."""
    import zarr
    store = zarr.open(os.path.join(DATA_DIR, "fixture_small.zarr"), mode="r")
    colors = sorted(float(v) for v in store["obs"]["total_counts"][:])
    n = len(colors)
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(large_server))
            traces = """() => document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot').data""" % PID
            assert len(page.evaluate(traces)) > 2, "not drawn by the large-plot path"

            open_point_size(page, PID)
            _click_track(page, f"#point-size-{PID}", 0.10)
            size = float(page.input_value(f"#point-size-input-{PID}"))
            assert size == 0.392, size
            drift.quiet(page)
            sizes = {t["marker"]["size"] for t in page.evaluate(traces) if t.get("x") and len(t["x"]) > 1}
            assert sizes == {size}, sizes

            _click_track(page, f"#color-max-slider-{PID}", 0.5)
            value = float(page.input_value(f"#color-max-{PID}"))
            assert colors[int(0.46 * (n - 1))] <= value <= colors[int(0.54 * (n - 1))], value
            drift.quiet(page)
            bar = [t for t in page.evaluate(traces) if t["marker"].get("colorbar")]
            assert bar and bar[0]["marker"]["cmax"] == pytest.approx(value, rel=0.01), bar[:1]

            # every change redraws in this mode; the next one keeps the bound just set
            _click_track(page, f"#color-min-slider-{PID}", 0.10)
            drift.quiet(page)
            assert float(page.input_value(f"#color-max-{PID}")) == value
            bar = [t for t in page.evaluate(traces) if t["marker"].get("colorbar")]
            assert bar[0]["marker"]["cmax"] == pytest.approx(value, rel=0.01)
            assert bar[0]["marker"]["cmin"] <= colors[int(0.03 * (n - 1))]
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_automatic_point_style(browser, server):
    """Without a size or opacity in the link both are automatic: shown, marked, and ended by a user value."""
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))
            m = _marker(page)
            # 200 points: the curve is flat, today's default (base.yaml: 5 px, opaque), as the
            # size scattergl draws it: 13 steps of 100/255 px = 5.1 (5 drew the same)
            assert (m["size"], m["opacity"]) == (5.1, 1)
            size_box, opacity_box = f"#point-size-input-{PID}", f"#point-opacity-input-{PID}"
            open_point_size(page, PID)                     # the size is in Plot options, drawn when it is open
            assert page.input_value(size_box) == "5.1"
            assert "is-auto" in page.get_attribute(size_box, "class")
            assert "auto" in page.get_attribute(size_box, "title")
            assert "active" in page.get_attribute(f"#point-size-auto-{PID}", "class")
            assert "active" in page.get_attribute(f"#point-opacity-auto-{PID}", "class")

            open_point_size(page, PID)
            _type(page, size_box, 2.5)
            assert _marker(page)["size"] == 2.35            # snapped to 6 steps
            assert "is-auto" not in page.get_attribute(size_box, "class")
            assert "is-auto" in page.get_attribute(opacity_box, "class"), "opacity is still automatic"
            assert "active" not in page.get_attribute(f"#point-size-auto-{PID}", "class")
            assert "active" in page.get_attribute(f"#point-opacity-auto-{PID}", "class")

            # a Refresh redraws (and recomputes automatic values): the user's size stays (the header's; the plot's own
            # Refresh is gone, decision 39)
            page.click("#refresh-dataset")
            drift.quiet(page)
            assert _marker(page)["size"] == 2.35

            # the saved layout (what links and sessions store) says which values are automatic
            cfg = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs['%s']" % PID)
            assert (cfg["pointSize"], cfg["autoPointSize"]) == (2.35, False)
            assert (cfg["pointOpacity"], cfg["autoPointOpacity"]) == (1, True)

            open_point_size(page, PID)
            page.click(f"#point-size-auto-{PID}")
            drift.quiet(page)
            assert _marker(page)["size"] == 5.1
            assert "is-auto" in page.get_attribute(size_box, "class")
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def _plot_pixels(page):
    """The plot at fixed axes, as an image array (the axes do not follow a marker change)."""
    import io
    import numpy as np
    from PIL import Image
    page.evaluate("""() => Plotly.relayout(document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot'),
                     {'xaxis.range': [-3, 3], 'yaxis.range': [-3, 3]})""" % PID)
    drift.quiet(page)
    png = page.locator(f'.tile[data-tile-id="{PID}"] .js-plotly-plot').screenshot()
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).astype(int)


@pytest.mark.parametrize("mode", ["regular", "large"])
@pytest.mark.parametrize("size,opacity", [(0.5, 0.3), (1, 0.6), (2, 1), (6, 0.2)])
def test_marker_change_draws_like_a_fresh_load(browser, request, mode, size, opacity):
    """2D plots (both modes) set size/opacity in the regl scene, not by Plotly.restyle (a restyle reruns
    calc for every trace: V8 out of memory at 95.6M, heap nearly doubled at 5M). It must draw what a fresh
    load at those values draws (per-point colours here; the focused-cell highlight in the regular mode)."""
    server = request.getfixturevalue("server" if mode == "regular" else "large_server")
    colour = {"color": {"type": "obs", "key": "total_counts", "column": ""}}
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            ref_page, errors = _open(browser, _link(server, pointSize=size, pointOpacity=opacity, **colour))
            ref = _plot_pixels(ref_page)
            ref_page.close()

            page, errors2 = _open(browser, _link(server, **colour))
            page.evaluate("""() => { window.__restyles = 0; document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot')
                             .on('plotly_restyle', () => window.__restyles++); }""" % PID)
            open_point_size(page, PID)
            _type(page, f"#point-size-input-{PID}", size)
            _type(page, f"#point-opacity-input-{PID}", opacity)
            state = page.evaluate("""() => { const gd = document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot');
                const pts = gd.data.filter(t => t.x && t.x.length > 1);
                return { restyles: window.__restyles, sizes: [...new Set(pts.map(t => t.marker.size))],
                         scene: [...new Set(gd._fullLayout._plots.xy._scene.markerOptions
                                 .filter((o, i) => o && pts.includes(gd.data[i])).map(o => o.size))] }; }""" % PID)
            assert state["restyles"] == 0, "a size/opacity change must not restyle"
            assert len(state["sizes"]) == 1 and state["sizes"] == state["scene"], state
            # the box shows the size scattergl draws: whole steps of 100/255 px
            shown = float(page.input_value(f"#point-size-input-{PID}"))
            assert round(255 * shown / 100) == max(1, round(255 * size / 100)), shown
            assert state["sizes"][0] == shown
            page.keyboard.press("Escape")           # Plot options closed: the plot as a fresh load shows it
            got = _plot_pixels(page)
            assert got.shape == ref.shape
            differ = int((abs(got - ref).max(axis=2) > 8).sum())
            assert differ <= 0.001 * got.shape[0] * got.shape[1], f"{differ} pixels differ from a fresh load"
            assert not errors and not errors2, errors + errors2
            page.close()
        finally:
            browser.close()


def test_hover_finds_the_point_after_a_size_change(browser, server):
    """Hover reads calcdata positions, which the direct regl update leaves alone: after a size change
    the hover label is still the point under the cursor."""
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, highlightFocusedCell=False))
            open_point_size(page, PID)
            _type(page, f"#point-size-input-{PID}", 6)
            _type(page, f"#point-opacity-input-{PID}", 0.3)
            assert _marker(page)["size"] == 5.88
            # the most isolated point of the first trace, and where it is on screen
            target = page.evaluate("""() => {
                const gd = document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot');
                const t = gd._fullData.findIndex(d => d.x && d.x.length > 1);
                const xs = gd._fullData[t].x, ys = gd._fullData[t].y, xa = gd._fullLayout.xaxis, ya = gd._fullLayout.yaxis;
                const all = gd._fullData.flatMap(d => (d.x || []).map((x, i) => [xa.l2p(x), ya.l2p(d.y[i])]));
                let best = -1, gap = -1;
                xs.forEach((x, i) => { const px = xa.l2p(x), py = ya.l2p(ys[i]);
                    const d = Math.min(...all.filter(q => q[0] !== px || q[1] !== py).map(q => Math.hypot(q[0] - px, q[1] - py)));
                    if (d > gap) { gap = d; best = i; } });
                const box = gd.querySelector('.nsewdrag').getBoundingClientRect();
                window.__hover = null;
                gd.on('plotly_hover', (e) => { window.__hover = { curve: e.points[0].curveNumber, i: e.points[0].pointIndex }; });
                return { curve: t, i: best, gap, x: box.left + xa.l2p(xs[best]), y: box.top + ya.l2p(ys[best]) };
            }""" % PID)
            assert target["gap"] > 8, target
            page.mouse.move(target["x"] - 40, target["y"] - 40)
            page.mouse.move(target["x"], target["y"], steps=4)
            page.wait_for_function("() => window.__hover !== null", timeout=5000)
            hover = page.evaluate("() => window.__hover")
            assert (hover["curve"], hover["i"]) == (target["curve"], target["i"]), (hover, target)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


@pytest.fixture(scope="module")
def faint_server(tmp_path_factory):
    """Server default opacity 0.5: on the 200-cell fixture the 2D automatic opacity is then 0.5, not 1."""
    home = tmp_path_factory.mktemp("home-faint")
    cfg = home / "faint.yaml"
    cfg.write_text("ui:\n  defaults:\n    point_opacity: 0.5\n")
    proc, root = _serve(home, "--config", str(cfg))
    yield root
    proc.terminate()
    proc.wait(10)


POINTS = """() => { const gd = document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot');
    const t = gd.data.filter(t => t.x && t.x.length > 1);
    return { types: [...new Set(t.map(d => d.type))], opacity: [...new Set(t.map(d => d.marker.opacity))] }; }""" % PID


# What the automatic rule gives the plot drawn now (utils/point-style.js autoPointStyle, from its points, size and plot area); 1 where
# the scene says the browser cannot blend by depth (its status is a fallback), as the automatic 3D opacity is then
RULE = """async () => {
    const gd = document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot');
    const m = { ...(await import('/static/js/utils/point-style.js')), ...(await import('/static/js/utils/view-point-style.js')),
                ...(await import('/static/js/panels/plot-utilities/plot-make.js')), ...(await import('/static/js/utils/slider-scales.js')) };
    const traces = gd.data.filter(t => t.x && t.x.length > 1 && t.marker);
    const n = traces.reduce((s, t) => s + t.x.length, 0);
    const scene = gd._fullLayout.scene && gd._fullLayout.scene._scene;
    const st = scene && typeof scene.getOITStatus === 'function' ? scene.getOITStatus() : null;
    const fallback = !!st && st.mode === 'legacy' && !['off', 'no-oit-objects'].includes(st.reason);
    const want = m.autoPointStyle(n, { ...m.pointStyleBase(), opaque3D: fallback }, !!gd._fullLayout.scene, m.plotArea(gd)).opacity;
    return { want, fallback, slider: String(Math.round(m.opacityScale.toPos(want) * 1000)) };
}""" % PID


def test_3d_automatic_opacity_follows_the_rule(browser, faint_server):
    """Automatic opacity in 3D is what the automatic rule gives this plot's points, size and area (0.9.1: translucent scatter3d
    points blend by depth), and 1 where the browser cannot blend by depth; back in 2D it is the 2D automatic value again.
    The opacity tooltip says why."""
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(faint_server))
            box = f"#point-opacity-input-{PID}"
            assert page.evaluate(POINTS) == {"types": ["scattergl"], "opacity": [0.5]}
            assert page.input_value(box) == "0.5"

            page.click(f"#z-axis-toggle-{PID}")
            page.wait_for_function(POINTS.replace("return {", "return t.length && t[0].type === 'scatter3d' && {"),
                                   timeout=30000)
            drift.quiet(page)
            rule = page.evaluate(RULE)
            assert page.evaluate(POINTS) == {"types": ["scatter3d"], "opacity": [rule["want"]]}, rule
            assert rule["want"] == 1 or not rule["fallback"], rule
            # not only the app checking itself: with depth blending available this fixture's 3D plot is translucent (its cap is 0.5)
            assert rule["fallback"] or rule["want"] < 1, rule
            assert page.input_value(box) == f"{rule['want']:g}"
            assert page.input_value(f"#point-opacity-{PID}") == rule["slider"]        # the slider at the rule's value
            assert "is-auto" in page.get_attribute(box, "class")
            assert "blend by depth" in page.get_attribute(box, "title")

            page.click(f"#z-axis-toggle-{PID}")
            page.wait_for_function(POINTS.replace("return {", "return t.length && t[0].type === 'scattergl' && {"),
                                   timeout=30000)
            drift.quiet(page)
            assert page.evaluate(POINTS) == {"types": ["scattergl"], "opacity": [0.5]}
            assert page.input_value(box) == "0.5"
            assert "blend by depth" not in page.get_attribute(box, "title")
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_3d_keeps_a_chosen_opacity(browser, faint_server):
    """An opacity the user chose (here from the link) stays in 3D; only the tooltip says how overlaps blend."""
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(faint_server, pointOpacity=0.3))
            page.click(f"#z-axis-toggle-{PID}")
            page.wait_for_function(POINTS.replace("return {", "return t.length && t[0].type === 'scatter3d' && {"),
                                   timeout=30000)
            drift.quiet(page)
            assert page.evaluate(POINTS)["opacity"] == [0.3]
            assert page.input_value(f"#point-opacity-input-{PID}") == "0.3"
            assert "blend by depth" in page.get_attribute(f"#point-opacity-input-{PID}", "title")
            assert not errors, errors
            page.close()
        finally:
            browser.close()


SORT_STATE = """() => { const gd = document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot');
    const pts = gd.data.filter(t => t.x && t.x.length > 1);
    const c = pts[0].marker.color.map(v => Math.abs(v));
    const b = document.getElementById('sort-by-color-%s');
    return { type: pts[0].type, sorted: pts.some(t => !!t._azOrder),
             ascending: c.every((v, i) => i === 0 || c[i - 1] <= v),
             highlight: gd.data.some(t => /^focused (cell|gene)$/i.test((t.name || '').trim())),
             disabled: b.disabled, active: b.classList.contains('active'), title: b.title }; }""" % (PID, PID)


def test_strong_on_top_is_off_in_3d(browser, server):
    """In 3D depth decides which points are in front: the toggle is disabled with that reason, the
    points keep data order whatever the setting, and the 2D setting applies again back in 2D."""
    colour = {"color": {"type": "obs", "key": "total_counts", "column": ""}}
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, **colour))
            s = page.evaluate(SORT_STATE)
            assert (s["type"], s["sorted"], s["ascending"], s["disabled"], s["active"]) == ("scattergl", True, True, False, True), s

            page.click(f"#z-axis-toggle-{PID}")
            page.wait_for_function(SORT_STATE.replace("return {", "return pts.length && pts[0].type === 'scatter3d' && {"),
                                   timeout=30000)
            drift.quiet(page)
            s = page.evaluate(SORT_STATE)
            assert s["disabled"] and s["title"] == "In 3D, depth decides which points are in front", s
            assert s["active"], "the 2D setting is shown, not changed"
            assert not s["sorted"] and not s["ascending"], "3D points keep data order"
            assert s["highlight"], "the focused-cell highlight still works in 3D"

            page.click(f"#z-axis-toggle-{PID}")
            page.wait_for_function(SORT_STATE.replace("return {", "return pts.length && pts[0].type === 'scattergl' && {"),
                                   timeout=30000)
            drift.quiet(page)
            s = page.evaluate(SORT_STATE)
            assert (s["sorted"], s["ascending"], s["disabled"], s["active"]) == (True, True, False, True), s
            assert s["title"] == "Draw the largest |color| values on top"

            # off in 2D stays off through a 3D round trip
            page.click(f"#sort-by-color-{PID}")
            drift.quiet(page)
            assert page.evaluate(SORT_STATE)["active"] is False
            for kind in ("scatter3d", "scattergl"):
                page.click(f"#z-axis-toggle-{PID}")
                page.wait_for_function(SORT_STATE.replace("return {", f"return pts.length && pts[0].type === '{kind}' && {{"),
                                       timeout=30000)
                drift.quiet(page)
            s = page.evaluate(SORT_STATE)
            assert (s["active"], s["sorted"], s["disabled"]) == (False, False, False), s
            cfg = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs['%s']" % PID)
            assert cfg["sortByColor"] is False and not cfg.get("z"), cfg
            assert not errors, errors
            page.close()
        finally:
            browser.close()


# `([pid, which]) => bound|null`: the drawn colour bound, null while the plot has no figure (until() retries on null)
DRAWN = """([pid, which]) => {
    const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
    const t = gd && gd.data && gd.data.find(t => t.marker && t.marker.colorbar);
    return t ? t.marker['c' + which] : null;
}"""
LINK_HAS = """async ([pid, which, want]) => {
    const enc = new URLSearchParams(location.hash.slice(1)).get('view');
    if (!enc) return false;
    const b = enc.replace(/^z1\\./, '').replace(/-/g, '+').replace(/_/g, '/');
    const bytes = Uint8Array.from(atob(b + '='.repeat((4 - b.length % 4) % 4)), (c) => c.charCodeAt(0));
    const text = enc.startsWith('z1.')
        ? await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text()
        : new TextDecoder().decode(bytes);
    return JSON.parse(text).layout.panelConfigs[pid]['color' + which] === want;
}"""


def _drawn(page, which):
    return page.evaluate(DRAWN, [PID, which])


DRAWN_WHEN = """([pid, which, kind, ref]) => {
    const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
    const t = gd && gd.data && gd.data.find(t => t.marker && t.marker.colorbar);
    if (!t) return null;
    const v = t.marker['c' + which];
    return (kind === 'gt' ? v > ref : kind === 'lt' ? v < ref : v === ref) ? { v } : null;
}"""


def _drawn_is(page, which, kind, ref):
    """Wait until the drawn bound `which` is above ('gt'), below ('lt') or equal ('eq') to `ref`; return it."""
    return until(page, DRAWN_WHEN, [PID, which, kind, ref], timeout=10)["v"]


SETTLED = """async ([pid, which, kind, ref, slider, pos]) => {
    const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
    const t = gd && gd.data && gd.data.find(t => t.marker && t.marker.colorbar);
    if (!t) return null;
    const el = document.querySelector(slider);
    const { valueOnTrack } = await import('/static/js/utils/slider-scales.js');
    const want = valueOnTrack(jQuery(el).data('scale'), Number(el.value));
    const v = t.marker['c' + which], box = Number(document.querySelector('#color-' + which + '-' + pid).value);
    return el.value === pos && box === want && v === want && (kind === 'gt' ? v > ref : v < ref) ? { v } : null;
}"""


def _press_and_settle(page, slider, key, which, times, start, pos):
    """Press `key` `times` times; return the drawn bound once it moved off `start` and the box and the plot agree.

    The thumb stands at `pos` (steps from its end) with the box and the plot agreeing: a redraw leaves a thumb where the user put it."""
    for _ in range(times):
        page.locator(slider).press(key)
    return _wait_for(page, SETTLED, [PID, which, "gt" if key == "ArrowRight" else "lt", start, slider, pos], f"{key} x{times}")["v"]


def _wait_for(page, js, arg, what):
    try:
        return until(page, js, arg, timeout=10)
    except AssertionError as error:
        raise AssertionError(f"{what}: {error}; the box shows {page.input_value('#color-min-' + PID)} to {page.input_value('#color-max-' + PID)}, "
                             f"drawn {_drawn(page, 'min')} to {_drawn(page, 'max')}") from None


@pytest.mark.parametrize("mode", ["regular", "large"])
def test_colour_slider_ends_are_shallow(browser, request, mode):
    """Ten steps off an end stay inside the end gap; the box is the drawn number; the 90% click is the 98th percentile.

    Each phase opens its own page: in large-plot mode every change redraws, and a redraw still running would meet the next phase's input."""
    import zarr
    root = request.getfixturevalue("server" if mode == "regular" else "large_server")
    store = zarr.open(os.path.join(DATA_DIR, "fixture_small.zarr"), mode="r")
    colors = sorted(float(v) for v in store["obs"]["total_counts"][:])
    n = len(colors)
    assert len(set(colors)) == n == 200
    lo_slider, hi_slider = f"#color-min-slider-{PID}", f"#color-max-slider-{PID}"
    with drift.borrowed(browser) as p:
        browser = p.chromium.launch()
        try:
            # Min: ten steps off the minimum move the bound up, not past the second-smallest value (the end is shallow). The
            # first steps move it less than the box's quantum (a ten-thousandth of the span), so they may draw the same number
            page, errors = _open(browser, _link(root))
            _wait_for(page, DRAWN_WHEN, [PID, "min", "eq", colors[0]], "the plot starts at the minimum")
            page.locator(lo_slider).press("Home")
            value = _press_and_settle(page, lo_slider, "ArrowRight", "min", 10, colors[0], "10")
            assert colors[0] < value < colors[1], (value, colors[:2])
            assert not errors, errors
            page.close()

            # Max: the mirror statement from the maximum; the box is the drawn number, not 3 digits of it
            page, errors = _open(browser, _link(root))
            _wait_for(page, DRAWN_WHEN, [PID, "max", "eq", colors[-1]], "the plot starts at the maximum")
            before = page.input_value(f"#color-max-{PID}")
            page.locator(hi_slider).press("End")
            value = _press_and_settle(page, hi_slider, "ArrowLeft", "max", 10, colors[-1], "990")
            assert colors[-2] < value < colors[-1], (value, colors[-2:])
            assert page.input_value(f"#color-max-{PID}") != before
            assert float(page.input_value(f"#color-max-{PID}")) == value
            assert not errors, errors
            page.close()

            # a click at 90% of the Max track is the 98th percentile, not the 90th
            page, errors = _open(browser, _link(root))
            _click_track(page, hi_slider, 0.90)
            value = float(page.input_value(f"#color-max-{PID}"))
            assert colors[int(0.97 * (n - 1))] <= value <= colors[int(0.99 * (n - 1))], value

            # a typed 98th percentile is drawn exactly, the slider stands at 900, and the link holds it
            typed = colors[int(0.98 * (n - 1))]
            _type(page, f"#color-max-{PID}", typed)
            _wait_for(page, DRAWN_WHEN, [PID, "max", "eq", typed], "the typed maximum is drawn")
            assert abs(int(page.input_value(hi_slider)) - 900) <= 5, page.input_value(hi_slider)
            until(page, LINK_HAS, [PID, "Max", typed], timeout=10)
            assert not errors, errors
            page.close()
        finally:
            browser.close()
