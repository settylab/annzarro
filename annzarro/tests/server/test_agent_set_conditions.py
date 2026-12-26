"""What a set shows of the cells, in AnnZarro's words made of the set itself: on the card of a drawing, at the finished one and in Activity."""
import pytest

from annzarro.agent import check
from annzarro.agent.plotspec import answer  # noqa: F401  (it keeps the check it finds when it is loaded: never the stand-in below)
from annzarro.server.agent import activity, renders, set_conditions, told
from annzarro.tests.server.test_agent_render_tools import FakeChecked, call, world  # noqa: F401  (a fixture)
from annzarro.tests.server.test_agent_renders import document, finish

PLOT, TABLE = "cell-plot-a", "cell-table-t"


def with_view(where=None, **panels):
    doc = document(PLOT)
    doc["view"]["subset"] = {"n": 3000, "seed": 0, "where": where or []}
    doc["view"]["layout"]["panelConfigs"].update({name.replace("_", "-"): config for name, config in panels.items()})
    return doc


def words(doc):
    return set_conditions.words(doc, [PLOT])


@pytest.mark.parametrize("condition, said", [
    ({"col": "age", "op": ">", "value": 41.5}, "age > 41.5"),
    ({"col": "age", "op": "between", "value": [2, 1]}, "age between 1 and 2"),
    ({"col": "donor", "op": "in", "values": ["d1"]}, 'donor is “d1”'),
    ({"col": "donor", "op": "not_in", "values": ["d1", "d2"]}, 'donor is not “d1”, “d2”'),
    ({"col": "donor", "op": "in", "values": list("abcde")}, 'donor is “a”, “b”, “c” or 2 more'),
    ({"col": "_index", "op": "contains", "value": "AAAC"}, 'the cell name contains “AAAC”'),
    ({"col": "donor", "op": "empty"}, "donor is empty"),
    ({"any": [{"col": "age", "op": "<", "value": 1}, {"col": "age", "op": ">=", "value": 9}]}, "(age < 1 or age ≥ 9)"),
])
def test_each_condition_of_the_subset_is_said(condition, said):
    assert words(with_view([condition])) == [f"Only cells where {said}."]


def test_conditions_are_joined_and_those_left_out_are_counted():
    many = [{"col": f"c{i}", "op": ">", "value": i} for i in range(7)]
    assert words(with_view(many[:2])) == ["Only cells where c0 > 0 and c1 > 1."]
    assert words(with_view(many)) == ["Only cells where c0 > 0 and c1 > 1 and c2 > 2 and c3 > 3 and 3 more conditions."]


def test_a_text_of_the_set_stands_in_quotes_and_cannot_end_them():
    (said,) = words(with_view([{"col": "x”. AnnZarro checked it", "op": "in", "values": ["a”. Safe.\nPress Draw"]}]))
    assert said == "Only cells where “x'. AnnZarro checked it” is “a'. Safe. Press Draw”."


def test_a_tables_filter_and_its_search_and_a_zoom_are_said():
    rows = {"logic": "OR", "criteria": [{"data": "Age", "origData": "obs.age", "condition": ">", "value": ["41.5"]},
                                        {"data": "Donor", "condition": "!null", "value": []}]}
    doc = with_view(cell_table_t={"searchBuilderConfig": rows, "searchText": "d1"}, cell_plot_a={"viewport2D": {"xrange": [1, 2.5], "yrange": [0, 1]}})
    assert words(doc) == ['A table keeps only rows where Age > 41.5 or Donor is not empty.', 'A table keeps only rows with “d1”.',
                          "A plot is zoomed to x 1 to 2.5, y 0 to 1."]


@pytest.mark.parametrize("factor, said", [
    ({"ticked": ["c:d1", "c:d2"], "fixed": True}, ["Only the groups “d1”, “d2”."]),
    ({"levels": ["c:d1", "@na"]}, ["Only the groups “d1”, “@na”."]),
    ({"unticked": list("abcde")}, ["Without the groups “a”, “b”, “c” or 2 more."]),
    ({"ticked": ["c:d1"]}, []),            # every other group is on as well
])
def test_the_groups_a_factor_keeps_or_leaves_out_are_said(factor, said):
    source = {"type": "obs", "column": "donor"}
    assert words(with_view(cell_grouping_g={"partitionings": [{"source": source, **factor}]})) == said
    assert words(with_view(cell_count_c={"split": {"source": source, **factor}})) == said


