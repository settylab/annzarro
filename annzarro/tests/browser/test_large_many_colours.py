"""A large plot coloured by a column with more categories than colours (design-many-colour-categories A2.3 step D).

The shared store of tests/many_colours_store.py (2,400 cells, a grid of points) is served with
``ui.defaults.large_plot_points: 100``, so every plot here is drawn in large-plot mode.

- ``l3`` (79 categories, stored colours) under Dataset colors: at most 64 entries; a category that stands alone keeps its
  exact stored colour; the two categories with one identical colour share one entry; the strip says colours are combined;
  the hover names the exact category and says it is drawn with another.
- ``plain`` (70 categories, no stored colours): the smallest are one grey entry, other; the hover says "(in other)".
- ``colorsPast: 'repeat'`` gives the picture before this work: rank mod 64, one legend group per colour.
- ``few`` (5 categories): nothing is combined, nothing is said.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import threading

import numpy as np
import pytest

from annzarro.tests import many_colours_store as store
from annzarro.tests.zarr_compat import open_group, write_array

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

COLS, ROWS = 50, store.N_OBS // 50


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("many")
    _client, path = store.build(tmp)
    store.clear()
    # a grid of points: every cell has a place of its own, so a hover finds one cell
    root = open_group(path, mode="a")
    obsm = root.require_group("obsm")
    i = np.arange(store.N_OBS)
    a = write_array(obsm, "X_grid", np.stack([i % COLS, i // COLS], axis=1).astype(np.float32))
    a.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    home = tmp_path_factory.mktemp("home")
    cfg = home / "large.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n")
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)(
            "annzarro console script not found")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(tmp / "data"), "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    # the server says when it listens; what it says after is drained so it never blocks on a full pipe
    for line in proc.stdout:
        if b"Serving on" in line:
            break
    else:
        proc.kill()
        pytest.fail("server did not start")
    threading.Thread(target=lambda: [None for _ in proc.stdout], daemon=True).start()
    yield base, path
    proc.terminate()
    proc.wait(10)


def _link(base, path, column, **settings):
    cfg = {"id": "cell-plot-M", "title": "umap", "z": None,
           "x": {"type": "obsm", "key": "X_grid", "column": "0"},
           "y": {"type": "obsm", "key": "X_grid", "column": "1"},
           "color": {"type": "obs", "key": column, "column": ""}, "pointSize": 8, "pointOpacity": 1, **settings}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-M", "controlsVisible": True}],
                               "controlState": {"cell-plot-M": True}, "panelConfigs": {"cell-plot-M": cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={path}#view={enc}"


STATE = """() => {
  const tile = document.querySelector('.tile[data-tile-id="cell-plot-M"]');
  const g = tile && tile.querySelector('.js-plotly-plot');
  if (!g || !g._fullData) return null;
  const real = (t) => t.x && !(t.x.length === 1 && t.x[0] === null) && !/Focused/.test(t.name || '');
  const points = g._fullData.filter(t => t.meta === 'az-points' && real(t));
  const legend = g._fullData.filter(t => t.meta === 'az-legend' && t.name !== 'NA');
  const tag = tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
  const busy = [...document.querySelectorAll('.loading-overlay, .spinner-border')].filter(e => e.offsetParent !== null).length;
  const st = g.__largeState;
  return {
    drawn: points.reduce((n, t) => n + t.x.length, 0),
    groups: points.map(t => ({group: t.legendgroup, name: t.name, color: t.marker.color, n: t.x.length, x: t.x[0], y: t.y[0]})),
    legend: legend.map(t => ({group: t.legendgroup, name: t.name, color: t.marker.color, rank: t.legendrank})),
    tag: tag ? tag.textContent.trim() : null,
    indexed: !!(st && st.index),
    busy
  };
}"""


def _drawn(page):
    """The state once the plot holds every cell, the hover index is built and nothing is loading."""
    page.wait_for_function(f"""() => {{ const s = ({STATE})();
        return !!s && !s.busy && s.drawn === {store.N_OBS} && s.indexed && s.groups.length > 0; }}""", timeout=90000)
    return page.evaluate(STATE)


def _label(column, rank):
    return f"{column}-{store.COLUMNS[column]['code_of_rank'][rank]:03d}"


def _hover(page, x, y):
    """The text of the large plot's tooltip with the colour line in it, with the pointer on the data point (x, y)."""
    box = page.evaluate("""([x, y]) => {
      const g = document.querySelector('.tile[data-tile-id="cell-plot-M"] .js-plotly-plot');
      const r = g.querySelector('.nsewdrag').getBoundingClientRect();
      return {x: r.left + g._fullLayout.xaxis.l2p(x), y: r.top + g._fullLayout.yaxis.l2p(y)};
    }""", [x, y])
    page.mouse.move(box["x"] + 2, box["y"] + 2)
    page.mouse.move(box["x"], box["y"])
    page.wait_for_function("""() => { const t = document.querySelector('.large-plot-tip');
        return t && t.style.display !== 'none' && t.children.length >= 4; }""",
                           timeout=30000)
    return page.evaluate("() => document.querySelector('.large-plot-tip').innerText")


