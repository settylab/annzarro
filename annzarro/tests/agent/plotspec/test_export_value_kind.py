"""A count plot whose stored value kind the page does not know (``{"kind": "bogus"}``) is drawn by the page as counts (``normalizeValue`` drops it),
so the script gives the numbers of the same plot with no value, and never stops with a bare TypeError."""
import json

import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_review7_export_prune import DS, cc, store_path  # noqa: F401  (fixture)

S = C.source
BAR = {"x": S("population"), "split": S("rare")}


def _numbers(extra, store, folder):
    spec = build(C.panel_set("kind", {"cell-count-a": cc("cell-count-a", "bar", **BAR, **extra)}), dataset=DS)
    folder.mkdir()
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), folder, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-1500:]
    assert "TypeError" not in done.stderr, done.stderr[-800:]
    return numbers, done


@needs_run
@pytest.mark.parametrize("value", [{"kind": "bogus"}, {"kind": "Share"}, {"kind": None}, {"of": "all"}], ids=["bogus", "Share", "null", "no-kind"])
def test_finding_an_unknown_value_kind_on_a_bar_is_the_counts_of_a_plain_bar(value, store_path, tmp_path):
    """The counts are the plain bar's, and the colour node, where the builder writes one, is the unset scale (a bar of counts has no limits)
    instead of the stop ``TypeError`` (the grid carried as the colour's values was read as numbers)."""
    plain, _ = _numbers({}, store_path, tmp_path / "plain")
    got, done = _numbers({"value": value}, store_path, tmp_path / "value")
    assert got["cell-count-a#counts"] is not None, done.stderr[-800:]
    assert json.dumps(got["cell-count-a#counts"], sort_keys=True) == json.dumps(plain["cell-count-a#counts"], sort_keys=True)
    assert got.get("cell-count-a#color") in (None, {"lo": None, "hi": None, "mid": None}), got.get("cell-count-a#color")
    assert 'cell-count-a#color" (TypeError' not in done.stderr