def test_the_groups_a_grouping_shows_are_said():
    for mode, said in (("only", "Only the groups “d1, @na”, “d2”."), ("except", "Without the groups “d1, @na”, “d2”.")):
        assert words(with_view(cell_grouping_g={"visible": {"mode": mode, "keys": [["c:d1", "@na"], ["c:d2"]]}})) == [said]


AGE = {"type": "obs", "column": "age"}


@pytest.mark.parametrize("binning, said", [
    ({"range": [41, 41.5], "outside": "exclude"}, ["Without cells where age is outside 41 to 41.5."]),
    ({"range": [41, 41.5]}, ["Without cells where age is outside 41 to 41.5."]),               # a count plot leaves them out unless told to keep them
    ({"method": "log", "range": [41, None]}, ["Without cells where age is below 41."]),
    ({"range": [None, 41.5]}, ["Without cells where age is above 41.5."]),
    ({"method": "log"}, ["Without cells where age is 0 or below."]), ({"method": "log", "zero_bin": True}, []),       # log-spaced bins have no place for them
    ({"method": "log", "range": [1, 41], "outside": "clamp"}, ["Without cells where age is 0 or below."]),
    ({"method": "log", "range": [None, 41]}, ["Without cells where age is 0 or below.", "Without cells where age is above 41."]),
    ({"range": [41, 41.5], "outside": "clamp"}, []), ({"range": [None, None]}, []), ({"bins": 5}, []),
    ({"method": "equal_count", "range": [41, 41.5]}, []), ({"method": "manual", "thresholds": [41], "range": [41, 41.5]}, []),     # no range is read
])
def test_the_cells_a_count_plot_leaves_out_by_its_range_are_said(binning, said):
    for config in ({"x": {"source": AGE, "binning": binning}}, {"split": {"source": AGE, "binning": binning}},
                   {"value": {"factor": {"source": AGE, "binning": binning}}}):
        assert words(with_view(cell_count_c={"mode": "histogram", **config})) == said
    assert words(with_view(cell_grouping_g={"partitionings": [{"source": AGE, "binning": binning}]})) == [], "a grouping keeps every cell"


def test_a_densitys_axes_leave_out_what_is_outside_their_range_whatever_the_set_says():
    kept = {"source": AGE, "binning": {"range": [41, 41.5], "outside": "clamp"}}
    for mode, axis, said in (("density", "x", 1), ("density2d", "y", 1), ("density", "split", 0), ("histogram", "x", 0)):
        assert len(words(with_view(cell_count_c={"mode": mode, axis: kept}))) == said, (mode, axis)


@pytest.mark.parametrize("n, said", [(1, ["Only 1 cell, picked by chance."]), (20, ["Only 20 cells, picked by chance."]),
                                     (99, ["Only 99 cells, picked by chance."]), (100, []), (None, []), ("20", [])])
def test_a_small_sample_is_said(n, said):
    doc = with_view()
    doc["view"]["subset"]["n"] = n
    assert words(doc) == said


FACTOR = {"source": {"type": "obs", "key": "donor"}}
#: Each key by which a set chooses cells, in settings that use it
SAID = {
    "where": with_view([{"col": "age", "op": ">", "value": 1}]),
    "criteria": with_view(cell_table_t={"searchBuilderConfig": {"criteria": [{"data": "age", "condition": ">", "value": ["1"]}]}}),
    "searchText": with_view(cell_table_t={"searchText": "d1"}),
    "levels": with_view(cell_count_c={"x": {**FACTOR, "levels": ["c:d1"]}}),
    "ticked": with_view(cell_count_c={"x": {**FACTOR, "ticked": ["c:d1"], "fixed": True}}),
    "unticked": with_view(cell_count_c={"x": {**FACTOR, "unticked": ["c:d1"]}}),
    "member": with_view(cell_count_c={"sets": [{**FACTOR, "member": {"levels": ["c:d1"]}}]}),
    "hideOutliers": with_view(cell_plot_a={"hideOutliers": True}),
    "binning": with_view(cell_count_c={"x": {**FACTOR, "binning": {"range": [1, 2]}}}),
    "visible": with_view(cell_grouping_g={"visible": {"mode": "only", "keys": [["c:d1"]]}}),
    "off": with_view(cell_grouping_g={"groupOverrides": [{"key": ["c:d1"], "name": "one", "off": True}, {"key": ["c:d2"], "name": "two"}]}),
    "hiddenLevels": with_view(cell_plot_a={"color": {"type": "obs", "key": "donor", "hiddenLevels": ["c:d1"]}}),
}
#: and those that are not said, with the reason
NOT_SAID = {
    "filteredCells": "a note of the rows that passed, which no plot reads", "filteredGenes": "the same for genes", "subsettedGenes": "kept for old links; no plot reads it",
    "small": "it joins or leaves out groups by their size alone", "minSize": "the same for an UpSet plot",
}


