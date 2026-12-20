"""The plot specification held to the page: what the page draws, and what it asks the server for (design-0100-plot-spec.md 11.5, tests 1 and 8).

Each document is opened once in a page of its own. Two things are read: the arrays of the drawn figures, compared with the numbers of the
exported script (which runs without the package) and, for what the script leaves to pseudocode (the draw order, the bars, the Cell-Gene
matrix), with the evaluator's; and the bodies of the page's requests, compared key by key with the bodies the evaluator builds.

Equal means: rows, counts, levels and their order identical; a float the page holds as float32 identical after rounding to float32; any other
float within 1e-9 relative. The comparisons are plain functions that return the differences, so the last tests can change one side and see
each comparison report it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import copy
import dataclasses
import json
import os
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.agent.plotspec import adapters, requests as builder  # noqa: E402
from annzarro.agent.plotspec import evaluate as ev  # noqa: E402
from annzarro.agent.plotspec.build import build  # noqa: E402
from annzarro.agent.plotspec.reference import page as page_rules, stats  # noqa: E402
from annzarro.core import cell_grid, cell_groups, gene_score, get_reader, group_features  # noqa: E402
from annzarro.tests.agent.plotspec import cases as cs, store as st  # noqa: E402
from annzarro.tests.agent.plotspec.numbers_helpers import DATASET  # noqa: E402
from annzarro.tests.agent.plotspec.test_export import run as run_script  # noqa: E402
from annzarro.tests.browser.figure_reads import DATA_OF, TICKS_OF  # noqa: E402
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402

SUBSET = {"n": st.SUBSET_N, "seed": st.SUBSET_SEED}


# ------------------------------------------------------------------------------------------------ the documents

def _case(name, subset=None):
    """A case's document as the page stores it: a table's column says its ``column``, empty for an obs column (see the last tests)."""
    document = copy.deepcopy(next(c["document"] for c in cs.CASES if c["name"] == name))
    for config in document["view"]["layout"]["panelConfigs"].values():
        for column in config.get("columns") or []:
            column.setdefault("column", "")
    if subset:
        document["view"]["subset"] = dict(subset)
    return document


def _scored():
    """Four signatures, each the colour of a plot: without a plot the page asks for no score."""
    document = _case("signature_score", SUBSET)
    configs = document["view"]["layout"]["panelConfigs"]
    for letter in "abcd":
        signature = configs[f"gene-signature-{letter}"]
        configs[f"cell-plot-{letter}"] = {"id": f"cell-plot-{letter}", **cs.umap(color={
            "type": "gene-score", "key": signature["id"], "column": signature["method"], "layer": signature["input"]})}
    return cs.case("scored", configs, [], subset=SUBSET)["document"]


def _top_levels():
    """A heatmap whose most frequent level differs between rectangles (in ``top_level_factor`` it is one level everywhere)."""
    return cs.case("top_levels", {"cell-count-a": {
        "id": "cell-count-a", "version": 1, "mode": "heatmap", "x": cs.source("population"), "y": cs.source("with_na"),
        "value": {"kind": "top_level", "factor": cs.source("population")}}}, [])["document"]


def _tied_levels():
    """The same over few cells each: in many rectangles two levels are equally frequent, and the first of them is the one drawn."""
    return cs.case("tied_levels", {"cell-count-a": {
        "id": "cell-count-a", "version": 1, "mode": "heatmap", "x": cs.source("levels70"), "y": cs.source("with_na"),
        "value": {"kind": "top_level", "factor": cs.source("population")}}}, [], subset=SUBSET)["document"]


def _coloured_by(key, **extra):
    return cs.case(key, {"cell-plot-a": {"id": "cell-plot-a", **cs.umap(color=cs.obs(key)), **extra}}, [])["document"]


def _locked(low, high):
    return {"colorMin": low, "colorMax": high, "lockColorRange": True, "sortByColor": True}


DOCUMENTS = {
    # values past both ends of a locked range, which tie in the draw order
    "clamped": lambda: _coloured_by("signed", **_locked(-0.5, 0.5)),
    # a colour column that holds NaN and three infinities
    "infinite": lambda: _coloured_by("measure", **_locked(30, 70), hideNaN=True),
    # a categorical colour with 900 cells that have no category (in ``embedding_masked`` a missing value is a group, so nothing is hidden)
    "no_category": lambda: _coloured_by("with_na", hideNaN=True),
    "embedding_gene": lambda: _case("embedding_gene"),
    "embedding_masked": lambda: _case("embedding_masked"),
    "linked_panels": lambda: _case("linked_panels", SUBSET),
    "histogram_numeric": lambda: _case("histogram_numeric", SUBSET),
    "equal_count_and_log": lambda: _case("equal_count_and_log"),
    "bar_split": lambda: _case("bar_split"),
    "grid_64": lambda: _case("grid_64"),
    "top_level_factor": lambda: _case("top_level_factor"),
    "top_levels": _top_levels,
    "tied_levels": _tied_levels,
    "grouping_mixed": lambda: _case("grouping_mixed"),
    "dots_signature": lambda: _case("dots_signature", SUBSET),
    "scored": _scored,
    "d1_shown": lambda: _case("d1_shown"),
}

#: The page can say "ready" before a figure is final (the strict xfail below), so the capture waits for more than that.
#: ALL OF THIS GOES when the page's own answer is enough: ``FINAL``, ``COLOURED`` and their two waits in ``_capture``.
#: ``FINAL``: what the final figure of two documents shows: three bars for three groups, and every cell of an unfiltered table in the table.
FINAL = {
    "linked_panels": "() => { const t = (" + TICKS_OF + ")(document.querySelector('[data-tile-id=\"cell-count-d\"] .js-plotly-plot')); return !!t && t.length === 3; }",
    "d1_shown": "() => { const t = document.querySelector('[data-tile-id=\"cell-table-a\"] tbody'); return !!t && /\\tin Cell Table/.test(t.innerText) && !/not in Cell Table/.test(t.innerText); }",
}
#: ``COLOURED``: no coloured Cell Plot still shows its points in one grey (a text as the colour of the one trace ``Points`` or ``In table``):
#: each trace has a number per point as its colour, or is the trace of a group.
COLOURED = """(ids) => ids.every((id) => {
  const data = (""" + DATA_OF + """)(`[data-tile-id="${id}"] .js-plotly-plot`);
  const points = (data || []).filter((t) => t.customdata && t.customdata.length && t.name !== 'Not in table');
  const numbers = (t) => { const c = t.marker && t.marker.color; return !!c && typeof c !== 'string' && Array.from(c).some((v) => Number.isFinite(v) && v !== 0); };
  return points.length > 0 && points.every((t) => numbers(t) || !['Points', 'In table'].includes(t.name));
})"""


# ------------------------------------------------------------------------------------------------ the two sides

#: What a figure holds, by panel: its traces as plain lists, the axis texts, and the panel's stored configuration.
READ = """() => {
  const list = (v) => ArrayBuffer.isView(v) ? Array.from(v) : Array.isArray(v) ? v.map(list) : v;
  const pick = (from, keys) => Object.fromEntries(keys.filter((k) => from[k] !== undefined).map((k) => [k, list(from[k])]));
  const out = {};
  for (const tile of document.querySelectorAll('.tile[data-tile-id]')) {
    const gd = tile.querySelector('.js-plotly-plot');
    const config = window.PanelManager.getPanel(tile.dataset.tileId).getConfig();
    const one = out[tile.dataset.tileId] = { passing: (config.currentEntries || []).length };
    if (!gd || !gd.data) continue;
    one.ticks = list((gd.layout.xaxis && gd.layout.xaxis.ticktext) || null);
    one.yticks = list((gd.layout.yaxis && gd.layout.yaxis.ticktext) || null);
    one.traces = gd.data.map((t) => ({ ...pick(t, ['type', 'name', 'meta', 'x', 'y', 'z', 'width', 'text', 'hovertext', 'customdata']),
      marker: t.marker ? pick(t.marker, ['color', 'cmin', 'cmax']) : {} }));
  }
  return out;
}"""


def _capture(browser, root, store, document, final=None):
    """Open the document in a fresh page; the figures when the page says they are final, and every request it made for them."""
    page = browser.new_page(viewport={"width": 1500, "height": 1100})
    sent = []
    page.on("request", lambda r: sent.append((urllib.parse.urlsplit(r.url), r.post_data)) if "/api/v1/data/" in r.url else None)
    try:
        page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        page.evaluate("async () => { await window.annzarro.ready; }")
        before = len(sent)
        opened = page.evaluate("([d, o]) => window.annzarroHeadless.open(d, o)", [document, {"dataset": store, "timeoutMs": 60000}])
        assert opened["status"] == "success", opened
        ids = list(document["view"]["layout"]["panelConfigs"])
        done = page.evaluate("([i, o]) => window.annzarroHeadless.settled(i, o)", [ids, {"timeoutMs": 60000, "asksEnd": True}])
        assert done["ok"] is True, done
        configs = document["view"]["layout"]["panelConfigs"]
        page.wait_for_function(COLOURED, arg=[i for i in ids if i.startswith("cell-plot") and configs[i].get("color")], timeout=20000)
        if final:
            page.wait_for_function(final, timeout=20000)
        figures = page.evaluate(READ)
    finally:
        page.close()
    bodies, subsets = [], []
    for url, body in sent[before:]:
        route = url.path.rsplit("/", 1)[1]
        if route in ("cell_groups", "gene_score"):
            bodies.append({"route": route, "body": json.loads(body)})
        elif route == "subset":
            subsets.append(json.loads(urllib.parse.parse_qs(url.query)["subset"][0]))
    return {"figures": figures, "states": {k: v["state"] for k, v in done["panels"].items()}, "bodies": bodies, "subsets": subsets}


def evaluated(store, document):
    """The evaluator's answer and raw numbers, the cells shown, and the bodies and features it handed to the product's own parsers."""
    bodies, features, contexts = [], [], []

    class Kept(ev.Context):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            contexts.append(self)

    def spied(made, function):
        def call(body, *args, **kw):
            made(copy.deepcopy(body))
            return function(body, *args, **kw)
        return call

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ev, "Context", Kept)
        for module in (cell_grid, cell_groups):
            patch.setattr(module, "parse_request", spied(lambda b: bodies.append({"route": "cell_groups", "body": b}), module.parse_request))
        patch.setattr(gene_score, "parse_recipe", spied(lambda b: bodies.append({"route": "gene_score", "body": {"recipe": b}}), gene_score.parse_recipe))
        patch.setattr(group_features, "parse_features", spied(features.append, group_features.parse_features))
        answer = ev.evaluate(build(document, dataset=DATASET), document, lambda: (get_reader(store), store),
                             values_setting=True, grant_tick=True, strict=True)
    rows = contexts[0].rows
    return {"answer": answer, "raw": contexts[0].raw, "rows": np.arange(st.N_OBS) if rows is None else np.asarray(rows),
            "bodies": bodies, "features": features}


def _numbers_of(text, folder, store):
    """The numbers of an exported script, run on the store in a process of its own."""
    done, numbers, _ = run_script(text, folder, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return numbers


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return str(st.make_store(str(tmp_path_factory.mktemp("data") / "plot.zarr")))


@pytest.fixture(scope="module")
def captured(store, tmp_path_factory):
    """``captured(name)``: the page's side of a document of ``DOCUMENTS`` (or a document), opened once."""
    root, proc = _serve(tmp_path_factory, data_dir=os.path.dirname(store))
    made = {}
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()

            def get(name, document=None):
                if name not in made:
                    made[name] = _capture(browser, root, store, document or DOCUMENTS[name](), FINAL.get(name))
                return made[name]
            get.browser, get.root = browser, root
            yield get
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)


