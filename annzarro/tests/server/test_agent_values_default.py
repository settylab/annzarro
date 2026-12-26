"""``agent.values`` defaults to on where sign-in is off and off where it is on and more than one person may reach it
(test_agent_values_one_person.py has the signs; here there are three accounts);
every grant's Values tick for a dataset still starts off, in both states, and the operator's own setting wins either way."""
import pytest

from annzarro.server.policy import REGISTRY, load_declarations
from annzarro.server.policy import agents as settings
from annzarro.tests.server.agent_helpers import Page, kept, make_world

NAME = "Values (exact coordinates and the numbers of plots)"


def test_the_default_is_on_without_sign_in_and_off_with_it_from_one_declaration():
    load_declarations()
    key = REGISTRY.get("agent.values")
    assert key.scope == "config" and key.restart and callable(key.default), "one declaration holds the rule, as agent.max_level does"
    assert settings.setting({"auth_enabled": False}, "agent.values") is True
    assert settings.setting({"auth_enabled": True}, "agent.values") is False
    assert settings.setting({}, "agent.values") is True, "no sign-in is stated: it is off, so Values default on"
    assert NAME in key.description


@pytest.mark.parametrize("auth", [True, False])
def test_the_operators_setting_wins_in_both_states(auth):
    load_declarations()
    for chosen in (True, False):
        assert settings.setting({"auth_enabled": auth, "agent": {"values": chosen}}, "agent.values") is chosen
    assert settings.setting({"auth_enabled": auth, "agent": {"values": None}}, "agent.values") is (not auth), "null is not set"


def test_the_shipped_configuration_leaves_the_setting_unset():
    import yaml
    from annzarro.utils import paths
    shipped = yaml.safe_load((paths.DEFAULTS_DIR / "base.yaml").read_text(encoding="utf-8"))["agent"]
    assert "values" in shipped and shipped["values"] is None, "a value here would stop the default from following sign-in"


@pytest.mark.parametrize("auth", [True, False])
def test_the_state_tells_the_page_whether_the_tick_is_offered(tmp_path, auth):
    page = Page(make_world(tmp_path, auth=auth), "alice")
    page.pair()
    assert page.get("state").get_json()["policy"]["values"] is (not auth)


@pytest.mark.parametrize("auth", [True, False])
def test_every_grants_tick_starts_off_and_is_given_only_where_it_is_offered(tmp_path, auth):
    page = Page(make_world(tmp_path, auth=auth), "alice")
    token, gid = page.pair()
    reply = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr", "b.zarr"], "see_view": False})
    assert reply.status_code == 200
    assert {d: s["values"] for d, s in reply.get_json()["scopes"].items()} == {kept(page, "a.zarr"): False, kept(page, "b.zarr"): False}
    given = page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": True})
    if auth:
        assert given.status_code == 403 and given.get_json() == {"error": "values_not_offered"}
    else:
        assert given.status_code == 200 and given.get_json()["scopes"][kept(page, "a.zarr")]["values"] is True
        assert given.get_json()["scopes"][kept(page, "b.zarr")]["values"] is False


def test_the_scope_has_one_name_wherever_a_user_or_an_agent_reads_it():
    from pathlib import Path
    from annzarro.server.agent import errors
    root = Path(__file__).resolve().parents[3]
    assert NAME in errors.sentence("values_not_offered") and NAME in errors.ERRORS["values_scope_needed"].meaning
    assert f"text: '{NAME}'" in (root / "static/js/agents/panel-agents.js").read_text(encoding="utf-8")
    assert NAME in (root / "docs/deployment/admin.md").read_text(encoding="utf-8")
    assert "Values (exact coordinates)" not in (root / "annzarro/config/base.yaml").read_text(encoding="utf-8")
