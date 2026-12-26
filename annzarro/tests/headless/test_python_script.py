"""The Python file of one plot (headless/script.py): what it holds, and that no name of any script or language breaks it."""
import ast
import json
import re
import sys
import types

import pytest

from annzarro.headless import script
from annzarro.headless.errors import InputError

NAMES = 'q"uote \'\'\' """ back\\slash \\n \r\n \u2028 \x00 Zürich 細胞 \U0001f9ec \ud800 {x} %s'


def a_view(**plot):
    tiles = [{"type": "tile", "id": i, "width": 300} for i in ("cell-plot-1", "cell-table-9")]
    return {"v": 1, "constants": {"focusedGene": NAMES}, "store": {"v": 1, "path": "/srv/secret/bm.zarr", "abs": "/srv/secret/bm.zarr"},
            "layout": {"v": 1, "controlState": {"cell-plot-1": True, "cell-table-9": True},
                       "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [], "children": tiles}],
                       "panelConfigs": {
                           "cell-plot-1": {"id": "cell-plot-1", "title": NAMES, "tableFilter": "cell-table-1"},
                           "cell-table-1": {"id": "cell-table-1", "columns": [{"type": "gene-score", "key": "gene-signature-1"}]},
                           "gene-signature-1": {"id": "gene-signature-1", "genes": [NAMES]},
                           "cell-table-9": {"id": "cell-table-9", "columns": []}}}}


def run(text, monkeypatch, failed=()):
    """Execute the file with ``export_panels`` stood in for; what it was called with."""
    called = {}

    def export_panels(dataset, document, **more):
        called.update(more, dataset=dataset, document=document)
        return types.SimpleNamespace(written=[], failed=list(failed))

    stand_in = types.ModuleType("annzarro")
    stand_in.export_panels = export_panels
    monkeypatch.setitem(sys.modules, "annzarro", stand_in)
    exec(compile(text.encode("utf-8"), "plot.py", "exec"), {})
    return called


def test_the_view_is_cut_to_the_plot_and_what_it_reads_through_other_panels():
    cut = script.cut_view(a_view(), "cell-plot-1")
    assert list(cut["layout"]["panelConfigs"]) == ["cell-plot-1", "cell-table-1", "gene-signature-1"]
    assert cut["layout"]["hierarchy"] == [{"type": "tile", "id": "cell-plot-1"}]
    assert cut["layout"]["controlState"] == {"cell-plot-1": True}
    assert cut["store"] == {"v": 1, "path": "bm.zarr"}


def test_every_name_arrives_as_it_was(monkeypatch):
    path = "/data/my \"files\"/back\\slash\n細胞.zarr"
    text = script.export_script(a_view(), "cell-plot-1", dataset=path, width=700, height=500, scale=2, background="transparent")
    assert text.isascii()
    got = run(text, monkeypatch)
    assert got["dataset"] == path
    assert got["document"]["view"] == script.cut_view(a_view(), "cell-plot-1")
    assert got["panels"] == ["cell-plot-1"] and got["formats"] == ("png",)
    assert (got["width"], got["height"], got["scale"], got["background"], got["out"]) == (700, 500, 2, "transparent", "figures")


def test_a_view_of_one_megabyte(monkeypatch):
    view = a_view()
    view["layout"]["panelConfigs"]["gene-signature-1"]["genes"] = [f"{NAMES}{i}" for i in range(12000)]
    text = script.export_script(view, "cell-plot-1", dataset="/data/a.zarr")
    assert len(text) > 1_000_000
    assert run(text, monkeypatch)["document"]["view"] == script.cut_view(view, "cell-plot-1")


@pytest.mark.parametrize("web, said", [(False, script.NO_PATH), (True, script.WEB_ADDRESS)], ids=["no-path", "web-address"])
def test_without_a_path_the_file_stops_and_says_what_to_do(monkeypatch, web, said):
    text = script.export_script(a_view(), "cell-plot-1", dataset="https://u:pw@host/a.zarr" if web else None, web_address=web)
    assert "secret" not in text and "host" not in text and "pw" not in text
    with pytest.raises(SystemExit) as stop:
        run(text, monkeypatch)
    assert stop.value.code == said
    # with a path written in, it runs
    assert run(re.sub(r"^DATASET = ''", "DATASET = '/data/a.zarr'", text, flags=re.M), monkeypatch)["dataset"] == "/data/a.zarr"


def test_a_failed_plot_ends_the_file_with_its_reason(monkeypatch):
    text = script.export_script(a_view(), "cell-plot-1", dataset="/data/a.zarr")
    with pytest.raises(SystemExit) as stop:
        run(text, monkeypatch, failed=[{"panel": "cell-plot-1", "reason": "too large"}])
    assert stop.value.code == "too large"


@pytest.mark.parametrize("panel", ["cell-plot-7", "cell-table-1", "cell-plot-*"])
def test_only_a_plot_of_the_view_is_written(panel):
    view = a_view()
    view["layout"]["panelConfigs"]["cell-plot-*"] = {}
    with pytest.raises(InputError):
        script.export_script(view, panel)


def test_the_version_it_needs_is_named():
    from annzarro import __version__
    first = script.export_script(a_view(), "cell-plot-1").splitlines()[0]
    assert first == f'# AnnZarro {__version__}. Needs: pip install "annzarro=={__version__}", and Chrome, Chromium or Edge.'


def test_the_two_lines_an_agent_is_told_are_the_call_of_the_file():
    from annzarro.server.agent import render_linkage
    python = render_linkage.snippet({"dataset": "a.zarr", "set_name": "s", "width": 700}, "cell-plot-1", "png")["python"]
    assert python.splitlines()[1] == script.call('"a.zarr"', '"s.json"', "cell-plot-1", "png", ["width=700", 'out="figures"'], quote=json.dumps)
    assert ast.parse(python)
