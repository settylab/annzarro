"""Review round 4 of the export, family stats (the seed stop, the stored score pair, ``scoreOptions``). Probes, not lane tests.

``test_finding_*`` and ``test_note_*`` assert what the page does; each fails on the head under review where it names a defect. ``test_check_*``
pass when the round-4 fix holds. Page side, read with node on the worktree's static/js at 32e307309 and written here as literals:
``JSON.stringify(serverRecipe(normalizeRecipe(JSON.parse(stored))))`` (utils/gene-signature.js) for the seed sent; ``legacyPair``
(utils/options-model.js) for the pair; a signature holds its options flat, a gene table under ``scoreOptions`` (signature-options.js:211).
Product side: ``annzarro.core.gene_score.parse_recipe`` behind a plain ``json.loads`` (server/routes/compute_stream.py ``read_body``).
"""
import json

import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.core import gene_score as gs
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_adapters_stats import page_spec, stopped
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review3_export_stats import UP, verdicts

DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review4_stats_store") / "plot.zarr"))


# --- the seed (round-3 major 7) ------------------------------------------------------------------------------------------------------------

#: what JSON.stringify sends for the stored seed (node), and whether parse_recipe takes it
SENT = {"9223372036854775807": ("9223372036854776000", False), "18446744073709551616": ("18446744073709552000", False),
        "1e300": ("1e+300", False), "9.2e18": ("9200000000000000000", True), "4611686018427387904": ("4611686018427388000", True),
        "9007199254740993": ("9007199254740992", True)}


def test_check_the_server_takes_or_refuses_what_the_page_sends():
    for stored, (sent, taken) in SENT.items():
        raw = {"genes": ["a"], "down": [], "input": "X", "method": "mean", "seed": json.loads(sent)}
        if taken:
            assert gs.parse_recipe(raw).seed == json.loads(sent), stored
        else:
            with pytest.raises(gs.ScoreError):
                gs.parse_recipe(raw)
    # above 2**53 the page sends ANOTHER whole number (shortest decimal of the double): the control-adjusted stop at 2**53 is right
    assert json.loads(SENT["4611686018427387904"][0]) != 2 ** 62


REFUSED = [2 ** 63 - 1, 2 ** 63, 2 ** 64, 1e300, 1e19]
#: the page reads these as no seed (10**400 parses as Infinity; -1, 1.5, True, "5", None are no whole number from 0 up) or sends one < 2**63
SEEDLESS = [10 ** 400, -1, 1.5, True, "5", None, 2 ** 62, 9.2e18, 2 ** 63 - 1024, -1e300]


@needs_run
@pytest.mark.parametrize("method", ["mean", "zscore_mean", "sum", "fraction_of_genes", "fraction_of_total"])
def test_check_a_method_that_reads_no_seed_stops_where_the_server_refuses_and_scores_elsewhere(method, tmp_path, store_path):
    forms = {f"r{i}": (dict(method=method, seed=s), []) for i, s in enumerate(REFUSED)}
    forms.update({f"k{i}": (dict(method=method, seed=s), []) for i, s in enumerate(SEEDLESS)})
    page = {k: (None if k.startswith("r") else dict(method=method)) for k in forms}
    got, _, err = verdicts(forms, page, tmp_path, store_path)
    assert got == {k: ("stop" if k.startswith("r") else "page") for k in forms}
    for i in range(len(REFUSED)):
        assert f'not computed: "gene-signature-r{i}#score" (SeedRefusedByServer)' in err


@needs_run
def test_check_control_adjusted_keeps_its_line_at_two_to_the_53(tmp_path, store_path):
    forms = {"a": (dict(method="control_adjusted", seed=2 ** 53), []), "b": (dict(method="control_adjusted", seed=2 ** 53 + 1), []),
             "c": (dict(method="control_adjusted", seed=2 ** 64), []), "d": (dict(method="control_adjusted", seed=-1), []),
             "e": (dict(method="control_adjusted", seed=1.5), []), "f": (dict(method="control_adjusted", seed=None), [])}
    page = {"a": dict(method="control_adjusted", seed=2 ** 53), "b": None, "c": None,
            "d": dict(method="control_adjusted"), "e": dict(method="control_adjusted"), "f": dict(method="control_adjusted")}
    got, _, _ = verdicts(forms, page, tmp_path, store_path)
    assert got == {"a": "page", "b": "stop", "c": "stop", "d": "page", "e": "page", "f": "page"}


def test_check_an_infinite_seed_refuses_the_export():
    """JSON.parse refuses ``Infinity`` (the page cannot open the document); the export refuses it by name."""
    config = cm.signature("gene-signature-i", UP, method="mean", seed=float("inf"))
    spec = build(cm.panel_set("r4", {"gene-signature-i": config}), dataset=DS)
    with pytest.raises(export.ExportRefused):
        adapters.full_script(spec, limit=10 ** 8)


