"""Review round 3 of the export, family stats (scores and the Cell-Gene statistics). Probes, not lane tests.

``test_finding_*`` and ``test_note_*`` assert what the page does; each fails on the head under review where it names a defect. ``test_check_*``
are independent checks that pass when the lane's fix holds. The page side: the pair ``writableOptions``/``legacyPair``
(static/js/utils/signature-options.js, options-model.js) and the seed ``serverRecipe(normalizeRecipe(...))`` (gene-signature.js) give,
read with node by the reviewer at d29c887fb and written here as literals; the product side is ``annzarro.core.gene_score`` on that recipe.
"""
import json

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.core import get_reader
from annzarro.core import gene_score as gs
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_adapters_stats import STAT_STOP_RULES, page_spec, stopped
from annzarro.tests.agent.plotspec.test_export import needs_run, run

UP = st.GENES[0:6]


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review3_stats_store") / "plot.zarr"))


def product(store_path, **recipe):
    full = {"genes": sorted(UP), "down": [], "input": "X", "method": "zscore_mean", **recipe}
    plan = gs.plan(get_reader(store_path), store_path, gs.parse_recipe(full))
    return np.asarray([p for k, p in gs.compute(plan, None) if k == "result"][-1].values, dtype=np.float64)


def run_forms(forms, tmp_path, store_path):
    configs = {}
    for key, (stored, dropped) in forms.items():
        config = cm.signature(f"gene-signature-{key}", UP, **stored)
        for name in dropped:
            config.pop(name)
        configs[f"gene-signature-{key}"] = config
    configs["cell-plot-a"] = {"id": "cell-plot-a", **cm.umap(color={"type": "gene-signature", "key": next(iter(configs))})}
    spec = build(cm.panel_set("review3", configs), dataset={"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR})
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    return numbers, done.stderr.splitlines()


def verdicts(forms, page, tmp_path, store_path):
    """Per form: 'stop' (None and a named line), or 'page' (the product's numbers on the page's pair), or what went wrong."""
    numbers, err = run_forms(forms, tmp_path, store_path)
    out = {}
    for key in forms:
        nid = f"gene-signature-{key}#score"
        value = numbers[nid]
        named = [line for line in err if line.startswith(f'not computed: "{nid}" (') and not line.endswith("(no value)")]
        if value is None:
            out[key] = "stop" if named else "None without a named line"
            continue
        if not isinstance(value, list) or any(isinstance(v, (dict, list)) for v in value):
            out[key] = "not a score: " + str(value)[:60]
            continue
        if page[key] is None:
            out[key] = "computed where the product refuses"
            continue
        mine = np.asarray([np.nan if v is None else v for v in value], dtype=np.float64)
        theirs = product(store_path, **page[key])
        out[key] = "page" if mine.shape == theirs.shape and np.allclose(mine, theirs, atol=1e-6, equal_nan=True) else f"wrong {mine[:2]} vs {theirs[:2]}"
    return out, numbers, err


# --- the method and the layer of an older link (round-2 finding 3 / stats N1, N2): forms near the fix -----------------------------------------

#: form -> (stored keys, keys removed, the pair writableOptions gives (node)); every form scores as the page or stops by name
FORMS = {
    "a1": (dict(method="mean", offered=["sum", "mean"]), [], dict(method="mean")),
    "a2": (dict(method="sum", offered=["mean"]), [], dict(method="mean")),
    "a3": (dict(method="sum", offered=["bogus", "detected"]), [], dict(method="sum")),
    "a4": (dict(method="sum", offered=[]), [], dict(method="sum")),
    "a5": (dict(method="sum", offered="mean"), [], dict(method="sum")),
    "a6": (dict(method="sum", offered=None), [], dict(method="sum")),
    "a7": (dict(offered=["sum", "zscore_mean"]), ["method"], dict(method="zscore_mean")),
    "a8": (dict(offered="sum"), ["method"], dict(method="zscore_mean")),
    "a9": (dict(method="detected", offered=["fraction_of_genes"]), [], dict(method="fraction_of_genes")),
    "b1": (dict(method="detected"), [], dict(method="zscore_mean")),
    "b2": (dict(method="nonsense"), [], dict(method="zscore_mean")),
    "b3": (dict(), ["method"], dict(method="zscore_mean")),
    "b4": (dict(method=None), [], dict(method="zscore_mean")),
    "b5": (dict(method="Mean"), [], dict(method="zscore_mean")),
    "c1": (dict(method="mean", layers=["", "counts"]), ["input"], dict(method="mean", input="counts")),
    "c2": (dict(method="mean", layers=[5, "counts"]), ["input"], dict(method="mean", input="counts")),
    "c3": (dict(method="mean", layers=[]), ["input"], dict(method="mean", input="X")),
    "c4": (dict(method="mean", layers="counts"), ["input"], dict(method="mean", input="X")),
    "c5": (dict(method="mean", input=""), [], dict(method="mean", input="X")),
    "c6": (dict(method="mean", input="", layers=["counts", "X"]), [], dict(method="mean", input="counts")),
    "c7": (dict(method="mean", input="counts", layers=["X"]), [], dict(method="mean", input="counts")),
    "c8": (dict(method="mean", input=None, layers=["counts"]), [], dict(method="mean", input="counts")),
    "c9": (dict(method="mean", input=7, layers=["counts"]), [], dict(method="mean", input="counts")),
    "d1": (dict(method="mean", input=7), [], dict(method="mean", input="X")),
}


@needs_run
def test_check_older_link_forms_near_the_fix_score_as_the_page_or_stop_by_name(tmp_path, store_path):
    forms = {k: (s, d) for k, (s, d, _) in FORMS.items()}
    got, numbers, err = verdicts(forms, {k: p for k, (_, _, p) in FORMS.items()}, tmp_path, store_path)
    assert {k: v for k, v in got.items() if v not in ("page", "stop")} == {}
    # the method stops are the named ones the report claims, and nothing downstream computes from the stopped score
    for key in ("b1", "b2", "b3", "b4", "b5", "a7", "a8", "a9"):
        assert f'not computed: "gene-signature-{key}#score" (its method names no scoring rule)' in err, key
    assert 'not computed: "gene-signature-a2#score" (OfferedNamesAnotherMethod)' in err
    assert numbers["cell-plot-a#color"] is None


# --- the seed: round 3 made SeedBeyondDouble control-adjusted only (NOTE N5) ----------------------------------------------------------------

#: the page sends the seed of EVERY method (serverRecipe); parse_recipe refuses one >= 2**63 (bad_seed), so the page shows no score
SEEDS = {
    "s1": (dict(method="zscore_mean", seed=2 ** 64), [], None),
    "s2": (dict(method="zscore_mean", seed=2 ** 63 - 1), [], None),       # the page sends the double 2**63
    "s3": (dict(method="zscore_mean", seed=1e300), [], None),
    "s4": (dict(method="mean", seed=2 ** 64), [], None),
    "s5": (dict(method="zscore_mean", seed=2 ** 60), [], dict(method="zscore_mean")),     # accepted by the server, unused
}


def test_check_the_server_refuses_the_seed_the_page_sends_for_a_method_that_reads_none():
    for sent in ("18446744073709552000", "9223372036854776000", "1e+300"):        # JSON.stringify of the page's double (node)
        with pytest.raises(gs.ScoreError):
            gs.parse_recipe({"genes": ["a"], "down": [], "input": "X", "method": "zscore_mean", "seed": json.loads(sent)})
    assert gs.parse_recipe({"genes": ["a"], "down": [], "input": "X", "method": "zscore_mean", "seed": json.loads("1152921504606847000")})


@needs_run
def test_finding_a_seed_the_server_refuses_stops_the_score_for_every_method(tmp_path, store_path):
    forms = {k: (s, d) for k, (s, d, _) in SEEDS.items()}
    got, _, _ = verdicts(forms, {k: p for k, (_, _, p) in SEEDS.items()}, tmp_path, store_path)
    assert got == {"s1": "stop", "s2": "stop", "s3": "stop", "s4": "stop", "s5": "page"}


# --- the stats stop on an 0.8.2 override (NOTE N3 fix) --------------------------------------------------------------------------------------

def with_override(entry, panel="g"):
    nodes = page_spec()
    nodes[f"{panel}#stat"] = {**nodes.get(f"{panel}#stat", {"panel": panel, "aspect": "stat", "inputs": [], "steps": []}), "look": {"groupOverrides": [entry]}}
    return nodes


@pytest.mark.parametrize("rule", STAT_STOP_RULES)
def test_check_a_named_override_off_on_the_statistics_grouping_stops(rule):
    assert stopped(rule, with_override({"name": "A", "key": ["c:group_a"], "off": True})) == "GroupsTurnedOff"


def test_check_an_override_off_on_an_unrelated_grouping_does_not_stop():
    assert stopped("stat.mean", with_override({"name": "A", "key": ["c:group_a"], "off": True}, panel="other")) is None


@pytest.mark.xfail(strict=True, reason="kept as a named stop: the script stops (GroupsTurnedOff, OffByOverride) on an entry the page drops, where it could compute; no wrong number")
@pytest.mark.parametrize("entry", [{"key": ["c:group_a"], "off": True}, {"name": "", "key": ["c:group_a"], "off": True},
                                   {"name": 3, "key": ["c:group_a"], "off": True}])
def test_note_an_override_the_page_drops_switches_nothing_off(entry):
    """normalizeGroupOverrides (static/js/utils/cell-grouping.js) skips an entry without a non-empty text name before it reads ``off``."""
    assert stopped("stat.mean", with_override(entry)) is None
