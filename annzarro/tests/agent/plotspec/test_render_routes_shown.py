"""A stored set drawn or proposed without Values (ruling J4b-r2 (a), J4b-r4): the request and the proposal keep the ids and titles as the agent is
told them, every route tells those, the image draws those titles, and a plot is read by an opaque handle. Controls: with Values, or for a set
the agent wrote, nothing changes. Synthetic data only."""
import json
from types import SimpleNamespace

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import (REAL, _ctx, _drawn, _named_doc, _quiet, _render, store, world)  # noqa: F401


def _stored(world, doc):
    return store_module.store_set(world.path, doc)[len("dataset:"):]


def test_the_image_draws_the_shown_title_and_the_stored_document_keeps_its_own(world):
    from annzarro.server.agent import renders
    doc, pid = _named_doc()
    rid = _render(world, world.agent(), _stored(world, doc))["id"]
    world.page.post(f"renders/{rid}/consent")
    reply, _ = world.claim(rid)
    drawn = reply.get_json()["document"]["view"]["layout"]["panelConfigs"][pid]["title"]
    assert REAL not in drawn and "<cell name>" in drawn, f"the page draws {drawn!r}"
    assert REAL in json.dumps(renders.document_of(world.app.config, rid)), "the stored document is the set's own (its hash)"


def test_control_the_image_of_a_set_with_values_draws_its_own_title(world):
    doc, pid = _named_doc()
    rid = _render(world, world.agent(values=True), _stored(world, doc))["id"]
    world.page.post(f"renders/{rid}/consent")
    reply, _ = world.claim(rid)
    assert reply.get_json()["document"]["view"]["layout"]["panelConfigs"][pid]["title"] == f"Around {REAL}"


def test_a_drawn_plot_is_read_by_its_handle_and_not_by_its_raw_id(world):
    from annzarro.server.agent import render_tools
    doc, pid = _named_doc()
    gid, rid = _drawn(world, _stored(world, doc), pid)
    config, grant = world.app.config, world.grant(gid)
    got = render_tools.get_render(config, world.user, grant, rid)
    item = got["results"][0]
    uri = item["images"][0]["uri"]
    assert REAL not in json.dumps(got) and item["handle"] == "p0" and uri.endswith("/p0.png"), got
    assert item["recipe"] == "none" and "cli" not in item and "python" not in item, "no recipe is read, so no line that needs one"
    mime, data = render_tools.read_resource(config, world.user, grant, uri)
    assert mime == "image/png" and data[:4] == b"\x89PNG"
    for raw in (f"annzarro-render://{rid}/{pid}.png", f"annzarro-render://{rid}/cell-plot-nothing.png"):
        with pytest.raises(render_tools.ToolRefusal) as refused:
            render_tools.read_resource(config, world.user, grant, raw)
        assert refused.value.code == "not_found", "a raw id finds nothing, right or wrong"


def test_control_with_values_the_raw_ids_stand_in_the_uris(world):
    from annzarro.server.agent import render_tools
    doc, pid = _named_doc()
    gid = world.agent(values=True)
    # drawn by hand: _drawn makes its own agent without Values
    from annzarro.tests.server.test_agent_renders import CLAIM, png
    rid = _render(world, gid, _stored(world, doc))["id"]
    world.page.post(f"renders/{rid}/consent")
    _, token = world.claim(rid)
    assert world.put(rid, token, pid, world.ok(png())).status_code == 200
    assert world.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token}).status_code == 200
    item = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)["results"][0]
    assert item["panel"] == pid and item["images"][0]["uri"].endswith(f"/{pid}.png") and "handle" not in item
    assert "document" in item["panel_set"]
    assert render_tools.read_resource(world.app.config, world.user, world.grant(gid), item["images"][0]["uri"])[0] == "image/png"


def test_current_title_is_the_shown_one(world):
    from annzarro.server.agent import render_tools, renders
    doc, pid = _named_doc()
    gid = world.agent()
    rid = _render(world, gid, _stored(world, doc))["id"]
    world.page.post(f"renders/{rid}/consent")
    _, token = world.claim(rid)
    renders.heartbeat(world.app.config, world.user, rid, token, phase="drawing", current={"panel": pid, "index": 1})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert got["current"] and got["current"]["title"] and REAL not in json.dumps(got), got["current"]
    assert REAL in json.dumps(renders.shown(world.app.config, renders.read(world.app.config)["requests"][rid])["current"]), "the user's page is told its own"


def test_a_guess_of_the_shown_id_selects_the_plot_and_the_agent_can_name_it(world):
    doc, pid = _named_doc()
    ref = _stored(world, doc)
    first = _render(world, world.agent(), ref)
    told = first["panels"][0]["id"]
    assert REAL not in told and told != pid
    again = _render(world, world.agent(), ref, panels=[told])
    assert [p["id"] for p in again["panels"]] == [told]


def _propose_row(store, monkeypatch, doc, values=False):
    from annzarro.server.agent import proposal_tools, proposals
    store_module.store_set(store, doc)
    ctx = _ctx(store, monkeypatch, values)
    rows = []
    monkeypatch.setattr(proposals, "create", lambda config, row, text, findings: rows.append(row))
    proposal_tools.propose_view(ctx, {"dataset": "plot.zarr", "set": "stored", "mode": "replace", "description": "Two plots.", "reason": "To compare."})
    return rows[0]


def _told(row, pid, subset=None, choice=None):
    from annzarro.server.agent import proposal_form as form
    kept = form.own_result(row, {"panels": {pid: {"state": "ready"}}, "subset": subset})
    row["results"] = {"applied": {"at": 1.0, **kept}}
    return form.public(row, "agent", now=2.0, detail=False, choice=choice, values=choice == "raw")      # no choice: as without Values


def test_get_proposal_does_not_return_a_stored_sets_panel_ids(store, monkeypatch):
    """Replaces the round 9 probe of the same name, which built the row without the set being stored: the row now comes from ``propose_view``."""
    doc, pid = _named_doc()
    told = _told(_propose_row(store, monkeypatch, doc), pid)
    assert REAL not in json.dumps(told), f"get_proposal shows a cell name: {json.dumps(told['result'])}"
    assert list(told["result"]["panels"].values()) == [{"state": "ready"}], "the page's state is still told, under the shown id"


def test_get_proposal_leaves_the_typed_subset_values_out(store, monkeypatch):
    doc, pid = _named_doc()
    asked = {"where": [{"col": "_index", "op": "in", "values": [REAL]}]}
    doc["view"]["subset"] = asked
    row = _propose_row(store, monkeypatch, doc)
    told = _told(row, pid, {"requested": asked, "applied": asked, "n": 1, "n_total": 9000})
    assert REAL not in json.dumps(told)
    assert told["result"]["subset"] == {"applied": True}, "a condition: how many cells it leaves is not told"


def test_control_with_values_the_proposal_keeps_the_raw_ids_and_the_subset(store, monkeypatch):
    doc, pid = _named_doc()
    asked = {"where": [{"col": "_index", "op": "in", "values": [REAL]}]}
    doc["view"]["subset"] = asked
    row = _propose_row(store, monkeypatch, doc, values=True)
    told = _told(row, pid, {"requested": asked, "applied": asked, "n": 1, "n_total": 9000}, choice="raw")
    assert pid in told["result"]["panels"] and told["result"]["subset"]["requested"]["where"]