@needs_run
def test_note_a_control_adjusted_seed_the_page_reads_as_infinity_scores_with_the_default_seed(tmp_path, store_path):
    """10**400 in the stored JSON is Infinity to JSON.parse, so the page sends seed null (node): the default seed. The report says 10**400 is
    no stop; for control_adjusted it is SeedBeyondDouble (over-cautious, no number)."""
    got, _, _ = verdicts({"z": (dict(method="control_adjusted", seed=10 ** 400), [])}, {"z": dict(method="control_adjusted")}, tmp_path, store_path)
    assert got == {"z": "page"}


# --- the stored pair: non-text input (round-3 minor 11) and scoreOptions (minor 12) -----------------------------------------------------------

@needs_run
def test_check_a_stored_input_that_is_not_text_reads_as_legacy_pair(tmp_path, store_path):
    forms = {"n0": (dict(method="mean", input=None), []), "n1": (dict(method="mean", input=[]), []), "n2": (dict(method="mean", input={}), []),
             "n3": (dict(method="mean", input=""), []), "n4": (dict(method="mean", input=None, layers=["counts"]), []),
             "n5": (dict(method="mean", input={}, layers=[{}, "", "counts"]), []), "n6": (dict(method="mean", input=False, layers=[3]), []),
             "n7": (dict(method="mean"), ["input"])}
    page = {"n0": dict(method="mean"), "n1": dict(method="mean"), "n2": dict(method="mean"), "n3": dict(method="mean"),
            "n4": dict(method="mean", input="counts"), "n5": dict(method="mean", input="counts"), "n6": dict(method="mean"), "n7": dict(method="mean")}
    got, _, _ = verdicts(forms, page, tmp_path, store_path)
    assert got == {k: "page" for k in forms}


def table_score(**table):
    spec = build(cm.panel_set("r4", {"gene-table-a": {"id": "gene-table-a", "columns": [], "filteredGenes": [UP[0]], **table}}), dataset=DS)
    return spec["nodes"].get("gene-table-a#score")


def test_check_a_gene_table_reads_its_score_options_not_its_top_level():
    node = table_score(offered=["sum"], layers=["counts"], scoreOptions={"method": "mean", "input": "", "layers": ["counts"]})
    assert [s["input"] for s in node["steps"]] == ["counts"] and "offered" not in (node.get("settings") or {})
    node = table_score(scoreOptions={"method": "mean", "offered": ["sum"]})
    assert node["settings"]["offered"] == ["sum"]


@needs_run
def test_finding_a_signature_with_a_stray_score_options_key_is_scored_as_the_page_reads_it(tmp_path, store_path):
    """A signature holds its options flat; the page (normalizeRecipe -> writableOptions -> legacyPair) never reads ``scoreOptions`` on it,
    so ``method sum, offered [mean]`` scores mean. build.py _stored_pair reads ``scoreOptions`` for ANY panel, so the offered list is not
    kept and the script prints the sum score, rc 0, no stop line."""
    forms = {"o1": (dict(method="sum", offered=["mean"], scoreOptions={}), []),
             "o2": (dict(method="sum", offered=["mean"], scoreOptions={"method": "sum"}), [])}
    got, _, _ = verdicts(forms, {"o1": dict(method="mean"), "o2": dict(method="mean")}, tmp_path, store_path)
    assert {k: v for k, v in got.items() if v not in ("page", "stop")} == {}


@needs_run
def test_note_a_signature_with_a_stray_score_options_key_keeps_its_older_layer(tmp_path, store_path):
    """Same root: ``input "", layers [counts]`` with a ``scoreOptions`` dict leaves the step's layer "", a KeyError stop where the page scores counts."""
    forms = {"l1": (dict(method="mean", input="", layers=["counts"], scoreOptions={}), [])}
    got, _, err = verdicts(forms, {"l1": dict(method="mean", input="counts")}, tmp_path, store_path)
    assert got == {"l1": "page"}, [e for e in err if "l1" in e]


# --- not fixed (a): the override the page drops stays a named stop, never a number ---------------------------------------------------------

@pytest.mark.parametrize("entry", [{"key": ["c:group_a"], "off": True}, {"name": "", "key": ["c:group_a"], "off": True},
                                   {"name": 3, "key": ["c:group_a"], "off": True}])
def test_check_an_override_the_page_drops_is_a_named_stop(entry):
    nodes = page_spec()
    nodes["g#stat"] = {**nodes["g#stat"], "look": {"groupOverrides": [entry]}}
    assert stopped("stat.mean", nodes) == "GroupsTurnedOff"
