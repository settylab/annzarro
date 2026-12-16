"""Tier 0 of ``check`` reads the generated schema (lane sot-check, C11 to C14, C23, C24).

Part 1 pins every tier-0 finding as it is written today (code, level, panel, path, message, hint, allowed, value) so a change of
reader cannot change a word. Part 2 holds each derived list to the schema: the schema is copied and changed, and ``check`` must
follow. A failure there means a hand list is back in ``annzarro/agent/check.py``: read the rule from the schema key it names.
"""
import copy
import inspect
import re
from pathlib import Path

import pytest

from annzarro.agent import check as ck
from annzarro.agent import describe
from annzarro.agent.check import check_document
from annzarro.agent.schema import panel_schema

HERE = Path(ck.__file__)
NODES = ("document", "view", "keys", "layout", "keys", "hierarchy", "items", "keys")


def tile(i):
    return {"type": "tile", "id": f"cell-plot-{i}"}


def doc(hierarchy, configs=None):
    configs = configs if configs is not None else {f"cell-plot-{i}": {"id": f"cell-plot-{i}"} for i in "ab"}
    return {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "controlState": {}, "panelConfigs": configs}}}


def split(panes, children=None, direction="horizontal", **extra):
    children = children if children is not None else [tile("a"), tile("b")]
    return doc([{"type": "split", "direction": direction, "children": children, "panes": panes, **extra}])


def of(document, code):
    return [f for f in check_document(document).findings if f["code"] == code]


def only(document, code):
    got = of(document, code)
    assert len(got) == 1, got
    return got[0]


def by_id(pid):
    return doc([{"type": "tile", "id": pid}], {pid: {"id": pid}})


HINT_ID = "A tile id is `<panel type>-<unique>`, for example `cell-plot-a`."
MSG_ID = "A panel id is at most 128 characters: letters a-z and A-Z, digits and `. : _ -` only."


# ------------------------------------------------------------------------------------------------ part 1: the pins

def test_pin_a_valid_id_of_128_characters_and_the_allowed_marks_raise_nothing():
    for pid in ("cell-plot-" + "a" * 118, "cell-plot-a.b:c_d"):
        assert not of(by_id(pid), "bad_panel_id")


@pytest.mark.parametrize("pid", ["cell-plot-" + "a" * 119, "cell-plot-a b", "cell-plot-a/b", "cell-plot-é"])
def test_pin_bad_panel_id(pid):
    f = only(by_id(pid), "bad_panel_id")
    assert (f["level"], f["message"], f["hint"], f["panel"]) == ("error", MSG_ID, HINT_ID, ck.clean(pid))
    assert f["path"].startswith("/view/layout/panelConfigs/")
    assert f["value"] == ck.clean(pid)


def test_pin_unknown_panel_type_not_reserved_and_reserved():
    f = only(by_id("foo-bar-a"), "unknown_panel_type")
    assert (f["level"], f["message"], f["hint"], f["panel"], f["value"]) == (
        "error", "The id's prefix is not a panel type.", HINT_ID, "foo-bar-a", "foo-bar")
    assert f["path"] == "/view/layout/panelConfigs/foo-bar-a"
    assert f["allowed"] == list(panel_schema()["panelTypes"])
    r = only(by_id("gene-count-a"), "unknown_panel_type")
    assert (r["level"], r["message"], r["hint"], r["value"]) == ("error", "This panel type is reserved and not available.", HINT_ID, "gene-count")
    assert only(by_id("group-stat-a"), "unknown_panel_type")["message"] == "This panel type is reserved and not available."


def test_pin_unknown_node_type():
    f = only(doc([{"type": "pane"}]), "unknown_node_type")
    assert (f["level"], f["message"], f["path"], f["allowed"], f["value"], f["hint"]) == (
        "error", "A layout node is a tile, a split or a selector.", "/view/layout/hierarchy/0/type", ["tile", "split", "selector"], "pane", "")
    assert not of(doc([{"type": "selector"}]), "unknown_node_type")


def test_pin_bad_direction():
    f = only(split([{"percentage": 50}, {"percentage": 50}], direction="diagonal"), "bad_direction")
    assert (f["level"], f["message"], f["path"], f["allowed"], f["value"]) == (
        "error", "A split is horizontal (side by side) or vertical (stacked).", "/view/layout/hierarchy/0/direction",
        ["horizontal", "vertical"], "diagonal")


def test_pin_split_too_small():
    f = only(split([{"percentage": 100}], children=[tile("a")]), "split_too_small")
    assert (f["level"], f["message"], f["path"], f["hint"]) == (
        "warning", "A split holds two or more children; one child is the child itself.", "/view/layout/hierarchy/0/children", "")
    assert not of(split([{"percentage": 50}, {"percentage": 50}]), "split_too_small")


