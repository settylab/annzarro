"""Review round 6 of the export (family colour): N1 (log on a categorical colour), N2 (the page's kind of a text colour), the all-missing
colour ("Open" in the round-6 report) and N3 (control characters in a ``g:`` id), with inputs beyond the round-6 tests and generator.

``test_finding_*`` asserts what the page draws (or an honest stop); a failure is a finding. ``test_minor_*`` asserts a number or a name where
the script stops over-cautiously or by a wrong name. ``test_check_*`` should pass. The page's kind is always taken from the REAL
static/js/utils/array-stats.js ``inferValueType`` under node, on the array the page passes it: plot-make.js:570 ``values = data.data[key]``,
the column over every shown cell (``rowsArr = null``: the obs read is not cut to a table filter; the subset is applied by the server).
"""
import json
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.adapters import page as P
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_export_colour_kind_differential import MODULE, REPO

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
N = st.N_OBS
KEEP = np.arange(N) % 10 == 0                       # 900 cells: the rows of the table filter below
B, C = "cell-grouping-b", "cell-grouping-c"
#: one category per control character (and DEL, C1 NEL, U+2028, U+2029), each named "k<char>x"
CONTROL = [chr(c) for c in list(range(1, 0x20)) + [0x7F, 0x85, 0x2028, 0x2029]]

NODE = """
import fs from 'node:fs';
const { inferValueType } = await import(process.argv[2]);
const job = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
fs.writeFileSync(process.argv[4], JSON.stringify({
  kinds: job.columns.map(c => inferValueType(c)),
  parses: job.texts.map(s => !Number.isNaN(parseFloat(s))),
  ids: job.keys.map(k => 'g:' + JSON.stringify(k)),
}));
"""


def page(tmp_path, columns=(), texts=(), keys=()):
    """The page's own answers under node: inferValueType of each column (JSON: NaN and None are null, as the server sends them),
    ``!isNaN(parseFloat(s))`` of each text, and level-id.js's ``'g:' + JSON.stringify(key)`` of each key."""
    node = shutil.which("node")
    assert node is not None, "node is not on PATH"
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "page.mjs").write_text(NODE, encoding="utf-8")
    clean = [[None if (isinstance(v, (float, np.floating)) and v != v) else v for v in c] for c in columns]
    (tmp_path / "job.json").write_text(json.dumps({"columns": clean, "texts": list(texts), "keys": list(keys)}), encoding="utf-8")
    done = subprocess.run([node, str(tmp_path / "page.mjs"), MODULE.as_uri(), str(tmp_path / "job.json"), str(tmp_path / "out.json")],
                          capture_output=True, text=True, timeout=120, cwd=REPO)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))


def pop(data):
    return data.obs["population"].astype(str).to_numpy()


def columns_of(data):
    p = pop(data)
    return {
        "population": pd.Categorical(p),
        "nbool": pd.array(np.where(p == "group_a", True, np.where(p == "group_b", False, None)), dtype="boolean"),
        "intcat": pd.Categorical(np.where(p == "group_a", 1, np.where(p == "group_b", 10, 0))),
        "part": pd.Categorical(np.where(KEEP, "keep", "rest")),
        # 90% of the column parses (exactly 80% of the page's sample, stride 2: numerical, checked under node); the 900 table rows hold none
        "mixk": np.array(["n/a%d" % j if KEEP[j] else "%d.5" % j for j in range(N)], dtype=object),
        # about 40% of the page's sample parses (stride 2): the page reads it as categories; the 900 table rows all parse
        "mixr": np.array(["%d.5" % j if KEEP[j] else ("n/a%d" % j if j % 3 else "%d.25" % j) for j in range(N)], dtype=object),
        "fnan": np.full(N, np.nan),
        "inan": pd.array([pd.NA] * N, dtype="Int64"),
        "ctl": pd.Categorical.from_codes(np.arange(N) % len(CONTROL), categories=["k%sx" % c for c in CONTROL]),
    }


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def store(tmp_path_factory, data):
    import anndata
    import scipy.sparse as sp
    obs = pd.DataFrame(columns_of(data), index=[f"cell_{i:04d}" for i in range(N)])
    adata = anndata.AnnData(X=sp.csr_matrix((N, 3), dtype=np.float32), obs=obs, obsm={"X_umap": data.obsm["X_umap"]})
    path = str(tmp_path_factory.mktemp("review6_colour") / "r6.zarr")
    adata.write_zarr(path)
    back = anndata.read_zarr(path).obs
    assert back["mixk"].dtype.kind in "OT" or str(back["mixk"].dtype) == "str"           # kept as text, not categories
    assert back["fnan"].dtype.kind == "f" and back["fnan"].isna().all()
    assert list(back["ctl"].cat.categories) == ["k%sx" % c for c in CONTROL]            # every control character survives the store
    return path


