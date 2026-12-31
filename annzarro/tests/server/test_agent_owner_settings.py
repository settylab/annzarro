"""The owner-token lifetimes are settings (Q17): ``agent.owner_max_age_h`` (default 168) and ``agent.owner_idle_h`` (default 24), whole
hours, bounded, the idle one never above the absolute one. A value outside stops the start."""
import pytest

from annzarro.server.agent import limits, owner
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.utils.config_manager import ConfigManager

HOUR = 3600
AGE, IDLE = "agent.owner_max_age_h", "agent.owner_idle_h"


@pytest.fixture
def clock(monkeypatch):
    """One clock for the owner tokens and the limiter."""
    now = [1_700_000_000.0]
    monkeypatch.setattr(owner, "_now", lambda: now[0])
    monkeypatch.setattr(limits, "clock", lambda: now[0])
    return now


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def app_with(tmp_path, **agent):
    return make_world(tmp_path, agent={"connections": True, **agent})


def locked(reply):
    return reply.status_code == 403 and reply.get_json() == {"error": "locked"}


def test_the_defaults_are_seven_days_and_a_day(tmp_path):
    from annzarro.server.policy import REGISTRY, agents, load_declarations
    load_declarations()
    assert (REGISTRY.get(AGE).default, REGISTRY.get(IDLE).default) == (168, 24)
    assert (agents.setting({}, AGE), agents.setting({}, IDLE)) == (168, 24)
    for name in (AGE, IDLE):
        key = REGISTRY.get(name)
        assert key.scope == "config" and key.restart and key.client is False and key.label and key.description, name
    app = app_with(tmp_path)
    assert owner.idle_s(app.config) == 24 * HOUR and owner.absolute_s(app.config) == 168 * HOUR


def test_a_token_ends_at_the_configured_absolute_time_though_it_is_in_use(tmp_path, clock):
    app = app_with(tmp_path, owner_max_age_h=2, owner_idle_h=2)
    page = Page(app)
    unlocked = clock[0]
    clock[0] = unlocked + 2 * HOUR - 1
    assert page.get("state").status_code == 200
    clock[0] = unlocked + 2 * HOUR + 1
    assert locked(page.get("state"))


def test_a_token_ends_at_the_configured_idle_time(tmp_path, clock):
    app = app_with(tmp_path, owner_idle_h=1)
    used, idle = Page(app), Page(app)
    clock[0] += HOUR - 1
    assert used.get("state").status_code == 200
    clock[0] += 2
    assert used.get("state").status_code == 200 and locked(idle.get("state"))


def test_longer_lifetimes_than_the_defaults_hold_a_token_longer(tmp_path, clock):
    app = app_with(tmp_path, owner_max_age_h=400, owner_idle_h=300)
    page = Page(app)
    clock[0] += 299 * HOUR
    assert page.get("state").status_code == 200, "past the default 7 days and 24 hours"


def test_the_page_is_told_the_configured_ends(tmp_path, clock):
    from annzarro.server.agent import grants
    app = app_with(tmp_path, owner_max_age_h=50, owner_idle_h=3)
    page = Page(app)
    told = page.get("state").get_json()["owner"]
    assert told == {"expires": grants.iso(clock[0] + 50 * HOUR), "idle_s": 3 * HOUR}
    from annzarro.tests.server.test_agent_owner import unlock_key
    client = app.test_client()
    body = client.post("/api/v1/agent/owner", json={"key": unlock_key(client, app)}).get_json()
    assert (body["expires"], body["idle_s"]) == (grants.iso(clock[0] + 50 * HOUR), 3 * HOUR)


def test_the_setting_is_read_where_it_is_used(tmp_path, clock):
    app = app_with(tmp_path)
    page = Page(app)
    clock[0] += 2 * HOUR
    app.config["agent"] = {**app.config["agent"], "owner_max_age_h": 1, "owner_idle_h": 1}
    assert locked(page.get("state"))


BAD = [({"owner_max_age_h": 0}, AGE), ({"owner_max_age_h": 2161}, AGE), ({"owner_max_age_h": 1.5}, AGE), ({"owner_max_age_h": "a week"}, AGE),
       ({"owner_max_age_h": True}, AGE), ({"owner_idle_h": 0}, IDLE), ({"owner_idle_h": 721, "owner_max_age_h": 2160}, IDLE),
       ({"owner_idle_h": -1}, IDLE), ({"owner_max_age_h": 12, "owner_idle_h": 13}, IDLE), ({"owner_max_age_h": 12}, IDLE),
       ({"owner_idle_h": 200}, IDLE)]


