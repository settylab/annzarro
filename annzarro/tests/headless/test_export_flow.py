"""``export_panels`` and the command, with a stand-in driver and server: no browser is started.

What the real page does is tested in tests/integration/test_export_headless.py; here the order of the steps, what is
decided before anything starts, the files, the result and the exit codes.
"""
import base64
import json
import shutil
import struct
import subprocess
import zlib

import pytest

from annzarro import export
from annzarro.headless import browsers, driver as driver_module
from annzarro.headless.errors import ExportTimeout, InputError, NoBrowserError

import os

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")


def png(width, height):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    raw = b"".join(b"\0" + b"\xff\xff\xff" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def data_url(data):
    return "data:image/png;base64," + base64.b64encode(data).decode()


def panel_set(open_ids=("cell-plot-1", "gene-plot-1", "cell-table-1"), closed=(), titles=None):
    titles = titles or {}
    tiles = [{"type": "tile", "id": i} for i in open_ids]
    configs = {i: {"id": i, **({"title": titles[i]} if i in titles else {})} for i in list(open_ids) + list(closed)}
    return {"name": "Fig", "view": {"v": 1, "layout": {"v": 1, "hierarchy": tiles, "panelConfigs": configs}}}


class FakeDriver:
    """Stands in for headless.driver.Driver; ``script`` says what the page does."""

    calls = []
    script = {}
    export_extra = {}

    def __init__(self, program, root, token, **kwargs):
        self.kwargs = kwargs
        self.product = "FakeChrome/999.0.1.2"
        FakeDriver.calls.append(("init", program.path, kwargs))

    def __enter__(self):
        FakeDriver.calls.append(("enter",))
        return self

    def __exit__(self, *exc):
        FakeDriver.calls.append(("exit",))

    def load(self, dataset_path):
        FakeDriver.calls.append(("load", dataset_path))

    def open_set(self, document, dataset_path, **kwargs):
        FakeDriver.calls.append(("open", kwargs))
        return FakeDriver.script.get("open", driver_module.OpenResult("success", webgl={"ok": True, "renderer": "SwiftShader"}))

    def settle(self, ids):
        FakeDriver.calls.append(("settle", list(ids)))
        states = FakeDriver.script.get("states", {})
        if "timeout" in FakeDriver.script:
            raise ExportTimeout(FakeDriver.script["timeout"])
        out = {}
        for i in ids:
            state = states.get(i, {"state": "ready", "message": ""})
            if isinstance(state, list):             # one answer per attempt, the last one repeats
                state = state.pop(0) if len(state) > 1 else state[0]
            out[i] = state
        return out

    def size_of(self, panel_id, overrides=None):
        return FakeDriver.script.get("size", {}).get(panel_id, {"width": 900, "height": 600, "scale": 1})

    def set_window(self, width, height):
        FakeDriver.calls.append(("window", width, height))

    def stage(self, panel_id, size=None):
        FakeDriver.calls.append(("stage", panel_id))
        return FakeDriver.script.get("stage", {}).get(panel_id, {"status": "success"})

    def unstage(self, panel_id):
        FakeDriver.calls.append(("unstage", panel_id))

    def clear_cache(self):
        FakeDriver.calls.append(("clear_cache",))
        return {"before": 10, "after": 0}

    def export(self, panel_id, formats, overrides):
        FakeDriver.calls.append(("export", panel_id, list(formats), dict(overrides)))
        refuse = FakeDriver.script.get("refuse", {}).get(panel_id)
        if refuse:
            if isinstance(refuse, list):
                refuse = refuse.pop(0) if len(refuse) > 1 else refuse[0]
            if refuse:
                return {"refused": refuse}
        out = {}
        for fmt in formats:
            out[fmt] = data_url(png(60, 40)) if fmt == "png" else ('<svg width="60" height="40"></svg>' if fmt == "svg"
                                                                   else data_url(b"x"))
        out.update(FakeDriver.export_extra)
        return out

    def page_errors(self):
        return []


class FakeServer:
    started = 0
    asked = []
    fingerprint = {"v": 1, "n_obs": 200, "n_var": 10, "data": "d", "meta": "m"}

    def __init__(self, data_dir, verbose=False, config=None):
        FakeServer.started += 1
        self.root, self.token, self.config = "http://127.0.0.1:1", "t", config

    def get(self, path, timeout=30):
        FakeServer.asked.append(path)
        return {"status": "ready", "fingerprint": FakeServer.fingerprint}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    from annzarro.utils import paths
    monkeypatch.setattr(paths, "_state_dir", None)
    monkeypatch.setattr(paths, "_cache_dir", None)
    store = tmp_path / "bm.zarr"
    shutil.copytree(FIXTURE, store)
    program = tmp_path / "chrome"
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    monkeypatch.setenv("ANNZARRO_BROWSER", str(program))
    monkeypatch.setattr("annzarro.headless.driver.Driver", FakeDriver)
    monkeypatch.setattr(export, "LocalServer", FakeServer)
    FakeDriver.calls, FakeDriver.script, FakeServer.started, FakeServer.asked = [], {}, 0, []

    def popen(*args, **kwargs):
        raise AssertionError("a process was started")
    monkeypatch.setattr(subprocess, "Popen", popen)
    return tmp_path, store


def names(calls):
    return [c[0] for c in calls]


def test_open_plots_are_written_into_the_directory_and_the_result_says_so(world):
    tmp, store = world
    result = export.export_panels(store, panel_set(titles={"cell-plot-1": "UMAP"}), out=tmp / "figs")
    assert sorted(p.name for p in (tmp / "figs").iterdir()) == ["cell-plot-1_UMAP.png", "gene-plot-1.png"]
    assert [(w.panel, w.format, w.width, w.height) for w in result.written] == [
        ("cell-plot-1", "png", 60, 40), ("gene-plot-1", "png", 60, 40)]
    assert result.skipped == [{"panel": "cell-table-1", "reason": "a cell-table has no image export"}]
    assert result.failed == [] and result.ok
    assert result.browser["product"] == "FakeChrome/999.0.1.2" and result.browser["webgl"] == "SwiftShader"
    assert result.panel_set["source"] == "file"


def test_the_stores_fingerprint_is_complete_before_the_page_opens(world):
    tmp, store = world
    export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp)
    assert any("/api/v1/data/fingerprint" in p for p in FakeServer.asked)