def obs(key, **extra):
    return {"type": "obs", "key": key, **extra}


def plot(color, **extra):
    return {"id": "cell-plot-a", **cm.umap(color=color), **extra}


TABLE = {"id": "cell-table-a", "columns": [{"type": "obs", "key": "part"}], "searchBuilderEnabled": True,
         "searchBuilderConfig": cm.rows_where("part", "keep")}


def numbers_of(configs, tmp_path, store):
    spec = build(cm.panel_set("r6", configs), dataset=DATASET)
    text = adapters.full_script(spec, limit=10 ** 7)
    tmp_path.mkdir(parents=True, exist_ok=True)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return numbers, done, text


# --- which array the page classifies ---------------------------------------------------------------------------------------------------------


@needs_run
def test_finding_a_table_filter_cuts_the_colour_before_the_adapter_classifies_it(tmp_path, store, data):
    """The page classifies the colour over every shown cell (plot-make.js:570, ``rowsArr = null``); a table filter only masks points later
    (createFilterMask). ``mixk`` is 90% numbers over the column, so the page reads it as numbers, and Hide NaN on the table's points
    (plot-make.js:2177 ``isNaN(data.color[i])`` over tableEntities) drops each of the 900 table rows, none of which parses: 0 drawn.
    The adapter (page.py:204 ``_numeric(color)``) classifies the colour cut to the mask's rows, the 900 table rows, which hold no number:
    categories, so it draws all 900."""
    col = list(columns_of(data)["mixk"])
    kinds = page(tmp_path / "node", columns=[col])["kinds"]
    assert kinds == ["numerical"]
    numbers, done, _ = numbers_of({"cell-table-a": TABLE, "cell-plot-a": plot(obs("mixk"), tableFilter="cell-table-a",
                                                                               removeNonTableEntries=True, hideNaN=True)}, tmp_path, store)
    mask = numbers["cell-plot-a#mask"]
    page_drawn = 0
    assert mask is None or mask["drawn"] == page_drawn, (mask, done.stderr[-400:])


@needs_run
def test_finding_a_table_filter_cut_colour_with_log_is_not_logged(tmp_path, store, data):
    """Same root under Log: the page logs the numerical colour (applyLogColor:2030), the adapter's ``_log10`` sees the 900 table rows,
    calls them categories and passes the text through; the script prints the text as the plot's colours and draws them as categories."""
    numbers, done, _ = numbers_of({"cell-table-a": TABLE, "cell-plot-a": plot(obs("mixk", log=True), tableFilter="cell-table-a",
                                                                               removeNonTableEntries=True)}, tmp_path, store)
    colours = numbers["cell-plot-a#color"]
    assert colours is None or not any(isinstance(v, str) for v in colours), (colours[:3], done.stderr[-400:])


@needs_run
def test_minor_a_table_filter_cut_colour_stops_as_read_as_numbers_where_the_page_reads_categories(tmp_path, store, data):
    """The reverse: ``mixr`` is about 40% numbers in the page's sample (page: categories, nothing missing, Hide NaN drops none: 900 drawn), the 900
    table rows are all numbers, so the adapter stops ``TextColourReadAsNumbers``, a name that says the page reads numbers."""
    kinds = page(tmp_path / "node", columns=[list(columns_of(data)["mixr"])])["kinds"]
    assert kinds == ["categorical"]
    numbers, done, _ = numbers_of({"cell-table-a": TABLE, "cell-plot-a": plot(obs("mixr"), tableFilter="cell-table-a",
                                                                               removeNonTableEntries=True, hideNaN=True)}, tmp_path, store)
    assert "TextColourReadAsNumbers" not in done.stderr, done.stderr[-400:]
    assert numbers["cell-plot-a#mask"]["drawn"] == 900


