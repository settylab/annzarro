"""Review round 6 of the export, area subset (S1 as fixed at a2b086977). Probes, not lane tests.

Each probe runs the real exported script on the 9,000-cell fixture and compares ``view#subset`` with the rows the product shows. What the product
shows was read off the real code: static/js/utils/subset.js ``normalizeViewSubset`` / ``canonicalSubset`` / ``subsetParam`` under node, then
core/subset.py ``parse_spec`` on the exact text the page sends; a refusal by the server opens the site's default (data-manager.js
``_resolveSubset``: notify, then ``subset: 'auto'``).

``test_finding_*`` fail at a2b086977 where they name a defect.
"""
import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference import bins as R
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_review3_export_stats import UP

DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
BUILTIN = {"ValueError", "TypeError", "OverflowError", "KeyError", "IndexError", "AttributeError", "ZeroDivisionError"}
#: a site whose default subset is a sample of the fixture (threshold below 9,000 cells)
LARGE = {"subset_threshold": 1000, "subset_size": 500, "large_plot_points": 1_000_000}
DEFAULT_ROWS = R.subset_rows(st.N_OBS, 500, 0, None)


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review6_subset_store") / "plot.zarr"))


def outcome(subset, tmp_path, store_path, expected):
    """'page' (exactly ``expected``), 'stop <Name>', or what the script printed instead."""
    configs = {"gene-signature-a": cm.signature("gene-signature-a", UP, method="mean")}
    configs["cell-plot-a"] = {"id": "cell-plot-a", **cm.umap(color={"type": "gene-signature", "key": "gene-signature-a"})}
    spec = build(cm.panel_set("subset-r6", configs, subset=subset), dataset=DS, site=LARGE)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    if done.returncode != 0:
        return "exit %d" % done.returncode
    got = numbers["view#subset"]
    if got is None:
        names = [line.split("(", 1)[1].rstrip(")") for line in done.stderr.splitlines() if line.startswith('not computed: "view#subset" (')]
        return ("stop " + names[0]) if names else "None without a line"
    if len(got) == len(expected) and np.array_equal(np.asarray(got, dtype=np.int64), expected):
        return "page"
    return "computed %d cells" % len(got)


def ok(got):
    return got == "page" or (got.startswith("stop ") and got[5:] not in BUILTIN)


#: n the adapter takes (<= 2**62) that JS holds as the double 2**62; JSON.stringify writes 4611686018427388000 > 2**62, the server refuses
#: (``subset n must be between 1 and 4611686018427387904``) and the page opens the site's default
NEAR_2_62 = {"2**62": 2 ** 62, "2**62 float": float(2 ** 62), "2**62-1": 2 ** 62 - 1, "2**62-256": 2 ** 62 - 256}


@needs_run
@pytest.mark.parametrize("key", list(NEAR_2_62))
def test_finding_an_n_the_server_refuses_after_the_page_rounds_it_is_computed(key, tmp_path, store_path):
    got = outcome({"n": NEAR_2_62[key], "seed": 0}, tmp_path, store_path, DEFAULT_ROWS)
    assert ok(got), got


@needs_run
def test_check_an_n_just_below_the_rounding_window_is_the_servers(tmp_path, store_path):
    """2**62 - 257 is sent as 4611686018427387400, which the server takes: every cell is right."""
    got = outcome({"n": 2 ** 62 - 257, "seed": 0}, tmp_path, store_path, np.arange(st.N_OBS))
    assert got == "page", got


@needs_run
@pytest.mark.parametrize("balance", [0, False, ""], ids=["0", "false", "empty"])
def test_finding_a_falsy_balance_the_page_ignores_stops(balance, tmp_path, store_path):
    """``if (spec.balance)``: the page sends {n: 100, seed: 0} and shows those 100 cells; the adapter stops (over-cautious, minor)."""
    got = outcome({"n": 100, "seed": 0, "balance": balance}, tmp_path, store_path, R.subset_rows(st.N_OBS, 100, 0, None))
    assert got == "page", got


@needs_run
@pytest.mark.parametrize("where", [{"col": "population", "op": "in", "values": ["a"]}, "population"], ids=["dict", "text"])
def test_finding_a_where_that_is_no_list_the_page_ignores(where, tmp_path, store_path):
    """``Array.isArray(spec.where) ? spec.where : []``: the page keeps {n: 100, seed: 0}; the export computes no number (minor)."""
    got = outcome({"n": 100, "seed": 0, "where": where}, tmp_path, store_path, R.subset_rows(st.N_OBS, 100, 0, None))
    assert got == "page", got