def test_the_plots_are_drawn_one_at_a_time_each_staged_exported_and_unstaged_before_the_next(world):
    tmp, store = world
    export.export_panels(store, panel_set(), out=tmp)
    assert [n for n in names(FakeDriver.calls) if n != "window"] == ["init", "enter", "load", "open", "stage", "settle", "export", "unstage",
                                       "stage", "settle", "export", "unstage", "exit"]
    assert ("open", {"allow_other_store": False, "yes": False, "staged": True}) in FakeDriver.calls
    assert [c[1] for c in FakeDriver.calls if c[0] == "settle"] == [["cell-plot-1"], ["gene-plot-1"]], "never two at once"


def test_open_and_closed_plots_go_through_the_same_loop_in_order(world):
    tmp, store = world
    doc = panel_set(open_ids=("cell-plot-1",), closed=("gene-plot-1", "cell-count-1"))
    result = export.export_panels(store, doc, panels="all", out=tmp)
    steps = [(c[0], c[1]) for c in FakeDriver.calls if c[0] in ("stage", "export", "unstage")]
    assert steps == [("stage", "cell-plot-1"), ("export", "cell-plot-1"), ("unstage", "cell-plot-1"),
                     ("stage", "gene-plot-1"), ("export", "gene-plot-1"), ("unstage", "gene-plot-1"),
                     ("stage", "cell-count-1"), ("export", "cell-count-1"), ("unstage", "cell-count-1")]
    assert [w.panel for w in result.written] == ["cell-plot-1", "gene-plot-1", "cell-count-1"]


def test_a_failed_panel_is_unstaged_too_and_the_run_goes_on(world):
    tmp, store = world
    FakeDriver.script["states"] = {"cell-plot-1": {"state": "error", "message": "boom"}}
    result = export.export_panels(store, panel_set(), out=tmp)
    assert [f["panel"] for f in result.failed] == ["cell-plot-1"] and [w.panel for w in result.written] == ["gene-plot-1"]
    assert [c[1] for c in FakeDriver.calls if c[0] == "unstage"] == ["cell-plot-1", "gene-plot-1"]


