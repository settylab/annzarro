"""The redactor (``plotspec/redact.py``): the one place a cell's name is kept out of an answer, and where its name set comes from."""
import json
import random

import pytest

from annzarro.agent.plotspec.redact import CELL_LABEL, MAX_DEPTH, SUBSTRING_MIN, redact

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
def test_a_name_under_the_substring_length_is_found_as_a_whole_string_only(name):
    assert len(name) < SUBSTRING_MIN
    assert redact([name, f"L: {name}", f"x{name}y"], [name]) == [CELL_LABEL, f"L: {name}", f"x{name}y"]


def test_a_long_name_is_found_inside_any_string():
    assert len(NAME) >= SUBSTRING_MIN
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
