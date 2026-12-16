"""Colouring by the obs index (`_index`, the cell names) says that its colours repeat (design-many-colour-categories A2).

The shared store of tests/many_colours_store.py has 2,400 cells with 2,400 distinct names. Colouring by them draws more
categories than colours on every path, so the strip's tag says so:

- the regular path and the large path (``ui.defaults.large_plot_points: 100``);
- a column whose rank info could not be read (the ``category_ranks`` request fails): the colours repeat and the tag says so.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
Set ANNZARRO_SHOTS=<dir> to save a PNG of each plot.
"""
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading

import pytest

from annzarro.tests import many_colours_store as store

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

SHOTS = os.environ.get("ANNZARRO_SHOTS")
PID = "cell-plot-M"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(tmp_path_factory, tmp, path, config):
    home = tmp_path_factory.mktemp("home")
    cfg = home / "c.yaml"
    cfg.write_text(config)
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)("annzarro console script not found")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(tmp / "data"), "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for line in proc.stdout:
        if b"Serving on" in line:
            break
    else:
        proc.kill()
        pytest.fail("server did not start")
    threading.Thread(target=lambda: [None for _ in proc.stdout], daemon=True).start()
    return proc, f"http://127.0.0.1:{port}"


@pytest.fixture(scope="module", params=["regular", "large"])
def server(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("index")
    _client, path = store.build(tmp)
    store.clear()
    config = "ui: {}\n" if request.param == "regular" else "ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n"
    proc, base = _serve(tmp_path_factory, tmp, path, config)
    yield request.param, base, path
    proc.terminate()
    proc.wait(10)


def _link(base, path, column, **settings):
    cfg = {"id": PID, "title": "umap", "z": None,
           "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "color": {"type": "obs", "key": column, "column": ""}, **settings}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}],
                               "controlState": {PID: True}, "panelConfigs": {PID: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={path}#view={enc}"


# the plot has drawn every cell and nothing is loading; the strip's colour-entries tag, when there is one
STATE = """() => {
  const tile = document.querySelector('.tile[data-tile-id="cell-plot-M"]');
  const g = tile && tile.querySelector('.js-plotly-plot');
  if (!g || !g._fullData) return null;
  const points = g._fullData.filter(t => t.meta === 'az-points' && t.x && !(t.x.length === 1 && t.x[0] === null) && !/Focused/.test(t.name || ''));
  const tag = tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
  const busy = [...document.querySelectorAll('.loading-overlay, .spinner-border')].filter(e => e.offsetParent !== null).length;
  return { drawn: points.reduce((n, t) => n + t.x.length, 0), traces: points.length, busy, tag: tag ? tag.textContent.trim() : null,
           tagTitle: tag ? tag.title : null };
}"""


def _drawn(page, tag=True):
    page.wait_for_function(f"""() => {{ const s = ({STATE})(); return !!s && !s.busy && s.drawn === {store.N_OBS} && s.traces > 0
        && ({'true' if tag else 'false'} ? !!s.tag : true); }}""", timeout=90000)
    return page.evaluate(STATE)


def _draw(server, column="_index", tag=True, fail_ranks=False, shot=None, **settings):
    _kind, base, path = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950})
            if fail_ranks:
                page.route(re.compile(r"category_ranks="), lambda route: route.fulfill(status=500, body="{}"))
            page.goto(_link(base, path, column, **settings))
            state = _drawn(page, tag)
            if SHOTS and shot:
                os.makedirs(SHOTS, exist_ok=True)
                page.screenshot(path=os.path.join(SHOTS, f"{shot}-{_kind}.png"))
            return state
        finally:
            browser.close()


def test_the_obs_index_says_what_is_drawn(server):
    s = _draw(server, shot="index-tag")
    # no stored colours: the largest 63 keep a colour, the rest are drawn together as other (the default past 64 categories)
    assert s["tag"] == f"Other: {store.N_OBS - 63:,} categories", s
    assert s["traces"] <= 64


def test_the_obs_index_says_its_colours_repeat_under_repeat(server):
    s = _draw(server, colorsPast="repeat", shot="index-repeat")
    assert s["tag"] == f"Colors repeat: {store.N_OBS:,} categories in 64 colors", s
    assert s["traces"] == 64 or server[0] == "large"


def test_a_column_whose_ranks_could_not_be_read_says_its_colours_repeat(server):
    s = _draw(server, column="plain", fail_ranks=True, shot="bare-tag")
    assert s["tag"] == "Colors repeat: 70 categories in 64 colors", s
