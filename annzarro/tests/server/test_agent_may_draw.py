"""Whether a drawing may happen is asked where it happens (M2 contract 3h item 5, L10 to L14).

A drawing is queued at one time and claimed, uploaded and read at others. Every step asks ``renders.may_draw`` about the live grant,
dataset and scopes, so a switch turned off, a pause, a revocation or a lost dataset reaches what is already queued or drawn. Each test
fails when its check is removed.
"""
import html
import json
import re

import pytest

from annzarro.agent import schema
from annzarro.server import access, static_versions
from annzarro.server.policy import csp
from annzarro.server.agent import activity, grants, limits, renders, store
from annzarro.tests.server.agent_helpers import Page, make_world, kept
from annzarro.tests.server.test_agent_mcp import call, new_session, rpc
from annzarro.tests.server.test_agent_renders import CLAIM, SEEN, document, png, uri

OFF = "Images were turned off for this dataset."


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


class World:
    """One app, its page, a clock, and agents that speak MCP."""

    def __init__(self, tmp_path, monkeypatch, auth=False, **config):
        self.app = make_world(tmp_path, auth=auth, **config)
        self.data = tmp_path / "data"
        self.user = "bob" if auth else None
        self.page = Page(self.app, self.user)
        self.key = grants.user_key(self.user)
        self.client = self.app.test_client()
        self.now = 1_000_000.0
        monkeypatch.setattr(renders, "clock", lambda: self.now)
        monkeypatch.setattr(grants, "clock", lambda: self.now)

    def agent(self, images="on", name="A"):
        token, gid = self.page.pair(name=name)
        assert self.page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200
        self.scope(gid, images)
        return token, gid

    def scope(self, gid, images):
        assert self.page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": images}).status_code == 200

    def tool(self, token, name, **args):
        limits.reset()                    # the tool limit is not what these tests are about
        got = call(self.client, token, name, args)
        assert isinstance(got, tuple), (got.status_code, got.get_data())
        payload, _ = got
        return payload

    def render(self, token, doc=None, **args):
        self.now += 1
        return self.tool(token, "render", dataset="a.zarr", set=doc or document("cell-plot-a"), reason="To look.", **args)

    def claim(self, rid):
        reply = self.page.post(f"renders/{rid}/claim", {"kind": "same"})
        return reply.status_code, reply.get_json()

    def draw(self, rid, panel="cell-plot-a", data=None):
        status, body = self.claim(rid)
        assert status == 200, body
        headers = {CLAIM: body["claim"]}
        image = {"ok": True, "state": "ready", "images": {"png": uri(data or png())}, "seconds": 1.0, "browser": "Chrome/1"}
        assert self.page.put(f"renders/{rid}/panels/{panel}", image, headers=headers).status_code == 200
        assert self.page.post(f"renders/{rid}/done", {}, headers=headers).status_code == 200

    def read(self, token, rid, panel="cell-plot-a"):
        reply = rpc(self.client, "resources/read", {"uri": f"annzarro-render://{rid}/{panel}.png"}, token).get_json()
        if "result" in reply:
            return "served"
        error = reply["error"]          # an object from the protocol, a plain word from the door
        return error["message"] if isinstance(error, dict) else error

    def shown(self, rid):
        return next(r for r in self.page.get("state").get_json()["renders"] if r["id"] == rid)

    def drawn_ids(self):
        return [r["id"] for r in self.page.get("state").get_json()["drawn"]]

    def record(self, rid):
        return renders.read(self.app.config)["requests"][rid]


@pytest.fixture
def w(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch)
    with world.app.app_context():
        yield world


# ---- images turned off, or set to ask ------------------------------------------------------------------------------------------

