"""The export of a view whose stored subset has a null ``n`` or a null ``seed`` (the builder writes null for a value that is no whole number).

Page side (static/js/utils/subset.js): ``canonicalSubset`` takes ``n: null`` as every cell and throws on a seed that is not a whole number from 0
(only ``undefined`` is 0), which ``normalizeViewSubset`` reads as an absent subset, so the site's default subset opens. Server side:
core/subset.py ``_int(raw.get("n"), ..., allow_none=True)`` takes a null n, and refuses a null seed. A null n scores on every cell; a null seed
is the named stop ``SubsetValueDropped``.
"""
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_review3_export_stats import UP

DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("subset_null_store") / "plot.zarr"))


def numbers_of(subset, tmp_path, store_path):
    configs = {"gene-signature-a": cm.signature("gene-signature-a", UP, method="mean")}
    configs["cell-plot-a"] = {"id": "cell-plot-a", **cm.umap(color={"type": "gene-signature", "key": "gene-signature-a"})}
    spec = build(cm.panel_set("subset-null", configs, subset=subset), dataset=DS)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    return numbers, done.stderr


@needs_run
def test_a_null_n_scores_every_cell(tmp_path, store_path):
    numbers, err = numbers_of({"n": None, "seed": 3}, tmp_path, store_path)
    assert len(numbers["view#subset"]) == st.N_OBS and "SubsetValueDropped" not in err


@needs_run
@pytest.mark.parametrize("subset", [{"n": 100, "seed": None}, {"n": None, "seed": None}], ids=["null seed", "null n and null seed"])
def test_a_null_seed_is_a_named_stop_and_no_number(subset, tmp_path, store_path):
    numbers, err = numbers_of(subset, tmp_path, store_path)
    assert numbers["view#subset"] is None and 'not computed: "view#subset" (SubsetValueDropped)' in err