@pytest.fixture(scope="module")
def plan(store):
    made = {}

    def get(name):
        if name not in made:
            made[name] = evaluated(store, DOCUMENTS[name]())
        return made[name]
    return get


@pytest.fixture(scope="module")
def script(store, tmp_path_factory):
    """``script(name)``: the numbers of a document's exported script. The scripts run two at a time while the pages are open."""
    names = sorted({"embedding_gene", "clamped", "infinite", "no_category", "scored", "embedding_masked", "linked_panels", *(name for name, _, _ in COUNTS)})
    texts = {n: adapters.full_script(build(DOCUMENTS[n](), dataset=DATASET), limit=10 ** 8) for n in names}
    with ThreadPoolExecutor(max_workers=2) as pool:
        made = {n: pool.submit(_numbers_of, texts[n], tmp_path_factory.mktemp("script"), store) for n in names}
        yield lambda name: made[name].result()


# ------------------------------------------------------------------------------------------------ the requests

def _plain(value):
    """A body with a table's bitset as its row list."""
    if isinstance(value, dict):
        if value.get("encoding") == "bitset-base64":
            bits = np.unpackbits(np.frombuffer(base64.b64decode(value["data"]), dtype=np.uint8), bitorder="little")[:value["length"]]
            return {"length": value["length"], "rows": np.flatnonzero(bits).tolist()}
        return {k: _plain(v) for k, v in value.items()}
    return [_plain(v) for v in value] if isinstance(value, (list, tuple)) else value


