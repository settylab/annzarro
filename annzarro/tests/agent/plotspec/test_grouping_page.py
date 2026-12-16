"""The display order and the groups turned off of a grouping that a plot reads as an axis (``evaluators/_grouping_page.py``), held to the page.

``annzarro/tests/data/grouping_page_vectors.json`` is written by ``annzarro/tests/js/grouping-page-vectors.test.mjs`` from the page's own
``groupingOrder``: for each stored grouping and the product's reply, the ids of the groups in display order, those turned off, and the reply index at
each place. The port gives the same for each. What it does not model it refuses with ``needs_page``, and each such case is named here.
"""
import json
from pathlib import Path

import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.evaluators import _grouping_page as gp

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "data" / "grouping_page_vectors.json").read_text(encoding="utf-8"))


def _levels(plain):
    return [{"id": lv["id"], "n": lv["n"]} for lv in plain]


@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_the_port_gives_what_the_pages_function_gives(vector):
    made = gp.page_of(vector["recipe"], vector["reply"]["groups"], vector["reply"]["partitionings"])
    assert made == vector["expected"]


def test_the_vectors_exercise_every_rule_the_port_models():
    names = " ".join(v["name"] for v in VECTORS)
    for word in ("by size", "reversed", "empty", "except", "only", "small", "two factors", "tie"):
        assert word in names, word


def _plain(**extra):
    return {"version": 1, "partitionings": [{"source": {"type": "obs", "key": "p"}}], **extra}


_GROUPS = [{"key": ["c:a"], "n": 5}, {"key": ["c:b"], "n": 3}]
_PARTS = [{"levels": [{"id": "c:a", "n": 5}, {"id": "c:b", "n": 3}]}]


@pytest.mark.parametrize("config", [
    _plain(order={"by": "name"}),
    _plain(order={"mode": "manual", "anchors": [{"key": ["c:b"], "after": None}]}),
    _plain(order={"keys": [["c:b"], ["c:a"]]}),
    {"version": 1, "partitionings": [{"source": {"type": "obs", "key": "p"}, "order": {"by": "size"}}]},
    {"version": 1, "partitionings": [{"source": {"type": "cell-group", "key": "inner"}}]},
    _plain(groupOverrides=[{"name": "zz", "key": ["c:zz"], "label": "z"}]),
    {"version": 1, "partitionings": [{"source": {"type": "obs", "key": "p"}, "labels": {"c:zz": "z"}}]},
], ids=["by-name", "manual", "legacy-keys", "factor-rule", "nested", "entry-for-a-missing-group", "label-for-a-missing-level"])
def test_what_the_port_does_not_model_is_refused_not_guessed(config):
    with pytest.raises(ev.Refused) as caught:
        gp.page_of(config, _GROUPS, _PARTS)
    assert caught.value.reason == "needs_page"


def test_an_entry_or_label_for_a_group_the_data_has_is_no_reason_to_refuse():
    config = _plain(groupOverrides=[{"key": ["c:a"], "label": "A"}, {"name": "b", "color": "#ffffff"}])
    config["partitionings"][0]["labels"] = {"c:a": "A"}
    assert gp.page_of(config, _GROUPS, _PARTS)["order"] == ['g:["c:a"]', 'g:["c:b"]']


def test_an_unset_or_malformed_visible_turns_nothing_off():
    for visible in (None, {"mode": "weird", "keys": [["c:a"]]}, "all"):
        assert gp.page_of(_plain(visible=visible), _GROUPS, _PARTS)["off"] == []


def test_only_with_no_key_list_turns_every_group_off():
    """normalizeVisible makes {mode: only} into {mode: only, keys: []}: every group is off (this test asserted 'nothing off' before round 3)."""
    for visible in ({"mode": "only"}, {"mode": "only", "keys": "x"}):
        assert gp.page_of(_plain(visible=visible), _GROUPS, _PARTS)["off"] == ['g:["c:a"]', 'g:["c:b"]']


def test_the_collected_small_group_is_never_off():
    groups = _GROUPS + [{"key": ["@small"], "n": 1}]
    made = gp.page_of(_plain(visible={"mode": "only", "keys": []}), groups, _PARTS)
    assert made["off"] == ['g:["c:a"]', 'g:["c:b"]']
    assert made["order"][-1] == 'g:["@small"]'