def test_pin_panes_mismatch():
    f = only(split([{"percentage": 100}]), "panes_mismatch")
    assert (f["level"], f["message"], f["path"]) == ("warning", "A split needs one `panes` entry for each child.", "/view/layout/hierarchy/0/panes")


def test_pin_panes_sum_value_and_the_tolerance():
    f = only(split([{"percentage": 20}, {"percentage": 20}]), "panes_sum")
    assert (f["level"], f["message"], f["path"], f["value"]) == (
        "warning", "The `percentage` of a split's panes sums to 100; the page rescales them.", "/view/layout/hierarchy/0/panes", 40.0)
    assert not of(split([{"percentage": 50.4}, {"percentage": 50}]), "panes_sum")
    assert of(split([{"percentage": 50.6}, {"percentage": 50}]), "panes_sum")


@pytest.mark.parametrize("share", [0, -5, True, "50", None])
def test_pin_bad_pane_share(share):
    f = only(split([{"percentage": share}, {"percentage": 50}]), "bad_pane_share")
    assert (f["level"], f["message"], f["path"], f["hint"]) == (
        "error", "A pane's `percentage` is a number above 0.", "/view/layout/hierarchy/0/panes/0/percentage", "")
    assert not of(split([{"percentage": share}, {"percentage": 50}]), "panes_sum")      # a bad share leaves the sum unsaid


def test_pin_height_not_on_row():
    nested = doc([{"type": "split", "direction": "horizontal", "children": [{**tile("a"), "height": 5}, tile("b")],
                   "panes": [{"percentage": 50}, {"percentage": 50}]}])
    f = only(nested, "height_not_on_row")
    assert (f["level"], f["message"], f["path"]) == ("note", "`height` is read on top-level nodes only.", "/view/layout/hierarchy/0/children/0/height")
    assert not of(doc([{**tile("a"), "height": 5}, tile("b")]), "height_not_on_row")


def test_pin_duplicate_tile_tile_without_id_and_the_two_not_a_list_codes():
    f = only(doc([tile("a"), tile("a")]), "duplicate_tile")
    assert (f["level"], f["message"], f["panel"], f["path"]) == ("error", "A panel id appears in two tiles.", "cell-plot-a", "/view/layout/hierarchy/1/id")
    g = only(doc([{"type": "tile"}]), "tile_without_id")
    assert (g["level"], g["message"], g["path"]) == ("error", "A tile needs the id of its panel.", "/view/layout/hierarchy/0")
    h = only(doc({"type": "tile"}), "hierarchy_not_a_list")
    assert (h["level"], h["message"], h["path"]) == ("error", "The layout hierarchy must be a list of nodes.", "/view/layout/hierarchy")
    n = only(doc(["tile"]), "node_not_an_object")
    assert (n["level"], n["message"], n["path"]) == ("error", "A layout node must be an object.", "/view/layout/hierarchy/0")


# ------------------------------------------------------------------------------------------------ part 2: the schema is followed

@pytest.fixture
def changed(monkeypatch):
    """``changed(fn)``: ``check`` reads a copy of the schema that ``fn(copy)`` has changed."""
    def apply(fn):
        schema = copy.deepcopy(panel_schema())
        fn(schema)
        monkeypatch.setattr(ck, "panel_schema", lambda *a, **k: copy.deepcopy(schema))
        return schema
    return apply


def nodes(schema):
    out = schema
    for key in NODES:
        out = out[key]
    return out


def test_the_node_kinds_come_from_the_schema(changed):
    changed(lambda s: nodes(s)["type"]["values"].append("pane"))
    assert not of(doc([{"type": "pane"}]), "unknown_node_type"), "tier 0 holds its own list of node kinds: read `type.values` of the layout node"
    f = only(doc([{"type": "other"}]), "unknown_node_type")
    assert f["allowed"] == ["tile", "split", "selector", "pane"]
    assert "a pane" in f["message"]


def test_a_removed_node_kind_is_unknown(changed):
    changed(lambda s: nodes(s)["type"]["values"].remove("selector"))
    f = only(doc([{"type": "selector"}]), "unknown_node_type")
    assert f["allowed"] == ["tile", "split"]


def test_the_split_directions_come_from_the_schema(changed):
    changed(lambda s: nodes(s)["direction"]["values"].append("diagonal"))
    assert not of(split([{"percentage": 50}, {"percentage": 50}], direction="diagonal"), "bad_direction"), "read `direction.values`"
    assert only(split([{"percentage": 50}, {"percentage": 50}], direction="x"), "bad_direction")["allowed"] == ["horizontal", "vertical", "diagonal"]