def test_images_off_ends_what_is_queued_and_hands_nothing_drawn_to_the_agent(w):
    token, gid = w.agent()
    drawn = w.render(token)["id"]
    w.draw(drawn)
    assert w.read(token, drawn) == "served"
    queued = w.render(token)["id"]
    w.scope(gid, "off")
    assert w.record(queued)["status"] == "declined" and w.record(queued)["why"] == OFF, "ended by the switch itself"
    assert w.claim(queued)[0] != 200
    assert w.read(token, drawn) == "images_off"
    assert w.tool(token, "get_render", id=drawn)["error"] == "images_off"
    assert w.page.get(f"renders/{drawn}/panels/cell-plot-a/png").status_code == 200, "the user still sees what was drawn for them"


def test_every_step_asks_even_when_the_switch_was_not_seen(w, monkeypatch):
    """The scope changes in the store without the route that reconciles: claim, read and get_render still ask."""
    token, gid = w.agent()
    drawn = w.render(token)["id"]
    w.draw(drawn)
    queued = w.render(token)["id"]

    def off(data):
        data["grants"][gid]["scopes"][kept(w.app, "a.zarr")]["images"] = "off"
    store.update(w.app.config, off)
    with pytest.raises(renders.RenderError) as refused:      # not through the route, which ends what may not run before it claims
        renders.claim(w.app.config, w.key, queued, "same")
    assert refused.value.code == "images_off"
    assert w.read(token, drawn) == "images_off", "resources/read asks may_draw itself"
    assert w.tool(token, "get_render", id=drawn)["error"] == "images_off"


def test_a_claimed_drawing_stops_at_its_next_upload(w, monkeypatch):
    token, gid = w.agent()
    rid = w.render(token)["id"]
    _, body = w.claim(rid)
    monkeypatch.setitem(w.app.config, "agent", {"connections": True, "images": "off"})     # the administrator's switch: no route runs
    image = {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.0, "browser": "Chrome/1"}
    reply = w.page.put(f"renders/{rid}/panels/cell-plot-a", image, headers={CLAIM: body["claim"]})
    assert reply.status_code == 409
    assert w.record(rid)["status"] in ("declined", "cancelled") and w.record(rid)["results"] == {}


@pytest.mark.parametrize("step", ["upload", "done"])
def test_an_upload_and_the_end_ask_too_when_no_route_saw_the_switch(w, monkeypatch, step):
    """The page's routes end what may not run before they act; the store's own two functions ask as well."""
    token, gid = w.agent()
    rid = w.render(token)["id"]
    _, body = w.claim(rid)
    monkeypatch.setitem(w.app.config, "agent", {"connections": True, "images": "off"})
    image = {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.0, "browser": "Chrome/1"}
    if step == "upload":
        renders.put_panel(w.app.config, w.key, rid, body["claim"], "cell-plot-a", image, {"id": gid}, True)
    else:
        renders.done(w.app.config, w.key, rid, body["claim"])
    assert w.record(rid)["status"] in ("declined", "cancelled") and w.record(rid)["results"] == {}


def test_ask_after_on_shows_a_card_for_what_was_queued_and_gives_nothing_more_of_what_was_drawn(w):
    token, gid = w.agent()
    drawn = w.render(token)["id"]
    w.draw(drawn)
    queued = w.render(token)["id"]
    w.scope(gid, "ask")
    shown = w.shown(queued)
    assert shown["status"] == "waiting_for_user" and shown["consent_needed"] is True
    assert w.claim(queued)[1]["error"] == "needs_consent"
    assert w.read(token, drawn) == "needs_consent", "it was drawn without a press, and what let that be has ended"
    assert w.page.post(f"renders/{queued}/consent").status_code == 200
    assert w.claim(queued)[0] == 200


# ---- the queue holds only what can run -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("stop, why", [("pause", "The agent was paused."), ("revoke", "The agent was revoked."),
                                       ("pause-all", "The user paused all agents.")])
