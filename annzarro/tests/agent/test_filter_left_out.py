"""A set made from what ``get_view`` told: a table's filter that was left out is not taken away by sending the set back."""
import pytest

from annzarro.agent.check import FILTER_WITHHELD, check_panel_set
from annzarro.tests.agent.plotspec.test_redact_stored import _quiet, store  # noqa: F401
from annzarro.tests.agent.plotspec import cases as cs

CRITERION = {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_a"]}
GROUP = {"logic": "OR", "criteria": [CRITERION, CRITERION]}


@pytest.mark.parametrize("filter_, refused", [
    ({"criteria": [], "criteria_total": 3, "withheld": FILTER_WITHHELD}, True), ({"criteria": [CRITERION], "criteria_total": 3}, True), ({"criteria": [], "withheld": FILTER_WITHHELD}, True),
    ({"criteria": [CRITERION, GROUP], "criteria_total": 3, "withheld": FILTER_WITHHELD}, False), ({"criteria": []}, False)],
    ids=["as-told", "poorer", "count-removed", "written-whole", "no-mark"])
def test_a_set_that_lost_the_filter_of_a_table_is_refused(store, filter_, refused):
    document = cs.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [cs.obs("population")], "searchBuilderConfig": {"logic": "AND", **filter_}}})
    found = [f for f in check_panel_set(store, document, values=False).as_dict()["findings"] if f["code"] == "filter_left_out"]
    assert [f["level"] for f in found] == (["error"] if refused else [])
    assert all("ask the user" in f["hint"] for f in found)
