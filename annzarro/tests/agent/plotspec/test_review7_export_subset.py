"""Review round 7 of the export, area subset (B1, B2, M1 and the subset minors as fixed at 3f04fae2d). Probes, not lane tests.

Each script probe runs the real exported script on the 9,000-cell fixture and compares ``view#subset`` with the rows the product shows (the helper
``outcome`` of test_review6_export_subset.py). What the product shows was read off the real code: static/js/utils/subset.js
``normalizeViewSubset`` then ``subsetParam`` under node (the page canonicalises twice: once when the link or set opens, deeplink.js:390, and
again when it asks, data-manager.js:640), then core/subset.py ``parse_spec`` on that exact text; a refusal opens the site's default
(data-manager.js ``_resolveSubset``).

``test_finding_*`` fail at 3f04fae2d where they name a defect.
"""
import json
import pathlib
import shutil
import subprocess

import numpy as np
import pytest

from annzarro.agent.check import check_document
from annzarro.agent.plotspec.build import _subset as build_subset
from annzarro.agent.plotspec.reference import bins as R
from annzarro.core.subset import SubsetError, parse_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.adapter_util import load, make_ctx, ref_module
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review6_export_subset import DEFAULT_ROWS, LARGE, ok, outcome, store_path  # noqa: F401 (fixture)

ROOT = pathlib.Path(__file__).resolve().parents[4]
SUBSET_JS = ROOT / "static" / "js" / "utils" / "subset.js"
B = 2 ** 62
EVERY = np.arange(st.N_OBS)
PLAIN_100 = R.subset_rows(st.N_OBS, 100, 0, None)

NODE = """
import { normalizeViewSubset, subsetParam } from %s;
const texts = JSON.parse(await new Promise(r => { let s = ''; process.stdin.on('data', d => s += d).on('end', () => r(s)); }));
console.log(JSON.stringify(texts.map(t => { const v = normalizeViewSubset(JSON.parse(t)); return v === undefined ? {dropped: true} : {param: subsetParam(v)}; })));
"""


def page_says(texts):
    """What the page sends for each stored subset text: {'dropped': True} or {'param': <the JSON text of the request>}."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed: the page's subset.js cannot run")
    done = subprocess.run(["node", "--input-type=module", "-e", NODE % json.dumps(SUBSET_JS.as_uri())], input=json.dumps(texts), capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def product_rows(answer):
    """The rows the product shows for the page's answer: None for the site's default (dropped or refused), else the rows (None n: every cell)."""
    if "dropped" in answer:
        return None
    try:
        spec = parse_spec(answer["param"])
    except SubsetError:
        return None
    if spec is None:
        return EVERY
    try:
        return R.subset_rows(st.N_OBS, spec.n, spec.seed, None, part=spec.part)
    except ValueError:                       # the server's part_out_of_range: the page opens the default
        return None


def export_rows(text):
    """The adapter on the step build writes, with the REAL reference (not a recording stand-in): 'stop <Name>', 'none' or the rows."""
    step = build_subset(json.loads(text), True, {"n_obs": st.N_OBS}, LARGE)
    try:
        got = load("bins").ADAPTERS["subset.rank@1"](R.subset_rows, np.zeros(st.N_OBS), step, [], make_ctx(ref_module("bins"), aspects=["column"]))
    except Exception as error:
        return "stop " + type(error).__name__
    return "none" if got is None else np.asarray(got)


# ------------------------------------------------------------------------------------------------ B1: n and part around 2**62

def _window_texts():
    ints = sorted(set(list(range(B - 520, B - 240)) + list(range(B - 10, B + 10)) + list(range(B - 512, B + 1025, 7)) + [B + 1024]))
    numbers = []
    for v in ints:
        numbers += [str(v), repr(float(v))]
    numbers += ["1e3", "1.0", "-0.0", "5e-324", "1e21", "1e+21", "1E3", str(2 ** 53 + 1), "9007199254740993.0", "4611686018427387903.5",
                "4611686018427388000", "4611686018427387400", "4.611686018427388e18"]
    numbers = list(dict.fromkeys(numbers))
    out = []
    for t in numbers:
        out += ['{"n": %s, "seed": 0}' % t, '{"n": 100, "seed": 0, "part": %s}' % t, '{"n": 1, "seed": 0, "part": %s}' % t]
    return out


def test_check_n_and_part_around_2_62_are_the_page_and_servers_or_stop_by_name():
    """1485 stored texts: every int in [2**62-520, 2**62-240) and [2**62-10, 2**62+10), every 7th to 2**62+1024, each also as a float, and the
    texts the page rewrites (1e3, 1.0, -0.0, 5e-324, 1e21 sent as "1e+21", 2**53+1). The export must give the product's rows or stop by name."""
    texts = _window_texts()
    wrong = []
    for text, answer in zip(texts, page_says(texts)):
        page, got = product_rows(answer), export_rows(text)
        if isinstance(got, str):
            if got.startswith("stop ") and got[5:] in ("ValueError", "TypeError", "OverflowError"):
                wrong.append((text, answer, got))
            continue
        if page is None or not np.array_equal(page, got):
            wrong.append((text, answer, "computed %d cells" % got.size))
    assert len(texts) >= 1400
    assert wrong == []