def _told(body):
    text = json.dumps(body, sort_keys=True)
    return text if len(text) < 600 else text[:600] + "..."


def request_differences(sent, planned, subset):
    """What the page asked for that the plan does not hold, and the other way round; ``[]`` when they agree.

    Compared apart, because the evaluator does not write them: ``subset`` (the evaluator works on the rows it resolved), which must be the
    document's on every computing body; ``want``, which says what the answer carries and no number depends on; ``features``, which the evaluator
    plans per panel. An estimate carries no subset and must be the estimate of a body of the plan. While a table is still being filled the
    page may ask with the rows it has so far: such a body must be followed by the one with the plan's rows.
    """
    out = []
    wanted = {}
    for entry in planned["bodies"]:
        body = _plain(entry["body"])
        wanted[_key(entry["route"], body)] = body
    last = {}
    for entry in sent["bodies"]:
        body = _plain(entry["body"])
        estimate, asked = body.get("estimate_only", False), body.get("subset")
        if not estimate and (json.loads(asked) if asked else None) != subset:
            out.append(f"subset {asked} sent, the document's is {subset}: {_told(body)}")
        if body.get("want") and body["want"].get("histograms"):
            out.append(f"histograms asked for: {_told(body['want'])}")
        last[_key(entry["route"], body, rows=False)] = _key(entry["route"], body)
    for rowless, key in last.items():
        if key not in wanted:
            out.append(f"only the page asks: {key[:900]}")
    for key in wanted:
        if key not in last.values():
            out.append(f"only the plan asks: {key[:900]}")
    return out


def _key(route, body, rows=True):
    """A body as text, without what ``request_differences`` compares apart; ``rows=False`` also leaves out which rows a table holds."""
    kept = {k: v for k, v in body.items() if k not in ("subset", "want", "features", "estimate_only", "confirm", "force")}
    if not rows and "sets" in kept:
        kept["sets"] = sorted(kept["sets"])
    return route + " " + json.dumps(kept, sort_keys=True)


def feature_differences(sent, planned):
    """The genes and scores the Cell-Gene panels ask for, as sets of wires without their running ``id``."""
    def wire(feature):
        # the page writes every field of a recipe, the evaluator only those that are not the server's default: the server's own parser fills both
        full = {"recipe": dataclasses.asdict(gene_score.parse_recipe(feature["recipe"]))} if "recipe" in feature else {}
        return json.dumps({k: v for k, v in {**feature, **full}.items() if k != "id"}, sort_keys=True)

    def wires(lists):
        return {wire(f) for features in lists for f in features}
    page = wires(e["body"]["features"] for e in sent["bodies"] if e["body"].get("features"))
    mine = wires(planned["features"])
    return [f"only the page asks: {w}" for w in sorted(page - mine)] + [f"only the plan asks: {w}" for w in sorted(mine - page)]


# ------------------------------------------------------------------------------------------------ the figures

def _unlike(what, page, want, kind="float64"):
    """``[]``, or one line that names the first place where the page's array is not the wanted one."""
    if kind == "exact":
        page, want = list(page), list(want)
        if page == want:
            return []
        at = next((i for i, (a, b) in enumerate(zip(page, want)) if a != b), min(len(page), len(want)))
        return [f"{what}: {len(page)} drawn, {len(want)} wanted, first at {at}: {page[at:at + 3]} for {want[at:at + 3]}"]
    page, want = np.asarray(page, dtype=np.float64), np.asarray(want, dtype=np.float64)
    if page.shape != want.shape:
        return [f"{what}: shape {page.shape} drawn, {want.shape} wanted"]
    if kind == "float32":
        same = (page.astype(np.float32) == want.astype(np.float32)) | (np.isnan(page) & np.isnan(want))
    else:
        same = np.isclose(page, want, rtol=1e-9, atol=0, equal_nan=True)
    if same.all():
        return []
    at = tuple(int(i[0]) for i in np.nonzero(~same))
    return [f"{what}: {int((~same).sum())} of {same.size} differ, first at {at}: {page[at]} for {want[at]}"]


