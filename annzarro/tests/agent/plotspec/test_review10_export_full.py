"""Round 10 (export-full): one predicate, "the page keeps the value", for every stored factor source.

The builder records ``keeps`` on the ``factor:value`` node from the stored document (the page's ``normalizeSource``: a text type and a text key, whatever the
type); groups.py ``_value_factor_dropped`` and export.py ``_unreadable_value_factor`` read it. The page side runs under node (test_review8_export_grids.page).
"""
import numpy as np
import pytest

from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review6_export_grids import (  # noqa: F401  (fixtures)
    BX, BY, DS, grid, path, same, script)
from annzarro.tests.agent.plotspec.test_review8_export_grids import page
from annzarro.tests.agent.plotspec.test_review9_export_full import AXES, GROUPING, GROUP_SOURCE, SPLIT, count

S = C.source

SOURCES = {
    "store": {"type": "obs", "key": "t8"}, "cell-group": GROUP_SOURCE, "table": {"type": "table", "key": "cell-table-a"},
    "gene-score": {"type": "gene-score", "key": "gene-signature-a"}, "none": {"type": "none", "key": "x"},
    "empty-type": {"type": "", "key": "t8"}, "empty-key": {"type": "obs", "key": ""}, "no-key": {"type": "obs"}, "no-type": {"key": "t8"},
    "number-key": {"type": "obs", "key": 5}, "list-type": {"type": ["obs"], "key": "t8"}, "string": "t8", "null": None, "empty": {},
}


@pytest.mark.parametrize("name", sorted(SOURCES))
def test_the_builder_records_what_the_page_keeps(name):
    raw = {k: v for k, v in count("hist2d", SOURCES[name]).items() if k != "id"}
    kept = page([raw])[0]["value"] is not None
    spec = build(C.panel_set("rv10", {"cell-grouping-g": GROUPING, "cell-count-a": count("hist2d", SOURCES[name])}, None), dataset=DS)
    node = spec["nodes"].get("cell-count-a#factor:value")
    if node is not None:
        assert node.get("keeps") is kept, (name, node)
    else:
        assert not kept, name


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
@pytest.mark.parametrize("name", ["empty-key", "no-type", "empty-type"])
def test_a_factor_the_page_drops_counts_what_the_page_sends(mode, name, script, path):
    xy, wire = AXES[mode]
    numbers, done = script({"cell-count-a": count(mode, SOURCES[name])})
    same(numbers.get("cell-count-a#counts"), grid(path, wire, xy + ([SPLIT] if mode == "hist2d" else [])), done)


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
def test_a_type_none_source_is_a_stop_that_names_its_reason(mode, script, path):
    """The page keeps the value (a text type and key), then asks the product for a source of type none, which the product refuses: the script prints no counts, and says so."""
    xy, wire = AXES[mode]
    assert grid(path, wire, xy + [{"source": SOURCES["none"]}]) is None
    numbers, done = script({"cell-count-a": count(mode, SOURCES["none"])})
    assert numbers["cell-count-a#counts"] is None
    assert 'not computed: "cell-count-a#counts" (the value\'s factor source cannot be read here)' in done.stderr, done.stderr


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
def test_a_top_level_values_colour_range_names_its_reason(mode, script):
    config = count(mode, SOURCES["store"])
    config["color"] = {"min": 3}
    numbers, done = script({"cell-count-a": config})
    assert numbers["cell-count-a#color"] is None
    assert 'not computed: "cell-count-a#color" (a top_level value\'s levels and colour range are not computed here)' in done.stderr, done.stderr


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
def test_a_dropped_values_colour_range_says_the_page_draws_no_value_there(mode, script):
    """Round 11 (m3): the page drops the value (an empty source type) and colours the plain counts; the reason names that, not a top_level value it never builds."""
    config = count(mode, SOURCES["empty-type"])
    config["color"] = {"min": 3}
    numbers, done = script({"cell-count-a": config})
    assert numbers["cell-count-a#color"] is None
    assert "the page draws no top_level value here" in done.stderr, done.stderr
    assert "a top_level value's levels and colour range are not computed here" not in done.stderr, done.stderr


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
@pytest.mark.parametrize("name", ["store", "cell-group"])
def test_the_kept_factor_adds_its_axis_to_the_counts(mode, name, script, path):
    """A store factor and a grouping panel of the same column give the same grid: x, y and the factor (t8)."""
    xy, wire = AXES[mode]
    numbers, done = script({"cell-grouping-g": GROUPING, "cell-count-a": count(mode, SOURCES[name])})
    same(numbers.get("cell-count-a#counts"), grid(path, wire, xy + [S("t8")]), done)


@needs_run
def test_a_hostile_panel_name_in_the_named_stops_stays_one_ascii_line(tmp_path):
    """The stops the script names for a top_level value carry a node id: a hostile id is escaped, one line, and the id reads back."""
    from annzarro.agent.plotspec import adapters
    from annzarro.tests.agent.plotspec import store as st
    from annzarro.tests.agent.plotspec.test_export import run
    from annzarro.tests.agent.plotspec.test_export_script_safety import hostile_document
    store = st.make_store(str(tmp_path / "plot.zarr"))
    document = next(c for c in C.CASES if c["name"] == "top_level_factor")["document"]
    spec = build(hostile_document(document), dataset=DS)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    named = [line for line in done.stderr.splitlines() if "colour range are not computed here" in line]
    assert named, done.stderr[-1500:]
    for line in named:
        assert all(" " <= ch <= "~" for ch in line), line