MALFORMED_WHERE = {
    "unknown op": [{"col": "population", "op": "like", "value": "a"}],
    "no col": [{"op": "in", "values": ["a"]}],
    "empty group": [{"any": []}],
    "depth 3": [{"any": [{"all": [{"any": [{"col": "population", "op": "empty"}]}]}]}],
    "17 conditions": [{"col": "population", "op": "empty"}] * 17,
    "needle 201": [{"col": "population", "op": "contains", "value": "x" * 201}],
    "between text": [{"col": "score", "op": "between", "value": ["a", "b"]}],
    "empty values": [{"col": "population", "op": "in", "values": []}],
    "over 2000 chars": [{"col": "population", "op": "in", "values": ["v%04d" % i for i in range(190)]}],
}


@needs_run
@pytest.mark.parametrize("key", list(MALFORMED_WHERE))
def test_check_a_malformed_where_prints_no_number(key, tmp_path, store_path):
    """canonicalSubset throws, the page opens the site's default: the script must not print rows of its own."""
    got = outcome({"n": 100, "seed": 0, "where": MALFORMED_WHERE[key]}, tmp_path, store_path, DEFAULT_ROWS)
    assert not got.startswith("computed"), got


@needs_run
@pytest.mark.parametrize("subset", [{"n": 100, "seed": 0, "part": 2 ** 62}, {"n": 9000, "seed": 0, "part": 1}, {"n": 100, "seed": 0, "part": 90}],
                         ids=["part 2**62", "part 1 of one part", "part 90 of 90 parts"])
def test_finding_a_part_the_server_refuses_stops_by_a_builtin_name(subset, tmp_path, store_path):
    """The server refuses (``part ... must be between`` after rounding, or ``part_out_of_range``); the page opens the default. The script stops,
    but as ``ValueError`` from the reference, not by a name of its own (minor)."""
    got = outcome(subset, tmp_path, store_path, DEFAULT_ROWS)
    assert ok(got), got


@needs_run
def test_finding_the_text_all_is_every_cell_on_the_page(tmp_path, store_path):
    """normalizeViewSubset('all') is null: every cell. build reads a non-dict as 'no subset named' and writes the site's default."""
    got = outcome("all", tmp_path, store_path, np.arange(st.N_OBS))
    assert ok(got), got


@needs_run
@pytest.mark.parametrize("subset", [[1, 2], "auto", 5], ids=["list", "auto", "number"])
def test_check_a_subset_that_is_no_object_opens_the_default(subset, tmp_path, store_path):
    got = outcome(subset, tmp_path, store_path, DEFAULT_ROWS)
    assert ok(got), got


@needs_run
@pytest.mark.parametrize("subset", [{"n": 1.0, "seed": 0}, {"n": 100, "seed": -0.0}, {"n": 100, "seed": 4294967295.0}, {"n": 100, "seed": 2 ** 32 - 1},
                                    {"n": 2 ** 53 + 1, "seed": 3}, {"n": 100, "seed": 0, "part": -0.0}],
                         ids=["n 1.0", "seed -0.0", "seed 2**32-1 float", "seed 2**32-1", "n 2**53+1", "part -0.0"])
def test_check_a_kept_subset_is_the_products(subset, tmp_path, store_path):
    n = subset["n"]
    expected = R.subset_rows(st.N_OBS, int(n), int(subset["seed"]), None)
    assert outcome(subset, tmp_path, store_path, expected) == "page"


@needs_run
@pytest.mark.parametrize("subset", [{"n": 1e300, "seed": 0}, {"n": -0.0, "seed": 0}, {"n": 2 ** 62 + 1, "seed": 0}, {"n": float(2 ** 62 + 2048), "seed": 0},
                                    {"n": "<list of 3>", "seed": 0}, {"n": "<object>", "seed": 0}, {"n": 100, "seed": "<list of 3>"},
                                    {"n": 100, "seed": 2 ** 32}, {"n": 100, "seed": 4294967296.0}],
                         ids=["n 1e300", "n -0.0", "n 2**62+1", "n 2**62+2048 float", "n list", "n object", "seed list", "seed 2**32", "seed 2**32 float"])
def test_check_a_dropped_or_refused_subset_stops_by_name(subset, tmp_path, store_path):
    got = outcome(subset, tmp_path, store_path, DEFAULT_ROWS)
    assert ok(got), got
