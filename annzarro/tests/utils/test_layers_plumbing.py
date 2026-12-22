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


def _group_cpu_seconds_proc(pgid):
    """CPU seconds of one process group from ``/proc/<pid>/stat`` (utime+stime in clock ticks: precise, unlike ``ps``)."""
    tck = os.sysconf("SC_CLK_TCK")
    total = 0
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name) as fh:
                line = fh.read()
            # comm (field 2) may hold spaces and parentheses: parse what follows the LAST ")".
            rest = line[line.rindex(")") + 1:].split()
            # rest[0] is field 3 (state), so pgrp (field 5) is rest[2], utime (14) rest[11], stime (15) rest[12].
            if int(rest[2]) != pgid:
                continue
            total += int(rest[11]) + int(rest[12])
        except (OSError, ValueError, IndexError):
            continue  # the process vanished mid-read, or a line we cannot parse
    return total / tck


def _group_snapshot(pgid, limit=4000):
    """What the processes of a group were doing when the helper gave up on them: the process table rows, and on macOS a one-second
    ``sample`` of each (the call stacks of a stuck or spinning pytest controller or xdist worker). Two failures of the plumbing tests
    ('no output for 180 s', 'ran past the 600 s cap') were never seen again by a person, and nothing said what the child was doing."""
    try:
        table = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,stat=,pcpu=,time=,command="], capture_output=True, text=True, encoding="utf-8", timeout=20).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        return "(no process table: %s)" % exc
    rows = [line for line in table.splitlines() if len(line.split()) > 3 and line.split()[2] == str(pgid)]
    out = ["\n".join(r[:200] for r in rows) or "(no live process in the group)"]
    if sys.platform == "darwin":
        for r in rows[:4]:
            pid = r.split()[0]
            try:
                sampled = subprocess.run(["sample", pid, "1"], capture_output=True, text=True, encoding="utf-8", timeout=30).stdout
                out.append("--- sample %s\n%s" % (pid, sampled[:1200]))
            except (OSError, subprocess.SubprocessError):
                pass
    return "\n".join(out)[:limit]


def _group_cpu_seconds(pgid):
    """CPU seconds used so far by the live processes of one process group.

    Linux reads ``/proc`` (clock-tick precision): procps ``ps`` prints whole seconds, so a busy child on a loaded runner
    looked idle for seconds at a time. Elsewhere (macOS, hundredths) it uses ``ps``."""
    if os.path.isdir("/proc") and os.path.exists("/proc/self/stat"):
        return _group_cpu_seconds_proc(pgid)
    out = subprocess.run(["ps", "-axo", "pgid=,time="], capture_output=True, text=True, encoding="utf-8").stdout
    total = 0.0
    for line in out.splitlines():
        parts = line.split()
        if len(parts) != 2 or parts[0] != str(pgid):
            continue
        days, _, clock = parts[1].rpartition("-")
        secs = 0.0
        for piece in clock.split(":"):
            secs = secs * 60 + float(piece)
        total += secs + (float(days) * 86400 if days else 0)
    return total


@pytest.mark.skipif(not os.path.exists("/proc/self/stat"), reason="needs /proc (Linux)")
def test_group_cpu_seconds_is_sub_second_precise_on_linux():
    import signal
    import time
    proc = subprocess.Popen([sys.executable, "-c", "while True: pass"], start_new_session=True)
    try:
        time.sleep(0.5)
        a = _group_cpu_seconds(proc.pid)
        time.sleep(1.0)
        b = _group_cpu_seconds(proc.pid)
        assert 0 < b - a < 1.5 and a > 0
    finally:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def _run_group(cmd, cwd, env, timeout=60, silent=180, cap=600):
    """Run ``cmd`` in its own process group and kill the group when it stops making progress (an xdist run has workers).

    Progress is output or CPU. Killed when: nothing new was printed for ``timeout`` s AND the group used no CPU in that window
    (a stalled machine, a hang); nothing was printed for ``silent`` s whatever the CPU (a child spinning); or the whole run
    passed ``cap`` s. The failure carries what the run had printed. A fixed 120 s limit failed this test on a machine at load
    50 whose children simply ran 50 times slower (2026-12-03)."""
    import signal
    import threading
    import time
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            start_new_session=True)
    bufs = {"out": [], "err": []}
    last = {"t": time.time()}

    def pump(stream, key):
        for chunk in iter(lambda: stream.read1(4096) if hasattr(stream, "read1") else stream.readline(), ""):
            bufs[key].append(chunk)
            last["t"] = time.time()
    threads = [threading.Thread(target=pump, args=(proc.stdout, "out"), daemon=True),
               threading.Thread(target=pump, args=(proc.stderr, "err"), daemon=True)]
    for t in threads:
        t.start()
    start = time.time()
    cpu_at, cpu_seen = time.time(), _group_cpu_seconds(proc.pid)
    why = None
    while proc.poll() is None:
        time.sleep(0.2)
        now = time.time()
        quiet = now - last["t"]
        cpu = _group_cpu_seconds(proc.pid)
        if cpu > cpu_seen + 0.05:
            cpu_at, cpu_seen = now, cpu
        if now - start > cap:
            why = "ran past the %d s cap" % cap
        elif quiet > silent:
            why = "no output for %d s (CPU or not)" % silent
        elif quiet > timeout and now - cpu_at > timeout:
            why = "no output and no CPU for %d s" % timeout
        if why:
            snapshot = _group_snapshot(proc.pid)        # before the kill: what each process of the group was doing
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass          # the group ended while it was sampled (macOS answers EPERM for a group of zombies)
            proc.wait()
            break
    for t in threads:
        t.join(5)
    out, err = "".join(bufs["out"]), "".join(bufs["err"])
    if why:
        pytest.fail("pytest %s: %s (after %d s)\n--- stdout\n%s\n--- stderr\n%s\n--- processes of the group when it was killed\n%s"
                    % (cmd[-4:], why, time.time() - start, out[-3000:], err[-3000:], snapshot))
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


