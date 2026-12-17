"""The redactor (``plotspec/redact.py``): the one place a cell's name is kept out of an answer, and where its name set comes from."""
import json
import random

import pytest

from annzarro.agent.plotspec.redact import CELL_LABEL, CONTAINED_MIN, MAX_DEPTH, cell_names, redact
from annzarro.tests.agent.plotspec import cases as cm

NAME = "AAACCTGAGAAACCAT-1"


def test_a_string_that_is_a_name_is_the_label_and_one_that_holds_it_keeps_its_rest():
    out = redact({"a": NAME, "b": f"x {NAME} y", "c": "other"}, [NAME])
    assert out == {"a": CELL_LABEL, "b": f"x {CELL_LABEL} y", "c": "other"}


def test_a_key_is_redacted_and_the_string_that_refers_to_it_reads_the_same():
    out = redact({"nodes": {f"p#column:{NAME}": 1}, "order": [f"p#column:{NAME}"]}, [NAME])
    (key,) = out["nodes"]
    assert NAME not in json.dumps(out) and out["order"] == [key]


def test_two_keys_that_come_to_the_same_text_stay_two_deterministically():
    tree = {"a-" + NAME: 1, "a-" + NAME.replace("A", "C", 1): 2}
    names = [NAME, NAME.replace("A", "C", 1)]
    first = redact(tree, names)
    assert len(first) == 2 and first == redact(tree, names) and list(first.values()) == [1, 2]


def test_a_key_that_meets_an_unchanged_key_is_told_apart():
    out = redact({CELL_LABEL: 1, NAME: 2}, [NAME])
    assert sorted(out.values()) == [1, 2] and out[CELL_LABEL] == 1


@pytest.mark.parametrize("name", ["c7", "7", "a-b"])
def test_a_short_name_is_found_as_a_whole_word_only(name):
    out = redact([name, f"L: {name}", f"x{name}y", f"table {name}s"], [name])
    assert out[:2] == [CELL_LABEL, f"L: {CELL_LABEL}"]
    assert out[2] == f"x{name}y" and out[3] == f"table {name}s"


def test_a_long_name_is_found_inside_any_string():
    assert len(NAME) >= CONTAINED_MIN
    assert redact(f"pre{NAME}post", [NAME]) == f"pre{CELL_LABEL}post"


def test_the_longer_name_wins_over_the_one_it_contains():
    assert redact("xx NAME-LONG-1 xx", ["NAME-LONG-1", "NAME-LONG"]) == f"xx {CELL_LABEL} xx"


def test_no_names_returns_the_tree_and_nothing_is_changed_in_place():
    tree = {"a": [NAME, {"b": NAME}]}
    snapshot = json.dumps(tree)
    assert redact(tree, []) is tree
    redact(tree, [NAME])
    assert json.dumps(tree) == snapshot


@pytest.mark.parametrize("value", [None, True, 3, 2.5, "", [], {}, {"": ""}, [[], [{}]], {"n": None}])
def test_values_that_hold_no_name_come_back_equal(value):
    assert redact(value, [NAME]) == value


def test_a_name_of_the_wrong_type_or_empty_is_ignored():
    assert redact(["a", "b"], ["", None, 3, ("a",)]) == ["a", "b"]


def test_a_regex_special_name_is_taken_literally():
    assert redact(["a.c", "abc", "(x+)"], ["a.c", "(x+)"]) == [CELL_LABEL, "abc", CELL_LABEL]


def test_a_very_deep_tree_does_not_raise():
    tree = leaf = []
    for _ in range(MAX_DEPTH * 3):
        nxt = [NAME]
        leaf.append(nxt)
        leaf = nxt
    out = redact(tree, [NAME])
    assert NAME not in json.dumps(out)


