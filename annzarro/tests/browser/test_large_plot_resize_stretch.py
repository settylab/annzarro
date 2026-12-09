"""A large plot follows a continuous resize by stretching its picture and fits once when the size is still.

static/js/panels/plot-utilities/resize-stretch.js, wired in listeners.js. The size of the plot's box is changed in
steps a frame apart (well inside the settle time), and every ``Plotly.relayout`` of the graph is counted:

1. a large plot: no relayout during the steps, the picture carries a CSS scale; after them one relayout fits the
   plot to the final size and the scale is gone;
2. under Equal aspect the scale is the same on both sides;
3. a small plot and a small 3D plot keep their fit at every step and carry no scale.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")
GD = ".js-plotly-plot"
PICTURE = f"{GD} > .plot-container"


def _serve(tmp_path_factory, config):
    home = tmp_path_factory.mktemp("home")
    cfg = home / "c.yaml"
    cfg.write_text(config)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        pytest.skip("annzarro console script not found")
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", os.path.dirname(STORE), "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for i in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (i + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    return proc, root


@pytest.fixture(scope="module")
def large(tmp_path_factory):
    proc, root = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    proc, root = _serve(tmp_path_factory, "ui:\n  defaults:\n    three_d_max_points: 100000\n")
    yield root
    proc.terminate()
    proc.wait(10)


def _link(root, equal=False, z=False):
    col = lambda c: {"type": "obsm", "key": "X_umap", "column": c}
    cfg = {"id": "cell-plot-L", "title": "L", "x": col("0"), "y": col("1"), "z": col("2") if z else None,
           "pointSize": 12, "pointOpacity": 1, "equalAspect": equal}
    tile = {"type": "tile", "id": "cell-plot-L", "controlsVisible": True}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [tile], "controlState": {"cell-plot-L": True},
                                              "panelConfigs": {"cell-plot-L": cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}"


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.errors = []
            page.on("pageerror", lambda e: page.errors.append(str(e)))
            yield page
            assert not page.errors, page.errors
        finally:
            browser.close()


# count the graph's relayouts from the moment the plot is drawn
COUNT = """() => {
  const g = document.querySelector('.js-plotly-plot'); window.__relayouts = 0;
  const o = Plotly.relayout; Plotly.relayout = function (...a) { if (a[0] === g) window.__relayouts++; return o.apply(this, a); };
}"""

# the box takes each size in turn, a frame apart (about 16 ms, far inside the 130 ms settle time); returns what the
# picture carried after the last step
STEPS = """async (sizes) => {
  const g = document.querySelector('.js-plotly-plot');
  const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  for (const [w, h] of sizes) { g.style.width = w + 'px'; g.style.height = h + 'px'; await frame(); }
  const el = g.querySelector(':scope > .plot-container');
  return { relayouts: window.__relayouts, transform: el ? el.style.transform : null };
}"""

SIZES = [[1300, 600], [1100, 560], [900, 520], [700, 480], [560, 300]]


def _drawn(page, root, equal=False, z=False, large=True):
    page.goto(_link(root, equal=equal, z=z))
    page.wait_for_function(
        "(large) => { const g = document.querySelector('.js-plotly-plot');"
        " return !!g && !!g._fullLayout && g.data && g.data.length > 0 && !!g.__isLarge === large; }",
        arg=large, timeout=60000)
    page.evaluate(COUNT)
    # the plot has its own size to start from
    page.evaluate("() => { const g = document.querySelector('.js-plotly-plot'); g.style.width = '1400px'; g.style.height = '640px'; }")
    page.wait_for_function("() => document.querySelector('.js-plotly-plot')._fullLayout.width === 1400", timeout=10000)
    page.evaluate("() => { window.__relayouts = 0; }")


def _scale(transform):
    inner = transform[transform.index("(") + 1:transform.index(")")]
    return [float(v) for v in inner.split(",")]


def test_a_large_plot_is_stretched_while_it_resizes_and_fitted_once_after(page, large):
    _drawn(page, large)
    during = page.evaluate(STEPS, SIZES)
    assert during["relayouts"] == 0, during
    sx, sy = _scale(during["transform"])
    assert sx != sy, "the picture is stretched to the new box, each side by its own ratio"
    # one relayout fits the plot to the last size; the stretch is gone with it
    page.wait_for_function("() => { const g = document.querySelector('.js-plotly-plot');"
                           " return window.__relayouts >= 1 && g._fullLayout.width === 560 && !g.querySelector(':scope > .plot-container').style.transform; }",
                           timeout=10000)
    # nothing more follows (a negative assertion: there is no event to wait for)
    page.wait_for_timeout(400)
    assert page.evaluate("() => window.__relayouts") == 1


def test_equal_aspect_scales_both_sides_alike(page, large):
    _drawn(page, large, equal=True)
    assert page.evaluate("() => document.querySelector('.js-plotly-plot')._fullLayout.yaxis.scaleanchor") == "x"
    during = page.evaluate(STEPS, SIZES)
    assert during["relayouts"] == 0, during
    sx, sy = _scale(during["transform"])
    assert sx == sy, during
    page.wait_for_function("() => !document.querySelector('.js-plotly-plot > .plot-container').style.transform", timeout=10000)


@pytest.mark.parametrize("z", [False, True], ids=["2d", "3d"])
def test_a_small_plot_keeps_its_fit_at_every_step(page, small, z):
    _drawn(page, small, z=z, large=False)
    during = page.evaluate(STEPS, SIZES)
    assert not during["transform"], during
    assert during["relayouts"] >= 2, during