def _rows_of(trace):
    """The dataset rows of a trace's points, from the cell names it carries."""
    return np.array([int(name.rpartition("_")[2]) for name in trace["customdata"]], dtype=np.int64)


def _points(figure):
    return [t for t in figure["traces"] if t.get("customdata") and t.get("meta") in (None, "az-points")]


def _colours(numbers, panel):
    """The script's colours; it writes a value that is not finite as a word."""
    return np.array([float(v["nonfinite"]) if isinstance(v, dict) else v for v in numbers[f"{panel}#color"]], dtype=float)


def numeric_plot_differences(figure, panel, planned, numbers):
    """One trace: its cells in the evaluator's draw order, and x, y, the colour and its range as the exported script computes them."""
    trace, = _points(figure)
    drawn = np.flatnonzero(numbers[f"{panel}#mask"]["mask"])
    order = drawn[np.asarray(planned["raw"][f"{panel}#draw"]["draw.order"]["order"])]
    out = _unlike("cells in draw order", _rows_of(trace).tolist(), planned["rows"][order].tolist(), "exact")
    for axis in ("x", "y"):
        out += _unlike(axis, trace[axis], np.asarray(numbers[f"{panel}#{axis}"], dtype=float)[order], "float32")
    out += _unlike("colour", np.array(trace["marker"]["color"], dtype=float), _colours(numbers, panel)[order], "float32")
    domain = planned["raw"][f"{panel}#colorScale"]["color.domain"]
    out += _unlike("the evaluator's colour range", [domain["lo"], domain["hi"]], numbers[f"{panel}#colorScale"], "float32")
    return out + _unlike("colour range", [trace["marker"]["cmin"], trace["marker"]["cmax"]], numbers[f"{panel}#colorScale"], "float32")


def categorical_plot_differences(figure, panel, planned, numbers, groups, rows):
    """One trace per group: the cells drawn, each in the trace of its group, at its x and y. With more than 64 groups the first 63 have a
    trace of their own, when they have a cell to draw, and the others share one.

    ``groups`` is the node with the cells' codes, ``rows`` the positions of the cells the plot draws among the cells shown.
    """
    made = planned["raw"][groups]["groups.build"]
    codes, shown = np.asarray(made["codes"]), planned["rows"]
    position = {int(row): i for i, row in enumerate(shown)}
    traces = _points(figure)
    at = [np.array([position.get(int(r), -1) for r in _rows_of(t)], dtype=np.int64) for t in traces]
    out = _unlike("cells drawn", np.sort(np.concatenate(at)).tolist(), np.sort(rows).tolist(), "exact")
    if out:
        return out
    named, rest = {}, set()
    passing = np.asarray(planned["raw"]["cell-table-a#filter"]["table.filter"]["rows"])
    for trace, cells in zip(traces, at):
        held = set(codes[cells].tolist())
        if trace["name"] == "Not in table":           # grey, whatever their group
            out += _unlike("cells not in the table", np.sort(cells).tolist(), np.setdiff1d(rows, passing).tolist(), "exact")
            continue
        if trace["name"].startswith("other ("):
            rest = held
            continue
        if len(held) != 1:
            out.append(f"{trace['name']}: cells of {len(held)} groups in one trace")
            continue
        code = held.pop()
        if code in named:
            out.append(f"{trace['name']}: its group is drawn in two traces")
        named[code] = trace["name"]
        out += _unlike("group name", [_words(trace["name"])], [_words(made["groups"][code])], "exact")
    own = range(63 if len(made["groups"]) > page_rules.GROUP_COLOURS else len(made["groups"]))
    out += _unlike("groups with a trace of their own", sorted(named), sorted(set(codes[np.intersect1d(rows, passing)].tolist()) & set(own)), "exact")
    if rest & set(named):
        out.append(f"groups {sorted(rest & set(named))} are named and in the rest")
    for axis in ("x", "y"):
        want = np.asarray(numbers[f"{panel}#{axis}"], dtype=float)
        for trace, cells in zip(traces, at):
            out += _unlike(f"{axis} of {trace['name']}", trace[axis], want[cells], "float32")
    return out


#: How the page writes the level identities the evaluator keeps as they are.
_WRITTEN = (("in Cell Table", "@in"), ("not in Cell Table", "@out"), ("with_na no value", "@na"), ("population other", "@other"))


def _words(name):
    """A group's name with the page's words for a special level put back to its identity, and without the ``c:`` of a category."""
    parts = [p.strip() for p in name.split(" | ")]
    return [dict(_WRITTEN).get(p, p[2:] if p.startswith("c:") else p) for p in parts]


def _middle(edges):
    edges = np.asarray(edges, dtype=float)
    return (edges[:-1] + edges[1:]) / 2


def _level_words(levels):
    return [_words(" | ".join(json.loads(x[2:])) if x.startswith("g:") else x) for x in levels]