def _run(base, path, column, check, **settings):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950})
            page.goto(_link(base, path, column, **settings))
            check(page, _drawn(page))
        finally:
            browser.close()


def test_l3_keeps_stored_colours_and_joins_the_identical_pair(server):
    base, path = server
    spec = store.COLUMNS["l3"]

    def check(page, s):
        assert len(s["groups"]) <= 64 and len(s["legend"]) <= 64 and len(s["legend"]) == len(s["groups"])
        assert len({g["group"] for g in s["groups"]}) == len(s["groups"])
        assert all(g["group"].startswith("az-colour-entry-") for g in s["groups"])
        by_name = {e["name"]: e["color"] for e in s["legend"]}
        # the largest categories stand alone, each in the exact colour stored for it
        for r in (0, 1, 2):
            assert by_name[_label("l3", r)].lower() == spec["colours"][r].lower(), r
        # ranks 3 and 10 hold one colour: one entry names both
        pair = [e for e in s["legend"] if _label("l3", 3) in e["name"]]
        assert len(pair) == 1 and _label("l3", 10) in pair[0]["name"], [e["name"] for e in s["legend"]]
        assert pair[0]["color"].lower() == spec["colours"][3].lower()
        # the legend keeps the column's order: each entry stands where its first (largest) member does
        listed = [e["name"] for e in sorted(s["legend"], key=lambda e: e["rank"])]
        lead = [spec["code_of_rank"].index(int(n.split(",")[0].split(" +")[0].rsplit("-", 1)[1])) for n in listed]
        assert lead == sorted(lead) and len(set(lead)) == len(lead) and lead[0] == 0, lead
        # the strip says it
        assert s["tag"] == "Colors combined: 79 categories in 64", s["tag"]
        # the hover names the exact category and says what it is drawn with
        entry = next(g for g in s["groups"] if g["name"] == pair[0]["name"])
        tip = _hover(page, entry["x"], entry["y"])
        assert (_label("l3", 3) in tip or _label("l3", 10) in tip) and "(drawn with 1 other)" in tip, tip

    _run(base, path, "l3", check, categoryPalette="uns")


def test_columns_without_stored_colours_draw_the_smallest_as_grey_other(server):
    base, path = server
    spec = store.COLUMNS["plain"]

    def check(page, s):
        assert len(s["legend"]) == 64
        other = [e for e in s["legend"] if e["name"].startswith("other (")]
        assert len(other) == 1 and other[0]["name"] == "other (7 categories)", [e["name"] for e in s["legend"]][-3:]
        assert other[0]["color"].lower() == "#808080"
        assert s["tag"] == "Other: 7 categories", s["tag"]
        # the 63 largest keep a colour of their own, in the palette's order
        own = [e for e in s["legend"] if not e["name"].startswith("other (")]
        assert len(own) == 63 and len({e["color"] for e in own}) == 63
        entry = next(g for g in s["groups"] if g["name"] == other[0]["name"])
        assert entry["n"] == sum(spec["sizes"][63:])
        tip = _hover(page, entry["x"], entry["y"])
        smallest = {_label("plain", r) for r in range(63, 70)}
        assert any(name in tip for name in smallest) and "(in other)" in tip, tip

    _run(base, path, "plain", check, categoryPalette="uns")


def test_repeat_the_colors_is_the_picture_before(server):
    base, path = server

    def check(page, s):
        assert [g["group"] for g in s["legend"]][:3] == ["az-colour-group-0", "az-colour-group-1", "az-colour-group-2"]
        assert len(s["legend"]) == 64
        first = s["legend"][0]["name"]
        assert _label("l3", 0) in first and _label("l3", 64) in first, first   # rank 0 shares its colour with rank 64
        assert s["tag"] == "Colors repeat: 79 categories in 64 colors", s["tag"]
        entry = next(g for g in s["groups"] if g["group"] == "az-colour-group-0")
        tip = _hover(page, entry["x"], entry["y"])
        assert "(drawn with" not in tip and "(in other)" not in tip, tip

    _run(base, path, "l3", check, categoryPalette="uns", colorsPast="repeat")


def test_the_447_stress_column_is_at_most_64_entries(server):
    base, path = server

    def check(page, s):
        assert len(s["legend"]) <= 64 and len(s["groups"]) <= 64
        assert s["tag"] == f"Colors combined: 447 categories in {len(s['legend'])}", s["tag"]
        # 60 hues in all: every entry is one hue, whatever joined
        assert sum(g["n"] for g in s["groups"]) == store.N_OBS

    _run(base, path, "sub", check, categoryPalette="uns")


def test_a_column_within_the_colours_says_nothing(server):
    base, path = server
    spec = store.COLUMNS["few"]

    def check(page, s):
        assert s["tag"] is None
        assert len(s["legend"]) == 5
        by_name = {e["name"]: e["color"] for e in s["legend"]}
        for r in range(5):
            assert by_name[_label("few", r)].lower() == spec["colours"][r].lower()

    _run(base, path, "few", check, categoryPalette="uns")