# --- the all-missing colour (round-6 "Open") ----------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("key", ["fnan", "inan"])
def test_finding_an_all_missing_colour_is_categories_on_the_page_and_its_na_entry_can_be_hidden(tmp_path, store, key):
    """The server sends an all-NaN float column (and an all-NA Int64 one, zarr_reader._read_member) as nulls; inferValueType gives
    'categorical' (present 0). The page draws every point in the 'NA' trace (plot-make-helper.js:1105, NO_VALUE_CATEGORY), whose legend
    entry is a level (legendKey 'NA'); hiddenLevels ['NA'] hides all 9,000. The adapter's ``_numeric`` says numbers (dtype f), so the
    HiddenLevels stop is skipped and the script prints drawn 9,000."""
    assert page(tmp_path / "node", columns=[[None] * N])["kinds"] == ["categorical"]
    numbers, done, _ = numbers_of({"cell-plot-a": plot(obs(key, hiddenLevels=["NA"]))}, tmp_path, store)
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["drawn"] == 0, (mask, done.stderr[-400:])


@needs_run
@pytest.mark.parametrize("extra,drawn", [({}, N), ({"hideNaN": True}, 0), ({"hideOutliers": True}, N)])
def test_check_an_all_missing_colour_draws_what_the_page_draws(tmp_path, store, extra, drawn):
    """Without hidden levels the counts agree: the page's categorical Hide NaN drops every missing category (isMissingCategory), the
    script's numerical one every NaN; outliers keep NaN."""
    numbers, _, _ = numbers_of({"cell-plot-a": plot(obs("fnan"), **extra)}, tmp_path, store)
    assert numbers["cell-plot-a#mask"]["drawn"] == drawn


@needs_run
def test_minor_an_all_missing_colour_prints_a_colour_scale(tmp_path, store):
    """The page draws a legend (one 'NA' entry), no colour bar; the script prints a colour scale of two non-finite placeholders."""
    numbers, _, _ = numbers_of({"cell-plot-a": plot(obs("fnan"))}, tmp_path, store)
    assert numbers["cell-plot-a#colorScale"] is None, numbers["cell-plot-a#colorScale"]


# --- N1 with new inputs --------------------------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("key,hidden,extra", [
    ("population", "group_c", {}),                                  # a string category with Log
    ("nbool", "false", {"hideNaN": True}),                          # a nullable bool with Log and Hide NaN
    ("intcat", "1", {}),                                            # log10(1) = 0: the level at the boundary of the floor
    ("intcat", "0", {"hideNaN": True, "hideOutliers": True}),       # log10(0) is -inf: the level the floor would clamp
])
def test_check_log_on_a_categorical_colour_keeps_the_hidden_levels_stop(tmp_path, store, key, hidden, extra):
    numbers, done, _ = numbers_of({"cell-plot-a": plot(obs(key, log=True, hiddenLevels=[hidden]), **extra)}, tmp_path, store)
    assert numbers["cell-plot-a#mask"] is None and '"cell-plot-a#mask" (HiddenLevels)' in done.stderr, done.stderr[-400:]


@needs_run
@pytest.mark.parametrize("key,extra,drawn", [("population", {}, N), ("nbool", {"hideNaN": True}, None), ("intcat", {"hideNaN": True}, N)])
def test_check_log_on_a_categorical_colour_prints_no_scale_and_the_pages_count(tmp_path, store, data, key, extra, drawn):
    """No colour scale; the nullable bool under Hide NaN drops its 2,000 NA (group_c), as the page's categorical Hide NaN does."""
    numbers, _, _ = numbers_of({"cell-plot-a": plot(obs(key, log=True), **extra)}, tmp_path, store)
    want = int((pop(data) != "group_c").sum()) if drawn is None else drawn
    assert numbers["cell-plot-a#colorScale"] is None and numbers["cell-plot-a#mask"]["drawn"] == want


# --- N2: the text rule against node, inputs beyond the generator ------------------------------------------------------------------------------

TEXTS = ["", "Infinity", "-Infinity", "+Infinity", "infinity", "0x1A", "  12", "\u180e12", "\u200b12", "\uff11\uff12", ".e5", "-.5",
         "\x1c12", "\x1d12", "\x1e12", "\x1f12", "\x8512", "\xa012", "\u2028 12", "\ufeff12", "\u3000+1", "- 1", "+-1", "Infinityx", "1e",
         "\u206012", "\U0001D7CE", "\u0660", "\u096612", "5\u0301", "\u2007-3", "\u200a.5", "\u000b7", "\u000c7"]


def test_check_the_text_rule_on_new_inputs_is_parsefloat(tmp_path):
    js = page(tmp_path, texts=TEXTS)["parses"]
    assert [P._parses(s) for s in TEXTS] == js