def test_a_plot_that_cannot_be_staged_fails_alone(world):
    tmp, store = world
    FakeDriver.script["stage"] = {"cell-plot-1": {"status": "error", "message": "Panel cell-plot-1 is not a closed panel."}}
    result = export.export_panels(store, panel_set(), out=tmp)
    assert result.failed == [{"panel": "cell-plot-1", "reason": "Panel cell-plot-1 is not a closed panel."}]
    assert [w.panel for w in result.written] == ["gene-plot-1"]


def test_a_refused_draw_is_tried_once_more_with_the_cache_emptied_and_then_reported(world):
    tmp, store = world
    FakeDriver.script["states"] = {"cell-plot-1": [{"state": "refused", "message": "This browser cannot hold 200 points."},
                                                   {"state": "ready", "message": ""}]}
    result = export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp)
    assert result.ok and [n for n in names(FakeDriver.calls) if n != "window"][4:] == ["stage", "settle", "unstage", "clear_cache", "stage", "settle",
                                                         "export", "unstage", "exit"]
    FakeDriver.calls.clear()
    FakeDriver.script["states"] = {"cell-plot-1": {"state": "refused", "message": "too much on its own"}}
    result = export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp)
    assert result.failed == [{"panel": "cell-plot-1", "reason": "too much on its own"}]
    assert names(FakeDriver.calls).count("clear_cache") == 1, "one retry, not more"


def test_a_refused_export_is_tried_once_more_with_the_cache_emptied(world):
    tmp, store = world
    FakeDriver.script["refuse"] = {"cell-plot-1": ["next to what was cached", None]}
    result = export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp)
    assert result.ok and [c[0] for c in FakeDriver.calls].count("export") == 2
    assert names(FakeDriver.calls).count("clear_cache") == 1
    FakeDriver.calls.clear()
    FakeDriver.script["refuse"] = {"cell-plot-1": "too much on its own"}
    result = export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp)
    assert result.failed == [{"panel": "cell-plot-1", "reason": "too much on its own"}]
    assert [c[0] for c in FakeDriver.calls].count("export") == 2


def test_the_window_is_sized_for_each_plot_before_it_is_staged(world):
    tmp, store = world
    FakeDriver.script["size"] = {"cell-plot-1": {"width": 3000, "height": 2000, "scale": 1}}
    export.export_panels(store, panel_set(open_ids=("cell-plot-1", "gene-plot-1")), out=tmp)
    steps = [c for c in FakeDriver.calls if c[0] in ("window", "stage")]
    assert steps == [("window", 3000, 2000), ("stage", "cell-plot-1"), ("window", 900, 600), ("stage", "gene-plot-1")]


def test_a_plot_drawn_twice_is_named_with_its_reason_and_counted(world):
    tmp, store = world
    logged = []
    FakeDriver.export_extra = {"drawn": "twice", "why": "3D plots are not yet exported from a single drawing"}
    result = export.export_panels(store, panel_set(), out=tmp, log=logged.append)
    assert [(w.drawn, w.why) for w in result.written] == [("twice", "3D plots are not yet exported from a single drawing")] * 2
    assert "cell-plot-1: drawn twice (3D plots are not yet exported from a single drawing)" in logged
    assert "2 plots written, 2 drawn twice" in logged
    assert result.as_dict()["written"][0]["drawn"] == "twice"
    FakeDriver.export_extra = {"drawn": "once"}
    logged.clear()
    export.export_panels(store, panel_set(), out=tmp, log=logged.append)
    assert not any("drawn twice" in line for line in logged)
    FakeDriver.export_extra = {}


def test_each_file_reports_what_the_plot_uses_and_its_seconds(world):
    tmp, store = world
    FakeDriver.script["open"] = driver_module.OpenResult("success", webgl={"ok": True}, plots=[
        {"id": "cell-plot-1", "uses": ["cell-table-1"]}, {"id": "gene-plot-1", "uses": []}])
    result = export.export_panels(store, panel_set(), out=tmp)
    assert [w.uses for w in result.written] == [["cell-table-1"], []]
    assert all(isinstance(w.seconds, float) for w in result.written)
    assert "uses" in result.as_dict()["written"][0] and "seconds" in result.as_dict()["written"][0]


