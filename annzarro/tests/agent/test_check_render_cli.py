"""``panel-sets check --render``: what needs no browser. Tiers 0 to 2 run first and an error stops before any browser starts; the
exit statuses 2, 3 and 4; the arguments; and the way a render's records and derived findings join the result (the render itself is
replaced by a canned result here, the real one is tested in tests/integration/test_check_render.py)."""
import json
import logging
from pathlib import Path

import pytest

from annzarro import export
from annzarro.agent import check as ck, render as rd
from annzarro.agent.check import check_panel_set
from annzarro.headless.errors import ExportTimeout, InputError, NoBrowserError

STORE = str(Path(__file__).resolve().parents[1] / "data" / "fixture_small.zarr")

@pytest.fixture(autouse=True)
def _quiet_readers():
    """The readers log every open at INFO; quiet them for each test here and give the worker its logging back after
    (a module-level logging.disable silenced every later test in the same xdist worker)."""
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)

GOOD = {"name": "t", "view": {"v": 1, "layout": {"v": 1, "controlState": {}, "hierarchy": [{"type": "tile", "id": "cell-plot-a"}],
                                                  "panelConfigs": {"cell-plot-a": {"id": "cell-plot-a"}}}}}
BAD = json.loads(json.dumps(GOOD))
BAD["view"]["layout"]["panelConfigs"]["cell-plot-a"]["pointSize"] = -1


def canned(*records):
    return {"window": [1440, 900], "layout": "out/layout.png", "browser": {"name": "x"}, "seconds": 1.0, "panels": list(records), "findings": []}


def record(panel="cell-plot-a", state="ready", findings=()):
    return {"panel": panel, "type": "cell-plot", "state": state, "message": "the app's words", "findings": list(findings)}


@pytest.fixture
def calls(monkeypatch):
    """Replace the render: every call is kept, and returns what the test set in ``calls.answer``."""
    class Calls(list):
        answer = canned(record())
    box = Calls()

    def fake(dataset, document, out_dir, window=rd.DEFAULT_WINDOW, yes=False, **kw):
        box.append({"dataset": dataset, "out_dir": out_dir, "window": window, "yes": yes, **kw})
        if isinstance(box.answer, Exception):
            raise box.answer
        return box.answer
    monkeypatch.setattr(rd, "render_check", fake)
    return box


def run(args, capsys):
    from annzarro.cli import main
    try:
        rc = main(["panel-sets", "check"] + args)
    except SystemExit as e:
        rc = e.code
    return rc, capsys.readouterr()


@pytest.fixture
def files(tmp_path):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(GOOD))
    bad.write_text(json.dumps(BAD))
    return good, bad


def test_an_error_in_tiers_0_to_2_stops_before_any_browser_starts(calls, files, tmp_path):
    result = check_panel_set(STORE, str(files[1]), render=str(tmp_path / "out"))
    assert result.count("error") and calls == [] and result.panels == [] and result.tiers == [0, 1, 2]
    assert "render" not in result.as_dict()


def test_a_clean_set_is_rendered_at_the_window_and_joins_the_result(calls, files, tmp_path):
    calls.answer = canned(record(findings=["not_in_view", "empty_plot"]))
    result = check_panel_set(STORE, str(files[0]), render=str(tmp_path / "out"), window="800x600", yes=True)
    assert [(c["window"], c["yes"], c["out_dir"]) for c in calls] == [("800x600", True, str(tmp_path / "out"))]
    assert result.tiers == [0, 1, 2, 3] and [p["panel"] for p in result.panels] == ["cell-plot-a"]
    levels = {(f["level"], f["code"]) for f in result.findings}
    assert {("warning", "empty_plot"), ("note", "not_in_view")} <= levels and not result.count("error")
    out = result.as_dict()
    assert out["panels"][0]["state"] == "ready" and out["render"]["window"] == [1440, 900] and out["render"]["layout"] == "out/layout.png"
    assert out["tiers"] == [0, 1, 2, 3] and out["ok"] is True
    assert result.exit_code() == 0 and result.exit_code(strict=True) == 1      # a warning counts when strict
    json.dumps(out)


@pytest.mark.parametrize("state", ["error", "refused", "question", "cancelled", "nodata", "timeout", "missing"])
def test_a_tile_that_did_not_end_ready_is_an_error(calls, files, tmp_path, state):
    calls.answer = canned(record(), record("cell-plot-b", state))
    result = check_panel_set(STORE, str(files[0]), render=str(tmp_path))
    errors = [f for f in result.findings if f["level"] == "error"]
    assert [(f["code"], f["panel"], f["value"]) for f in errors] == [("panel_not_ready", "cell-plot-b", state)]
    assert "the app's words" not in json.dumps(errors)                      # the page's text stays in the record, not the message
    assert result.exit_code() == 1 and result.as_dict()["ok"] is False