def test_a_stopped_agents_queued_drawing_ends_at_once_and_blocks_nobody(w, stop, why):
    ta, ga = w.agent(name="A")
    tb, _ = w.agent(name="B")
    ra = w.render(ta)["id"]
    rb = w.render(tb)["id"]
    if stop == "pause-all":
        assert w.page.post("pause-all", {"paused": True}).status_code == 200
        assert w.record(ra)["why"] == why and w.record(rb)["status"] == "declined"
        return
    assert w.page.post(f"grants/{ga}/{stop}").status_code == 200
    assert (w.record(ra)["status"], w.record(ra)["why"]) == ("declined", why)
    assert w.claim(rb)[0] == 200


def test_the_head_of_the_queue_is_chosen_among_what_may_be_drawn(w):
    """A pause written to the store alone: the older request has not been ended, and it still does not hold the queue."""
    ta, ga = w.agent(name="A")
    tb, _ = w.agent(name="B")
    ra = w.render(ta)["id"]
    rb = w.render(tb)["id"]
    store.update(w.app.config, lambda data: grants.set_paused(data, w.key, ga, True))
    assert w.record(ra)["status"] in ("queued", "waiting_for_user")
    renders_claim = renders.claim(w.app.config, w.key, rb, "same")
    assert renders_claim