def test_the_least_children_of_a_split_come_from_the_schema(changed):
    changed(lambda s: nodes(s)["children"].update(minItems=1))
    assert not of(split([{"percentage": 100}], children=[tile("a")]), "split_too_small"), "read `children.minItems`"
    changed(lambda s: nodes(s)["children"].update(minItems=3))
    assert only(split([{"percentage": 50}, {"percentage": 50}]), "split_too_small")["message"].startswith("A split holds three or more children")


def test_the_pane_share_bound_comes_from_the_schema(changed):
    changed(lambda s: nodes(s)["panes"]["items"]["keys"]["percentage"].update(min=10))
    f = only(split([{"percentage": 10}, {"percentage": 90}]), "bad_pane_share")
    assert "above 10" in f["message"], "read `percentage.min`"
    changed(lambda s: nodes(s)["panes"]["items"]["keys"]["percentage"].pop("exclusiveMin"))
    assert not of(split([{"percentage": 0}, {"percentage": 100}]), "bad_pane_share"), "read `percentage.exclusiveMin`"


def test_the_pane_sum_comes_from_the_schema(changed):
    changed(lambda s: nodes(s)["panes"].update(sumsTo=50))
    assert not of(split([{"percentage": 25}, {"percentage": 25}]), "panes_sum"), "read `panes.sumsTo`"
    f = only(split([{"percentage": 50}, {"percentage": 50}]), "panes_sum")
    assert "sums to 50" in f["message"] and f["value"] == 100.0


def test_the_panes_length_rule_follows_the_schema(changed):
    changed(lambda s: nodes(s)["panes"].pop("sameLengthAs"))
    assert not of(split([{"percentage": 100}]), "panes_mismatch"), "read `panes.sameLengthAs`"


def test_height_is_a_note_only_where_the_schema_says_top_level_only(changed):
    changed(lambda s: nodes(s)["height"].pop("topLevelOnly"))
    nested = doc([{"type": "split", "direction": "horizontal", "children": [{**tile("a"), "height": 5}, tile("b")],
                   "panes": [{"percentage": 50}, {"percentage": 50}]}])
    assert not of(nested, "height_not_on_row"), "read `height.topLevelOnly`"


def test_the_id_length_comes_from_the_schema(changed):
    changed(lambda s: nodes(s)["id"].update(maxLength=64))
    assert not of(by_id("cell-plot-" + "a" * 54), "bad_panel_id")
    f = only(by_id("cell-plot-" + "a" * 55), "bad_panel_id")
    assert "at most 64 characters" in f["message"], "read `id.maxLength`"


def test_the_id_pattern_comes_from_the_schema(changed):
    changed(lambda s: nodes(s)["id"].update(pattern="^[a-z-]+$"))
    assert only(by_id("cell-plot-A"), "bad_panel_id"), "read `id.pattern`"
    assert not of(by_id("cell-plot-a"), "bad_panel_id")


def test_the_reserved_types_come_from_the_schema(changed):
    changed(lambda s: s.update(reservedTypes=["foo-bar"]))
    assert only(by_id("foo-bar-a"), "unknown_panel_type")["message"] == "This panel type is reserved and not available."
    assert only(by_id("gene-count-a"), "unknown_panel_type")["message"] == "The id's prefix is not a panel type.", "read `reservedTypes`"


def test_the_label_cut_is_the_one_of_describe():
    assert ck.MAX_CHARS is describe.LABEL_CHARS or ck.MAX_CHARS == describe.LABEL_CHARS
    source = HERE.read_text(encoding="utf-8")
    assert not re.search(r"^MAX_CHARS\s*=\s*\d", source, re.M), "MAX_CHARS is describe.LABEL_CHARS, not a number of its own"


def test_the_prefix_function_is_the_only_one_in_check():
    source = HERE.read_text(encoding="utf-8")
    assert len(re.findall(r'\.split\("-"\)', source)) == 1, "a tile id's type is read in one function, `panel_type_of`"
    assert re.search(r'def panel_type_of[^\n]*\n(?:.*\n){0,3}.*split\("-"\)', source)
    assert ck.panel_type_of("cell-plot-a") == "cell-plot" and ck.panel_type_of("a") == ""


def test_the_tier0_literals_are_gone_from_check():
    source = HERE.read_text(encoding="utf-8")
    for literal in ('"gene-count"', '"group-stat"', '"selector"', "128"):
        body = [ln for ln in source.splitlines() if literal in ln and not ln.lstrip().startswith(("#", '"""'))]
        assert not body, f"{literal} is written in check.py again: {body[:2]}"


def test_the_id_rule_is_offered_to_the_form_reader():
    pattern, longest = ck.panel_id_rule()
    assert longest == 128 and pattern.fullmatch("cell-plot-a") and not pattern.fullmatch("cell plot")
