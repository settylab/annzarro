"""Colour entries of a Cell Plot and a Gene Plot, in a real browser (design-many-colour-categories A2, step C).

The shared store of ``many_colours_store`` (79, 447, 70 and 5 categories, stored colours for all but ``plain``). A column with
more than 64 used categories draws in at most 64 traces, one per colour entry:

- ``similar`` (the default under Dataset colors with stored colours): a category alone in its entry keeps its exact stored
  colour, categories with an identical stored colour share one entry, and the strip says "Colors combined".
- ``other`` (no stored colours): the 63 largest keep a colour, the rest are drawn together in the grey of other.
- ``repeat``: today's picture, rank mod 64.
- the hover names the exact category, then how it is drawn.
- a Gene Plot coloured by a var column does the same.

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
import urllib.request

import pytest

from annzarro.tests import many_colours_store as store_module

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

COLUMNS = store_module.COLUMNS
SHOTS = os.environ.get("ANNZARRO_SHOTS")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("colours")
    _client, path = store_module.build(tmp, genes=True)
    store_module.clear()
    home = tmp_path_factory.mktemp("home")
    (home / "c.yaml").write_text("ui: {}\n")
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)("annzarro console script not found")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(home / "c.yaml"), "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(tmp / "data"), "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(300):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            try:
                proc.wait(0.1)           # the server's exit ends the wait, else the next try
                pytest.fail("server exited")
            except subprocess.TimeoutExpired:
                pass
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root, path
    proc.terminate()
    proc.wait(10)


def _link(root, path, column, plot="cell", past=None):
    pid = "cell-plot-M" if plot == "cell" else "gene-plot-G"
    slot = "obs" if plot == "cell" else "var"
    if plot == "cell":
        axes = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
    else:
        axes = {"x": {"type": "varm", "key": "X_gene", "column": "0"}, "y": {"type": "varm", "key": "X_gene", "column": "1"}}
    cfg = {"id": pid, "title": "colours", "z": None, **axes, "color": {"type": slot, "key": column, "column": ""}}
    if past:
        cfg["colorsPast"] = past
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": pid, "controlsVisible": True}],
                               "controlState": {pid: True}, "panelConfigs": {pid: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={path}#view={enc}", pid


# The point traces of the plot, what each is drawn with, and the strip's colour-entries tag.
STATE = """(pid) => {
  const tile = document.querySelector(`.tile[data-tile-id="${pid}"]`);
  const g = tile && tile.querySelector('.js-plotly-plot');
  if (!g || !g.data) return null;
  const points = g.data.filter(t => t.meta === 'az-points');
  const tag = tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
  return {
    traces: points.length,
    drawn: points.reduce((n, t) => n + t.x.filter(v => v !== null).length, 0),
    legend: g.data.filter(t => t.meta === 'az-legend').sort((a, b) => (a.legendrank ?? 0) - (b.legendrank ?? 0)).map(t => t.name),
    entries: points.map(t => ({ name: t.name, colour: t.marker.color, group: t.legendgroup, rank: t.legendrank,
        labels: [...new Set(t._azLabels || [])], hover: (t.hovertext || []).slice(0, 1).map(String) })),
    tag: tag ? tag.textContent.trim() : null,
    busy: [...document.querySelectorAll('.loading-overlay, .spinner-border')].filter(e => e.offsetParent !== null).length
  };
}"""

# the plot has drawn (and its colour entries tag is, or is not, in the strip)
SETTLED = """([pid, wantTag]) => {
  const tile = document.querySelector(`.tile[data-tile-id="${pid}"]`);
  const g = tile && tile.querySelector('.js-plotly-plot');
  if (!g || !g.data || !g.data.some(t => t.meta === 'az-points' && t.x && t.x.length)) return false;
  if (document.querySelector('.loading-overlay, .spinner-border') && [...document.querySelectorAll('.loading-overlay, .spinner-border')].some(e => e.offsetParent !== null)) return false;
  return !wantTag || !!tile.querySelector('.plot-status .ps-tag[data-tag="colour-entries"]');
}"""

OTHER = """async () => (await import('/static/js/utils/plot-theme.js')).otherColour()"""
PALETTE = """async () => (await import('/static/js/panels/plot-utilities/colors.js')).groupColours(64)"""


def _draw(server, column, plot="cell", past=None, tag=True, shot=None):
    root, path = server
    url, pid = _link(root, path, column, plot, past)
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        try:
            page.goto(url)
            page.wait_for_function(SETTLED, arg=[pid, tag], timeout=60000)
            state = page.evaluate(STATE, pid)
            state["other"] = page.evaluate(OTHER)
            state["palette"] = page.evaluate(PALETTE)
            if SHOTS and shot:
                os.makedirs(SHOTS, exist_ok=True)
                page.screenshot(path=os.path.join(SHOTS, f"{shot}.png"))
            return state
        finally:
            browser.close()


def _label(column, rank):
    return f"{column}-{COLUMNS[column]['code_of_rank'][rank]:03d}"


def _stored(column):
    """label -> stored colour"""
    return {_label(column, r): c for r, c in enumerate(COLUMNS[column]["colours"])}


@pytest.mark.parametrize("plot", ["cell", "gene"])
def test_l3_combines_similar_colours_into_at_most_64_entries(server, plot):
    s = _draw(server, "l3", plot=plot, shot=f"l3-similar-{plot}")
    assert s["drawn"] == store_module.N_OBS
    assert 1 < s["traces"] <= 64, s["traces"]
    assert s["tag"] == "Colors combined: 79 categories in 64", s["tag"]
    stored = _stored("l3")
    alone = [e for e in s["entries"] if len(e["labels"]) == 1]
    assert len(alone) >= 40, "most categories keep an entry of their own"
    for e in alone:
        assert e["colour"].lower() == stored[e["labels"][0]].lower(), e
        assert e["hover"][0] == f"<br>{e['labels'][0]}"                          # nothing else is said of a category alone
    # the identical pair (ranks 3 and 10) shares one entry, and no other entry mixes colours that were not close
    pair = [e for e in s["entries"] if _label("l3", 3) in e["labels"]]
    assert len(pair) == 1 and _label("l3", 10) in pair[0]["labels"]
    assert pair[0]["colour"].lower() == stored[_label("l3", 3)].lower()          # identical colours: that colour, exactly
    # an entry of several categories names each point's exact category, then how it is drawn
    many = [e for e in s["entries"] if len(e["labels"]) > 1]
    assert many and len(alone) + sum(len(e["labels"]) for e in many) == 79
    for e in many:
        m = re.fullmatch(r"<br>(l3-\d{3}) \(drawn with (\d+) others?\)", e["hover"][0])
        assert m and m.group(1) in e["labels"] and int(m.group(2)) == len(e["labels"]) - 1, e
    # the legend keeps the column's order: each entry stands where its first (largest) member does
    lead = [COLUMNS["l3"]["code_of_rank"].index(int(n.split(",")[0].split(" +")[0].rsplit("-", 1)[1])) for n in s["legend"]]
    assert lead == sorted(lead) and len(set(lead)) == len(lead) and lead[0] == 0, lead
    assert len(s["legend"]) == s["traces"]
    assert all(e["group"].startswith("az-colour-entry-") for e in s["entries"])


def test_a_hover_names_the_exact_category_in_a_combined_entry(server):
    s = _draw(server, "l3")
    entry = next(e for e in s["entries"] if len(e["labels"]) > 1)
    assert re.fullmatch(r"<br>l3-\d{3} \(drawn with \d+ others?\)", entry["hover"][0]), entry


def test_a_column_without_stored_colours_draws_the_smallest_as_grey_other(server):
    s = _draw(server, "plain", shot="plain-other")
    assert s["drawn"] == store_module.N_OBS
    assert s["traces"] == 64
    assert s["tag"] == "Other: 7 categories", s["tag"]
    other = [e for e in s["entries"] if e["group"] == "az-colour-other"]
    assert len(other) == 1
    assert other[0]["colour"] == s["other"]
    assert other[0]["name"] == "other (7 categories)"
    assert len(other[0]["labels"]) == 7 and other[0]["hover"][0].endswith(" (in other)")
    rest = [e for e in s["entries"] if e["group"] != "az-colour-other"]
    assert all(len(e["labels"]) == 1 for e in rest) and len({e["colour"] for e in rest}) == 63
    # the largest keep the most distinct colours: palette colour at the rank
    assert [e["colour"] for e in sorted(rest, key=lambda e: e["rank"])] == s["palette"][:63]


def test_repeat_gives_todays_picture(server):
    s = _draw(server, "l3", past="repeat", shot="l3-repeat")
    assert s["traces"] == 64 and s["drawn"] == store_module.N_OBS
    assert s["tag"] == "Colors repeat: 79 categories in 64 colors", s["tag"]
    assert s["legend"][0] == f"{_label('l3', 0)}, {_label('l3', 64)}", s["legend"][:2]
    by_rank = sorted(s["entries"], key=lambda e: e["rank"])
    assert [e["colour"] for e in by_rank] == s["palette"]                       # rank mod 64, the palette's colours
    assert all(e["group"] == f"az-colour-group-{i}" for i, e in enumerate(by_rank))
    assert all("(" not in e["hover"][0] for e in s["entries"])                    # the hover says nothing more than before


def test_up_to_64_categories_nothing_changes(server):
    s = _draw(server, "few", tag=False)
    assert s["traces"] == 5 and s["tag"] is None
    assert sorted(s["legend"]) == [f"few-{k:03d}" for k in range(5)]


def test_a_gene_plot_with_a_column_without_stored_colours_is_other_too(server):
    s = _draw(server, "plain", plot="gene")
    assert s["tag"] == "Other: 7 categories" and s["traces"] == 64
