"""The desktop view of the policy (server/desktop_policy.py): the 71 shown keys, the choices, the words, the refusals.

The admin page of a login server is untouched (``test_admin_settings.py`` runs unedited)."""
import json
import os
from collections import Counter

import pytest

from annzarro.server import desktop_policy
from annzarro.server.policy import REGISTRY, load_declarations
from annzarro.tests.server.test_desktop_owner import BASE, HEADER, TOKEN, build, put

load_declarations()

#: The decision for every key outside ``limits``, by name. A new key in the registry that is not here (and not in
#: a hidden area) fails ``test_every_registry_key_has_a_desktop_decision``.
SHOWN_OUTSIDE_LIMITS = {
    "ui.defaults.point_size", "ui.defaults.point_opacity", "ui.defaults.auto_opacity_level",
    "ui.defaults.auto_size_scale",
    "outbound.allow_external", "panel.gene-set.external_requests", "panel.gene-set.links",
    "panel.gene-set.services", "panel.gene-set.species_search",
    "datasets.text-search.enabled", "ui.paste_focus.enabled", "ui.paste_focus.rules",
    "dataset.panel_sets.offer_default", "dataset.panel_sets.write", "dataset.refresh",
}
HIDDEN_LIMITS = {"limits.limit_request_field_size", "limits.limit_request_fields", "limits.limit_request_line",
                 "limits.max_requests", "limits.max_requests_jitter", "limits.read_user_share_percent"}
MEMORY_BUDGETS = {"limits.compute_budget_mb", "limits.group_code_cache_mb", "limits.max_request_mb",
                  "limits.subset_wait_s", "limits.max_read_mb", "limits.read_budget_mb",
                  "limits.subset_budget_mb", "limits.read_wait_s", "limits.name_search_max_regex_chars"}


HIDDEN_PANEL = next(k.name for k in REGISTRY if k.area == "panels")


