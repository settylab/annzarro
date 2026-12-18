"""Review round 5 of the export, family stats (B4 scoreOptions scope, minor 2 huge ints, M2 the stored subset). Probes, not lane tests.

``test_finding_*`` assert what the page does and fail at 043fdab60 where they name a defect; ``test_check_*`` pass when the round-5 fix holds.

Page side (static/js/utils/subset.js): ``normalizeViewSubset`` drops a subset ``canonicalSubset`` throws on (n not null and not a JS integer
>= 1; seed not a JS integer in [0, 2**32 - 1]; balance with a null n) and the server's default subset opens: on the 9,000-cell fixture with
the built-in site lines (threshold 200,000) that is every cell. Server side (core/subset.py ``_int``): n in [1, 2**62], seed in [0, 2**32 - 1].
Lane 11 round 6 keeps such values as given in ``view.subset``; at 043fdab60 the builder already copies ``n`` and ``seed`` as given
(build.py ``_subset``), so these documents put exactly those values in the subset step.
"""
import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference import bins as R
from annzarro.agent.schema import panel_schema
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_review3_export_stats import UP, verdicts

DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
BUILTIN = {"ValueError", "TypeError", "OverflowError", "KeyError", "IndexError", "AttributeError", "ZeroDivisionError"}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review5_stats_store") / "plot.zarr"))


# --- B4: scoreOptions is read only on the panel type whose schema declares it ------------------------------------------------------------

def test_check_only_the_gene_table_declares_score_options_among_the_score_panels():
    types = panel_schema()["panelTypes"]
    scored = {t for t, e in types.items() if "score" in (e.get("aspects") or {})}
    assert scored == {"gene-table", "gene-signature"}
    assert {t for t, e in types.items() if "scoreOptions" in (e.get("keys") or {})} == {"gene-table"}


@needs_run
def test_check_a_signature_ignores_a_stray_score_options_dict(tmp_path, store_path):
    forms = {"s1": (dict(method="mean", scoreOptions={"method": "sum", "input": "counts", "layers": ["counts"], "offered": ["sum"]}), []),
             "s2": (dict(method="mean", input="", layers=["counts"], scoreOptions={"method": "sum", "input": "X", "layers": ["X"]}), []),
             "s3": (dict(method="sum", offered=["mean"], scoreOptions={"offered": ["sum"]}), [])}
    page = {"s1": dict(method="mean"), "s2": dict(method="mean", input="counts"), "s3": dict(method="mean")}
    got, _, _ = verdicts(forms, page, tmp_path, store_path)
    assert {k: v for k, v in got.items() if v not in ("page", "stop")} == {}


def table_score(**table):
    spec = build(cm.panel_set("r5", {"gene-table-a": {"id": "gene-table-a", "columns": [], "filteredGenes": [UP[0]], **table}}), dataset=DS)
    return spec["nodes"].get("gene-table-a#score")


@pytest.mark.parametrize("options", ["junk", [], 3, None])
def test_check_a_gene_table_whose_score_options_is_no_dict_takes_nothing_from_its_top_level(options):
    assert table_score(method="sum", input="counts", offered=["sum"], layers=["counts"], scoreOptions=options) is None


def test_check_a_gene_table_with_flat_keys_and_score_options_reads_score_options():
    node = table_score(method="sum", input="counts", offered=["sum"], layers=["counts"], scoreOptions={"method": "mean", "input": "X"})
    assert [(s["rule"], s["input"]) for s in node["steps"]] == [("score.mean@1", "X")] and "offered" not in (node.get("settings") or {})


# --- minor 2: numbers no double holds read as the page reads them (JSON.parse: +-Infinity -> the default) ---------------------------------

@needs_run
def test_check_huge_integers_take_the_default_as_the_page_does(tmp_path, store_path):
    big = 10 ** 400
    forms = {"h1": (dict(method="control_adjusted", seed=big), []), "h2": (dict(method="control_adjusted", seed=-big), []),
             "h3": (dict(method="control_adjusted", bins=big, controls=big), []), "h4": (dict(method="control_adjusted", bins=-big, controls=-big), []),
             "h5": (dict(method="zscore_mean", clip=big), []), "h6": (dict(method="zscore_mean", clip=-big), []),
             "h7": (dict(method="fraction_of_genes", detect_above=big), []), "h8": (dict(method="fraction_of_genes", detect_above=-big), [])}
    page = {"h1": dict(method="control_adjusted"), "h2": dict(method="control_adjusted"), "h3": dict(method="control_adjusted"),
            "h4": dict(method="control_adjusted"), "h5": dict(method="zscore_mean"), "h6": dict(method="zscore_mean"),
            "h7": dict(method="fraction_of_genes"), "h8": dict(method="fraction_of_genes")}
    got, _, _ = verdicts(forms, page, tmp_path, store_path)
    assert got == {k: "page" for k in forms}