@needs_run
@pytest.mark.parametrize("n,expected", [(B - 512, "every"), (float(B - 512), "every"), (B - 300, "every"), (B - 255, "stop"), (B - 256, "stop"),
                                        (float(B + 1024), "stop"), (1e21, "stop"), (5e-324, "stop")],
                         ids=["2**62-512", "2**62-512 float", "2**62-300", "2**62-255", "2**62-256", "2**62+1024 float", "1e21", "5e-324"])
def test_check_the_script_on_an_n_in_the_rounding_window(n, expected, tmp_path, store_path):
    """2**62-512..-257 are sent as 4611686018427387400, which the server takes (every cell); from 2**62-256 the page sends 4611686018427388000."""
    got = outcome({"n": n, "seed": 0}, tmp_path, store_path, EVERY if expected == "every" else DEFAULT_ROWS)
    assert (got == "page") if expected == "every" else (got.startswith("stop ") and ok(got)), got


@needs_run
@pytest.mark.parametrize("part", [B - 257, float(B - 512), B - 256, float(B)], ids=["2**62-257", "2**62-512 float", "2**62-256", "2**62 float"])
def test_check_a_part_in_the_rounding_window_stops_as_part_refused(part, tmp_path, store_path):
    """Sent as 4611686018427387400 (the server parses it, then part_out_of_range) or 4611686018427388000 (the parser refuses): the default."""
    got = outcome({"n": 100, "seed": 0, "part": part}, tmp_path, store_path, DEFAULT_ROWS)
    assert got == "stop PartRefused", got


# ------------------------------------------------------------------------------------------------ falsy values: JS and Python truthiness

@needs_run
@pytest.mark.parametrize("part", [False, "", [], {}], ids=["false", "empty text", "empty list", "empty object"])
def test_finding_a_falsy_part_the_page_drops_is_computed(part, tmp_path, store_path):
    """subset.js:174-175: a part that is not null and not a whole number throws, the page drops the subset and opens the site's default (500
    cells). build.py:161 ``if given.get("part")`` leaves a falsy part out of the step, so the adapter never sees it and computes 100 cells."""
    got = outcome({"n": 100, "seed": 0, "part": part}, tmp_path, store_path, DEFAULT_ROWS)
    assert ok(got), got


@needs_run
def test_finding_an_empty_object_balance_the_page_sends_as_text_is_not_balanced(tmp_path, store_path):
    """subset.js:158-160 ``if (spec.balance)``: {} is truthy in JS, the page sends balance "[object Object]", a column this dataset lacks, and the
    page opens the default. In Python {} is falsy: bins.py:205 and :225 ignore it and the export computes the plain 100-cell subset."""
    got = outcome({"n": 100, "seed": 0, "balance": {}}, tmp_path, store_path, DEFAULT_ROWS)
    assert not got.startswith("computed") and not got.startswith("exit"), got