def _arranged(n, good, bad, share):
    """n values; of the positions the page samples (stride max(1, n // 4000), first 1,000 present), ``share`` hold ``good``; the others ``bad``."""
    step = max(1, n // 4000)
    sampled = list(range(0, n, step))[:1000]
    out = [bad] * n
    for at in sampled[:int(round(share * len(sampled)))]:
        out[at] = good
    return out


@pytest.mark.parametrize("n", [3999, 4000, 4001, 7999, 8000, 8001, 11999, 12000])
@pytest.mark.parametrize("share", [0.799, 0.8, 0.801])
def test_check_the_sample_and_the_eighty_per_cent_line_at_stride_boundaries(tmp_path, n, share):
    """Exactly 80% of the sampled values parse (and one below, one above), at lengths where the stride changes; both a str ('U') and an
    object array."""
    col = _arranged(n, "1.5", "n/a", share)
    want = page(tmp_path, columns=[col])["kinds"][0]
    for array in (np.array(col, dtype=object), np.array(col)):
        try:
            got = "numerical" if P._numeric(array) else "categorical"
        except P.TextColourReadAsNumbers:
            got = "numerical"
        assert got == want, (array.dtype, got, want)


@pytest.mark.parametrize("name,col", [
    ("float32 NaN", [np.float32("nan")] * 2 + ["1", "2", "3", "x"]),
    ("float64 NaN", [np.float64("nan")] * 2 + ["1", "2", "3", "x"]),
])
def test_minor_a_float32_nan_in_an_object_column_counts_as_a_present_number(tmp_path, name, col):
    """``_page_kind`` skips ``isinstance(v, float) and v != v``; np.float32 is no float subclass, so its NaN is a present number: 5 of 6
    parse (83%, numerical, the stop TextColourReadAsNumbers). The page gets null for it (JSON) and reads 3 of 4 (75%): categorical.
    Not reachable from a stored column (anndata writes such a column as categories), so minor."""
    want = page(tmp_path, columns=[col])["kinds"][0]
    try:
        got = "numerical" if P._numeric(np.array(col, dtype=object)) else "categorical"
    except P.TextColourReadAsNumbers:
        got = "numerical"
    assert got == want, (name, got, want)


def test_minor_an_object_column_of_numbers_and_an_unknown_object_is_numbers_without_a_check():
    """``_numeric`` returns True for an object array with no str or bool before ``_page_kind`` looks at a value, so a value of a type the
    page has no rule for is not the named stop ColourValueNotMirrored (unreachable from a stored column: anndata writes it as text)."""
    with pytest.raises(P.ColourValueNotMirrored):
        P._numeric(np.array([1, 2, 3, object()], dtype=object))


# --- N3: control characters ----------------------------------------------------------------------------------------------------------------


def test_check_ids_with_control_characters_are_json_stringify(tmp_path):
    keys = [["c:k%sx" % c] for c in CONTROL] + [["c:" + "".join(CONTROL)], ["c:\x00"], ["c:a\"b\\c/\x7f\u2028"]]
    js = page(tmp_path, keys=keys)["ids"]
    from annzarro.tests.agent.plotspec.test_review5_export_safety import runtime
    level_id = runtime()["_group_level_id"]           # the function as the generated script defines it
    assert [level_id(k) for k in keys] == js


@needs_run
@pytest.mark.parametrize("i", [0, 8, 9, 10, 12, 13, 26, 30, len(CONTROL) - 4, len(CONTROL) - 3, len(CONTROL) - 2, len(CONTROL) - 1])
def test_check_a_control_character_id_turns_its_group_off_and_the_script_is_ascii(tmp_path, store, i):
    """An outer grouping with visible except the id node writes for one category; the script, its output and numbers.json stay printable
    ASCII, and the count is the page's (every other cell)."""
    key = ["c:k%sx" % CONTROL[i]]
    gid = page(tmp_path / "node", keys=[key])["ids"][0]
    configs = {B: {"id": B, "version": 1, "partitionings": [{"source": obs("ctl")}]},
               C: {"id": C, "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": B}}],
                   "visible": {"mode": "except", "keys": [[gid]]}},
               "cell-plot-a": plot({"type": "cell-group", "key": C})}
    numbers, done, text = numbers_of(configs, tmp_path, store)
    printable = lambda s: all(" " <= ch <= "~" for line in s.split("\n") for ch in line)
    assert printable(text) and printable(done.stdout) and printable(done.stderr)
    raw = (tmp_path / "o" / "numbers.json").read_bytes()
    assert all(0x20 <= b <= 0x7E or b == 0x0A for b in raw)
    assert numbers["cell-plot-a#mask"]["drawn"] == N - int((np.arange(N) % len(CONTROL) == i).sum()), done.stderr[-400:]
