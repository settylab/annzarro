"""One view, four ways to its pictures: the Export button, ``annzarro export``, the file of Copy Python and an agent's drawing.

Each plot type has a panel here, two of them without a colour and behind a table. The legend's lines on the page are those of the
command line's SVG, and every way's PNG is the button's, pixel for pixel: the ways are compared, so all of them draw with one
browser. Another browser may draw the edges of letters a little differently; what does not hang on the browser is asked once
of a command that finds its own.

When a picture differs, the button's, the other one and their difference are written to ``$ANNZARRO_TEST_ARTIFACTS`` (the
public run stores it), and the message says where they differ and which browser drew each.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import io
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro import export  # noqa: E402
from annzarro.tests.browser.test_agent_lane import CONFIG, _agent_with_the_view_tick, _http, app_server, page  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_memory_guard import DATA_DIR, _serve, until  # noqa: E402
from annzarro.tests.browser.test_python_file import DRAWN, POPOVER, run  # noqa: E402
from annzarro.tests.browser.test_render_drift import NONE, _encode  # noqa: E402
from annzarro.headless import browsers  # noqa: E402
from annzarro.headless.browsers import browser_version, playwright_candidates  # noqa: E402
from annzarro.headless.cdp import RENDER_FLAGS  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
STORE = os.path.join(DATA_DIR, "fixture_small.zarr")


def _obs(key):
    return {"type": "obs", "key": key, "column": ""}


UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None}
SIZE = {"exportWidth": 500, "exportHeight": 400, "scaleExport": False}
LOOK = {"look": {"exportWidth": 500, "exportHeight": 400, "export2x": False}}      # the Count and the Cell-Gene Plot keep it here
#: plot -> (its settings, the lines of its legend)
PLOTS = {
    "cell-plot-none": ({**UMAP, "color": NONE, "tableFilter": "cell-table-t", **SIZE}, ["In table"]),
    "cell-plot-groups": ({**UMAP, "color": _obs("cell_type"), "tableFilter": "cell-table-t", **SIZE}, ["Kupffer"]),
    "cell-plot-number": ({**UMAP, "color": _obs("total_counts"), "tableFilter": "cell-table-t", **SIZE}, []),
    "gene-plot-none": ({"x": {"type": "layer", "key": "X", "column": "cell_0000"}, "y": {"type": "layer", "key": "X", "column": "cell_0001"}, "z": None,
                        "tableFilter": "gene-table-t", **SIZE}, ["In table"]),
    "cell-count-c": ({"version": 1, "mode": "bar", "x": {"source": _obs("leiden")}, "split": {"source": _obs("cell_type")}, **LOOK},
                     ["Endothelial", "Hepatocyte", "Kupffer"]),
    "cell-gene-g": ({"version": 1, "mode": "dots", "cellAxis": _obs("cell_type"), "sections": [{"gene": "GENE004"}, {"gene": "GENE005"}],
                     "color": {"stat": "mean", "layer": "X"}, "size": {"stat": "fraction_of_cells", "layer": "X"}, **LOOK}, None),
}
#: what an agent is given: a set that names single cells needs a right of its own
AGENTS = [p for p in PLOTS if p != "gene-plot-none"]


def _doc(plots):
    kupffer = {"logic": "AND", "criteria": [{"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main", "type": "string", "value": ["Kupffer"]}]}
    configs = {**{i: {"id": i, **PLOTS[i][0]} for i in plots},
               "cell-table-t": {"id": "cell-table-t", "columns": [_obs("cell_type")], "searchBuilderEnabled": True, "searchBuilderConfig": kupffer},
               "gene-table-t": {"id": "gene-table-t", "columns": [], "searchText": "GENE00"}}
    ids = list(configs)

    def row(part):
        return {"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(part)}] * len(part), "children": [{"type": "tile", "id": i} for i in part]}
    tree = {"type": "split", "direction": "vertical", "panes": [{"percentage": 50}] * 2, "children": [row(ids[:4]), row(ids[4:])]}
    return {"name": "every way", "dataset": STORE, "view": {"v": 1, "subset": None, "layout": {
        "v": 1, "hierarchy": [tree], "controlState": {i: True for i in ids}, "panelConfigs": configs}}}


def _pixels(png):
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))


def _other(png, wanted):
    a, b = _pixels(png), _pixels(wanted)
    return "another size" if a.shape != b.shape else int((a != b).any(-1).sum())


def _one_browser():
    """The one the page is drawn in, and the other ways are given: Playwright's own Chromium, else what the command finds."""
    cached = playwright_candidates()
    return cached[0].path if cached else export.find_browser().path


