"""The shapes of a proposal (M3 contract section 3a) as ``proposal_form`` makes them: what the server, the page and the browser
tests' mock all go through."""
import pytest

from annzarro.server.agent import levels, proposal_form as form

DOC = {"name": "n", "view": {"v": 1, "layout": {"v": 1, "controlState": {}, "panelConfigs": {
    "cell-plot-a": {"id": "cell-plot-a", "title": "A"}, "cell-table-b": {"id": "cell-table-b", "title": "B"}},
    "hierarchy": [{"type": "tile", "id": "cell-plot-a"}]}}}
CARD = {"id", "grant", "agent", "dataset", "mode", "status", "created", "expires", "description", "reason", "sha256", "panels",
        "warnings", "render", "reviewing", "unseen_filters"}
AGENT = {"proposal", "dataset", "mode", "status", "created", "expires", "sha256", "reviewing", "decided", "applied", "why", "result",
         "next"}


def _row(**over):
    made, text = form.row(pid="0" * 32, user="owner", grant="g", agent="A", dataset="a.zarr", mode="replace", description="d",
                          reason="r", document=form.prepare(DOC, "d"), findings=[{"level": "warning"}, {"level": "note"}], now=100.0)
    return {**made, **over}, text


def test_the_three_forms_hold_the_keys_of_the_contract_and_the_agents_no_document():
    row, text = _row()
    assert set(form.public(row, "card", now=101)) == CARD
    assert set(form.public(row, "page", now=101, document=text)) == CARD | {"document", "findings", "why"}
    assert set(form.public(row, "agent", now=101)) == AGENT


def test_what_a_set_always_asks_for_is_told_whatever_the_agent_may_do_without_asking():
    row, _ = _row()
    many = levels.MAX_UNASKED_PANELS + 1
    asks = lambda **over: levels.always_asks({**row, **over})
    assert asks() is None and asks(mode="add") is None, "a level can let these through: the mode is no reason of the set's"
    assert asks(has_subset=True) == "subset" and asks(tiles=many) == "too_many_panels"
    assert asks(mode="add", panels=row["panels"] * many) == "too_many_panels" and asks(counted=False) == "level_ask"


def test_a_row_counts_warnings_tiles_and_every_panel():
    row, text = _row()
    assert row["warnings"] == 1 and row["tiles"] == 1 and row["sha256"] == form.digest(text) and row["expires_ts"] == 100.0 + 1800
    assert row["panels"] == [{"id": "cell-plot-a", "type": "cell-plot", "title": "A"}, {"id": "cell-table-b", "type": "cell-table", "title": "B"}]
    assert row["has_subset"] is False
    assert form.row(pid="1", user="o", grant="g", agent="A", dataset="a", mode="add", description="d", reason="r", findings=[], now=0,
                    document=form.prepare({"view": {"v": 1, "subset": None}}, "d"))[0]["has_subset"] is True


def test_a_document_is_text_of_sorted_keys_and_no_spaces():
    assert form.canonical({"b": "ü", "a": [1, 2]}) == '{"a":[1,2],"b":"ü"}'
    with pytest.raises(ValueError):
        form.canonical({"a": float("nan")})


def test_the_newest_result_is_told_and_without_detail_only_the_state():
    row, _ = _row(results={"preview": {"at": 1.0, "panels": {"cell-plot-a": {"state": "error", "message": "m"}}, "subset": None},
                           "accepted": {"at": 2.0, "panels": {"cell-plot-a": {"state": "ready", "message": "m2"}}, "subset": None}})
    told = form.public(row, "agent", now=3)["result"]
    assert told["phase"] == "accepted" and told["panels"] == {"cell-plot-a": {"state": "ready"}}
    assert form.public(row, "agent", now=3, detail=True)["result"]["panels"]["cell-plot-a"]["message"] == "m2"


@pytest.mark.parametrize("body", [None, [], {"sha256": "a" * 64, "page": "0" * 16}, {"sha256": "a" * 64, "page": "0" * 16, "phase": "kept"},
                                  {"sha256": "A" * 64, "page": "0" * 16, "phase": "preview"},
                                  {"sha256": "a" * 64, "page": "0" * 16, "phase": "preview", "panels": []}])
def test_a_result_body_of_another_shape_is_refused(body):
    assert form.result_body(body) is None


@pytest.mark.parametrize("elsewhere", ["view.panels", "view.panels empty", "panels", "panelConfigs"])
def test_a_set_that_names_panels_outside_its_layout_is_not_counted(elsewhere):
    """``may_apply`` asks for a set whose ``tiles`` and ``panels`` may not be all it opens."""
    made = {"view": {**DOC["view"]}}
    flat = [] if elsewhere.endswith("empty") else [{"type": "gene-set"}]
    if elsewhere.startswith("view.panels"):
        made["view"]["panels"] = flat
    else:
        made[elsewhere] = flat if elsewhere == "panels" else {"gene-set-z": {"type": "gene-set"}}
    assert form.counted_by_layout(made) is False
    assert form.row(pid="1", user="o", grant="g", agent="A", dataset="a", mode="add", description="d", reason="r", findings=[], now=0,
                    document=made)[0]["counted"] is False


@pytest.mark.parametrize("document,counted", [(DOC, True), ({"view": {"v": 1}}, False), ({"panelConfigs": {}}, False)])
def test_only_a_set_with_a_layout_of_panels_is_counted(document, counted):
    assert form.counted_by_layout(document) is counted
    assert _row()[0]["counted"] is True