def test_a_random_tree_never_keeps_a_planted_name_and_is_stable():
    rng = random.Random(20261216)
    names = [f"CELL{rng.randrange(10**9):09d}" for _ in range(20)]

    def make(depth):
        kind = rng.randrange(6)
        if depth > 5 or kind == 0:
            return rng.choice([None, True, 1, 1.5, "plain", rng.choice(names), "x" + rng.choice(names) + "y"])
        if kind <= 2:
            return [make(depth + 1) for _ in range(rng.randrange(4))]
        return {rng.choice(["k", "q", rng.choice(names), "k" + rng.choice(names)]): make(depth + 1) for _ in range(rng.randrange(4))}

    for _ in range(300):
        tree = make(0)
        out = redact(tree, names)
        text = json.dumps(out)
        assert not any(n in text for n in names)
        assert json.dumps(redact(tree, names)) == text


# ------------------------------------------------------------------------------------------------ the name set

def _doc(configs, subset=None):
    doc = cm.panel_set("p", configs)
    if subset is not None:
        doc["view"]["subset"] = subset
    return doc


def test_the_name_set_holds_what_the_name_holding_keys_hold():
    doc = _doc({"cell-table-a": {"id": "cell-table-a", "searchText": "ZZ-search", "currentEntries": ["ZZ-1", "ZZ-2"], "focusedCell": {"a": "ZZ-3"}}})
    assert {"ZZ-search", "ZZ-1", "ZZ-2", "ZZ-3"} <= cell_names(doc)


def test_the_name_set_holds_the_column_of_a_cell_named_slot_and_not_of_a_gene_named_one():
    cell = _doc({"cell-plot-a": {"id": "cell-plot-a", "color": {"type": "obsp", "key": "L", "column": "ZZ-cell"}}})
    gene = _doc({"cell-plot-a": {"id": "cell-plot-a", "color": {"type": "layer", "key": "X", "column": "gene_01"}}})
    assert "ZZ-cell" in cell_names(cell) and "gene_01" not in cell_names(gene)


def test_the_name_set_holds_the_values_of_a_condition_on_the_cell_names_and_on_the_named_index_at_any_depth():
    where = [{"any": [{"all": [{"col": "cell_id", "op": "in", "values": ["ZZ-a"]}]}, {"col": "_index", "op": "contains", "value": "ZZ-b"}]},
             {"col": "population", "op": "in", "values": ["group_a"]}]
    names = cell_names(_doc({}, {"n": 10, "where": where}), "cell_id")
    assert {"ZZ-a", "ZZ-b"} <= names and "group_a" not in names and "population" not in names and "cell_id" not in names


@pytest.mark.parametrize("subset", [["ZZ-x"], "ZZ-x", {"where": "ZZ-x"}, {"where": [["ZZ-x"]]}, {"balance": ["ZZ-x"]}, {"part": "ZZ-x"}, {"ZZ-x": 1}])
def test_a_subset_that_is_not_what_the_server_reads_gives_its_strings(subset):
    assert "ZZ-x" in cell_names(_doc({}, subset))


def test_a_criterion_on_a_listed_column_that_is_not_the_cell_names_gives_none_and_one_on_the_index_gives_its_values():
    columns = [{"type": "obs", "key": "population"}]
    on_column = {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_a"]}
    on_index = {"condition": "=", "data": "Cell ID", "origData": "_index", "type": "string", "value": ["ZZ-i"]}
    for criterion, expected in ((on_column, False), (on_index, True)):
        doc = _doc({"cell-table-a": {"id": "cell-table-a", "columns": columns,
                                      "searchBuilderConfig": {"logic": "AND", "criteria": [criterion]}}})
        names = cell_names(doc)
        assert ("ZZ-i" in names) is expected and "group_a" not in names


@pytest.mark.parametrize("document", [None, [], "x", 3, {}, {"view": 3}, {"view": {"layout": []}}, {"view": {"layout": {"panelConfigs": {"cell-plot-a": 3}}}}])
def test_a_document_of_any_shape_gives_a_set_and_no_exception(document):
    assert isinstance(cell_names(document), set)


@pytest.mark.parametrize("col", [["_index"], {"c": 1}, 7, None])
def test_a_condition_whose_column_is_not_a_string_gives_its_values_and_no_exception(col):
    where = [{"col": col, "op": "in", "values": ["ZZ-w-1"]}, {"any": [{"col": col, "op": "=", "value": "ZZ-w-2"}]}]
    assert {"ZZ-w-1", "ZZ-w-2"} <= cell_names(_doc({}, {"where": where}))