# --- M2: a stored subset the page or the server refuses -------------------------------------------------------------------------------

def subset_outcome(subset, tmp_path, store_path, site=None):
    """'page' (the rows the page shows: the default subset), 'stop <Name>' (no number, a named line), or what went wrong."""
    configs = {"gene-signature-a": cm.signature("gene-signature-a", UP, method="mean")}
    configs["cell-plot-a"] = {"id": "cell-plot-a", **cm.umap(color={"type": "gene-signature", "key": "gene-signature-a"})}
    spec = build(cm.panel_set("subset-r5", configs, subset=subset), dataset=DS, site=site)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    if done.returncode != 0:
        return "exit %d" % done.returncode
    got = numbers["view#subset"]
    if got is None:
        names = [line.split("(", 1)[1].rstrip(")") for line in done.stderr.splitlines() if line.startswith('not computed: "view#subset" (')]
        return ("stop " + names[0]) if names else "None without a line"
    site = site or {"subset_threshold": 200_000, "subset_size": 100_000}
    page = R.subset_rows(st.N_OBS, site["subset_size"] if st.N_OBS > site["subset_threshold"] else None, 0, None)
    if isinstance(got, list) and len(got) == len(page) and np.array_equal(np.asarray(got, dtype=np.int64), page):
        return "page"
    return "computed %d cells" % (len(got) if isinstance(got, list) else -1)


#: (n, seed) as lane 11 keeps them; the page drops every one of these subsets (2**70: the page sends it, the server refuses it)
REFUSED = {"n str": ("3000", 0), "n half": (3000.5, 0), "n true": (True, 0), "n -1": (-1, 0), "n 0": (0, 0), "n 2**70": (2 ** 70, 0),
           "n list marker": ("<list of 1000>", 0), "n object marker": ("<object of 2>", 0),
           "seed half": (100, 1.5), "seed str": (100, "7"), "seed true": (100, True), "seed 2**64": (100, 2 ** 64), "seed 2**32": (100, 2 ** 32),
           "seed 2**33": (100, 2 ** 33), "seed -1": (100, -1), "seed list marker": (100, "<list of 3>"),
           "seed half, n null": (None, 1.5), "seed str, n null": (None, "7")}


@needs_run
@pytest.mark.parametrize("key", list(REFUSED))
def test_finding_a_stored_subset_the_page_drops_prints_no_number_of_its_own(key, tmp_path, store_path):
    """Every value here makes canonicalSubset throw (or the server refuse): the page shows the default subset. The script must stop by a
    name of its own (not a builtin exception) or show exactly the page's rows."""
    n, seed = REFUSED[key]
    got = subset_outcome({"n": n, "seed": seed}, tmp_path, store_path)
    assert got == "page" or (got.startswith("stop ") and got[5:] not in BUILTIN), got


#: the same where the default subset is not every cell (a site whose threshold the fixture passes): only a stop can be right
LARGE = {"subset_threshold": 1000, "subset_size": 500, "large_plot_points": 1_000_000}


@needs_run
@pytest.mark.parametrize("key", ["n -1", "n 0", "n 2**70", "seed half, n null"])
def test_finding_a_dropped_subset_on_a_site_whose_default_is_a_sample(key, tmp_path, store_path):
    n, seed = REFUSED[key]
    got = subset_outcome({"n": n, "seed": seed}, tmp_path, store_path, site=LARGE)
    assert got == "page" or (got.startswith("stop ") and got[5:] not in BUILTIN), got


@needs_run
@pytest.mark.parametrize("subset", [{"n": None, "seed": 0, "balance": "population"}, {"n": None, "seed": 0, "part": 1}],
                         ids=["balance with null n", "part with null n"])
def test_finding_a_null_n_the_page_refuses_with_balance_or_part(subset, tmp_path, store_path):
    got = subset_outcome(subset, tmp_path, store_path)
    assert got == "page" or (got.startswith("stop ") and got[5:] not in BUILTIN), got


@needs_run
def test_check_a_valid_stored_subset_is_the_products(tmp_path, store_path):
    configs = {"gene-signature-a": cm.signature("gene-signature-a", UP, method="mean")}
    configs["cell-plot-a"] = {"id": "cell-plot-a", **cm.umap(color={"type": "gene-signature", "key": "gene-signature-a"})}
    spec = build(cm.panel_set("subset-r5", configs, subset={"n": 100, "seed": 7}), dataset=DS)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0 and numbers["view#subset"] == R.subset_rows(st.N_OBS, 100, 7, None).tolist()