def test_the_derived_findings_have_a_level_and_words_for_each(calls, files, tmp_path):
    calls.answer = canned(record(findings=list(rd.FINDINGS)))
    result = check_panel_set(STORE, str(files[0]), render=str(tmp_path))
    got = {f["code"]: f["level"] for f in result.findings if f["code"] in rd.FINDINGS}
    assert got == rd.FINDING_LEVELS and set(rd.FINDING_LEVELS) == set(rd.FINDINGS)


def test_python_arguments_without_render_are_refused(calls, files):
    for kw in ({"window": "800x600"}, {"yes": True}, {"timeout": 5}):
        with pytest.raises(InputError, match="--render"):
            check_panel_set(STORE, str(files[0]), **kw)
    with pytest.raises(InputError, match="--window"):
        check_panel_set(STORE, str(files[0]), render="out", window="10x10")
    assert calls == []


def test_cli_exit_status_zero_and_one_with_render(calls, files, tmp_path, capsys):
    rc, out = run([STORE, str(files[0]), "--render", str(tmp_path), "--json"], capsys)
    assert rc == 0 and json.loads(out.out)["tiers"] == [0, 1, 2, 3]
    calls.answer = canned(record(state="refused"))
    rc, out = run([STORE, str(files[0]), "--render", str(tmp_path), "--json"], capsys)
    data = json.loads(out.out)
    assert rc == 1 and data["ok"] is False and data["panels"][0]["state"] == "refused" and data["counts"]["error"] == 1
    rc, out = run([STORE, str(files[0]), "--render", str(tmp_path)], capsys)
    assert rc == 1 and "panel_not_ready" in out.out


def test_cli_an_error_in_the_checks_is_exit_1_and_starts_no_browser(calls, files, tmp_path, capsys):
    rc, out = run([STORE, str(files[1]), "--render", str(tmp_path), "--json"], capsys)
    assert rc == 1 and calls == [] and "panels" not in json.loads(out.out)


def test_cli_exit_status_2_for_unusable_input_and_bad_arguments(calls, files, tmp_path, capsys):
    assert run([STORE, str(tmp_path / "none.json"), "--render", str(tmp_path)], capsys)[0] == 2
    assert run([STORE, str(files[0]), "--render", str(tmp_path), "--window", "wide"], capsys)[0] == 2
    assert run([STORE, str(files[0]), "--window", "800x600"], capsys)[0] == 2           # needs --render
    assert run([STORE, str(files[0]), "--yes"], capsys)[0] == 2
    calls.answer = InputError("The panel set could not be applied: x")
    rc, out = run([STORE, str(files[0]), "--render", str(tmp_path)], capsys)
    assert rc == 2 and "could not be applied" in out.err


def test_cli_exit_status_3_without_a_browser(files, tmp_path, capsys, monkeypatch):
    """Not replaced: the real render_check finds no browser."""
    monkeypatch.setattr(export, "find_browser", lambda browser=None: None)
    rc, out = run([STORE, str(files[0]), "--render", str(tmp_path / "o")], capsys)
    assert rc == 3 and "rowser" in out.err
    with pytest.raises(NoBrowserError):
        check_panel_set(STORE, str(files[0]), render=str(tmp_path / "o"))


def test_cli_exit_status_4_on_a_deadline(calls, files, tmp_path, capsys):
    calls.answer = ExportTimeout("The browser did not answer in time.")
    rc, out = run([STORE, str(files[0]), "--render", str(tmp_path), "--timeout", "7"], capsys)
    assert rc == 4 and "in time" in out.err and calls[0]["timeout"] == 7.0


def test_the_window_and_timeout_reach_the_render(calls, files, tmp_path, capsys):
    run([STORE, str(files[0]), "--render", str(tmp_path), "--window", "1000x700", "--yes", "--timeout", "30"], capsys)
    assert [(c["window"], c["yes"], c["timeout"]) for c in calls] == [("1000x700", True, 30.0)]


# ---- the page is never stricter than the walker: the two cases that were (Cell Count `height` and a top_level `value`)

def _count(**cfg):
    return {"name": "t", "view": {"v": 1, "layout": {"v": 1, "controlState": {}, "hierarchy": [{"type": "tile", "id": "cell-count-a"}],
                                                      "panelConfigs": {"cell-count-a": {"id": "cell-count-a", **cfg}}}}}


def _codes(document):
    return {(f["level"], f["code"]) for f in ck.check_document(document).findings}


def test_a_height_that_is_not_in_the_format_the_page_reads_is_an_error():
    assert ("error", "bad_format") in _codes(_count(height="text"))
    assert ("error", "bad_format") in _codes(_count(height="share:everything"))
    for good in ("count", "share:row", "stat:mean", "stat:pct_above"):
        assert not _codes(_count(height=good)), good
    assert not _codes(_count(height=None))


def test_a_top_level_value_without_a_factor_is_an_error_and_with_one_is_clean():
    assert ("error", "key_required") in _codes(_count(value={"kind": "top_level"}))
    assert ("error", "key_required") in _codes(_count(value={"kind": "top_level", "factor": None}))
    assert not _codes(_count(value={"kind": "top_level", "factor": {"source": {"type": "obs", "key": "cell_type"}}}))
    assert not _codes(_count(value={"kind": "count"}))