@pytest.mark.parametrize("values,named", BAD)
def test_a_value_out_of_bounds_stops_the_start_and_names_the_key(tmp_path, values, named):
    with pytest.raises(ValueError, match="(^|; )" + named.replace(".", r"\.") + " "):
        app_with(tmp_path, **values)


@pytest.mark.parametrize("values", [{"owner_max_age_h": 1, "owner_idle_h": 1}, {"owner_max_age_h": 2160, "owner_idle_h": 720},
                                    {"owner_max_age_h": None, "owner_idle_h": None}])
def test_the_bounds_themselves_start(tmp_path, values):
    app_with(tmp_path, **values)



def _loaded(tmp_path, monkeypatch, text):
    for name in ("ANNZARRO_ELECTRON_MODE", "ANNZARRO_AGENT_CONNECTIONS", "ANNZARRO_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ConfigManager, "SYSTEM_CONFIG_PATH", str(tmp_path / "system.yaml"))
    monkeypatch.setattr(ConfigManager, "USER_CONFIG_PATH", str(tmp_path / "user.yaml"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "user.yaml").write_text(text, encoding="utf-8")
    manager = ConfigManager()
    manager.load_config(env="production")
    return manager


@pytest.mark.parametrize("values,named", BAD)
def test_the_configuration_check_of_a_start_refuses_the_same_values(tmp_path, monkeypatch, values, named):
    text = "agent:\n  connections: true\n" + "".join(f"  {k}: {str(v).lower() if isinstance(v, bool) else v}\n" for k, v in values.items())
    valid, errors = _loaded(tmp_path, monkeypatch, text).validate_config()
    assert not valid and any(e.startswith(named + " ") for e in errors), errors


def test_with_agents_off_the_values_are_not_looked_at(tmp_path, monkeypatch):
    make_world(tmp_path / "app", agent={"connections": False, "owner_max_age_h": 0})
    assert _loaded(tmp_path, monkeypatch, "agent:\n  connections: false\n  owner_max_age_h: 0\n").validate_config() == (True, [])


def test_base_yaml_states_the_defaults_and_the_environment_can_set_them(tmp_path, monkeypatch):
    manager = _loaded(tmp_path, monkeypatch, "agent:\n  connections: true\n")
    assert (manager.config["agent"]["owner_max_age_h"], manager.config["agent"]["owner_idle_h"]) == (168, 24)
    assert manager.validate_config() == (True, [])
    monkeypatch.setenv("ANNZARRO_AGENT_OWNER_MAX_AGE_H", "300")
    manager.load_config(env="production")
    assert manager.config["agent"]["owner_max_age_h"] == 300 and manager.validate_config() == (True, [])


def test_the_schema_declares_both_and_publishes_neither():
    manager = ConfigManager()
    props = manager._load_schema()["agent"]["properties"]
    assert (props["owner_max_age_h"]["default"], props["owner_max_age_h"]["minimum"], props["owner_max_age_h"]["maximum"]) == (168, 1, 2160)
    assert (props["owner_idle_h"]["default"], props["owner_idle_h"]["minimum"], props["owner_idle_h"]["maximum"]) == (24, 1, 720)
    assert manager._get_security_level(AGE) == manager._get_security_level(IDLE) == "internal"


@pytest.mark.parametrize("env,want", [({"MAX_AGE": "1", "IDLE": "1"}, (1, 1)), ({"MAX_AGE": "24", "IDLE": "24"}, (24, 24)),
                                      ({"IDLE": "1"}, (168, 1))])
def test_a_lifetime_from_the_environment_stays_a_whole_number(tmp_path, monkeypatch, env, want):
    """``1`` is one hour, not "yes" (review L1)."""
    for name, value in env.items():
        monkeypatch.setenv(f"ANNZARRO_AGENT_OWNER_{name}_H", value)
    manager = _loaded(tmp_path, monkeypatch, "agent:\n  connections: true\n")
    got = (manager.config["agent"]["owner_max_age_h"], manager.config["agent"]["owner_idle_h"])
    assert got == want and [type(v) for v in got] == [int, int]
    assert manager.validate_config() == (True, [])


@pytest.mark.parametrize("value", ["true", "no", "0", "1.5"])
def test_an_environment_value_that_is_no_whole_number_in_bounds_still_refuses(tmp_path, monkeypatch, value):
    monkeypatch.setenv("ANNZARRO_AGENT_OWNER_IDLE_H", value)
    valid, errors = _loaded(tmp_path, monkeypatch, "agent:\n  connections: true\n").validate_config()
    assert not valid and any(e.startswith(IDLE + " ") for e in errors), errors