@pytest.fixture
def same_browser(monkeypatch):
    """``annzarro export`` and the written file get the button's browser."""
    monkeypatch.setenv("ANNZARRO_BROWSER", _one_browser())


def _installed():
    """The browser ``annzarro export`` and the written file take, as they are run here."""
    info = export.find_browser()
    return f"{browser_version(info)} ({info.path})"


def _same(way, made, button, folder, drawn_by):
    """Every PNG of ``made`` ({plot: bytes}) is the button's, pixel for pixel; a red one leaves the pictures behind."""
    from PIL import Image
    counts = {pid: _other(png, button[pid]["png"]) for pid, png in made.items()}
    told = []
    for pid in (p for p, n in counts.items() if n):
        folder = Path(os.environ.get("ANNZARRO_TEST_ARTIFACTS") or folder)
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"legend-{way}-{pid}"
        (folder / f"{stem}-button.png").write_bytes(button[pid]["png"])
        (folder / f"{stem}-other.png").write_bytes(made[pid])
        line = f"{pid}: {counts[pid]} pixels; button drawn by {button[pid]['browser']}; {way} by {drawn_by}"
        a, b = _pixels(button[pid]["png"]), _pixels(made[pid])
        if a.shape == b.shape:
            differs = (a != b).any(-1)
            rows, cols = np.nonzero(differs)
            largest = int(np.abs(a.astype(int) - b.astype(int)).max())
            line += f"; box x {cols.min()}..{cols.max()}, y {rows.min()}..{rows.max()} of {a.shape[1]} x {a.shape[0]}, largest step {largest} of 255"
            marked = (255 - (255 - a) // 4).astype(np.uint8)
            marked[differs] = (255, 0, 0, 255)
            Image.fromarray(marked, "RGBA").save(folder / f"{stem}-difference.png")
        told.append(f"{line}; files {folder / stem}-*.png")
    assert counts == dict.fromkeys(made, 0), "\n".join(told)


LINES = "(id) => [...document.querySelectorAll(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot .legendtext`)].map((e) => e.textContent)"


@pytest.fixture(scope="module")
def browser():
    """Started with the flags of ``annzarro export``: hinted fonts are measured a fraction of a pixel narrower, and a legend's width moves the plot beside it."""
    with playwright.sync_playwright() as p:
        b = p.chromium.launch(executable_path=_one_browser(), args=RENDER_FLAGS)
        yield b
        b.close()


@pytest.fixture(scope="module")
def button(browser, tmp_path_factory):
    """{plot: {"lines", "png", "script"}} of the page, each by its own buttons."""
    root, proc = _serve(tmp_path_factory)
    out = {}
    try:
        drawer = f"Playwright's Chromium {browser.version}"
        context = browser.new_context(viewport={"width": 1900, "height": 2600}, accept_downloads=True)
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
        tab = context.new_page()
        tab.goto(f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={_encode(_doc(PLOTS)['view'])}")
        until(tab, DRAWN, list(PLOTS), timeout=120)
        for pid in PLOTS:
            lines = tab.evaluate(LINES, pid)
            tab.locator(f".tile[data-tile-id='{pid}']").get_by_role("button", name=re.compile("Plot options")).first.click()
            pop = tab.locator(POPOVER)
            pop.locator("[data-python='copy']").click()
            until(tab, "(s) => /Python copied/.test(document.querySelector(s + ' .az-pop-python-note').textContent)", POPOVER)
            script = tab.evaluate("() => navigator.clipboard.readText()")
            with tab.expect_download(timeout=120000) as png:
                pop.locator(".az-pop-export-btn[data-format='png'][data-how='full']").click()
            out[pid] = {"lines": lines, "script": script, "png": Path(png.value.path()).read_bytes(), "browser": drawer}
            tab.keyboard.press("Escape")
            pop.wait_for(state="detached")
        context.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


def test_the_page_has_the_lines(button):
    assert {p: got["lines"] for p, got in button.items() if PLOTS[p][1] is not None} == {p: lines for p, (_, lines) in PLOTS.items() if lines is not None}


def _export(tmp_path, doc, *options, its_own_browser=False):
    (tmp_path / "set.json").write_text(json.dumps(doc), encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(REPO) + os.pathsep + os.environ.get("PYTHONPATH", ""), ANNZARRO_BROWSER=_one_browser())
    if its_own_browser:
        del env["ANNZARRO_BROWSER"]
    return subprocess.run([sys.executable, "-m", "annzarro.cli", "export", STORE, "--panel-set", str(tmp_path / "set.json"), *options,
                           "--out", str(tmp_path / "out/")], env=env, cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=600)


@pytest.mark.parametrize("formats", ["png,svg", "svg,png"])
def test_the_command_line(button, same_browser, tmp_path, formats):
    """Several formats of one figure: the second file is as the first."""
    done = _export(tmp_path, _doc(PLOTS), "--format", formats)
    assert done.returncode == 0, done.stdout + done.stderr
    made = {(pid, f.suffix): f for f in (tmp_path / "out").iterdir() for pid in PLOTS if f.name.startswith(pid)}
    assert len(made) == 2 * len(PLOTS), sorted(made)
    lines = {pid: re.findall(r'<text class="legendtext"[^>]*>([^<]*)<', made[pid, ".svg"].read_text(encoding="utf-8")) for pid in PLOTS}
    assert lines == {pid: got["lines"] for pid, got in button.items()}
    _same(f"command-line-{formats.replace(',', '-')}", {pid: made[pid, ".png"].read_bytes() for pid in PLOTS}, button, tmp_path, _installed())


@pytest.mark.parametrize("pid", list(PLOTS))
def test_the_file_of_copy_python(button, same_browser, tmp_path, pid):
    _same("copy-python", {pid: run(button[pid]["script"], tmp_path / "run")}, button, tmp_path, _installed())


def _drawn(folder, pid):
    """What a plot's SVG says whatever browser drew it: its texts, and its bars to the whole pixel."""
    svg = next(f for f in folder.iterdir() if f.name.startswith(pid) and f.suffix == ".svg").read_text(encoding="utf-8")
    bars = [re.sub(r"-?\d+\.\d+", lambda m: str(round(float(m.group()))), d) for d in re.findall(r'<g class="point"><path d="([^"]*)"', svg)]
    return re.findall(r"<text\b[^>]*>(.*?)</text>", svg, re.S), bars


def test_the_command_line_in_a_browser_it_finds_itself(button, tmp_path):
    """As a user has it: the installed browser, which need not be the page's. The same sizes, texts and bars."""
    print(f"the page's browser: {browser_version(browsers.find_browser(_one_browser()))}; the command's own: {_installed()}")
    for name, its_own in (("page", False), ("own", True)):
        (tmp_path / name).mkdir()
        done = _export(tmp_path / name, _doc(PLOTS), "--format", "png,svg", its_own_browser=its_own)
        assert done.returncode == 0, done.stdout + done.stderr
    for pid in PLOTS:
        png = next(f for f in (tmp_path / "own" / "out").iterdir() if f.name.startswith(pid) and f.suffix == ".png")
        assert _pixels(png.read_bytes()).shape == _pixels(button[pid]["png"]).shape, pid
        texts, bars = _drawn(tmp_path / "own" / "out", pid)
        assert texts and (texts, bars) == _drawn(tmp_path / "page" / "out", pid), pid
    assert _drawn(tmp_path / "own" / "out", "cell-count-c")[1], "the Count Plot has bars"


@pytest.fixture(scope="module")
def agents(tmp_path_factory):
    """A server that offers Values; an agent has them only where a test gives them."""
    yield from app_server(tmp_path_factory, CONFIG.replace("  connections: true\n", "  connections: true\n  values: true\n"))


def _drawn_by_an_agent(agents, page, tmp_path, doc, values=False, **options):
    root, state = agents
    agent, owner, _ = _agent_with_the_view_tick(root, state, tmp_path)
    now = _http(root, "GET", "/api/v1/agent/state", headers=owner)
    row = next(g for g in now["grants"] if g["status"] == "allowed" and g["id"] == agent.grant)
    dataset = row["datasets"][0]
    if values:
        name = dataset if isinstance(dataset, str) else dataset["path"]
        _http(root, "POST", f"/api/v1/agent/grants/{row['id']}/scope", {"dataset": name, "values": True, "version": row["version"]}, owner)
    made = agent.tool("render", dataset=dataset if isinstance(dataset, str) else dataset["path"], set=doc, **options)["structuredContent"]
    assert made.get("id"), made
    _http(root, "POST", f"/api/v1/agent/renders/{made['id']}/consent", {}, owner)
    with page.expect_response(lambda r: r.url.endswith(f"/renders/{made['id']}/done"), timeout=150000):
        page.goto(root + "/agent/lane")
    return owner, agent.tool("get_render", id=made["id"])["structuredContent"], made


def test_an_agents_drawing(browser, button, page, agents, tmp_path):  # noqa: F811
    """The PNG is the second file the page makes of each figure."""
    root, _ = agents
    owner, got, made = _drawn_by_an_agent(agents, page, tmp_path, _doc(AGENTS), formats=["webp", "png"])
    assert got["ok"] == got["total"] == len(AGENTS), got
    drawn = {}
    for pid in AGENTS:
        url = f"{root}/api/v1/agent/renders/{made['id']}/panels/{pid}/png"
        with urllib.request.urlopen(urllib.request.Request(url, headers=owner), timeout=20) as reply:
            drawn[pid] = reply.read()
    _same("agent", drawn, button, tmp_path, f"Playwright's Chromium {browser.version}")


def _huge(plots):
    """The Count Plot set to 8000 pixels a side at 2x, the others as they are."""
    doc = _doc(plots)
    doc["view"]["layout"]["panelConfigs"]["cell-count-c"]["look"] = {"exportWidth": 8000, "exportHeight": 400}
    return doc


def test_a_set_size_over_the_browsers_limit_is_refused_by_the_command_line(tmp_path):
    done = _export(tmp_path, _huge(PLOTS), "--format", "png")
    assert done.returncode != 0 and "cell-count-c: width 8000 x scale 2 = 16000 pixels" in done.stderr, done.stdout + done.stderr
    assert not list(tmp_path.glob("out/*")), "found before anything is drawn"


@pytest.mark.parametrize("values", [False, True], ids=["without Values", "with Values"])
def test_a_set_size_over_the_browsers_limit_is_refused_in_an_agents_drawing(page, agents, tmp_path, values):  # noqa: F811
    """The plot is refused before it is opened, and the others are drawn. Without Values the agent is told why, and no number."""
    _, got, _ = _drawn_by_an_agent(agents, page, tmp_path, _huge(AGENTS), values)
    assert (got["ok"], got["total"]) == (len(AGENTS) - 1, len(AGENTS)), got
    assert next(p["state"] for p in got["panels"] if p["id"] == "cell-count-c") == "refused", got
    told = next(r for r in got["results"] if "refused" in json.dumps(r) or not r["ok"])
    assert told["reason"] == "The image is too large to be drawn. Lower its size or its scale.", told
    assert ("cannot draw an image larger than" in told["message"] and "8000 x 400 at scale 2" in told["message"]) if values else told["message"] == "", told
