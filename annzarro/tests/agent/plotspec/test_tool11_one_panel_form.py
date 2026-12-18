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
