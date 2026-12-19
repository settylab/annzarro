"""The plot display keys (annzarro/server/display.py): defaults, ranges, the config file and the admin overlay."""
import pytest

from annzarro.server.policy import PolicyEngine, REGISTRY, load_declarations
from annzarro.server.policy.resolver import OVERLAY
from annzarro.server.policy.types import PolicyValueError

load_declarations()
NAMES = ("ui.defaults.point_size", "ui.defaults.point_opacity", "ui.defaults.auto_opacity_level", "ui.defaults.auto_size_scale")
DEFAULTS = {"ui.defaults.point_size": 5, "ui.defaults.point_opacity": 1.0, "ui.defaults.auto_opacity_level": 0.2,
            "ui.defaults.auto_size_scale": 1}


def _engine(config=None, overlay=None):
    engine = PolicyEngine(config or {}, REGISTRY)
    store = {} if overlay is None else overlay
    engine.set_source(OVERLAY, lambda: store, stamp=lambda: repr(sorted(store.items())))
    return engine


def test_the_four_keys_are_in_the_display_area_for_the_server_to_set():
    for name in NAMES:
        key = REGISTRY.get(name)
        assert key.area == "display" and key.scope == "server" and key.combine == "override" and key.client and not key.restart
        assert key.config_path == name
    assert REGISTRY.get("ui.defaults.auto_opacity_level").subgroup == REGISTRY.get("ui.defaults.auto_size_scale").subgroup == "Crowded plots"


def test_the_defaults_are_the_shipped_ones():
    engine = _engine()
    for name, want in DEFAULTS.items():
        assert REGISTRY.get(name).default_value() == want
        assert engine.resolve(name).value == want


@pytest.mark.parametrize("name,bad", [
    ("ui.defaults.auto_opacity_level", 0.01), ("ui.defaults.auto_opacity_level", 2.5), ("ui.defaults.auto_opacity_level", "0.2"),
    ("ui.defaults.auto_size_scale", 0.2), ("ui.defaults.auto_size_scale", 4.5), ("ui.defaults.auto_size_scale", True),
    ("ui.defaults.point_size", 0), ("ui.defaults.point_size", 21), ("ui.defaults.point_opacity", 0), ("ui.defaults.point_opacity", 1.5)])
def test_a_value_out_of_range_is_refused(name, bad):
    with pytest.raises(PolicyValueError):
        REGISTRY.get(name).type.validate(bad)


@pytest.mark.parametrize("name,ok", [
    ("ui.defaults.auto_opacity_level", 0.02), ("ui.defaults.auto_opacity_level", 2), ("ui.defaults.auto_size_scale", 0.25),
    ("ui.defaults.auto_size_scale", 4), ("ui.defaults.point_size", 0.4), ("ui.defaults.point_opacity", 0.002)])
def test_the_ends_of_the_range_are_accepted(name, ok):
    assert REGISTRY.get(name).type.validate(ok) == ok


def test_the_admin_overlay_wins_over_the_config_file():
    config = {"config_tree": {"ui": {"defaults": {"auto_opacity_level": 0.5}}}, "config_origins": {}}
    overlay = {}
    engine = _engine(config, overlay)
    assert engine.resolve("ui.defaults.auto_opacity_level").value == 0.5     # the file
    overlay["ui.defaults.auto_opacity_level"] = 1.25
    assert engine.resolve("ui.defaults.auto_opacity_level").value == 1.25    # the overlay over it
    assert engine.resolve("ui.defaults.auto_size_scale").value == 1          # untouched keys keep their default


def test_the_shipped_config_and_schema_carry_the_two_new_keys():
    import yaml
    from annzarro.tests.server.docs_anchors import ROOT
    base = yaml.safe_load(open(f"{ROOT}/annzarro/config/base.yaml", encoding="utf-8"))["ui"]["defaults"]
    schema = yaml.safe_load(open(f"{ROOT}/annzarro/config/schema.yaml", encoding="utf-8"))["ui"]["properties"]["defaults"]["properties"]
    assert base["auto_opacity_level"] == 0.2 and base["auto_size_scale"] == 1
    assert (schema["auto_opacity_level"]["minimum"], schema["auto_opacity_level"]["maximum"]) == (0.02, 2)
    assert (schema["auto_size_scale"]["minimum"], schema["auto_size_scale"]["maximum"]) == (0.25, 4)


def test_the_words_and_the_two_headings_are_the_decided_ones_and_the_desktop_shares_them():
    from annzarro.server import desktop_policy
    labels = {n: REGISTRY.get(n).label for n in NAMES}
    assert labels == {"ui.defaults.auto_opacity_level": "Opacity level", "ui.defaults.auto_size_scale": "Point size scale",
                      "ui.defaults.point_size": "Point size", "ui.defaults.point_opacity": "Point opacity"}
    assert {REGISTRY.get(n).subgroup for n in NAMES[:2]} == {"Small plots"}
    assert {REGISTRY.get(n).subgroup for n in NAMES[2:]} == {"Crowded plots"}
    for name in NAMES:
        assert desktop_policy.WORDS[name] == (REGISTRY.get(name).label, REGISTRY.get(name).description)
