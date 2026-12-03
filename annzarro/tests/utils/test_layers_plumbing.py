"""The layered-test plumbing (tests/layers): ``--select-from`` and the durations recorder.

Each case runs a real pytest in a throwaway project that loads the same hooks the suite's conftest calls
(``-p annzarro.tests.layers.plugin``), so what is tested is what the gate relies on.
"""
import json
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LAYERS = os.path.join(REPO, "annzarro", "tests", "layers")

SAMPLE = '''
import pytest

def test_a(): pass
def test_b(): pass

@pytest.mark.parametrize("x", ["one", "two words", "q[1]", "a/b::c"])
def test_param(x): pass

class TestK:
    def test_m(self): pass

def test_fails(): assert False
@pytest.mark.skip(reason="no")
def test_skipped(): pass

@pytest.fixture
def bad(): raise RuntimeError("boom")
def test_errors(bad): pass

@pytest.mark.xfail
def test_xf(): assert False
'''


@pytest.fixture
def proj(tmp_path):
    (tmp_path / "test_sample.py").write_text(SAMPLE)
    (tmp_path / "test_other.py").write_text("def test_o(): pass\n")
    return tmp_path


def run(proj, *args):
    # the plugin loads standalone from its own folder: no import of the annzarro package (numpy, zarr) in each child pytest
    # no entry-point plugins either (playwright, cov, ...): 0.4 s a start under load, and about twenty starts here
    env = dict(os.environ, PYTHONPATH=LAYERS, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("ANNZARRO_DURATIONS_JSONL", None)
    cmd = [sys.executable, "-m", "pytest", "-p", "xdist.plugin", "-p", "plugin", "-p", "no:cacheprovider",
           "-p", "no:randomly", "-q", "--rootdir", str(proj), *args]
    return _run_group(cmd, str(proj), env)


def _run_group(cmd, cwd, env, timeout=120):
    """subprocess.run in its own process group: on a timeout the whole group (an xdist run has workers) is killed, and the
    failure carries what the run had printed, so a hang is diagnosed instead of leaving orphans and an empty timeout."""
    import signal
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
        pytest.fail("pytest %s did not finish in %d s\n--- stdout\n%s\n--- stderr\n%s" % (cmd[-4:], timeout, out[-3000:], err[-3000:]))
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def passed_ids(proj, *args):
    out = run(proj, "-v", "-rA", *args)
    ids = [ln.split(" ", 1)[1].split(" - ")[0] for ln in out.stdout.splitlines() if ln.startswith("PASSED ")]
    return out, sorted(ids)


def test_select_text_manifest_runs_exactly_those(proj):
    (proj / "m.txt").write_text("# a comment\n\ntest_sample.py::test_a\ntest_other.py::test_o\n")
    out, ids = passed_ids(proj, "--select-from", "m.txt")
    assert out.returncode == 0, out.stdout + out.stderr
    assert ids == ["test_other.py::test_o", "test_sample.py::test_a"]
    assert "select-from m.txt: 2 tests" in out.stdout


def test_select_lane_of_json_manifest(proj):
    manifest = {"lanes": {"python": [{"id": "test_sample.py::test_a", "seconds": 1, "reason": "greedy"},
                                     "test_sample.py::test_b"],
                          "browser": [{"id": "test_other.py::test_o"}]}}
    (proj / "m.json").write_text(json.dumps(manifest))
    _, ids = passed_ids(proj, "--select-from", "m.json:python")
    assert ids == ["test_sample.py::test_a", "test_sample.py::test_b"]
    _, ids = passed_ids(proj, "--select-from", "m.json:browser")
    assert ids == ["test_other.py::test_o"]


def test_select_json_list_and_lanes_at_top_level(proj):
    (proj / "l.json").write_text(json.dumps(["test_sample.py::test_b"]))
    assert passed_ids(proj, "--select-from", "l.json")[1] == ["test_sample.py::test_b"]
    (proj / "t.json").write_text(json.dumps({"python": ["test_sample.py::test_a"]}))
    assert passed_ids(proj, "--select-from", "t.json")[1] == ["test_sample.py::test_a"]


def test_manifest_with_several_lanes_needs_a_lane(proj):
    (proj / "m.json").write_text(json.dumps({"lanes": {"python": ["test_sample.py::test_a"], "browser": []}}))
    out = run(proj, "--select-from", "m.json")
    assert out.returncode == 4
    assert "name one" in out.stderr + out.stdout
    out = run(proj, "--select-from", "m.json:nope")
    assert out.returncode == 4 and "no lane" in out.stderr + out.stdout


def test_an_id_that_is_not_collected_is_an_error_not_a_silent_pass(proj):
    (proj / "m.txt").write_text("test_sample.py::test_a\ntest_sample.py::test_gone\n")
    out = run(proj, "--select-from", "m.txt")
    assert out.returncode != 0
    text = out.stdout + out.stderr
    assert "test_sample.py::test_gone" in text and "were not collected" in text
    assert "1 passed" not in text


def test_an_empty_or_missing_manifest_is_an_error(proj):
    (proj / "empty.txt").write_text("# nothing\n")
    assert run(proj, "--select-from", "empty.txt").returncode == 4
    assert run(proj, "--select-from", "absent.txt").returncode == 4


def test_parametrised_ids_round_trip(proj):
    out = run(proj, "--collect-only")
    param_ids = [ln for ln in out.stdout.splitlines() if "test_param[" in ln]
    assert len(param_ids) == 4
    (proj / "m.json").write_text(json.dumps(param_ids))
    _, ids = passed_ids(proj, "--select-from", "m.json")
    assert ids == sorted(param_ids)


def test_without_the_option_every_test_runs(proj):
    plain = run(proj, "--collect-only")
    with_plugin_only = [ln for ln in plain.stdout.splitlines() if "::" in ln]
    assert len(with_plugin_only) == 12


def test_select_composes_with_a_node_id_argument(proj):
    (proj / "m.txt").write_text("test_sample.py::test_a\ntest_other.py::test_o\n")
    out = run(proj, "--select-from", "m.txt", "test_sample.py")
    assert out.returncode != 0 and "test_other.py::test_o" in out.stdout + out.stderr


def read_rows(path):
    return [json.loads(ln) for ln in path.read_text().splitlines()]


def test_recorder_writes_one_line_per_test_with_outcomes(proj):
    log = proj / "d" / "durations.jsonl"
    run(proj, "--durations-jsonl", str(log))
    rows = {r["nodeid"]: r for r in read_rows(log)}
    assert len(rows) == 12
    assert rows["test_sample.py::test_a"]["outcome"] == "passed"
    assert rows["test_sample.py::test_fails"]["outcome"] == "failed"
    assert rows["test_sample.py::test_skipped"]["outcome"] == "skipped"
    assert rows["test_sample.py::test_errors"]["outcome"] == "error"
    assert rows["test_sample.py::test_xf"]["outcome"] == "xfailed"
    a = rows["test_sample.py::test_a"]
    assert a["worker"] == "main" and a["pid"] > 0
    assert all(a[p] is not None and a[p] >= 0 for p in ("setup", "call", "teardown"))
    assert a["total"] == pytest.approx(a["setup"] + a["call"] + a["teardown"], abs=1e-5)
    assert rows["test_sample.py::test_skipped"]["call"] is None


def test_recorder_ids_feed_back_into_select_from(proj):
    log = proj / "durations.jsonl"
    run(proj, "--durations-jsonl", str(log))
    ids = sorted({r["nodeid"] for r in read_rows(log) if r["outcome"] == "passed"})
    (proj / "m.txt").write_text("\n".join(ids) + "\n")
    out, ran = passed_ids(proj, "--select-from", "m.txt")
    assert ran == ids and out.returncode == 0


def test_recorder_is_off_by_default_and_env_turns_it_on(proj, tmp_path):
    run(proj)
    assert not list(proj.glob("*.jsonl"))
    log = tmp_path / "env.jsonl"
    env_run = _run_group(
        [sys.executable, "-m", "pytest", "-p", "xdist.plugin", "-p", "plugin", "-p", "no:cacheprovider", "-q",
         "--rootdir", str(proj), "test_other.py"], str(proj),
        dict(os.environ, PYTHONPATH=LAYERS, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", ANNZARRO_DURATIONS_JSONL=str(log)))
    assert env_run.returncode == 0
    assert [r["nodeid"] for r in read_rows(log)] == ["test_other.py::test_o"]


def test_recorder_under_xdist_writes_each_test_once(proj):
    pytest.importorskip("xdist")
    log = proj / "durations.jsonl"
    out = run(proj, "-n", "2", "--durations-jsonl", str(log))
    assert "passed" in out.stdout
    rows = read_rows(log)
    ids = [r["nodeid"] for r in rows]
    assert len(ids) == len(set(ids)) == 12
    assert {r["worker"] for r in rows} <= {"gw0", "gw1"}


def test_select_under_xdist_and_unknown_id_fails(proj):
    pytest.importorskip("xdist")
    (proj / "m.txt").write_text("test_sample.py::test_a\ntest_other.py::test_o\n")
    _, ids = passed_ids(proj, "-n", "2", "--select-from", "m.txt")
    assert ids == ["test_other.py::test_o", "test_sample.py::test_a"]
    (proj / "bad.txt").write_text("test_sample.py::test_a\ntest_sample.py::test_gone\n")
    out = run(proj, "-n", "2", "--select-from", "bad.txt")
    assert out.returncode != 0
    assert "1 passed" not in out.stdout
    assert "test_sample.py::test_gone" in out.stdout + out.stderr      # the cause is shown, not just a crash


def test_layers_config_is_valid():
    path = os.path.join(REPO, "annzarro", "tests", "layers", "config.json")
    with open(path) as fh:
        config = json.load(fh)
    assert config["lint_warning_cap"] == 178
    assert config["l1_budget_seconds"]["planned"] < config["l1_budget_seconds"]["hard"]


def test_the_plugin_also_loads_as_part_of_the_package(proj):
    """The suite's conftest imports it as annzarro.tests.layers.plugin; the other tests here load it standalone for speed."""
    env = dict(os.environ, PYTHONPATH=REPO)
    (proj / "m.txt").write_text("test_other.py::test_o\n")
    out = _run_group([sys.executable, "-m", "pytest", "-p", "annzarro.tests.layers.plugin", "-p", "no:cacheprovider", "-q",
                      "--rootdir", str(proj), "--select-from", "m.txt"], str(proj), env)
    assert out.returncode == 0 and "1 passed" in out.stdout


def test_select_missing_warn_runs_the_rest_and_says_how_many_are_left_out(proj):
    (proj / "m.txt").write_text("test_sample.py::test_a\ntest_sample.py::test_gone\ntest_other.py::test_o\n")
    out = run(proj, "-n", "2", "--select-from", "m.txt", "--select-missing", "warn")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "1 of 3 listed tests do not exist in this environment" in out.stdout + out.stderr
    assert "2 passed" in out.stdout
    strict = run(proj, "--select-from", "m.txt")                       # the default stays an error
    assert strict.returncode != 0 and "test_sample.py::test_gone" in strict.stdout + strict.stderr