def count_differences(figure, panel, planned, numbers, split=None):
    """A Count Plot: the bars' heights or the rectangles' values, where they stand, and the level each belongs to."""
    raw, traces = planned["raw"], figure["traces"]
    out = []
    levels = raw[f"{panel}#draw"]["order.levels"]
    top = raw.get(f"{panel}#values", {}).get("count.top_level")
    edges = {a: next((v["edges"] for k, v in raw.get(f"{panel}#factor:{a}", {}).items() if k.startswith("bin.")), None) for a in ("x", "y")}
    bars = [t for t in traces if t["type"] == "bar"]
    if bars:
        want = np.asarray(raw[f"{panel}#draw"]["bar.height"]["values"], dtype=float)
        want = want[:, None] if want.ndim == 1 else want
        out += _unlike("number of traces", [len(bars)], [want.shape[1]], "exact")
        if split:
            out += _unlike("split levels", sorted(t["name"] for t in bars), sorted(split), "exact")
        for k, trace in enumerate(bars):
            column = split.index(trace["name"]) if split else k
            out += _unlike(f"heights of {trace.get('name') or 'the bars'}", trace["y"], want[:, column])
    else:
        heat, = [t for t in traces if t["type"] == "heatmap"]
        if top:
            shape = raw[f"{panel}#counts"]["grid.counts"]["shape"]
            shown = [level for level, held in zip(top["levels"], top["held"]) if held]
            out += _unlike("levels in the legend", [_words(t["name"]) for t in traces if t["type"] == "scatter"], _level_words(shown), "exact")
            out += _unlike("most frequent level", np.array(heat["z"], dtype=float), np.reshape(top["level"], shape[:2]).T)
        else:
            out += _unlike("rectangles", np.array(heat["z"], dtype=float), np.asarray(raw[f"{panel}#draw"]["bar.height"]["values"], dtype=float).T)
        if edges["y"] is not None:
            out += _unlike("y centres", heat["y"], _middle(edges["y"]))
        else:                                         # the categorical y axis of every heatmap here is ``with_na``
            out += _unlike("levels along y", [_words(t) for t in figure["yticks"] or []], [[p] for p in st.POPULATIONS] + [["@na"]], "exact")
        bars = [heat]
    if edges["x"] is None:
        out += _unlike("levels along x", [_words(t) for t in figure["ticks"]], _level_words([levels["levels"][i] for i in range(len(levels["levels"]))]), "exact")
    elif not figure["ticks"]:                         # equal widths on a numeric axis; other binnings stand side by side, at 0, 1, 2
        zero = 1 if levels["levels"][0] == "@zero" else 0
        for trace in bars:
            out += _unlike("x centres", trace["x"][zero:], _middle(edges["x"]))
            if trace["type"] == "bar":                # a heatmap has no widths, its centres say where it stands
                out += _unlike("widths", (trace.get("width") or [])[zero:], np.diff(edges["x"]))
    counts = numbers[f"{panel}#counts"]
    if counts is None:
        if "cell-table-a#filter" not in raw:          # only the counts of a grouping made from a table are left to pseudocode
            out.append(f"{panel}: the script gives no counts")
    else:                                             # the script counted the same cells
        out += _unlike("the script's counts", counts["counts"], np.ravel(raw[f"{panel}#counts"]["grid.counts"]["counts"]).tolist(), "exact")
    return out


def dots_differences(figure, panel, planned, scaling):
    """A Cell-Gene plot: the colour of every dot is the scaled matrix; the mean and the share of cells are the ones its text tells."""
    matrix, row = planned["raw"][f"{panel}#matrix"], planned["raw"][f"{panel}#set"]
    trace = figure["traces"][0]
    mean = np.concatenate([matrix["stat.mean"]["values"], row["row.mean"]["values"]])
    share = np.concatenate([matrix["stat.fraction_of_cells"]["values"], row["row.fraction_of_cells"]["values"]])
    rows, groups = len(mean) // 3, 3
    made = matrix[f"scale.{scaling}"]
    references = list(zip(made["pooled_mean"], made["pooled_sd"])) if scaling == "z_pooled" else None
    out = _unlike("places", list(zip(trace["x"], trace["y"])), [(r, g) for r in range(rows) for g in range(groups)], "exact")
    out += _unlike("rows along x", figure["ticks"], [*st.SIGNATURE["up"], "<i>gene-signature-one</i>"], "exact")
    out += _unlike("groups along y", [_words(t) for t in figure["yticks"] or []], [[g] for g in planned["raw"]["cell-grouping-g#groups"]["groups.build"]["groups"]], "exact")
    out += _unlike("colours", trace["marker"]["color"], stats.group_scaling(mean, rows, groups, scaling, references))
    widest = max(abs(made["lo"]), abs(made["hi"]))
    out += _unlike("colour range", [trace["marker"]["cmin"], trace["marker"]["cmax"]], [-widest, widest])
    for what, label, values in (("mean", "Mean · X", mean), ("share", "Fraction of cells", share)):
        told = [next(line for line in text.split("<br>") if label in line) for text in trace["text"]]
        numbers = [float(line.split(" (z-score")[0].rsplit(": ", 1)[1].replace(",", "")) for line in told]
        out += _unlike(f"{what} in the text", numbers, [float(f"{v:.{4 if what == 'mean' else 3}g}") for v in values])
    return out


# ------------------------------------------------------------------------------------------------ the tests

@pytest.mark.parametrize("name, panel", [("embedding_gene", "cell-plot-a"), ("clamped", "cell-plot-a")] + [("scored", f"cell-plot-{x}") for x in "abcd"])
def test_a_plot_with_a_numerical_colour_draws_the_computed_points_in_the_computed_order(captured, plan, script, name, panel):
    assert numeric_plot_differences(captured(name)["figures"][panel], panel, plan(name), script(name)) == []


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "A Cell Plot coloured by a column that holds Infinity, with Hide NaN: the page reads every value that is not finite as missing "
    "(toPlainArray in static/js/utils/wire.js) and leaves those cells out, the evaluator and the script count and draw them. Which side changes is open."))