@pytest.fixture
def owner(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    app.admin_dir = str(tmp_path / "state" / "annzarro_admin")
    return app


def view(app):
    response = app.test_client().get("/api/v1/admin/policy", headers={HEADER: TOKEN}, base_url=BASE)
    assert response.status_code == 200, response.data
    return response.get_json()


def by_name(app):
    return {k["name"]: k for k in view(app)["keys"]}


def effective(app, name):
    response = app.test_client().get("/api/v1/policy/effective", headers={HEADER: TOKEN}, base_url=BASE)
    assert response.status_code == 200, response.data
    return response.get_json()["values"][name]


def audit_records(app):
    return [json.loads(line) for line in open(os.path.join(app.admin_dir, "audit.jsonl"), encoding="utf-8") if line.strip()]


def test_every_registry_key_has_a_desktop_decision():
    undecided = [k.name for k in REGISTRY if desktop_policy.decision(k) is None]
    assert not undecided, f"decide each of these for the desktop (desktop_policy.py): {undecided}"


def test_the_shown_keys_are_exactly_the_decided_ones():
    shown = {k.name for k in REGISTRY if desktop_policy.decision(k) == "shown"}
    limits = {n for n in shown if n.startswith("limits.")}
    assert shown - limits == SHOWN_OUTSIDE_LIMITS
    assert Counter(k.area for k in REGISTRY if k.name in limits) == {"limits": 56}
    assert not limits & HIDDEN_LIMITS and MEMORY_BUDGETS <= limits
    assert {k.name for k in REGISTRY if k.area == "limits"} - limits == HIDDEN_LIMITS
    assert len(shown) == 71 and len(list(REGISTRY)) == 124
    assert set(desktop_policy.HIDDEN_NAMES) == HIDDEN_LIMITS | {"feature.remote_stores"}


def test_every_agent_setting_is_hidden_and_refused(owner):
    from annzarro.server.policy import agents
    names = {k.name for k in REGISTRY if k.name.startswith("agent.")}
    assert names == {agents.KEY, *agents.SETTINGS} and len(names) == 20
    assert {desktop_policy.decision(REGISTRY.get(n)) for n in names} == {"hidden"}
    response = put(owner, {"agent.connections": True})
    assert response.status_code == 400 and response.get_json()["errors"] == {"agent.connections": "not_on_desktop"}


def test_the_desktop_policy_view_holds_exactly_the_shown_keys(owner):
    names = [k["name"] for k in view(owner)["keys"]]
    assert sorted(names) == sorted(k.name for k in REGISTRY if desktop_policy.decision(k) == "shown")
    assert len(names) == 71
    assert not [n for n in names if n.startswith("panel.") and n.endswith(".enabled")]


def test_the_login_server_view_is_the_whole_registry(tmp_path):
    from annzarro.server import desktop_owner
    from annzarro.tests.server.admin_helpers import ADMIN, login, make_app
    app = make_app(tmp_path)
    assert not desktop_owner.is_owner_mode(app)
    client = login(app, ADMIN)
    body = client.get("/api/v1/admin/policy").get_json()
    assert len(body["keys"]) == len(list(REGISTRY)) == 124
    refresh = next(k for k in body["keys"] if k["name"] == "dataset.refresh")
    assert refresh["type"]["choices"] == ["all", "admins", "off"]


def test_the_memory_budgets_are_read_only_config_keys(owner):
    keys = by_name(owner)
    for name in MEMORY_BUDGETS:
        assert keys[name]["scope"] == "config" and keys[name]["area"] == "limits"
    response = put(owner, {"limits.max_read_mb": 5})
    assert response.status_code == 409 and response.get_json()["errors"] == {"limits.max_read_mb": "config_scope"}


def test_refresh_and_panel_set_writes_offer_on_and_off(owner):
    keys = by_name(owner)
    for name in ("dataset.refresh", "dataset.panel_sets.write"):
        assert keys[name]["type"]["choices"] == [{"id": "all", "label": "On"}, {"id": "off", "label": "Off"}]
        assert put(owner, {name: "off"}).status_code == 200
        assert by_name(owner)[name]["value"] == "off"
        assert put(owner, {name: "all"}).status_code == 200
        response = put(owner, {name: "admins"})
        body = response.get_json()
        assert response.status_code == 400 and body["reason"] == "not_on_desktop"
        assert body["errors"] == {name: "not_on_desktop"} and "desktop app" in body["error"]
        assert by_name(owner)[name]["value"] == "all"


def test_a_hidden_key_is_refused_not_on_desktop_and_nothing_is_written(owner):
    panel = next(k for k in REGISTRY if k.area == "panels")
    site = next(k for k in REGISTRY if k.area == "site")
    for body in ({panel.name: False}, {"feature.remote_stores": {"mode": "off", "allowlist": []}},
                 {"limits.max_requests": 100}, {"ui.defaults.point_size": 6, site.name: "x"}):
        response = put(owner, body)
        assert response.status_code == 400, (body, response.data)
        assert response.get_json()["reason"] == "not_on_desktop"
        assert set(response.get_json()["errors"].values()) == {"not_on_desktop"}
    assert not os.path.exists(os.path.join(owner.admin_dir, "overlay.json"))
    assert audit_records(owner)[-1]["outcome"].startswith("refused:not_on_desktop")


def test_an_unknown_name_keeps_the_registrys_refusal(owner):
    response = put(owner, {"no.such.key": 1})
    assert response.status_code == 400 and response.get_json()["errors"] == {"no.such.key": "unknown_key"}


def test_a_limit_can_be_raised_and_it_is_audited_as_the_owner(owner):
    key = REGISTRY.get("limits.box_values")
    default = by_name(owner)["limits.box_values"]["default"]
    raised = default * 2
    assert key.scope == "server"
    response = put(owner, {"limits.box_values": raised})
    assert response.status_code == 200, response.data
    assert by_name(owner)["limits.box_values"]["value"] == raised
    assert effective_or_view(owner, "limits.box_values") == raised
    last = audit_records(owner)[-1]
    assert last["actor"] == "owner (desktop)" and last["action"] == "policy.update"
    lowered = put(owner, {"limits.box_values": default // 2}).get_json()
    assert by_name(owner)["limits.box_values"]["value"] == default // 2, lowered


def effective_or_view(app, name):
    return by_name(app)[name]["value"]


def test_a_changed_point_size_shows_in_the_effective_policy_without_a_restart(owner):
    assert effective(owner, "ui.defaults.point_size") == 5
    assert put(owner, {"ui.defaults.point_size": 8}).status_code == 200
    assert effective(owner, "ui.defaults.point_size") == 8
    assert put(owner, {"ui.defaults.point_size": None}).status_code == 200
    assert effective(owner, "ui.defaults.point_size") == 5


def test_the_fifteen_keys_have_desktop_words_without_admin_user_or_server():
    assert len(desktop_policy.WORDS) == 15
    shown = {k.name for k in REGISTRY if desktop_policy.decision(k) == "shown" and not k.name.startswith("limits.")}
    assert set(desktop_policy.WORDS) == shown
    for name, (label, text) in desktop_policy.WORDS.items():
        for word in (label, text):
            assert word.strip()
            assert not any(bad in word.lower() for bad in ("admin", "user", "server")), (name, word)


def test_the_view_serves_the_desktop_words_and_the_limits_keep_their_text(owner):
    keys = by_name(owner)
    for name, (label, text) in desktop_policy.WORDS.items():
        assert (keys[name]["label"], keys[name]["description"]) == (label, text)
    assert keys["limits.box_values"]["description"] == REGISTRY.get("limits.box_values").description


def test_issues_about_hidden_keys_are_not_shown(owner):
    stored = os.path.join(owner.admin_dir, "overlay.json")
    os.makedirs(owner.admin_dir, exist_ok=True)
    with open(stored, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "policy": {HIDDEN_PANEL: "bogus", "ui.defaults.point_size": 7}}, f)
    body = view(owner)
    assert not [i for i in body["issues"] if i["name"] == HIDDEN_PANEL]
    assert {k["name"]: k["value"] for k in body["keys"]}["ui.defaults.point_size"] == 7