def test_ending_an_mcp_session_frees_the_queue_at_once(w):
    code = w.page.post("pairing").get_json()["code"]
    session = new_session(w.client)
    ga = call(w.client, None, "pair", {"code": code, "name": "A"}, session=session)[0]["grant"]
    assert w.page.post(f"grants/{ga}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200
    w.scope(ga, "on")
    ra = call(w.client, None, "render", {"dataset": "a.zarr", "set": document("cell-plot-a"), "reason": "A"}, session=session)[0]["id"]
    assert w.client.delete("/mcp", headers={"Mcp-Session-Id": session}).status_code == 204
    assert (w.record(ra)["status"], w.record(ra)["why"]) == ("declined", "The agent ended its session.")
    tb, _ = w.agent(name="B")
    assert w.claim(w.render(tb)["id"])[0] == 200


def test_a_revoked_agents_card_is_gone_and_consent_to_it_is_refused(w):
    token, gid = w.agent(images="ask")
    rid = w.render(token)["id"]
    assert w.page.post(f"grants/{gid}/revoke").status_code == 200
    before = len(activity.of(w.app.config, w.key)[0])
    reply = w.page.post(f"renders/{rid}/consent")
    assert reply.status_code == 409 and reply.get_json()["error"] == "grant_ended"
    assert len(activity.of(w.app.config, w.key)[0]) == before


def test_a_drawing_nobody_started_in_time_does_not_claim_that_no_page_was_open(w):
    ta, _ = w.agent(name="A")
    unseen = w.render(ta)["id"]
    w.now += renders.WAIT_S + 1
    renders.update(w.app.config, lambda data: None)
    assert w.record(unseen)["why"] == "No AnnZarro page that could draw it was open."
    seen = w.render(ta)["id"]
    w.now += 5
    assert w.page.get(SEEN).status_code == 200
    w.now += renders.WAIT_S
    renders.update(w.app.config, lambda data: None)
    assert w.record(seen)["why"] == "The drawing did not start in time."


def test_three_cancels_pause_only_within_an_hour(w):
    token, gid = w.agent()

    def cancel():
        rid = w.render(token)["id"]
        assert w.page.post(f"renders/{rid}/cancel").status_code == 200
    cancel()
    cancel()
    w.now += renders.CANCELS_WINDOW_S + 1
    renders.update(w.app.config, lambda data: None)
    cancel()
    assert not next(g for g in w.page.get("state").get_json()["grants"] if g["id"] == gid)["paused"]
    cancel()
    cancel()
    assert next(g for g in w.page.get("state").get_json()["grants"] if g["id"] == gid)["paused"]


def test_a_dataset_the_user_can_no_longer_read_gives_nothing(tmp_path, monkeypatch):
    """No app context is held across the requests here: the access module remembers grants for one request in ``flask.g``."""
    w = World(tmp_path, monkeypatch, auth=True)
    store_path = str(w.data / "a.zarr")
    with w.app.app_context():
        access.set_restricted(w.app.config, "bob", True)
        access.add_grant(w.app.config, "bob", "store", store_path, actor="root")
    token, _ = w.agent()
    rid = w.render(token)["id"]
    w.draw(rid)
    assert rid in w.drawn_ids() and w.page.get(f"renders/{rid}").status_code == 200
    with w.app.app_context():
        access.remove_grant(w.app.config, "bob", store_path)
    assert rid not in w.drawn_ids(), "not listed under Drawn for you"
    assert w.page.get(f"renders/{rid}").status_code == 403
    assert w.read(token, rid) == "not_in_scope"
    refused = w.tool(token, "get_render", id=rid)
    assert refused["error"] == "not_in_scope" and "no longer" not in str(refused), "not told that access was taken away"
    assert w.page.get(f"renders/{rid}/panels/cell-plot-a/png").status_code == 403


def test_the_third_cancel_ends_what_the_agent_still_has_queued_at_once(w):
    token, gid = w.agent()
    for _ in range(2):
        assert w.page.post(f"renders/{w.render(token)['id']}/cancel").status_code == 200
    third = w.render(token)["id"]
    assert w.claim(third)[0] == 200                       # one running and one waiting is what an agent may have
    waiting = w.render(token)["id"]
    assert w.page.post(f"renders/{third}/cancel").status_code == 200
    # read from the store: no poll, claim or tool call has come since the Cancel
    assert (w.record(waiting)["status"], w.record(waiting)["why"]) == ("declined", "The agent was paused.")


def test_one_agents_reads_do_not_spend_another_s(w):
    ta, _ = w.agent(name="A")
    tb, _ = w.agent(name="B")
    ra = w.render(ta)["id"]
    w.draw(ra)
    rb = w.render(tb)["id"]
    w.draw(rb)
    limits.reset()
    assert [w.read(ta, ra) for _ in range(41)][-1] == "rate_limited"
    assert w.read(tb, rb) == "served"


@pytest.mark.parametrize("auth", [False, True], ids=["owner", "login"])
def test_the_stage_document_is_sent_with_the_policy_that_calls_nobody(tmp_path, monkeypatch, auth):
    w = World(tmp_path, monkeypatch, auth=auth)
    reply = w.page.client.get("/agent/stage?dataset_path=a.zarr", headers=w.page.headers)
    assert reply.status_code == 200
    sent = reply.headers["Content-Security-Policy"]
    assert sent == f"{csp.stage_policy(_import_map_hash(reply))}; frame-ancestors 'self'"
    assert "connect-src 'self';" in sent and "http" not in sent


def _import_map_hash(reply):
    found = re.search(r'<script type="importmap">(.*?)</script>', reply.get_data(as_text=True), re.S)
    return static_versions.csp_hash(found.group(1)) if found else None


@pytest.mark.parametrize("auth", [False, True], ids=["owner", "login"])
def test_the_stage_document_admits_its_import_map_and_no_other_inline_script(tmp_path, monkeypatch, auth):
    # a navigated stage frame (sign-in on, the desktop lane) gets only this header: without the map's hash the browser refuses the map
    w = World(tmp_path, monkeypatch, auth=auth)
    reply = w.page.client.get("/agent/stage?dataset_path=a.zarr", headers=w.page.headers)
    digest = _import_map_hash(reply)
    assert digest, "the stage document carries the page's import map"
    meta = re.search(r'http-equiv="Content-Security-Policy" content="([^"]*)"', reply.get_data(as_text=True)).group(1)
    for policy in (reply.headers["Content-Security-Policy"], html.unescape(meta)):
        script_src = next(d for d in policy.split(";") if d.strip().startswith("script-src")).split()
        assert script_src == ["script-src", "'self'", digest], policy
        assert "connect-src 'self';" in policy and "http" not in policy


# ---- the user's own keys -------------------------------------------------------------------------------------------------------

def test_cleaning_takes_the_user_s_keys_from_every_panel_and_nothing_from_inside_a_setting():
    agreed = {"selection": "x", "hosts": ["string-db.org"]}
    panel = {"consent": agreed, "autoUpdate": True, "colors": {"consent": "#f00", "autoUpdate": "#0f0"}, "title": "t"}
    kept = {"colors": panel["colors"], "title": "t"}
    document = {"view": {"v": 1, "layout": {"panelConfigs": {"gene-set-1": dict(panel), "cell-grouping-1": dict(panel)}}},
                "panelConfigs": {"a": {"type": "gene-set", "consent": agreed, "config": dict(panel)}}}
    cleaned = schema.drop_user_keys(document)
    assert cleaned["view"]["layout"]["panelConfigs"] == {"gene-set-1": kept, "cell-grouping-1": kept}
    assert cleaned["panelConfigs"] == {"a": {"type": "gene-set", "config": kept}}
    assert cleaned["view"]["v"] == 1 and "consent" in document["view"]["layout"]["panelConfigs"]["gene-set-1"], "the input is not changed"
    listed = schema.drop_user_keys({"panelConfigs": [dict(panel)], "view": {"layout": {"panelConfigs": [dict(panel)]}}})
    assert listed == {"panelConfigs": [kept], "view": {"layout": {"panelConfigs": [kept]}}}


def test_a_set_of_an_agent_does_not_say_what_a_data_source_is_called():
    """The page writes ``label`` and ``labelFull`` of a source; from a set they would stand in its lines, axes and legends for another column."""
    says = {"label": "CD4", "labelFull": "CD4\nlog"}
    obs, group = {"type": "obs", "key": "batch", "column": ""}, {"type": "cell-group", "key": "cell-grouping-1"}
    panels = {"cell-plot-1": {"color": {**obs, **says}, "colorMap": {"type": "#f00", "label": "#0f0"}},
              "cell-grouping-1": {"partitionings": [{"source": {**obs, **says}, "labels": {"label": "Mine"}}], "groupOverrides": [{"name": "0", "label": "B cells"}]},
              "cell-table-1": {"columns": [{**obs, **says, "name": "My column"}]},
              "cell-gene-1": {"cellAxis": {**group, **says}, "sections": [{"source": "gene-signature-1", "color": {**obs, **says}}]},
              "cell-count-1": {"sets": [{"name": "T", "source": {**group, **says}, "member": {"group": ["1"]}}], "value": {"factor": {"source": {**obs, **says}}}}}
    wanted = {"cell-plot-1": {"color": obs, "colorMap": {"type": "#f00", "label": "#0f0"}},
              "cell-grouping-1": {"partitionings": [{"source": obs, "labels": {"label": "Mine"}}], "groupOverrides": [{"name": "0", "label": "B cells"}]},
              "cell-table-1": {"columns": [{**obs, "name": "My column"}]},
              "cell-gene-1": {"cellAxis": group, "sections": [{"source": "gene-signature-1", "color": obs}]},
              "cell-count-1": {"sets": [{"name": "T", "source": group, "member": {"group": ["1"]}}], "value": {"factor": {"source": obs}}}}
    assert schema.drop_user_keys({"view": {"layout": {"panelConfigs": panels}}}) == {"view": {"layout": {"panelConfigs": wanted}}}
    from annzarro.server.agent import proposal_form
    made = proposal_form.prepare({"view": {"v": 1, "layout": {"v": 1, "hierarchy": [], "panelConfigs": panels}}}, "d")
    assert "CD4" not in str(made) and "B cells" in str(made), made


def test_an_agents_set_cannot_bring_names_the_page_keeps_of_another_dataset(w):
    """The page would say them in a notice of its own: "Names and colors of groups came along from ..."."""
    token, _ = w.agent()
    doc = document("cell-plot-a", "cell-grouping-1")
    doc["view"]["layout"]["panelConfigs"]["cell-grouping-1"].update(namesOf={"here": "a.zarr#1", "kept": {"MADE UP#2": {"groups": [{"name": "0", "label": "MADE UP"}]}}})
    made = w.render(token, doc=doc, panels=["cell-plot-a"])
    status, body = w.claim(made["id"])
    handed = json.dumps(body["document"])
    assert status == 200 and "cell-grouping-1" in handed and "namesOf" not in handed and "MADE UP" not in handed


# ---- what an agent may write, and how much it may fetch ------------------------------------------------------------------------

def test_an_agents_set_cannot_give_the_users_consent(w):
    assert {"consent", "autoUpdate"} <= set(schema.user_owned_keys())
    token, _ = w.agent()
    doc = document("cell-plot-a", "gene-set-1")
    doc["view"]["layout"]["panelConfigs"]["gene-set-1"].update(autoUpdate=True, consent={"selection": "x", "hosts": ["string-db.org"]})
    made = w.render(token, doc=doc, panels=["cell-plot-a"])
    assert "id" in made, made
    status, body = w.claim(made["id"])
    assert status == 200
    handed = body["document"]["view"]["layout"]["panelConfigs"]["gene-set-1"]
    assert "consent" not in handed and "autoUpdate" not in handed


@pytest.mark.parametrize("length, fits", [(128, True), (129, False)])
def test_a_panel_id_is_at_most_128_characters(w, length, fits):
    token, _ = w.agent()
    name = "cell-plot-" + "a" * (length - len("cell-plot-"))
    made = w.render(token, doc=document(name))
    assert ("id" in made) is fits, made
    if not fits:
        assert "bad_panel_id" in [f["code"] for f in made["findings"]]


def test_the_41st_read_in_a_minute_is_refused_and_tools_are_not_spent(w):
    token, _ = w.agent()
    rid = w.render(token)["id"]
    w.draw(rid)
    limits.reset()
    assert [w.read(token, rid) for _ in range(41)] == ["served"] * 40 + ["rate_limited"]
    payload, _ = call(w.client, token, "get_render", {"id": rid})
    assert payload.get("status") == "done", payload


def test_an_hours_hand_out_is_bounded_in_bytes(w, monkeypatch):
    token, _ = w.agent()
    rid = w.render(token)["id"]
    w.draw(rid, data=png(pad=700_000))
    monkeypatch.setitem(w.app.config, "agent", {"connections": True, "render_max_mb": 1, "render_keep_min": 1440})
    got = []
    for _ in range(40):
        got.append(w.read(token, rid))
        if got[-1] != "served":
            break
    size = len(png(pad=700_000))
    assert got[-1] == "rate_limited" and got.count("served") == renders.HANDED_FACTOR * 1024 * 1024 // size, got[-3:]
    w.now += renders.HANDED_WINDOW_S + 1
    limits.reset()
    renders.update(w.app.config, lambda data: None)
    assert w.read(token, rid) == "served"


def test_a_drawing_that_cannot_be_stored_ends_as_failed_and_frees_the_queue(w, monkeypatch):
    token, _ = w.agent()
    rid = w.render(token)["id"]
    _, body = w.claim(rid)

    def full(*args, **kw):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(renders, "_write", full)
    image = {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.0, "browser": "Chrome/1"}
    reply = w.page.put(f"renders/{rid}/panels/cell-plot-a", image, headers={CLAIM: body["claim"]})
    assert reply.status_code == 200, reply.get_data()
    assert w.record(rid)["results"]["cell-plot-a"]["state"] == "failed"
    assert w.page.post(f"renders/{rid}/done", {}, headers={CLAIM: body["claim"]}).status_code == 200
    assert w.record(rid)["status"] in renders.FINAL

