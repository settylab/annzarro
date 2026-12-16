"""A Cell Grouping of more than 64 groups as the colour of a plot (design-many-colour-categories A2.3 step E), regular and large path.

The shared store of tests/many_colours_store.py (2,400 cells) holds the groupings: a Cell Grouping of one column is one group per
category, with the column's own colours when it stores some. ``plain`` is a grouping of 70 groups on the default palette (its colours
repeat every 64 by position, which says nothing of the groups: it draws as other), ``l3`` one of 79 groups with 79 stored colours (two identical, two near).

Each is drawn with the grouping as colour of a Cell Plot, once in the regular path and once in the large one
(``ui.defaults.large_plot_points: 100``): at most 64 entries and legend names, the tag says how colours are drawn, a group that stands
alone keeps its colour, the hover names the exact group. ``colorsPast: 'repeat'`` is the picture before: rank mod 64.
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

COLS = 50
GA = "cell-grouping-A"
PID = "cell-plot-M"
SHOTS = os.environ.get("ANNZARRO_SHOTS")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(tmp_path_factory, large):
    tmp = tmp_path_factory.mktemp("grouping-colours")
    _client, path = store.build(tmp)
    store.clear()
    root = open_group(path, mode="a")
    i = np.arange(store.N_OBS)
    a = write_array(root.require_group("obsm"), "X_grid", np.stack([i % COLS, i // COLS], axis=1).astype(np.float32))
    a.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    home = tmp_path_factory.mktemp("home")
    cfg = home / "c.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n" if large else "ui: {}\n")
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
    return proc, f"http://127.0.0.1:{port}", path


@pytest.fixture(scope="module", params=["regular", "large"])
def server(request, tmp_path_factory):
    proc, base, path = _serve(tmp_path_factory, request.param == "large")
    yield request.param, base, path
    proc.terminate()
    proc.wait(10)


def _link(base, path, column, **settings):
    plot = {"id": PID, "title": "umap", "z": None,
            "x": {"type": "obsm", "key": "X_grid", "column": "0"}, "y": {"type": "obsm", "key": "X_grid", "column": "1"},
            "color": {"type": "cell-group", "key": GA, "column": ""}, "pointSize": 8, "pointOpacity": 1, **settings}
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": column}}]}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}],
                               "controlState": {PID: True}, "panelConfigs": {PID: plot, GA: grouping}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={path}#view={enc}"


# the point traces, their legend entries and the colour-entries tag, whichever path drew the plot
STATE = """() => {
  const tile = document.querySelector('.tile[data-tile-id="cell-plot-M"]');
  const g = tile && tile.querySelector('.js-plotly-plot');
  const all = g && (g._fullData || g.data);
  if (!all) return null;
  const real = (t) => t.x && !(t.x.length === 1 && t.x[0] === null) && !/Focused/.test(t.name || '');
  const points = all.filter(t => t.meta === 'az-points' && real(t));
  const legend = all.filter(t => t.meta === 'az-legend' && t.name !== 'NA' && t.name !== 'Not in any group');
  const tag = tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
  const busy = [...document.querySelectorAll('.loading-overlay, .spinner-border')].filter(e => e.offsetParent !== null).length;
  const st = g.__largeState;
  return {
    drawn: points.reduce((n, t) => n + t.x.length, 0),
    large: !!st,
    indexed: !!(st && st.index),
    groups: points.map(t => ({group: t.legendgroup, name: t.name, color: t.marker.color, n: t.x.length, x: t.x[0], y: t.y[0],
                              hover: (t.hovertext || [])[0] || ''})),
    legend: legend.map(t => ({group: t.legendgroup, name: t.name, color: t.marker.color})),
    tag: tag ? tag.textContent.trim() : null,
    busy
  };
}"""


def _drawn(page, kind, tag=True):
    page.wait_for_function(f"""() => {{ const s = ({STATE})();
        return !!s && !s.busy && s.drawn === {store.N_OBS} && s.groups.length > 0 && s.large === {str(kind == 'large').lower()}
            && (s.large ? s.indexed : true) && {'!!s.tag' if tag else 'true'}; }}""", timeout=90000)
    return page.evaluate(STATE)


def _label(column, rank):
    return f"{column}-{store.COLUMNS[column]['code_of_rank'][rank]:03d}"


def _hover(page, kind, entry):
    """What the hover says of the first point of an entry: the plot's hover line (regular) or the large plot's tooltip."""
    if kind == "regular":
        return entry["hover"]
    box = page.evaluate("""([x, y]) => {
      const g = document.querySelector('.tile[data-tile-id="cell-plot-M"] .js-plotly-plot');
      const r = g.querySelector('.nsewdrag').getBoundingClientRect();
      return {x: r.left + g._fullLayout.xaxis.l2p(x), y: r.top + g._fullLayout.yaxis.l2p(y)};
    }""", [entry["x"], entry["y"]])
    page.mouse.move(box["x"] + 2, box["y"] + 2)
    page.mouse.move(box["x"], box["y"])
    page.wait_for_function("""() => { const t = document.querySelector('.large-plot-tip');
        return t && t.style.display !== 'none' && t.children.length >= 4; }""", timeout=30000)
    return page.evaluate("() => document.querySelector('.large-plot-tip').innerText")


def _run(server, column, check, tag=True, shot=None, **settings):
    kind, base, path = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950})
            page.goto(_link(base, path, column, **settings))
            state = _drawn(page, kind, tag)
            if SHOTS and shot:
                os.makedirs(SHOTS, exist_ok=True)
                page.screenshot(path=os.path.join(SHOTS, f"{shot}-{kind}.png"))
            check(page, kind, state)
        finally:
            browser.close()


def test_a_grouping_on_the_default_palette_draws_the_last_groups_as_grey_other(server):
    """Its colours are the default palette by position, which says nothing about the groups: no 'Colors combined' for plain-000 and
    plain-064, which only happen to repeat a colour. As a column with no stored colours it is 63 groups and one grey other."""
    spec = store.COLUMNS["plain"]

    def check(page, kind, s):
        assert len(s["groups"]) == 64 and len(s["legend"]) == 64, (len(s["groups"]), len(s["legend"]))
        assert sum(g["n"] for g in s["groups"]) == store.N_OBS
        other = [e for e in s["legend"] if e["name"].startswith("other (")]
        assert len(other) == 1 and other[0]["name"] == "other (7 categories)", [e["name"] for e in s["legend"]][-3:]
        assert other[0]["color"].lower() == "#808080"
        assert s["tag"] == "Other: 7 categories", s["tag"]
        own = [e for e in s["legend"] if e not in other]
        assert len(own) == 63 and len({e["color"] for e in own}) == 63, "63 groups, 63 colours of their own"
        assert not any("," in e["name"] for e in own), [e["name"] for e in own if "," in e["name"]][:3]
        entry = next(g for g in s["groups"] if g["name"] == other[0]["name"])
        tip = _hover(page, kind, entry)
        assert any(f"plain-{c:03d}" in tip for c in range(70)) and "(in other)" in tip, tip

    _run(server, "plain", check, shot="grouping-70")


def test_a_lone_group_keeps_the_groupings_own_colour(server):
    spec = store.COLUMNS["l3"]
    by_label = {_label("l3", r): c for r, c in enumerate(spec["colours"])}

    def check(page, kind, s):
        assert len(s["legend"]) <= 64 and s["tag"] == "Colors combined: 79 categories in 64", (len(s["legend"]), s["tag"])
        alone = [e for e in s["legend"] if e["name"] in by_label]
        assert len(alone) >= 40, [e["name"] for e in s["legend"]][:5]
        for e in alone:
            assert e["color"].lower() == by_label[e["name"]].lower(), e
        # the hover names the exact group of a lone entry, and says nothing of other entries
        entry = next(g for g in s["groups"] if g["name"] in by_label)
        tip = _hover(page, kind, entry)
        assert entry["name"] in tip and "(drawn with" not in tip, tip

    _run(server, "l3", check, shot="grouping-79")


def test_repeat_the_colors_is_rank_mod_64_for_a_grouping_too(server):
    def check(page, kind, s):
        assert [g["group"] for g in s["legend"]][:2] == ["az-colour-group-0", "az-colour-group-1"], [g["group"] for g in s["legend"]][:3]
        assert len(s["legend"]) == 64
        assert s["tag"] == "Colors repeat: 70 categories in 64 colors", s["tag"]

    _run(server, "plain", check, colorsPast="repeat")
