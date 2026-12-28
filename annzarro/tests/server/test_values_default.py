"""The default of ``agent.values`` follows sign-in (like ``agent.max_level``), and the Values tick names what it covers (M3b Q32, Q33)."""
from pathlib import Path

import yaml

from annzarro.server.policy import REGISTRY, load_declarations
from annzarro.server.policy import agents

ROOT = Path(__file__).resolve().parents[3]


def test_default_is_off_with_sign_in_and_on_without():
    load_declarations()
    assert agents.setting({"auth_enabled": True}, "agent.values") is False
    assert agents.setting({"auth_enabled": False}, "agent.values") is True
    assert agents.setting({}, "agent.values") is True


def test_an_explicit_setting_wins_either_way():
    for auth in (True, False):
        for value in (True, False):
            assert agents.setting({"auth_enabled": auth, "agent": {"values": value}}, "agent.values") is value


def test_an_invalid_value_falls_back_to_the_default_per_sign_in():
    assert agents.setting({"auth_enabled": True, "agent": {"values": "yes"}}, "agent.values") is False
    assert agents.setting({"auth_enabled": False, "agent": {"values": "yes"}}, "agent.values") is True


def test_base_yaml_does_not_pin_the_default():
    base = yaml.safe_load((ROOT / "annzarro/config/base.yaml").read_text())
    assert base["agent"]["values"] is None
    assert callable(REGISTRY.get("agent.values").default)
    text = REGISTRY.get("agent.values").description
    assert "numbers of plots" in text and "with sign-in" in text


def test_the_panel_label_and_can_read_line_cover_the_numbers_of_plots():
    js = (ROOT / "static/js/agents/panel-agents.js").read_text()
    assert "Values (exact coordinates and the numbers of plots)" in js
    assert "'Values (exact coordinates)'" not in js
    assert "Also the values: exact coordinates and the numbers of plots." in js and "not the values cell by cell" in js     # where: agents-page-review.test.mjs
