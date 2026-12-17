"""Check `method-parity`: each method family the page offers is the list the server holds, and the facts reader behaves.

``static/js/panels/page-facts.json`` (generated) names, per family, the server's list (``module:NAME``) or why it has none.
"""
import importlib
import pathlib
import re

import pytest

from annzarro.agent import facts
from annzarro.server.agent import renders, view_form

FAMILIES = sorted(facts.methods())
TILE_STATES_SOURCE = "annzarro/agent/render.py"


def _server_ids(python):
    module, _, name = python.partition(":")
    return set(getattr(importlib.import_module(module), name))


@pytest.mark.parametrize("family", FAMILIES)
def test_method_parity(family):
    entry = facts.methods()[family]
    python = entry["python"]
    if python is None:
        assert str(entry.get("why") or "").strip(), f"{family}: python is null and no why says why the server has no list"
        return
    page, server = set(entry["ids"]), _server_ids(python)
    problems = []
    if page - server:
        problems.append(f"{family}: the page offers {sorted(page - server)} that {python} lacks")
    if server - page:
        problems.append(f"{family}: {python} lists {sorted(server - page)} that the page does not offer")
    assert not problems, "; ".join(problems)


@pytest.mark.parametrize("family", FAMILIES)
def test_python_form(family):
    python = facts.methods()[family]["python"]
    assert python is None or re.fullmatch(r"[A-Za-z_][\w.]*:[A-Za-z_]\w*", python), f"{family}: {python!r} is not module:NAME"


def test_facts_reader():
    assert facts.rule("bin.equal_width@1")["version"] == 1
    assert facts.rule("bin.equal_width")["version"] == 1
    with pytest.raises(facts.FactsError):
        facts.rule("bin.equal_width@2")
    with pytest.raises(facts.FactsError):
        facts.rule("no.such_rule")
    with pytest.raises(facts.FactsError):
        facts.fact_keys("no-such-fact")
    assert "bin.equal_width@1" in facts.rule_ids()
    assert "point.auto_size.size" in facts.page_outputs()
    facts.rules().clear()
    assert facts.rules(), "rules() must return a copy"


def test_record_keys_match_the_server():
    assert facts.fact_keys("coverage") == set(view_form.COVERAGE_KEYS)
    assert facts.fact_keys("gap") == set(view_form.GAP_KEYS)
    assert facts.fact_keys("notice") == set(view_form.NOTICE_KEYS)
    assert set(facts.record()["view"]) == set(view_form.RECORD_KEYS)
    for name in ("coverage", "drawn", "subset"):
        assert facts.fact_keys(name) == renders.FACT_KEYS[name], name


@pytest.mark.xfail(strict=True, reason="appendix row G8 (lane C): render.py lists its own tile states and lacks the page's `refused` and `nodata`; remove this mark when it reads facts.states()")
def test_states_match_the_python_side():
    """The python side's only list of tile states is the tuple in ``render.findings_of`` (the states with no plot) plus ``ready``."""
    source = (pathlib.Path(__file__).resolve().parents[3] / TILE_STATES_SOURCE).read_text(encoding="utf-8")
    tuple_text = re.search(r'state not in \(([^)]*)\)', source).group(1)
    python_states = set(re.findall(r'"([a-z]+)"', tuple_text)) | {"ready"}
    assert set(facts.states()) == python_states