def test_hide_nan_leaves_out_the_same_cells_of_a_colour_with_infinities(captured, plan, script):
    assert numeric_plot_differences(captured("infinite")["figures"]["cell-plot-a"], "cell-plot-a", plan("infinite"), script("infinite")) == []


def test_infinities_are_all_that_differs_in_a_colour_that_holds_them(captured, plan, script):
    """What the xfail above covers, and no more: without the three cells the two sides agree. It goes when that difference is settled."""
    planned, numbers = copy.deepcopy(plan("infinite")), copy.deepcopy(script("infinite"))
    drawn = np.flatnonzero(numbers["cell-plot-a#mask"]["mask"])
    finite = np.isfinite(_colours(numbers, "cell-plot-a")[drawn])
    step = planned["raw"]["cell-plot-a#draw"]["draw.order"]
    order = np.asarray(step["order"])
    step["order"] = (np.cumsum(finite) - 1)[order[finite[order]]]
    numbers["cell-plot-a#mask"]["mask"] = np.isin(np.arange(st.N_OBS), drawn[finite])
    assert (len(drawn), int(finite.sum())) == (8960, 8957)
    assert numeric_plot_differences(captured("infinite")["figures"]["cell-plot-a"], "cell-plot-a", planned, numbers) == []


def test_hide_nan_leaves_out_the_cells_without_a_category(captured, plan, script):
    column = st.make_data().obs["with_na"].cat
    rows = np.flatnonzero(script("no_category")["cell-plot-a#mask"]["mask"])
    assert plan("no_category")["raw"]["cell-plot-a#mask"]["points.drop"]["drawn"] == len(rows) == 8100
    planned = {"rows": np.arange(st.N_OBS), "raw": {
        "column": {"groups.build": {"codes": column.codes.to_numpy(), "groups": list(column.categories)}},
        "cell-table-a#filter": {"table.filter": {"rows": np.arange(st.N_OBS)}}}}
    assert categorical_plot_differences(captured("no_category")["figures"]["cell-plot-a"], "cell-plot-a", planned, script("no_category"), "column", rows) == []


@pytest.mark.parametrize("name, filtered", [("embedding_masked", True), ("linked_panels", False)])
def test_a_plot_coloured_by_a_grouping_draws_each_cell_in_its_group(captured, plan, script, name, filtered):
    planned = plan(name)
    rows = np.asarray(planned["raw"]["cell-table-a#filter"]["table.filter"]["rows"]) if filtered else np.arange(len(planned["rows"]))
    assert planned["raw"]["cell-plot-c#mask"]["points.drop"]["drawn"] == len(rows) and len(rows) > 0
    assert categorical_plot_differences(captured(name)["figures"]["cell-plot-c"], "cell-plot-c", planned, script(name), "cell-grouping-b#groups", rows) == []


COUNTS = ([("histogram_numeric", f"cell-count-{x}", False) for x in "abcd"] + [("equal_count_and_log", f"cell-count-{x}", False) for x in "ab"]
          + [("bar_split", f"cell-count-{x}", x in "afg") for x in "afghijbcd"] + [("linked_panels", "cell-count-d", False), ("grid_64", "cell-count-a", False)]
          + [("top_level_factor", f"cell-count-{x}", False) for x in "abcd"] + [(n, "cell-count-a", False) for n in ("top_levels", "tied_levels")])
POPULATION = ["group_a", "group_b", "group_c"]


@pytest.mark.parametrize("name, panel, split", COUNTS)
def test_a_count_plot_draws_the_computed_heights_at_the_computed_places(captured, plan, script, name, panel, split):
    assert count_differences(captured(name)["figures"][panel], panel, plan(name), script(name), POPULATION if split else None) == []


def test_the_most_frequent_levels_compared_are_not_all_the_same(plan):
    assert len(set(plan("top_levels")["raw"]["cell-count-a#values"]["count.top_level"]["level"])) == 3


def test_many_of_the_rectangles_compared_have_two_most_frequent_levels(plan):
    made = plan("tied_levels")["raw"]["cell-count-a#counts"]["grid.counts"]
    most = np.sort(np.reshape(made["counts"], made["shape"]), axis=-1)
    assert int(((most[..., -1] == most[..., -2]) & (most[..., -1] > 0)).sum()) == 62


@pytest.mark.parametrize("panel, scaling", [("cell-gene-a", "z_groups"), ("cell-gene-b", "z_pooled")])
def test_a_dot_plot_draws_the_computed_matrix(captured, plan, panel, scaling):
    assert dots_differences(captured("dots_signature")["figures"][panel], panel, plan("dots_signature"), scaling) == []