def test_formats_overrides_and_the_browser_flags_reach_the_driver(world):
    tmp, store = world
    export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), formats="png,svg", width=800, scale=2,
                         background="transparent", gpu=True, sandbox=False, timeout=33, out=tmp)
    call = next(c for c in FakeDriver.calls if c[0] == "export")
    assert call[2] == ["png", "svg"] and call[3] == {"width": 800, "scale": 2, "transparent": True}
    kwargs = FakeDriver.calls[0][2]
    assert kwargs["gpu"] is True and kwargs["sandbox"] is False and kwargs["timeout"] == 33
    assert sorted(p.name for p in tmp.glob("cell-plot-1.*")) == ["cell-plot-1.png", "cell-plot-1.svg"]


def with_store(doc, fp):
    doc["view"]["store"] = {"fp": fp}
    return doc


def test_a_store_with_other_fields_or_no_fingerprint_is_said_so(world):
    tmp, store = world
    logged = []
    export.export_panels(store, with_store(panel_set(open_ids=("cell-plot-1",)), {"v": 1, "n_obs": 200, "n_var": 10,
                                                                                  "data": "d", "meta": "other"}),
                         out=tmp, log=logged.append)
    assert any("other fields" in line for line in logged)
    logged.clear()
    export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp, log=logged.append)
    assert any("records no store fingerprint" in line for line in logged)
    logged.clear()
    export.export_panels(store, with_store(panel_set(open_ids=("cell-plot-1",)), dict(FakeServer.fingerprint)),
                         out=tmp, log=logged.append)
    assert not any(line.startswith("Note") for line in logged)


def test_an_image_larger_than_the_browsers_texture_limit_is_refused_with_the_numbers(world):
    tmp, store = world
    FakeDriver.script["open"] = driver_module.OpenResult("success", webgl={"ok": True, "maxTexture": 8192})
    doc = panel_set(open_ids=("cell-plot-1",))
    doc["view"]["layout"]["panelConfigs"]["cell-plot-1"].update(exportWidth=5000, scaleExport=True)
    with pytest.raises(InputError, match=r"(?s)8192 pixels a side.*cell-plot-1: width 5000 x scale 2 = 10000"):
        export.export_panels(store, doc, out=tmp)
    export.export_panels(store, doc, out=tmp, width=4000, scale=2)      # 8000: fits


def test_a_count_plots_own_size_is_known_before_it_is_drawn_too(world):
    tmp, store = world
    FakeDriver.script["open"] = driver_module.OpenResult("success", webgl={"ok": True, "maxTexture": 8192})
    doc = panel_set(open_ids=("cell-count-1",))
    config = doc["view"]["layout"]["panelConfigs"]["cell-count-1"]
    config["look"] = {"exportWidth": 5000, "export2x": True}
    with pytest.raises(InputError, match=r"(?s)8192 pixels a side.*cell-count-1: width 5000 x scale 2 = 10000"):
        export.export_panels(store, doc, out=tmp)
    config["look"] = {"exportWidth": 8000, "export2x": False}
    export.export_panels(store, doc, out=tmp)


def test_a_file_names_extension_sets_the_format_that_is_drawn(world):
    tmp, store = world
    export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp / "fig.svg")
    call = next(c for c in FakeDriver.calls if c[0] == "export")
    assert call[2] == ["svg"] and (tmp / "fig.svg").read_text().startswith("<svg")


def test_yes_and_allow_other_store_are_passed_to_the_page(world):
    tmp, store = world
    export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), yes=True, allow_other_store=True, out=tmp)
    assert ("open", {"allow_other_store": True, "yes": True, "staged": True}) in FakeDriver.calls


def test_a_panel_in_a_state_that_will_not_draw_fails_with_the_apps_words_and_the_others_are_written(world):
    tmp, store = world
    FakeDriver.script["states"] = {"gene-plot-1": {"state": "question", "message": "Load all 2,000,000 cells?"}}
    result = export.export_panels(store, panel_set(), out=tmp)
    assert [w.panel for w in result.written] == ["cell-plot-1"] and not result.ok
    assert result.failed[0]["panel"] == "gene-plot-1"
    assert "Load all 2,000,000 cells?" in result.failed[0]["reason"] and "--yes" in result.failed[0]["reason"]
    assert not (tmp / "gene-plot-1.png").exists()


def test_a_refusal_by_the_memory_check_fails_that_panel_with_the_apps_text(world):
    tmp, store = world
    FakeDriver.script["refuse"] = {"cell-plot-1": "This export needs about 9 GB; the browser has 4 GB."}
    result = export.export_panels(store, panel_set(), out=tmp)
    assert result.failed == [{"panel": "cell-plot-1", "reason": "This export needs about 9 GB; the browser has 4 GB."}]
    assert [w.panel for w in result.written] == ["gene-plot-1"]


