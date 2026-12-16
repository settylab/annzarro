"""The readers of the generated schema that ``check`` and the server's view form share (``annzarro.agent.schema``): each answers from the file, not from a list."""
import json
from pathlib import Path

from annzarro.agent import schema

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "static/js/panels/panel-schema.json").read_text(encoding="utf-8"))


def test_the_slots_the_sources_and_the_reserved_types_are_the_files():
    assert schema.slots() == SCHEMA["slots"]
    assert schema.sources() == SCHEMA["sources"]
    assert schema.reserved_types() == SCHEMA["reservedTypes"]


def test_a_type_attribute_is_the_descriptor_s_and_a_missing_one_is_the_default():
    assert schema.type_attribute("cell-gene", "entity") == SCHEMA["panelTypes"]["cell-gene"]["entity"]
    assert schema.type_attribute("cell-table", "tileMinHeight") is None
    assert schema.type_attribute("cell-table", "tileMinHeight", 7) == 7


def test_the_plot_types_are_the_descriptors_that_say_plot():
    assert schema.types_with("plot") == [t for t, e in SCHEMA["panelTypes"].items() if e.get("plot") is True]
    assert "cell-gene" in schema.types_with("plot")


def test_a_reader_returns_a_copy():
    schema.slots()["obs"]["axis"] = "x"
    assert schema.slots()["obs"]["axis"] == "cells"