@pytest.mark.parametrize("name", list(DOCUMENTS))
def test_the_page_sends_the_bodies_the_evaluator_builds(script, captured, plan, name):
    sent, planned = captured(name), plan(name)
    document = DOCUMENTS[name]()
    if name != "scored":
        # the evaluator computes every signature; the page asks for a score only when a plot or a table shows it
        assert not any(e["route"] == "gene_score" for e in sent["bodies"])
        planned = {**planned, "bodies": [e for e in planned["bodies"] if e["route"] != "gene_score"]}
    found = request_differences(sent, planned, document["view"].get("subset"))
    if name == "bar_split":
        # 300 levels are over the limit: the page asks and the server refuses; the evaluator refuses before it builds a body
        assert len(found) == 1 and found[0].startswith("only the page asks") and '"levels300"' in found[0], found
        assert sent["states"]["cell-count-e"] == "refused"
        assert "cell-count-e#counts" not in planned["raw"]
        found = []
    if name == "scored":
        # the evaluator counts the names of a signature that the dataset holds with the plan of a z-score mean; no score is made of it
        counted = {"recipe": {**next(e["body"]["recipe"] for e in sent["bodies"] if e["route"] == "gene_score"
                                     and e["body"]["recipe"]["method"] == "control_adjusted"), "method": "zscore_mean"}}
        assert found == [f"only the plan asks: {_key('gene_score', counted)}"]
        found = []
    assert found == []
    assert feature_differences(sent, planned) == []


@pytest.mark.parametrize("name", [n for n in DOCUMENTS if DOCUMENTS[n]()["view"].get("subset")])
def test_the_page_resolves_the_documents_subset(captured, name):
    """What the page asks ``data/subset`` for; later parts of the same subset (``part``) are the rest of it."""
    asked = [{k: v for k, v in s.items() if k != "part"} for s in captured(name)["subsets"]]
    assert asked and all(s == DOCUMENTS[name]()["view"]["subset"] for s in asked), asked


# ------------------------------------------------------------------------------------------------ what the page does otherwise

@pytest.mark.parametrize("column", [
    pytest.param({"column": ""}, id="written"),
    pytest.param({}, id="left_out", marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "The page drops an obs column of a Cell Table that has no `column` key, and the filter on it: populateColumnSection compares it with '' "
        "(static/js/panels/table-utilities/table-ui-make.js). The check finds nothing, and the evaluator applies the filter."))),
])
def test_a_table_filters_on_an_obs_column_whose_entry_has_no_column_key(captured, store, column):
    document = cs.case("table", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population", **column}],
                                                  "searchBuilderEnabled": True, "searchBuilderConfig": cs.rows_where("population", "group_a")}}, [])["document"]
    want = evaluated(store, document)["raw"]["cell-table-a#filter"]["table.filter"]["passing"]
    assert want == 4000
    assert captured(f"table {column}", document)["figures"]["cell-table-a"]["passing"] == want


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "window.annzarroHeadless.settled() says ready while a Count Plot still shows the counts of the earlier table filter: the facts of "
    "static/js/app/headless.js hold no such state for a panel that has drawn."))
def test_the_page_is_not_ready_while_the_counts_of_a_new_table_filter_are_computed(captured, store):
    """The final figure is drawn, the table is narrowed, and the answer with the new counts is held back while the page is asked.

    When the page waits for work under way, this passes and the strict marker fails the run. Then remove together: this xfail marker (the test
    stays, as a plain one), ``FINAL`` and ``COLOURED`` with their two waits in ``_capture``, and the wait for ``FINAL`` here (``settled`` says it).
    """
    def counts(request):
        body = json.loads(request.post_data) if request.url.split("?")[0].endswith("/cell_groups") else {}
        return body.get("shape") == "grid" and not body.get("estimate_only")

    page = captured.browser.new_page(viewport={"width": 1500, "height": 1100})
    try:
        page.goto(f"{captured.root}/?dataset_path={urllib.parse.quote(store, safe='/')}")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        page.evaluate("async () => { await window.annzarro.ready; }")
        page.evaluate("([d, o]) => window.annzarroHeadless.open(d, o)", [_case("linked_panels"), {"dataset": store, "timeoutMs": 60000}])
        page.wait_for_function(FINAL["linked_panels"], timeout=20000)
        page.route("**/api/v1/data/cell_groups*", lambda route: None if counts(route.request) else route.continue_())
        with page.expect_request(counts, timeout=20000):
            page.fill('.tile[data-tile-id="cell-table-a"] input[type="search"]', "cell_00")
        done = page.evaluate("([i, o]) => window.annzarroHeadless.settled(i, o)", [["cell-count-d"], {"timeoutMs": 5000, "asksEnd": True}])
    finally:
        page.unroute_all(behavior="ignoreErrors")
        page.close()
    assert done["ok"] is False, "ready without the counts"


# ------------------------------------------------------------------------------------------------ each comparison can fail

def test_edges_from_all_cells_for_the_cells_shown_is_reported(captured, store, monkeypatch):
    real = builder._effective_binning
    monkeypatch.setattr(builder, "_effective_binning", lambda *a, **kw: {**real(*a, **kw), **({"edges_from": "all"} if "edges_from" in real(*a, **kw) else {})})
    document = DOCUMENTS["histogram_numeric"]()
    found = request_differences(captured("histogram_numeric"), evaluated(store, document), document["view"]["subset"])
    assert len(found) == 8 and sum('"edges_from": "all"' in f for f in found) == 4, found


def test_a_body_without_the_subset_is_reported(captured, plan):
    sent = copy.deepcopy(captured("histogram_numeric"))
    for entry in sent["bodies"]:
        entry["body"]["subset"] = None
    found = request_differences(sent, plan("histogram_numeric"), DOCUMENTS["histogram_numeric"]()["view"]["subset"])
    assert len(found) == 4 and all(f.startswith("subset None sent") for f in found), found


def test_another_threshold_of_a_gene_is_reported(captured, plan):
    planned = copy.deepcopy(plan("dots_signature"))
    next(f for f in planned["features"] if f)[0]["detect_above"] = 1
    assert feature_differences(captured("dots_signature"), planned) != []


