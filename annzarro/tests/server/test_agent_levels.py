"""Levels above Ask, held by one page and checked where a proposal is accepted (M3 contract sections 8.1, 8.3 to 8.5 and invariant 12).

The clock is ``grants.clock``; a second app over one state directory is a second worker. ``POST grants/<id>/level`` takes ``renew`` from a
page that only keeps what it holds: a renewal never creates a level (ruled by the integrator 2026-12-12, so that a Stop, a Pause, a
restart or another tab's take-over is not undone by the holder's next renewal)."""
import json
import os

import pytest

from annzarro.server.admin import state_dir as admin_dir
from annzarro.server.agent import activity, grants, levels, proposal_form, store
from annzarro.server.policy import REGISTRY, load_declarations
from annzarro.server.policy import agents as settings
from annzarro.tests.server.agent_helpers import Page, make_agent_app, make_world

A, B = "a" * 16, "b" * 16
OWNER_PAGE = "0123456789abcdef"


@pytest.fixture(autouse=True)
def _fresh_limits():
    from annzarro.server.agent import limits
    limits.reset()
    yield
    limits.reset()


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(grants, "clock", lambda: now[0])
    return now


@pytest.fixture(params=["login", "owner"])
def world(request, tmp_path):
    cap = {"max_level": "change"} if request.param == "login" else {}
    app = make_world(tmp_path, auth=request.param == "login", agent={"connections": True, **cap})
    return app, Page(app, "alice")


def allowed(page, name="Test agent"):
    token, gid = page.pair(name=name)
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200
    return token, gid


def set_level(page, gid, level, who=A, renew=None):
    body = {"level": level, "page": who}
    if renew is not None:
        body["renew"] = renew
    return page.post(f"grants/{gid}/level", body)


def grant_of(app, gid):
    return store.read(app.config)["grants"][gid]


def level_of(app, gid):
    return levels.of(app.config, grant_of(app, gid))


def in_state(page, gid):
    return next(g for g in page.get("state").get_json()["grants"] if g["id"] == gid)


def row(mode="replace", tiles=1, subset="absent", closed=0, gid="0" * 16):
    ids = [f"cell-plot-{i}" for i in range(tiles + closed)]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i} for i in ids[:tiles]], "panelConfigs": {i: {"id": i} for i in ids}}}
    if subset != "absent":
        view["subset"] = subset
    record, _ = proposal_form.row(pid="1" * 32, user="owner", grant=gid, agent="a", dataset="a.zarr", mode=mode, description="d", reason="r",
                                  document={"name": "p", "view": view}, findings=[], now=grants.clock())
    return record


def may(app, gid, proposal=None, page=A):
    grant = grant_of(app, gid)
    return levels.may_apply(app.config, grant, {**(proposal or row()), "dataset": grant["datasets"][0]}, page)         # a row names it as the grant does


# ---- the cap ----------------------------------------------------------------------------------------------------------------

def test_max_level_is_declared_with_ask_under_sign_in_and_change_without():
    load_declarations()
    key = REGISTRY.get("agent.max_level")
    assert key is not None and key.scope == "config" and key.restart and key.client is False and key.description and key.label
    assert settings.setting({"auth_enabled": True}, "agent.max_level") == "ask"
    assert settings.setting({"auth_enabled": False}, "agent.max_level") == "change"
    assert settings.setting({"auth_enabled": True, "agent": {"max_level": "add"}}, "agent.max_level") == "add"
    assert settings.setting({"auth_enabled": False, "agent": {"max_level": "all"}}, "agent.max_level") == "change"


def test_login_on_without_the_setting_offers_nothing_above_ask(tmp_path, clock):
    app = make_world(tmp_path, auth=True)
    page = Page(app, "alice")
    _, gid = allowed(page)
    reply = set_level(page, gid, "add")
    assert reply.status_code == 403 and reply.get_json() == {"error": "above_cap"}
    assert in_state(page, gid)["level"] == "ask" and in_state(page, gid)["max_level"] == "ask"


def test_a_level_above_the_cap_is_refused(tmp_path, clock):
    app = make_world(tmp_path, agent={"connections": True, "max_level": "add"})
    page = Page(app)
    _, gid = allowed(page)
    assert set_level(page, gid, "change").get_json() == {"error": "above_cap"}
    assert set_level(page, gid, "add").status_code == 200