@pytest.mark.parametrize("status,message,match", [
    ("other-store", "x has other cells", "not the store this view was saved on.*--allow-other-store"),
    ("question", "Load all?", "(?s)asks a question.*--yes"),
    ("error", "not readable", "could not be applied: not readable")])
def test_what_the_page_refuses_at_open_is_an_input_error(world, status, message, match):
    tmp, store = world
    FakeDriver.script["open"] = driver_module.OpenResult(status, message, webgl={"ok": True})
    with pytest.raises(InputError, match=match):
        export.export_panels(store, panel_set(), out=tmp)


def test_a_browser_without_webgl_is_a_browser_error(world):
    tmp, store = world
    FakeDriver.script["open"] = driver_module.OpenResult("success", webgl={"ok": False})
    with pytest.raises(NoBrowserError, match="no WebGL"):
        export.export_panels(store, panel_set(), out=tmp)


def test_a_timeout_propagates_with_its_message_and_the_browser_is_still_closed(world):
    tmp, store = world
    FakeDriver.script["timeout"] = "The figures did not finish drawing within 600 s (cell-plot-1: not drawn yet)."
    with pytest.raises(ExportTimeout, match="cell-plot-1: not drawn yet"):
        export.export_panels(store, panel_set(), out=tmp)
    assert names(FakeDriver.calls)[-1] == "exit"


# --- decided before anything starts -------------------------------------------------

@pytest.mark.parametrize("kwargs,exc,match", [
    ({"panels": "nope"}, InputError, "matches no panel"),
    ({"panels": "cell-table-1"}, InputError, "no image export"),
    ({"formats": "pdf"}, InputError, "choose from"),
    ({"width": 3}, InputError, "--width"),
    ({"out": "fig.svg", "formats": "png"}, InputError, "give a directory"),
])
def test_bad_input_is_refused_before_a_server_or_browser_starts(world, kwargs, exc, match):
    tmp, store = world
    kwargs = {"out": tmp, **kwargs}
    with pytest.raises(exc, match=match):
        export.export_panels(store, panel_set(), **kwargs)
    assert FakeServer.started == 0 and FakeDriver.calls == []


def test_no_browser_is_exit_3_text_with_the_three_ways_out_and_nothing_started(world, monkeypatch):
    tmp, store = world
    monkeypatch.delenv("ANNZARRO_BROWSER")
    monkeypatch.setattr(browsers, "find_browser", lambda *a, **k: None)
    with pytest.raises(NoBrowserError) as raised:
        export.export_panels(store, panel_set(), out=tmp)
    assert "no Chrome, Chromium or Edge was found" in str(raised.value) and raised.value.exit_code == 3
    assert FakeServer.started == 0 and FakeDriver.calls == []


def test_a_browser_path_that_is_not_a_program_is_a_browser_error_not_a_fall_through(world):
    tmp, store = world
    with pytest.raises(NoBrowserError, match="not a program"):
        export.export_panels(store, panel_set(), out=tmp, browser=str(tmp / "missing"))
    assert FakeServer.started == 0


def test_no_clobber_refuses_before_drawing_and_the_default_replaces(world):
    tmp, store = world
    (tmp / "cell-plot-1.png").write_bytes(b"old")
    with pytest.raises(InputError, match="--no-clobber"):
        export.export_panels(store, panel_set(), out=tmp, overwrite=False)
    assert FakeDriver.calls == [] and (tmp / "cell-plot-1.png").read_bytes() == b"old"
    export.export_panels(store, panel_set(), out=tmp)
    assert (tmp / "cell-plot-1.png").read_bytes()[:4] == b"\x89PNG"


def test_a_missing_dataset_and_a_set_with_nothing_to_draw_are_input_errors(world):
    tmp, store = world
    with pytest.raises(InputError, match="no such dataset"):
        export.export_panels(tmp / "gone.zarr", panel_set(), out=tmp)
    with pytest.raises(InputError, match="no plot to export"):
        export.export_panels(store, panel_set(open_ids=("cell-table-1",)), out=tmp)


