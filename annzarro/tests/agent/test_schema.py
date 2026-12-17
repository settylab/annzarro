"""``annzarro.agent.panel_schema`` and ``annzarro panel-sets schema``: the generated panel schema, read from Python and from the
command line. The file itself is held to the code by a Node test (annzarro/tests/js/panel-schema.test.mjs)."""
from __future__ import annotations

import io
import json
import re
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from annzarro import cli
from annzarro.agent import SchemaError, panel_schema, panel_schema_markdown
from annzarro.agent import schema as schema_module
from annzarro.utils import paths

TYPES = ["cell-plot", "gene-plot", "cell-table", "gene-table", "gene-set", "gene-signature", "cell-grouping", "cell-gene", "cell-count"]
ROOT = Path(__file__).resolve().parents[3]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = cli.main(list(argv))
    return rc, out.getvalue(), err.getvalue()


def test_the_schema_lists_the_nine_panel_types():
    schema = panel_schema()
    assert list(schema["panelTypes"]) == TYPES
    assert schema["vocabulary"] == ["string", "number", "boolean", "enum", "list", "object", "dataRef", "panelRef", "factor"]
    assert schema["document"]["limits"]["descriptionChars"] == 2000


def test_one_panel_type_carries_the_document_grammar_and_the_limits_it_needs():
    one = panel_schema("cell-plot")
    assert list(one["panelTypes"]) == ["cell-plot"]
    assert {"document", "limits", "dataRef", "commonKeys"} <= set(one)
    keys = one["panelTypes"]["cell-plot"]["keys"]
    assert keys["colorScale"]["kind"] == "enum" and "Viridis" in keys["colorScale"]["values"]
    assert keys["tableFilter"] == {**keys["tableFilter"], "kind": "panelRef", "panelTypes": ["cell-table"]}   # review M3: the one encoding is a list
    # the Plot Options, from the registry: a dotted key, a kind, a default
    options = {o["key"]: o for o in one["panelTypes"]["cell-plot"]["look"]["options"]}
    assert options["fontSize"]["kind"] == "number" and options["fontSize"]["min"] == 8


def test_the_schema_is_a_copy():
    panel_schema()["panelTypes"].clear()
    assert panel_schema()["panelTypes"]
    panel_schema("cell-plot")["panelTypes"]["cell-plot"]["keys"].clear()
    assert panel_schema("cell-plot")["panelTypes"]["cell-plot"]["keys"]


def test_an_unknown_panel_type_is_named_with_the_known_ones():
    with pytest.raises(SchemaError, match="cell-plot, gene-plot"):
        panel_schema("cell_plot")


def test_a_missing_file_is_a_schema_error(monkeypatch, tmp_path):
    schema_module._load.cache_clear()
    monkeypatch.setattr(paths, "frontend_dir", lambda name: tmp_path)
    try:
        with pytest.raises(SchemaError, match="reinstall"):
            panel_schema()
    finally:
        schema_module._load.cache_clear()


def test_markdown_is_compact_text_for_a_models_context():
    text = panel_schema_markdown("cell-count")
    assert text.startswith("## Cell Count Plot (`cell-count`)")
    assert "| `mode` | one of: bar, histogram" in text
    assert len(text.splitlines()) < 400
    whole = panel_schema_markdown()
    assert whole.startswith("# Panel set format") and "`description`" in whole
    for t in TYPES:
        assert f"(`{t}`)" in whole


def test_every_type_stays_within_a_few_hundred_lines():
    for t in TYPES:
        assert len(panel_schema_markdown(t).splitlines()) < 400, t


def test_a_cell_in_the_markdown_cannot_break_its_table_row():
    text = panel_schema_markdown("gene-set")
    for line in text.splitlines():
        if line.startswith("| `"):
            assert len(re.findall(r"(?<!\\)\|", line)) == 5, line


def test_the_cli_prints_json_by_default_and_for_one_type():
    rc, out, err = run("panel-sets", "schema", "cell-table")
    assert (rc, err) == (0, "")
    assert list(json.loads(out)["panelTypes"]) == ["cell-table"]
    rc, out, _ = run("panel-sets", "schema", "--json")
    assert rc == 0 and list(json.loads(out)["panelTypes"]) == TYPES


def test_the_cli_prints_markdown():
    rc, out, _ = run("panel-sets", "schema", "gene-table", "--markdown")
    assert rc == 0 and out.startswith("## Gene Table (`gene-table`)")


def test_the_cli_refuses_an_unknown_type_with_status_2_and_json_and_markdown_exclude_each_other():
    rc, out, err = run("panel-sets", "schema", "nope")
    assert rc == 2 and out == "" and "Unknown panel type 'nope'" in err
    with pytest.raises(SystemExit) as stop:
        run("panel-sets", "schema", "--json", "--markdown")
    assert stop.value.code == 2


def test_the_schema_file_ships_in_the_wheel():
    """setup.py packages `js/**/*.json` of the frontend: the schema is under it, next to the file that names the panel types."""
    setup = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert '"js/**/*.json"' in setup
    shipped = paths.frontend_dir("static").joinpath(*schema_module.SCHEMA_RELPATH)
    assert shipped.is_file() and shipped.parent.joinpath("panel-types.json").is_file()


def test_markdown_names_every_type_a_panel_reference_takes():
    """Review L1: a panel reference reads `id of a `gene-table` or `gene-signature` panel`, not one type or a list's repr."""
    from annzarro.agent.schema import panel_schema_markdown
    text = panel_schema_markdown("gene-plot")
    assert "id of a `gene-table` or `gene-signature` panel" in text
    assert "['" not in text and "None" not in text.split("tableFilter")[1].split("\n")[0]
    assert "id of a `cell-table` panel" in panel_schema_markdown("cell-plot")
