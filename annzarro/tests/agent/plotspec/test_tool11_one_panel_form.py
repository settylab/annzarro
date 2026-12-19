"""One form of a panel id in an answer without Values: a node id, a finding's ``panel`` and a segment of its ``path`` write it alike, so the two forms
side by side never show which characters of the id are a cell's name (M3b lane 11, round 11, minor 8)."""
import pytest

from annzarro.agent import check
from annzarro.agent.plotspec import answer


def _redact(names):
    def shown(value):
        text = str(value)
        for name in names:
            text = text.replace(name, "[name]")
        return text
    return shown


@pytest.mark.parametrize("name", ["ll-pl", "cell-plot-", "l-plot-a"])
def test_a_finding_writes_a_panel_id_as_a_node_does(name):
    shown = _redact([name])
    pid = "cell-plot-a"
    token = check._SHOWN.set(shown)
    try:
        found = check.finding("error", "some_code", "msg", panel=pid, path=check.pointer("panelConfigs", pid, "title"))
    finally:
        check._SHOWN.reset(token)
    node_form = answer._shown_id(pid, None, shown)
    assert found["panel"] == node_form, f"the finding writes {found['panel']!r}, a node {node_form!r}"
    assert found["path"] == "/panelConfigs/" + node_form + "/title", f"the path writes {found['path']!r}, a node {node_form!r}"


def test_without_a_redactor_a_finding_keeps_the_panel_id():
    found = check.finding("error", "some_code", "msg", panel="cell-plot-a", path="/panelConfigs/cell-plot-a")
    assert found["panel"] == "cell-plot-a" and found["path"] == "/panelConfigs/cell-plot-a"


@pytest.mark.parametrize("name", ["ll-pl", "ell-p", "l-plot-a"])
def test_through_as_dict_a_finding_writes_a_panel_id_as_a_node_does(name):
    """Round 12 (minor 2): the real route. ``CheckResult.as_dict`` runs the whole-answer redaction, which must not redact a finding's already shown
    ``panel`` and ``path`` a second time (it would find ``name`` inside the type word put back)."""
    shown = _redact([name])
    pid = "cell-plot-a"
    def deep(value):
        if isinstance(value, str):
            return shown(value)
        if isinstance(value, list):
            return [deep(v) for v in value]
        return {k: deep(v) for k, v in value.items()} if isinstance(value, dict) else value
    result = check.CheckResult(redaction=deep, shown=shown)
    token = check._SHOWN.set(shown)
    try:
        result.add(check.finding("error", "some_code", "msg", panel=pid, path=check.pointer("panelConfigs", pid, "title")))
    finally:
        check._SHOWN.reset(token)
    got = result.as_dict()["findings"][0]
    node_form = answer._shown_id(pid, None, shown)
    assert got["panel"] == node_form and got["path"] == "/panelConfigs/" + node_form + "/title", got