def test_no_half_file_is_left_when_a_write_is_interrupted(world, monkeypatch):
    tmp, store = world

    def boom(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        export.export_panels(store, panel_set(open_ids=("cell-plot-1",)), out=tmp)
    assert list(tmp.glob("*.part")) == [] and list(tmp.glob(".*.part")) == []


# --- the command -----------------------------------------------------------------------

class Args:
    def __init__(self, **kw):
        base = dict(dataset=None, panel_set=None, panels=None, formats=None, out=None, width=None, height=None,
                    scale=None, background=None, from_figure=None, list_only=False, as_json=False, quiet=True,
                    verbose=False, no_clobber=False, allow_other_store=False, yes=False, timeout=600, browser=None,
                    gpu=False, no_sandbox=False, config=None, store=None, panel=None)
        base.update(kw)
        self.__dict__.update(base)


def captured(monkeypatch):
    seen = {}

    def fake(dataset, panel_set=None, **kwargs):
        seen.update(dataset=dataset, panel_set=panel_set, **kwargs)
        return export.ExportResult(dataset=str(dataset), written=[export.WrittenFile("p-1", "", "p", "png", "/o/p-1.png")])
    monkeypatch.setattr(export, "export_panels", fake)
    return seen


def test_the_older_form_maps_to_the_new_one_and_says_so(monkeypatch, capsys):
    seen = captured(monkeypatch)
    code = export.export_command(Args(dataset="view.json", store="bm.zarr", out="fig.svg", panel="cell-plot-2", quiet=False))
    assert code == 0
    assert (seen["dataset"], seen["panel_set"], seen["panels"], seen["out"]) == ("bm.zarr", "view.json", ["cell-plot-2"], "fig.svg")
    err = capsys.readouterr().err
    assert "older form" in err and "deprecated at 1.0" in err and "annzarro export DATASET --panel-set SOURCE" in err


def test_the_older_form_with_from_has_no_source(monkeypatch):
    seen = captured(monkeypatch)
    assert export.export_command(Args(store="bm.zarr", from_figure="fig.png", out="again.png")) == 0
    assert seen["dataset"] == "bm.zarr" and seen["panel_set"] is None and seen["from_figure"] == "fig.png"


def test_the_older_form_still_requires_out(monkeypatch, capsys):
    captured(monkeypatch)
    assert export.export_command(Args(dataset="view.json", store="bm.zarr")) == 2
    assert "--out is required with --store" in capsys.readouterr().err


def test_the_new_form_prints_the_paths_on_stdout_one_per_line(monkeypatch, capsys):
    seen = captured(monkeypatch)
    assert export.export_command(Args(dataset="bm.zarr", panel_set="Figure 2", formats="png,svg", out="figs")) == 0
    assert capsys.readouterr().out == "/o/p-1.png\n"
    assert (seen["panel_set"], seen["formats"], seen["out"], seen["panels"]) == ("Figure 2", "png,svg", "figs", None)


def test_json_replaces_the_paths_with_one_document(monkeypatch, capsys):
    captured(monkeypatch)
    assert export.export_command(Args(dataset="bm.zarr", as_json=True)) == 0
    doc = json.loads(capsys.readouterr().out)
    assert set(doc) == {"annzarro", "browser", "dataset", "panel_set", "written", "skipped", "failed"}
    assert doc["written"][0]["path"] == "/o/p-1.png" and doc["written"][0]["panel"] == "p-1"


def test_a_failed_panel_is_exit_1_with_its_reason_on_stderr(monkeypatch, capsys):
    monkeypatch.setattr(export, "export_panels", lambda *a, **k: export.ExportResult(
        written=[export.WrittenFile("a-1", "", "a", "png", "/o/a-1.png")], failed=[{"panel": "b-1", "reason": "too big"}]))
    assert export.export_command(Args(dataset="bm.zarr")) == 1
    out = capsys.readouterr()
    assert "/o/a-1.png" in out.out and "b-1: too big" in out.err


@pytest.mark.parametrize("error,code", [(InputError("bad"), 2), (NoBrowserError("none"), 3), (ExportTimeout("slow"), 4),
                                        (export.ExportError("other"), 2)])
def test_each_kind_of_error_has_its_exit_code(monkeypatch, capsys, error, code):
    def raising(*a, **k):
        raise error
    monkeypatch.setattr(export, "export_panels", raising)
    assert export.export_command(Args(dataset="bm.zarr")) == code
    assert f"annzarro export: {error}" in capsys.readouterr().err


def test_no_dataset_is_exit_2(capsys):
    assert export.export_command(Args()) == 2
    assert "Give the dataset" in capsys.readouterr().err


def test_list_without_a_set_prints_the_datasets_sets_and_never_starts_anything(world, capsys):
    tmp, store = world
    from annzarro.core import dataset_panel_sets as ps
    ps.save_set(str(store), "Figure 2", panel_set(titles={"cell-plot-1": "UMAP"}), default=True)
    assert export.export_command(Args(dataset=str(store), list_only=True)) == 0
    out = capsys.readouterr().out
    assert "'Figure 2'" in out and "[default]" in out
    assert export.export_command(Args(dataset=str(store), list_only=True, panel_set="Figure 2")) == 0
    out = capsys.readouterr().out
    assert "cell-plot-1" in out and '"UMAP"' in out and "cell-table-1" in out and "(no image export)" in out
    assert export.export_command(Args(dataset=str(store), list_only=True, as_json=True)) == 0
    assert json.loads(capsys.readouterr().out)["panel_sets"][0]["default"] is True
    assert FakeServer.started == 0 and FakeDriver.calls == []


def test_the_python_listing_functions_are_exported_and_need_no_browser(world):
    tmp, store = world
    from annzarro.core import dataset_panel_sets as ps
    ps.save_set(str(store), "Figure 2", panel_set(), default=True)
    for name in ("export_panels", "list_panel_sets", "list_panels", "find_browser", "ExportResult", "InputError",
                 "NoBrowserError", "ExportTimeout"):
        assert name in export.__all__
    assert [s["name"] for s in export.list_panel_sets(store)] == ["Figure 2"]
    assert [p["id"] for p in export.list_panels(store)] == ["cell-plot-1", "gene-plot-1", "cell-table-1"]
    assert export.find_browser().source == "ANNZARRO_BROWSER"


def test_image_sizes_are_read_from_each_format():
    assert driver_module.image_size(png(7, 5), "png") == (7, 5)
    assert driver_module.image_size(b'<svg xmlns="x" width="120.5" height="80"></svg>', "svg") == (120, 80)
    assert driver_module.image_size(b"junk", "png") is None
    jpeg = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x0b\x08\x00\x28\x00\x3c\x01\x00\x00"
    assert driver_module.image_size(jpeg, "jpeg") == (60, 40)
    vp8x = b"RIFF\x00\x00\x00\x00WEBPVP8X" + b"\x0a\x00\x00\x00" + b"\x00" * 4 + (59).to_bytes(3, "little") + (39).to_bytes(3, "little")
    assert driver_module.image_size(vp8x, "webp") == (60, 40)


# -- a figure made again takes the size, the scale and the background its recipe records -----------------

def recipe(recorded, panel="cell-plot-1", open_ids=("cell-plot-1", "gene-plot-1")):
    return {"annzarro_recipe": 1, "panel": panel, "panel_set": panel_set(open_ids=open_ids),
            **({} if recorded is None else {"export": recorded})}


def asked_for(panel="cell-plot-1"):
    """What the page was told to override for the panel."""
    [overrides] = [c[3] for c in FakeDriver.calls if c[0] == "export" and c[1] == panel]
    return overrides


PAGE = {"how": "full", "format": "png", "width": 640, "height": 480, "scale": 1.5}


@pytest.mark.parametrize("background", [None, True], ids=["opaque", "transparent"])
def test_what_the_recipe_records_is_asked_of_the_page(world, background):
    tmp, store = world
    recorded = {**PAGE, **({"transparent": True} if background else {})}
    result = export.export_panels(store, recipe(recorded), out=tmp / "f.png")
    assert asked_for() == {"width": 640, "height": 480, "scale": 1.5, "transparent": bool(background)}
    assert [w.scale for w in result.written] == [1.5]


@pytest.mark.parametrize("given, expected", [
    ({"width": 300}, {"width": 300, "height": 480, "scale": 1.5, "transparent": True}),
    ({"height": 300}, {"width": 640, "height": 300, "scale": 1.5, "transparent": True}),
    ({"scale": 3}, {"width": 640, "height": 480, "scale": 3, "transparent": True}),
    ({"background": "opaque"}, {"width": 640, "height": 480, "scale": 1.5, "transparent": False}),
], ids=["width", "height", "scale", "background"])
def test_what_the_command_line_gives_wins_each_value_for_itself(world, given, expected):
    tmp, store = world
    export.export_panels(store, recipe({**PAGE, "transparent": True}), out=tmp / "f.png", **given)
    assert asked_for() == expected


def test_the_recorded_export_is_for_the_recipes_own_plot_alone(world):
    tmp, store = world
    export.export_panels(store, recipe(PAGE), panels="all", out=tmp, width=300)
    assert asked_for() == {"width": 300, "height": 480, "scale": 1.5, "transparent": False}
    assert asked_for("gene-plot-1") == {"width": 300}


@pytest.mark.parametrize("recorded", [None, {}], ids=["no export", "empty"])
def test_a_recipe_that_records_no_export_changes_nothing(world, recorded):
    tmp, store = world
    export.export_panels(store, recipe(recorded), out=tmp / "f.png")
    assert asked_for() == {}


@pytest.mark.parametrize("recorded, given, expected", [
    ({"width": 640.5, "height": 480, "scale": 1.5}, {}, {"height": 480, "scale": 1.5}),
    ({"width": None, "height": "480", "scale": True}, {}, {}),
    ({"width": 8, "height": 480, "scale": 20}, {}, {"height": 480}),
    ({"width": 9000, "height": 480, "scale": 1}, {"scale": 4}, {"height": 480, "scale": 4}),
    ({"how": "shown", "width": 1200, "height": 800, "scale": 1}, {}, {}),
    ({"format": "svg", "width": 640, "height": 480, "scale": 1}, {}, {"width": 640, "height": 480}),
    ({"format": "svg", "width": 640, "height": 480, "scale": 3}, {}, {"width": 640, "height": 480, "scale": 3}),
], ids=["a fraction", "no numbers", "out of range", "too large with the scale given", "as shown", "an SVG that records 1", "an SVG with its scale"])
def test_a_recorded_value_that_cannot_be_taken_is_left_out_and_the_figure_is_made(world, recorded, given, expected):
    tmp, store = world
    result = export.export_panels(store, recipe(recorded), out=tmp / "f.png", **given)
    assert result.ok and asked_for() == {**expected, "transparent": False}


@pytest.mark.parametrize("bad", ["wide", True, [640], {"px": 640}, float("nan"), -1, 0, 1e9, 10 ** 9, 10 ** 400],
                         ids=["a word", "true", "a list", "an object", "not a number", "below zero", "zero", "1e9", "10**9", "10**400"])
def test_a_recorded_value_of_a_wrong_kind_is_left_out_without_a_traceback(world, bad):
    tmp, store = world
    for name in ("width", "height", "scale"):
        FakeDriver.calls.clear()
        result = export.export_panels(store, recipe({**PAGE, name: bad}), out=tmp / "f.png", overwrite=True)
        kept = {k: PAGE[k] for k in ("width", "height", "scale") if k != name}
        assert result.ok and asked_for() == {**kept, "transparent": False}, name


def test_the_log_says_when_the_figures_own_scale_does_not_fit_the_size_typed(world):
    tmp, store = world
    lines = []
    export.export_panels(store, recipe({**PAGE, "scale": 8}), out=tmp / "f.png", width=6000, log=lines.append)
    assert asked_for() == {"width": 6000, "height": 480, "transparent": False}
    assert "The figure's own scale 8 does not fit the rest of this export and is not taken." in lines


@pytest.mark.parametrize("kind", ["png", "svg", "json"])
def test_the_recipe_is_read_from_a_figure_and_from_a_file(world, kind):
    tmp, store = world
    text = json.dumps(recipe(PAGE))
    path = tmp / f"old.{kind}"
    if kind == "png":
        plain, body = png(60, 40), b"annzarro-recipe\0" + text.encode()
        chunk = struct.pack(">I", len(body)) + b"tEXt" + body + struct.pack(">I", zlib.crc32(b"tEXt" + body))
        path.write_bytes(plain[:-12] + chunk + plain[-12:])
    elif kind == "svg":
        path.write_text('<svg width="60" height="40"><metadata id="annzarro-recipe"><annzarro:recipe xmlns:annzarro="x">'
                        f'{text}</annzarro:recipe></metadata></svg>')
    else:
        path.write_text(text)
    export.export_panels(store, out=tmp / "f.png", **({"panel_set": str(path)} if kind == "json" else {"from_figure": str(path)}))
    assert asked_for() == {"width": 640, "height": 480, "scale": 1.5, "transparent": False}