def test_the_cap_is_read_when_the_accept_is_made_not_when_the_level_was_set(world, clock):
    app, page = world
    _, gid = allowed(page)
    assert set_level(page, gid, "change").status_code == 200 and may(app, gid)[0]
    app.config["agent"] = {**app.config["agent"], "max_level": "ask"}
    assert may(app, gid) == (False, "above_cap")
    assert level_of(app, gid) == {"level": "ask", "level_page": None, "max_level": "ask"}


# ---- what a level is -------------------------------------------------------------------------------------------------------

def test_a_grant_says_its_level_the_holding_page_and_the_cap_everywhere(world, clock):
    app, page = world
    token, gid = allowed(page)
    assert in_state(page, gid) | {"level": "ask", "level_page": None, "max_level": "change"} == in_state(page, gid)
    reply = set_level(page, gid, "change")
    assert reply.status_code == 200 and reply.get_json()["id"] == gid
    for got in (reply.get_json(), in_state(page, gid), level_of(app, gid)):
        assert (got["level"], got["level_page"], got["max_level"]) == ("change", A, "change")
    from annzarro.tests.server.test_agent_mcp import call
    told, failed = call(app.test_client(), token, "whoami")
    assert not failed and (told["level"], told["max_level"]) == ("change", "change")


def test_a_change_of_level_is_a_new_state(world, clock):
    app, page = world
    _, gid = allowed(page)
    tag = page.get("state").headers["ETag"]
    set_level(page, gid, "add")
    assert page.get("state", headers={"If-None-Match": tag}).status_code == 200
    tag = page.get("state").headers["ETag"]
    assert page.get("state", headers={"If-None-Match": tag}).status_code == 304
    clock[0] += levels.LEASE_S + 1              # nobody writes: the lapse alone is a change
    assert page.get("state", headers={"If-None-Match": tag}).status_code == 200


@pytest.mark.parametrize("body", [{}, {"level": "all", "page": A}, {"level": "add"}, {"level": "add", "page": "xyz"},
                                  {"level": "add", "page": A, "until": 9}, {"level": "add", "page": A, "renew": "yes"}])
def test_a_body_that_is_not_a_level_is_refused(world, clock, body):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/level", body)
    assert reply.status_code == 400 and reply.get_json() == {"error": "bad_level"}
    assert level_of(app, gid)["level"] == "ask"


def test_only_an_allowed_unpaused_grant_of_this_user_takes_a_level(world, clock):
    app, page = world
    _, pending = page.pair(name="pending")
    assert set_level(page, pending, "add").status_code == 409
    _, gid = allowed(page, "paused")
    page.post(f"grants/{gid}/pause")
    assert set_level(page, gid, "add").get_json() == {"error": "paused"}
    assert set_level(page, "f" * 16, "add").status_code == 404
    if app.config["auth_enabled"]:
        _, mine = allowed(page, "mine")
        assert set_level(Page(app, "bob"), mine, "add").status_code == 404


# ---- may_apply ----------------------------------------------------------------------------------------------------------------

def test_without_a_level_nothing_is_applied_unasked(world, clock):
    app, page = world
    _, gid = allowed(page)
    assert may(app, gid) == (False, "level_ask")


def test_the_add_level_applies_additions_and_no_replacement(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "add")
    assert may(app, gid, row("add")) == (True, None)
    assert may(app, gid, row("replace")) == (False, "mode")
    set_level(page, gid, "change")
    assert may(app, gid, row("add")) == (True, None) and may(app, gid, row("replace")) == (True, None)


def test_only_the_holding_page_applies(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    assert may(app, gid, page=B) == (False, "other_page")


@pytest.mark.parametrize("subset", [None, {"where": []}, {"where": [], "balance": None}])
def test_a_proposal_that_names_the_cells_shown_always_asks(world, clock, subset):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    assert may(app, gid, row(subset=subset)) == (False, "subset")


def test_an_add_with_a_subset_is_not_held_up_by_it(world, clock):
    """``add`` never applies a subset (contract 7 item 5): only a replacement changes the cells shown."""
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "add")
    assert may(app, gid, row("add", subset=None)) == (True, None)