@needs_run
@pytest.mark.parametrize("subset", [{"n": 100, "seed": 0, "balance": -0.0}, {"n": 100, "seed": 0, "balance": []}, {"n": 100, "seed": 0, "where": True},
                                    {"n": 100, "seed": 0, "where": 0}, {"n": 100, "seed": 0, "part": 0.0}],
                         ids=["balance -0.0", "balance [] (sent as no balance)", "where true", "where 0", "part 0.0"])
def test_check_a_value_the_page_ignores_gives_the_plain_subset(subset, tmp_path, store_path):
    """balance [] is truthy in JS, but String([]) is "" and the second canonicalisation (subsetParam) drops it: the page sends {n: 100, seed: 0}."""
    assert outcome(subset, tmp_path, store_path, PLAIN_100) == "page"


@needs_run
@pytest.mark.parametrize("balance", [True, 5, ["population"]], ids=["true", "5", "list naming a column"])
def test_check_a_truthy_balance_that_is_no_text_stops(balance, tmp_path, store_path):
    """The page sends "true" / "5" / "population" as the balance column (a column the document did not name, or one it reads from a list): no number
    (the report's Open). [""] is not here any more: String([""]) is "", the page sends no balance and the export computes the plain subset."""
    got = outcome({"n": 100, "seed": 0, "balance": balance}, tmp_path, store_path, DEFAULT_ROWS)
    assert got.startswith("stop ") and ok(got), got


@needs_run
def test_finding_a_part_without_n_is_named_as_a_subset_the_page_drops(tmp_path, store_path):
    """{n: null, part: 1}: the page keeps it and sends {"n":null,"seed":0,"part":1}; the server refuses the part (core/subset.py:1420,
    part_out_of_range). bins.py:207 stops it as SubsetValueDropped, "the page drops a subset that ... takes a part without a number of cells":
    the page does not drop it, the part is refused (minor naming)."""
    assert page_says(['{"n": null, "seed": 0, "part": 1}']) == [{"param": '{"n":null,"seed":0,"part":1}'}]
    got = outcome({"n": None, "seed": 0, "part": 1}, tmp_path, store_path, DEFAULT_ROWS)
    assert got == "stop PartRefused", got


# ------------------------------------------------------------------------------------------------ B2: "all"

@needs_run
@pytest.mark.parametrize("subset,expected", [("all", "every"), ("ALL", "default"), (" all", "default"), ("", "default"), ([], "default")],
                         ids=["all", "ALL", "space all", "empty text", "empty list"])
def test_check_a_stored_subset_that_is_no_object_is_the_pages(subset, expected, tmp_path, store_path):
    """normalizeViewSubset: null and exactly 'all' are every cell; anything else that is no object throws and the default opens. (null is not
    probed here: ``cases.panel_set(subset=None)`` leaves the key out; test_check_all_and_null_build_the_same_step covers it.)"""
    assert page_says([json.dumps(subset)]) == ([{"param": "all"}] if expected == "every" else [{"dropped": True}])
    got = outcome(subset, tmp_path, store_path, EVERY if expected == "every" else DEFAULT_ROWS)
    assert got == "page", got


@pytest.mark.parametrize("subset,warned", [("all", False), (None, False), ("ALL", True), (" all", True), ("", True), ([], True), ("auto", True)],
                         ids=["all", "null", "ALL", "space all", "empty text", "empty list", "auto"])
def test_check_bad_subset_warns_exactly_where_the_page_drops_the_subset(subset, warned):
    document = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap()}})
    document["view"]["subset"] = subset                  # set explicitly: panel_set(subset=None) would leave the key out
    codes = [f["code"] for f in check_document(document).findings]
    assert ("bad_subset" in codes) == warned, codes


def test_check_all_and_null_build_the_same_step():
    for dataset in ({"n_obs": 500}, {"n_obs": 5_000_000}, None):
        assert build_subset("all", True, dataset, LARGE) == build_subset(None, True, dataset, LARGE)
        assert build_subset("all", True, dataset, LARGE)["default"] is False
