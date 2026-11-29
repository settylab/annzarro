"""``ui.enabled_panel_types`` is a real switch: a type it leaves out is off everywhere,
and ``panel.<type>.enabled`` set by the YAML, the admin page or a user decides instead."""
from annzarro.server.policy import REGISTRY, load_declarations
from annzarro.server.policy.panels import panel_types
from annzarro.tests.server.policy_helpers import make_engine, set_path

load_declarations()
RELEASED = [e["type"] for e in panel_types() if not e.get("reserved") and e.get("released") is not False]


def enabled(engine):
    values = engine.effective("alice")
    return {t: values[f"panel.{t}.enabled"] for t in RELEASED}


def test_no_list_of_its_own_leaves_every_type_on():
    assert all(enabled(make_engine(REGISTRY)).values())
    assert all(enabled(make_engine(REGISTRY, config=set_path({}, "ui.enabled_panel_types", []))).values())


def test_a_type_left_out_of_the_operators_list_is_off_and_the_rest_stay_on():
    engine = make_engine(REGISTRY, config=set_path({}, "ui.enabled_panel_types", ["cell-plot", "gene-set"]))
    got = enabled(engine)
    assert got["cell-plot"] and got["gene-set"]
    assert [t for t, on in got.items() if on] == ["cell-plot", "gene-set"]


def test_the_package_default_list_switches_nothing_off():
    config = {"config_tree": {"ui": {"enabled_panel_types": ["cell-plot"]}},
              "config_origins": {"ui.enabled_panel_types": "defaults:base"}}
    assert all(enabled(make_engine(REGISTRY, config=config)).values())


def test_the_types_own_switch_overrides_the_list():
    config = set_path({}, "ui.enabled_panel_types", ["cell-plot"])
    got = enabled(make_engine(REGISTRY, config=config, overlay={"panel.gene-set.enabled": True}))
    assert got["gene-set"] is True and got["gene-table"] is False
    # and the other way: a listed type switched off by its own key stays off
    config = set_path({}, "ui.enabled_panel_types", ["cell-plot", "gene-set"])
    off = make_engine(REGISTRY, config=config, overlay={"panel.cell-plot.enabled": False})
    assert enabled(off)["cell-plot"] is False and enabled(off)["gene-set"] is True