def test_more_than_24_panels_asks(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    assert may(app, gid, row(tiles=24, closed=3)) == (True, None)
    assert may(app, gid, row(tiles=25)) == (False, "too_many_panels")
    assert may(app, gid, row("add", tiles=24)) == (True, None)
    assert may(app, gid, row("add", tiles=1, closed=24)) == (False, "too_many_panels")


def test_a_lease_151_seconds_old_is_ask(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    clock[0] += 149
    assert may(app, gid) == (True, None) and in_state(page, gid)["level"] == "change"
    clock[0] += 2
    assert may(app, gid) == (False, "level_ask")
    assert in_state(page, gid)["level"] == "ask" and in_state(page, gid)["level_page"] is None


def test_two_workers_agree_on_the_lease(tmp_path, clock, monkeypatch):
    from annzarro.server.agent import owner
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)          # one start, two workers: the second keeps what the first holds
    app = make_world(tmp_path)
    page = Page(app)
    _, gid = allowed(page)
    set_level(page, gid, "change")
    second = make_agent_app(tmp_path, auth=False, state_dir=app.config["state_dir"])
    assert may(second, gid) == (True, None)
    clock[0] += levels.LEASE_S + 1
    assert may(second, gid) == (False, "level_ask") and may(app, gid) == (False, "level_ask")


def test_pause_of_the_agent_or_of_all_ends_the_level(world, clock):
    app, page = world
    _, one = allowed(page, "one")
    _, two = allowed(page, "two")
    set_level(page, one, "change")
    set_level(page, two, "change")
    page.post(f"grants/{one}/pause")
    assert may(app, one)[0] is False and may(app, two) == (True, None)
    page.post(f"grants/{one}/resume")
    assert level_of(app, one)["level"] == "ask"
    page.post("pause-all", {"paused": True})
    page.post("pause-all", {"paused": False})
    assert level_of(app, two)["level"] == "ask"


def test_revoke_and_revoke_all_end_the_level(world, clock):
    app, page = world
    _, one = allowed(page, "one")
    _, two = allowed(page, "two")
    set_level(page, one, "change")
    set_level(page, two, "change")
    page.post(f"grants/{one}/revoke")
    assert may(app, one) == (False, "not_allowed") and may(app, two) == (True, None)
    page.post("revoke-all")
    assert may(app, two) == (False, "not_allowed") and held(app) == {}


def held(app):
    try:
        with open(levels.path(app.config), encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def test_lock_leaves_no_level(tmp_path, clock):
    app = make_world(tmp_path)
    page = Page(app)
    _, gid = allowed(page)
    set_level(page, gid, "change")
    assert held(app)
    assert page.delete("owner").status_code == 200
    assert held(app) == {}


def test_a_restart_leaves_no_level(world, tmp_path, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    make_agent_app(tmp_path, auth=app.config["auth_enabled"], state_dir=app.config["state_dir"], agent=app.config["agent"])
    assert held(app) == {}


def test_the_level_file_is_private_and_the_grant_store_only_ever_says_ask(world, clock):
    app, page = world
    _, gid = allowed(page)
    for level in ("add", "change", "ask"):
        set_level(page, gid, level)
        assert '"level"' not in open(store.path(app.config), encoding="utf-8").read()
    set_level(page, gid, "change")
    assert os.stat(levels.path(app.config)).st_mode & 0o777 == 0o600
    assert os.path.dirname(levels.path(app.config)).endswith("run")


# ---- the four ways a renewal must not bring a level back --------------------------------------------------------------------

def renew(page, gid, level="change", who=A):
    return set_level(page, gid, level, who, renew=True)


def test_a_renewal_keeps_a_live_lease_alive(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    for _ in range(10):
        clock[0] += 30
        assert renew(page, gid).get_json()["level"] == "change"
    assert may(app, gid) == (True, None)


def test_a_renewal_creates_no_level(world, clock):
    app, page = world
    _, gid = allowed(page)
    reply = renew(page, gid)
    assert reply.status_code == 200 and reply.get_json()["level"] == "ask" and held(app) == {}
    set_level(page, gid, "add")
    assert renew(page, gid, "change").get_json()["level"] == "add", "nor a higher one"
    clock[0] += levels.LEASE_S + 1
    assert renew(page, gid, "add").get_json()["level"] == "ask", "a lapsed lease is not picked up again"


def test_stop_from_another_tab_is_not_undone_by_the_holders_renewal(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change", A)
    assert set_level(page, gid, "ask", B).status_code == 200
    assert renew(page, gid, who=A).get_json()["level"] == "ask" and may(app, gid)[0] is False


def test_pause_then_resume_is_not_undone_by_the_holders_renewal(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    page.post(f"grants/{gid}/pause")
    page.post(f"grants/{gid}/resume")
    assert renew(page, gid).get_json()["level"] == "ask"


def test_a_restart_is_not_undone_by_the_holders_renewal(tmp_path, clock):
    app = make_world(tmp_path, auth=True, agent={"connections": True, "max_level": "change"})
    page = Page(app, "alice")
    _, gid = allowed(page)
    set_level(page, gid, "change")
    make_agent_app(tmp_path, auth=True, state_dir=app.config["state_dir"], agent=app.config["agent"])
    assert renew(page, gid).get_json()["level"] == "ask"          # the signed-in page lived through the restart


def test_another_tabs_level_is_not_taken_back_by_the_old_holders_renewal(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change", A)
    set_level(page, gid, "add", B)
    reply = renew(page, gid, "change", A).get_json()
    assert (reply["level"], reply["level_page"]) == ("add", B)


# ---- records -----------------------------------------------------------------------------------------------------------------

def records(app, action="agent.level"):
    with open(os.path.join(admin_dir(app.config), "audit.jsonl"), encoding="utf-8") as fh:
        return [r for r in map(json.loads, fh) if r["action"] == action]


def texts(page):
    return [r["text"] for r in page.get("activity").get_json()["records"]]


def test_every_change_of_level_is_one_activity_and_one_audit_record(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    renew(page, gid)
    set_level(page, gid, "change")
    assert len(records(app)) == 1, "a renewal and the same choice again change nothing"
    set_level(page, gid, "ask", B)
    set_level(page, gid, "ask", B)
    assert [r["detail"]["level"] for r in records(app)] == ["change", "ask"]
    assert all(r["target"] == gid for r in records(app))
    set_level(page, gid, "add")
    clock[0] += levels.LEASE_S + 1
    page.get("state")
    page.get("state")
    got = records(app)
    assert [r["detail"]["level"] for r in got] == ["change", "ask", "add", "ask"]
    assert got[-1]["detail"]["why"] == "lapsed"
    assert len([t for t in texts(page) if "Test agent" in t and "ask" in t.lower()]) >= 2


def test_a_level_ended_by_pause_says_so(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    page.post(f"grants/{gid}/pause")
    assert [r["detail"]["level"] for r in records(app)] == ["change", "ask"]


def test_the_tiles_that_are_never_unasked_are_the_links_own_limit():
    """One rule, two languages: the server's number is the ``MAX_PANELS`` a link's view is cut at (``app/open-view.js``)."""
    import re
    from pathlib import Path
    import annzarro
    source = (Path(annzarro.__file__).parent.parent / "static" / "js" / "app" / "open-view.js").read_text(encoding="utf-8")
    found = [int(m) for m in re.findall(r"const MAX_PANELS = (\d+)", source)]
    assert found == [levels.MAX_UNASKED_PANELS]


# ---- a pause ends a level at once, wherever it comes from (invariant 8) ------------------------------------------------------

def test_the_pause_of_a_third_drawing_cancel_ends_the_level_at_once(world, clock, monkeypatch):
    from annzarro.server.agent import renders
    from annzarro.tests.server.test_agent_renders import Env, consented
    app, page = world
    monkeypatch.setattr(renders, "clock", lambda: clock[0])
    with app.app_context():
        env = Env(app, page)
        gid = env.agent()
        set_level(page, gid, "change")
        for _ in range(renders.CANCELS_TO_PAUSE):
            reply = page.post(f"renders/{consented(env, gid)}/cancel")
        assert reply.get_json()["paused"] is True
        with open(levels.path(app.config), encoding="utf-8") as handle:
            assert gid not in json.load(handle), "gone with the pause, not at the next read"
        assert [r["detail"]["level"] for r in records(app)] == ["change", "ask"]
        assert page.post(f"grants/{gid}/resume").status_code == 200
        assert may(app, gid) == (False, "level_ask")


@pytest.mark.parametrize("which", ["grant", "all"])
def test_a_resume_does_not_bring_back_a_level_whose_pause_nothing_has_swept(world, clock, which):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    user = grant_of(app, gid)["user"]
    if which == "grant":
        store.update(app.config, lambda data: grants.set_paused(data, user, gid, True))
        assert page.post(f"grants/{gid}/resume").status_code == 200
    else:
        store.update(app.config, lambda data: data["paused"].__setitem__(user, True))
        assert page.post("pause-all", {"paused": False}).status_code == 200
    assert may(app, gid) == (False, "level_ask")
    set_level(page, gid, "change", renew=True)
    assert may(app, gid) == (False, "level_ask"), "and the holder's renewal does not remake it"


def test_a_paused_agent_with_no_level_is_refused_as_paused(world, clock):
    app, page = world
    _, gid = allowed(page)
    page.post(f"grants/{gid}/pause")
    assert may(app, gid) == (False, "paused")


def test_the_accept_route_asks_may_apply_before_it_applies_unasked(world):
    """Contract 8.3 and the 8.5 mutant "may_apply skipped on auto": on the real route, not on the function alone."""
    from annzarro.tests.server.test_agent_mcp import call
    from annzarro.tests.server.test_agent_proposals import doc
    app, page = world
    token, gid = allowed(page)
    made, is_error = call(app.test_client(), token, "propose_view",
                          {"dataset": "a.zarr", "set": doc(), "mode": "replace", "description": "d", "reason": "r"})
    assert not is_error, made
    pid = made["proposal"]
    body = {"sha256": page.get(f"proposals/{pid}").get_json()["sha256"], "page": A, "auto": True, "names_compared": True, "filters": {}, "dataset": "a.zarr"}
    reply = page.post(f"proposals/{pid}/accept", body)
    assert (reply.status_code, reply.get_json()["error"], reply.get_json()["why"]) == (403, "level", "level_ask")
    set_level(page, gid, "change")
    assert page.post(f"proposals/{pid}/accept", body).status_code == 200


# ---- a count that did not come from view.layout is not a count ----------------------------------------------------------------

def _proposal_of(document, mode):
    record, _ = proposal_form.row(pid="2" * 32, user="owner", grant="0" * 16, agent="a", dataset="a.zarr", mode=mode, description="d",
                                  reason="r", document=document, findings=[], now=grants.clock())
    return record


def _laid_out(**view):
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-a"}], "panelConfigs": {"cell-plot-a": {"id": "cell-plot-a"}}}
    return {"name": "p", "view": {"v": 1, "layout": layout, **view}}


FLAT = [{"type": "cell-plot"}] * 40


@pytest.mark.parametrize("mode", ["replace", "add"])
@pytest.mark.parametrize("document", [
    {"name": "p", "view": {"v": 1, "panels": FLAT}},                              # the flat list alone: the card counts 0 tiles
    _laid_out(panels=FLAT),                                                       # one tile counted, forty more beside it
    {**_laid_out(), "panelConfigs": {"cell-plot-b": {}}},                         # the old place for panel settings
    {**_laid_out(), "panels": FLAT},
    {"name": "p", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [], "panelConfigs": {}}}},      # counted, and nothing
    {"name": "p", "view": {"v": 1}},
])
def test_a_set_whose_panels_are_not_all_counted_from_the_layout_asks(world, clock, mode, document):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    assert may(app, gid, _proposal_of(document, mode)) == (False, "level_ask")
    assert may(app, gid, _proposal_of(_laid_out(), mode)) == (True, None), "the control: the same level, a counted set"


def test_a_row_that_does_not_say_how_it_was_counted_asks(world, clock):
    app, page = world
    _, gid = allowed(page)
    set_level(page, gid, "change")
    older = {k: v for k, v in _proposal_of(_laid_out(), "replace").items() if k != "counted"}
    assert may(app, gid, older) == (False, "level_ask")