def test_recorder_progress_keeps_what_a_killed_run_would_lose(proj):
    # a test that fails and then takes its whole process down in teardown: no result line, the failure is kept
    (proj / "test_dies.py").write_text(
        "import os, pytest\n@pytest.fixture\ndef dies():\n    yield\n    os._exit(3)\n"
        "def test_fails_then_dies(dies): assert 0, 'why it failed'\n")
    log = proj / "durations.jsonl"
    run(proj, "--durations-jsonl", str(log), "test_dies.py")
    rows = [json.loads(ln) for ln in (proj / "durations.jsonl.progress").read_text().splitlines()]
    dead = "test_dies.py::test_fails_then_dies"
    assert rows[0] == {"collected": [dead]} and rows[1] == {"start": dead}
    assert rows[2]["failed"] == dead and "why it failed" in rows[2]["error"]
    assert not log.exists()


def test_recorder_progress_names_the_test_a_worker_died_in(proj):
    (proj / "test_dies.py").write_text("import os\ndef test_dies(): os._exit(3)\n")
    log = proj / "durations.jsonl"
    run(proj, "-n", "2", "--durations-jsonl", str(log), "test_dies.py", "test_other.py")
    rows = [json.loads(ln) for ln in (proj / "durations.jsonl.progress").read_text().splitlines()]
    assert [r["crashed"] for r in rows if "crashed" in r] == ["test_dies.py::test_dies"]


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
    assert config["lint_warning_cap"] == 102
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


# ---- the helper's hang detector: progress, not a fixed 120 s (2026-12-03: a stalled machine tripped it, no bug in the plugin)

PRINTING = "import time\nfor i in range(12):\n    print(i, flush=True); time.sleep(0.5)\n"
SILENT_SLEEP = "import time\ntime.sleep(60)\n"
SILENT_BUSY = "while True:\n    pass\n"


def _child(code):
    return [sys.executable, "-c", code]


def test_a_child_that_keeps_printing_is_not_killed_by_a_window_shorter_than_its_run(tmp_path):
    out = _run_group(_child(PRINTING), str(tmp_path), dict(os.environ), timeout=3)      # runs 6 s, prints every 0.5 s
    assert out.returncode == 0 and out.stdout.split() == [str(i) for i in range(12)]


def test_a_silent_idle_child_is_killed_when_the_window_passes_without_output_or_cpu(tmp_path):
    with pytest.raises(pytest.fail.Exception) as e:
        _run_group(_child(SILENT_SLEEP), str(tmp_path), dict(os.environ), timeout=2, silent=30)
    assert "no output and no CPU" in str(e.value)


def test_a_silent_child_burning_cpu_is_killed_at_the_silent_limit(tmp_path):
    t = __import__("time").time()
    with pytest.raises(pytest.fail.Exception) as e:
        _run_group(_child(SILENT_BUSY), str(tmp_path), dict(os.environ), timeout=2, silent=5)
    assert "no output for" in str(e.value) and __import__("time").time() - t < 30
    # and the failure says what the child was doing: its row of the process table (it was spinning)
    assert "processes of the group when it was killed" in str(e.value) and "while True:" in str(e.value)


def test_the_whole_run_has_a_ceiling_even_while_it_prints(tmp_path):
    with pytest.raises(pytest.fail.Exception) as e:
        _run_group(_child(PRINTING), str(tmp_path), dict(os.environ), timeout=3, cap=2)
    assert "cap" in str(e.value)