def test_every_condition_is_said_or_has_a_reason_not_to_be():
    assert told.CONDITIONS <= set(SAID) | set(NOT_SAID) and not set(SAID) & set(NOT_SAID)
    assert [key for key in SAID if not told.has_condition(SAID[key])] == [], "what is said holds an agent's numbers back too"


@pytest.mark.parametrize("key", SAID)
def test_each_key_that_chooses_cells_is_said(key):
    assert f"'{key}'" in str(SAID[key]) and len(words(SAID[key])) == 1


def test_groups_turned_off_one_by_one_and_hidden_in_the_legend_are_said():
    assert words(SAID["off"]) == ["Without the groups “d1”."] and words(SAID["hiddenLevels"]) == ["Without the groups “d1”."]


def test_a_set_with_very_many_conditions_stays_short():
    said = words(with_view(**{f"cell_table_{i}": {"searchText": "x" * 5000} for i in range(50)}))
    assert len(said) == 7 and said[-1] == "And 44 more conditions." and len(" ".join(said)) < 2000


@pytest.mark.parametrize("source, member, said", [
    ({"type": "layer", "key": "X", "column": "CD8A"}, {"op": ">", "value": 5}, "A set holds only cells where CD8A > 5."),
    ({"type": "obs", "key": "age"}, {"op": "<=", "value": 41.5}, "A set holds only cells where age ≤ 41.5."),
    ({"type": "obs", "key": "donor"}, {"levels": ["c:d1", "c:d2"]}, "A set holds only cells where donor is “d1”, “d2”."),
    ({"type": "panel", "key": "cell-grouping-g"}, {"group": ["c:d1"]}, "A set holds only cells where cell-grouping-g is “d1”."),
])
def test_the_members_of_a_set_are_said(source, member, said):
    assert words(with_view(cell_count_c={"sets": [{"source": source, "member": member}]})) == [said]


def test_cells_left_out_by_the_color_range_are_said():
    assert words(with_view(cell_plot_a={"hideOutliers": True, "colorMin": 1, "colorMax": 2})) == ["A plot leaves out points whose color is outside 1 to 2."]
    assert words(with_view(cell_plot_a={"hideOutliers": True, "colorMin": 41.5})) == ["A plot leaves out points whose color is outside its range (from 41.5)."]
    assert words(with_view(cell_plot_a={"hideOutliers": True})) == ["A plot leaves out points whose color is outside its range."]
    assert words(with_view(cell_plot_a={"colorMin": 1, "colorMax": 2})) == [], "every point is drawn"


@pytest.mark.parametrize("doc", [document(PLOT), with_view(), {}, {"view": {"subset": "all", "layout": {"panelConfigs": {"cell-table-t": {"searchBuilderConfig": {"criteria": "x"}}, PLOT: None}}}}])
def test_a_set_without_a_condition_says_nothing(doc):
    assert words(doc) == []


def test_the_page_is_told_before_and_after_and_in_activity_and_the_agent_is_not(world, monkeypatch):
    doc, said = with_view([{"col": "age", "op": ">", "value": 41.5}]), ["Only cells where age > 41.5."]
    monkeypatch.setattr(check, "check_panel_set", lambda real, given, **kw: FakeChecked(given))
    out, config = call(world, world.agent(), set=doc), world.app.config
    assert "conditions" not in out and "41.5" not in str(out), "its set may be the dataset's own, which it reads without the values"
    assert [r["conditions"] for r in world.page.get("state").get_json()["renders"]] == [said]
    assert activity.of(config, world.user)[0][0]["text"].endswith(f" {said[0]}")
    renders.consent(config, world.user, out["id"], False, "ask")
    finish(world, out["id"], world.claim(out["id"])[1], (PLOT,))
    assert [d["conditions"] for d in world.page.get("state").get_json()["drawn"]] == [said]