def test_an_unsorted_draw_order_and_a_moved_point_are_reported(captured, store, script, plan, monkeypatch):
    figure = captured("embedding_gene")["figures"]["cell-plot-a"]
    with monkeypatch.context() as patch:
        patch.setattr(page_rules, "draw_order", lambda colors, **kw: np.arange(len(colors)))
        unsorted = evaluated(store, DOCUMENTS["embedding_gene"]())
    found = numeric_plot_differences(figure, "cell-plot-a", unsorted, script("embedding_gene"))
    assert found and found[0].startswith("cells in draw order"), found
    moved = copy.deepcopy(figure)
    trace, = _points(moved)
    trace["x"][5] = float(np.nextafter(np.float32(trace["x"][5]), np.float32(9)))
    found = numeric_plot_differences(moved, "cell-plot-a", plan("embedding_gene"), script("embedding_gene"))
    assert len(found) == 1 and found[0].startswith("x: 1 of 3000 differ"), found


def test_a_cell_in_the_trace_of_another_group_is_reported(captured, plan, script):
    moved = copy.deepcopy(captured("linked_panels")["figures"]["cell-plot-c"])
    first, second = _points(moved)[:2]
    for key in ("customdata", "x", "y"):
        second[key].append(first[key].pop())
    planned = plan("linked_panels")
    found = categorical_plot_differences(moved, "cell-plot-c", planned, script("linked_panels"), "cell-grouping-b#groups", np.arange(len(planned["rows"])))
    assert any("cells of 2 groups in one trace" in f for f in found), found


def test_a_height_off_by_one_cell_and_a_dot_off_by_a_millionth_are_reported(captured, plan, script):
    bars = copy.deepcopy(captured("histogram_numeric")["figures"]["cell-count-a"])
    next(t for t in bars["traces"] if t["type"] == "bar")["y"][2] += 1
    found = count_differences(bars, "cell-count-a", plan("histogram_numeric"), script("histogram_numeric"))
    assert len(found) == 1 and found[0].startswith("heights of the bars: 1 of 4"), found
    dots = copy.deepcopy(captured("dots_signature")["figures"]["cell-gene-a"])
    dots["traces"][0]["marker"]["color"][3] *= 1 + 1e-6
    found = dots_differences(dots, "cell-gene-a", plan("dots_signature"), "z_groups")
    assert len(found) == 1 and found[0].startswith("colours: 1 of 27"), found


def test_a_name_at_the_wrong_place_is_reported(captured, plan, script):
    heat = copy.deepcopy(captured("top_levels")["figures"]["cell-count-a"])
    heat["yticks"].reverse()
    legend = [t for t in heat["traces"] if t["type"] == "scatter"]
    for trace, name in zip(legend, [t["name"] for t in legend[1:] + legend[:1]]):
        trace["name"] = name
    found = count_differences(heat, "cell-count-a", plan("top_levels"), script("top_levels"))
    assert [f.split(":")[0] for f in found] == ["levels in the legend", "levels along y"], found
    dots = copy.deepcopy(captured("dots_signature")["figures"]["cell-gene-a"])
    dots["ticks"][:2] = dots["ticks"][1::-1]
    dots["yticks"].reverse()
    found = dots_differences(dots, "cell-gene-a", plan("dots_signature"), "z_groups")
    assert [f.split(":")[0] for f in found] == ["rows along x", "groups along y"], found


def test_bars_without_widths_and_a_script_without_counts_are_reported(captured, plan, script):
    bars = copy.deepcopy(captured("histogram_numeric")["figures"]["cell-count-a"])
    for trace in bars["traces"]:
        trace.pop("width", None)
    found = count_differences(bars, "cell-count-a", plan("histogram_numeric"), {"cell-count-a#counts": None})
    assert [f.split(":")[0] for f in found] == ["widths", "cell-count-a"] and found[1].endswith("the script gives no counts"), found


def test_groups_folded_before_the_palette_ends_are_reported(captured, plan, script):
    """Five groups keep their trace, the cells of all others are in the one past the palette."""
    figure = copy.deepcopy(captured("embedding_masked")["figures"]["cell-plot-c"])
    points = _points(figure)
    other, = [t for t in points if t["name"].startswith("other (")]
    named = [t for t in points if t is not other]
    assert len(named) == 63
    for trace in named[5:]:
        for key in ("customdata", "x", "y"):
            other[key] += trace[key]
    figure["traces"] = named[:5] + [other]
    planned = plan("embedding_masked")
    rows = np.asarray(planned["raw"]["cell-table-a#filter"]["table.filter"]["rows"])
    found = categorical_plot_differences(figure, "cell-plot-c", planned, script("embedding_masked"), "cell-grouping-b#groups", rows)
    assert len(found) == 1 and found[0].startswith("groups with a trace of their own: 5 drawn, 63 wanted"), found


def test_another_colour_range_and_an_order_past_the_locked_ends_are_reported(captured, store, plan, script, monkeypatch):
    figure = captured("clamped")["figures"]["cell-plot-a"]
    planned = copy.deepcopy(plan("clamped"))
    planned["raw"]["cell-plot-a#colorScale"]["color.domain"]["hi"] *= 2
    found = numeric_plot_differences(figure, "cell-plot-a", planned, script("clamped"))
    assert len(found) == 1 and found[0].startswith("the evaluator's colour range"), found
    # the order by the value itself: the cells past an end no longer tie
    monkeypatch.setattr(page_rules, "draw_order", lambda colors, **kw: np.argsort(np.asarray(colors, dtype=float), kind="stable"))
    found = numeric_plot_differences(figure, "cell-plot-a", evaluated(store, DOCUMENTS["clamped"]()), script("clamped"))
    assert found and found[0].startswith("cells in draw order"), found
