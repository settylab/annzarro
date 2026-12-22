#!/usr/bin/env python3
"""The layered-test gate: ``gate.py L1|L2|L3``, machine-neutral (CI calls it, the local shim wraps it).

    gate.py L1 [WORKTREE]            static, compile check, lint, Node suites, the L1 manifest's Python and browser tests
    gate.py L1 [WORKTREE] --lane A|B  one lane only (A: browser; B: the rest), for two machines; the gate is both
    gate.py L2 [WORKTREE] [--repeat N] [--py310] [--cpu-throttle N]   the tests in .gate/L2-plan.txt and .gate/L2-extra.txt
    gate.py L3 [WORKTREE]            everything
    gate.py L1|L2|L3 [WORKTREE] [--resume [RUNDIR]] [--browser-workers N]   finish a stopped run; browser lane workers
    gate.py plan [WORKTREE] [--base REF] [--budget S] [--map FILE] [--declare WHY]   the L2 impact tests of this diff
                                     -> .gate/L2-plan.txt and a verdict (L2 SUFFICIENT or WIDE: reasons)
    gate.py map build --out FILE SHARD... build testmap.sqlite from per-test coverage records (layers/testmap.py)
    gate.py map pull SRC             install a map (.sqlite[.gz] or a CI run id) as testmap/<commit>.sqlite, repoint current
    gate.py map info [FILE]          age, tests not in the map, source lines changed since it
    gate.py rerun IDS... [--repeat N] [--from LEVEL] [--cpu-throttle N]

``--cpu-throttle N`` (N > 1; L2 and rerun only, never L1 or L3) slows every Chromium page N times through the
pytest plugin ``annzarro.tests.layers.cov_plugin``. It is a targeted tool for diffs that touch layout restore, share
links, panel-set open or the axis-change load path, not a default. The run header, the log and the ledger line
(``cpu_throttle``) record N, so a throttled pass is never taken for a plain one.

    gate.py status [WORKTREE]        ledger lines for the current tree
    gate.py budget                   the measured L1 time check (median <= 480 s, p90 <= 600 s over the last 20 runs)
    gate.py l1 provisional --durations FILE   write the provisional L1 manifest from a durations recording

Two lanes run at once. Lane B (preflight, static, compile310, lint, node, python) fails fast: if the static stage
fails the browser lane is stopped. Lane A is the browser tests. Every failed test is rerun alone ONCE, only to label it
(``reproduced`` or ``passed alone: flake suspect``); the exit code stays non-zero either way, so nothing is retried
to green.

A level that was killed or timed out can be finished: ``gate.py L3 --resume [RUNDIR]``, on the same commit with a
clean tree both times. ``run.json`` in the run's folder keeps each stage's result as it ends, and the browser tests'
results are read from what the recorder wrote test by test (layers/record.py). Stages that ended are not run again,
failed or not; of the browser tests only those without a result run; a test that failed stays failed. A browser stage
passes only when every collected test has a result and none failed. ``gate.py status`` says what an unfinished run
passed, failed and never ran. ``--browser-workers N`` sets the browser lane's workers (default: config.json).

Each run appends one line to the gate ledger (``ANNZARRO_GATE_LEDGER``, default
``~/.annzarro-rt/gate-ledger.jsonl``): level, worktree, HEAD, a hash of the uncommitted diff, manifest version,
per-stage seconds and results, load averages, failed ids with labels.

Standard library only; written for Python 3.10.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import shlex
import statistics
import subprocess
import sys
import threading
import time

LAYERS = os.path.join("annzarro", "tests", "layers")
MANIFEST = os.path.join(LAYERS, "l1.json")
CONFIG = os.path.join(LAYERS, "config.json")
BUDGET_RUNS = 20
BUDGET_MEDIAN_S = 480
BUDGET_P90_S = 600
# CI runs one job per L1 lane (tests.yml); the limit is gate.py's own time, in each of them
LANE_JOBS = {"A": "job A (browser)", "B": "job B (static, Node, Python)"}
MAX_CLASSIFY = 30           # more failures than this: label nothing, the run is broken, not flaky
RUN_STATE = "run.json"
PASS, FAIL, SKIP, CANCEL = "PASS", "FAIL", "SKIPPED", "CANCELLED"
# Tests the static stage always includes besides annzarro/tests/static (the pinned hygiene tests, and the guards of L1's split
# into two CI jobs and of the test-store cache).
STATIC_PINS = ["annzarro/tests/utils/test_changelog.py", "annzarro/tests/utils/test_changelog_fragments.py",
               "annzarro/tests/utils/test_no_conflict_markers.py",
               "annzarro/tests/utils/test_repo_hygiene.py", "annzarro/tests/utils/test_layers_plumbing.py",
               "annzarro/tests/utils/test_layers_gate.py", "annzarro/tests/utils/test_layers_l1.py", "annzarro/tests/utils/test_toolchain_pins.py",
               "annzarro/tests/utils/test_store_cache.py",
               "annzarro/tests/utils/test_layers_ci.py::test_tests_yml_l1_jobs_call_the_gate_and_the_canary",
               "annzarro/tests/utils/test_ci_jobs.py::test_the_two_l1_jobs_run_in_parallel_one_lane_each_on_the_same_setup",
               "annzarro/tests/utils/test_ci_jobs.py::test_the_l1_check_fails_unless_both_jobs_passed",
               "annzarro/tests/utils/test_ci_jobs.py::test_a_listed_test_belongs_to_the_job_its_folder_says",
               # every module the packaged app requires ships (a missing one hangs the app at start, 2026-12-17)
               "annzarro/tests/utils/test_desktop_packaging.py"]


# --------------------------------------------------------------------------------------------------------- basics

def clip(line, n=400):
    """A log line shortened for the console: a CI log took 95 s a line to ship the 262,000-character test ids."""
    return line if len(line) <= n else line[:n] + "...(%d characters)" % len(line)


def say_now(*args):
    """print that reaches the log at once (a gate's output is read through rt-wait while it runs)."""
    print(*args)
    sys.stdout.flush()


def script_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resolve_root(worktree=None):
    if worktree:
        return os.path.abspath(worktree)
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True)
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return script_root()


def load_config(root):
    with open(os.path.join(root, CONFIG), encoding="utf-8") as fh:
        return json.load(fh)


def git(root, *args):
    out = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True)
    return out.returncode, out.stdout


def tree_id(root):
    """(HEAD sha, hash of the uncommitted state): tracked changes plus the content of untracked files."""
    _, head = git(root, "rev-parse", "HEAD")
    _, diff = git(root, "diff", "HEAD", "--binary")
    digest = hashlib.sha1(diff.encode("utf-8", "replace"))
    _, untracked = git(root, "ls-files", "--others", "--exclude-standard")
    for rel in sorted(p for p in untracked.splitlines() if p and not p.startswith(".gate/")):
        digest.update(rel.encode("utf-8"))
        try:
            with open(os.path.join(root, rel), "rb") as fh:
                digest.update(fh.read())
        except OSError:
            pass
    return head.strip(), digest.hexdigest()[:12]


def manifest_version(root):
    try:
        with open(os.path.join(root, MANIFEST), "rb") as fh:
            return hashlib.sha1(fh.read()).hexdigest()[:12]
    except OSError:
        return None


def ledger_path():
    return os.environ.get("ANNZARRO_GATE_LEDGER") or os.path.expanduser("~/.annzarro-rt/gate-ledger.jsonl")


def append_ledger(entry):
    path = ledger_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(entry, sort_keys=True) + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def read_ledger():
    try:
        with open(ledger_path(), encoding="utf-8") as fh:
            return [json.loads(ln) for ln in fh if ln.strip()]
    except OSError:
        return []


def loadavg():
    try:
        return round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        return None


# -------------------------------------------------------------------------------------------------------- stages

class Stage(object):
    """One command of a level. ``pytest_base`` (the command without the test arguments) lets the gate rerun failed ids."""

    def __init__(self, name, lane, argv, env=None, pytest_base=None, check=None, skip_reason=None, ids_from=None):
        self.name, self.lane, self.argv = name, lane, list(argv)
        self.env = env or {}
        self.pytest_base = pytest_base
        self.check = check              # callable(log_text) -> (ok, note): extra judgment on a finished stage
        self.skip_reason = skip_reason
        self.ids_from = ids_from        # callable(log_text) -> ids to rerun alone (default: pytest's -rfE summary)


class Result(object):
    def __init__(self, name, lane, status, rc=None, seconds=0.0, log=None, note=None, failed=None):
        self.name, self.lane, self.status, self.rc = name, lane, status, rc
        self.seconds, self.log, self.note = round(seconds, 1), log, note
        self.failed = failed or []     # [(node id, label)]
        self.interrupted = False       # stopped from outside: not a result, a resumed run runs it again

    def as_dict(self):
        return dict(name=self.name, lane=self.lane, status=self.status, rc=self.rc, seconds=self.seconds,
                    note=self.note)


def subprocess_runner(stage, cwd, env, log_path, cancel):
    """Run a stage with its output in a file; stop it when ``cancel`` is set. Returns the exit code (None: cancelled)."""
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(stage.argv, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL)
        while True:
            try:
                return proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                if cancel.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    return None


FAILED_LINE = re.compile(r"^(FAILED|ERROR) (\S.*?)(?: - .*)?$")


def failed_ids(log_text):
    """Node ids from pytest's ``-rfE`` summary (a collection error names a file, not a test: still returned)."""
    seen, out = set(), []
    for line in log_text.splitlines():
        m = FAILED_LINE.match(line)
        if m and ("::" in m.group(2) or m.group(2).endswith(".py")):
            if m.group(2) not in seen:
                seen.add(m.group(2))
                out.append(m.group(2))
    return out


def read_log(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def classify(stage, ids, cwd, env, logdir, runner, cancel):
    """Rerun each failed id alone, once, to label it. Never changes the stage's result."""
    labels = []
    if not stage.pytest_base or not ids or len(ids) > MAX_CLASSIFY:
        return [(i, "not classified" if stage.pytest_base else "no rerun for this stage") for i in ids]
    for n, test_id in enumerate(ids):
        again = Stage(stage.name + "-rerun", stage.lane, stage.pytest_base + [test_id], pytest_base=None)
        log = os.path.join(logdir, "%s.rerun%d.log" % (stage.name, n))
        rc = runner(again, cwd, env, log, cancel)
        labels.append((test_id, "reproduced" if rc != 0 else "passed alone: flake suspect"))
    return labels


def run_stage(stage, cwd, base_env, logdir, runner, cancel, part=1):
    log = os.path.join(logdir, stage.name + (".part%d" % part if part > 1 else "") + ".log")
    if stage.skip_reason:
        return Result(stage.name, stage.lane, SKIP, note=stage.skip_reason, log=log)
    env = dict(base_env, **stage.env)
    started = time.time()
    rc = runner(stage, cwd, env, log, cancel) if stage.argv else 0      # no argv: an earlier part ran it all
    seconds = time.time() - started
    if rc is None:
        return Result(stage.name, stage.lane, CANCEL, seconds=seconds, log=log)
    text = read_log(log)
    ok, note = rc == 0, None
    if stage.check:
        ok_check, note = stage.check(text)
        ok = ok and ok_check
    recorded = []
    if stage.name == "browser":
        tally = browser_tally(logdir)
        recorded = sorted(tally["failed"])
        if tally["collected"]:
            ok = ok and not recorded and not tally["never"]
            note = tally_line(tally)
        elif part > 1:      # only the record says what the earlier parts left to run
            ok, note = False, "a resumed run with no record of the collected tests: not known what ran"
    # killed by a signal, or (pytest's exit 2) stopped with browser tests left over
    interrupted = rc < 0 or (rc == 2 and stage.name == "browser" and bool(tally["never"]))
    if interrupted:
        note = "stopped (exit %d)%s" % (rc, "; " + note if note else "")
    failed = []
    if not ok and not interrupted:
        ids = (stage.ids_from or failed_ids)(text) if stage.pytest_base else []
        ids += [i for i in recorded if i not in ids]
        failed = classify(stage, ids, cwd, env, logdir, runner, cancel)
    elif interrupted:
        failed = [(i, "failed before the stop") for i in recorded]
    result = Result(stage.name, stage.lane, PASS if ok else FAIL, rc=rc, seconds=seconds, log=log, note=note,
                    failed=failed)
    result.interrupted = interrupted
    return result


# ----------------------------------------------------------------------------------------------- unfinished runs

def json_lines(path):
    """The complete JSON lines of a file that a killed process may have left half a line in."""
    for line in read_log(path).splitlines():
        try:
            yield json.loads(line)
        except ValueError:
            pass


def browser_tally(logdir):
    """What the recorder says of the browser tests of a run folder, over all its parts.

    ``failed`` stays failed whatever a later line says; ``never`` is collected and without a result; ``running`` is
    started, without a result, when a part stopped."""
    collected, started, done, failed = set(), set(), {}, {}
    record = os.path.join(logdir, "durations.jsonl")
    for row in json_lines(record + ".progress"):
        collected.update(row.get("collected", ()))
        if "start" in row:
            started.add(row["start"])
        for key in ("failed", "crashed"):
            if key in row:
                failed[row[key]] = row.get("error", "")
                if key == "crashed":
                    done[row[key]] = "crashed"
    for row in json_lines(record):
        done[row["nodeid"]] = row["outcome"]
        if row["outcome"] in ("failed", "error"):
            failed.setdefault(row["nodeid"], row.get("error", ""))
    collected = {i for i in collected if is_browser(i)}
    failed = {i: e for i, e in failed.items() if is_browser(i)}
    done = {i: o for i, o in done.items() if is_browser(i)}
    never = collected - set(done)
    return dict(collected=sorted(collected), done=done, failed=failed, never=sorted(never),
                running=sorted(never & started))


def tally_line(t):
    skipped = sum(1 for o in t["done"].values() if o == "skipped")
    passed = sum(1 for i, o in t["done"].items() if i not in t["failed"] and o != "skipped")
    return "%d collected: %d passed, %d failed, %d skipped, %d never ran" % (
        len(t["collected"]), passed, len(t["failed"]), skipped, len(t["never"]))


def clean_tree(root):
    rc, out = git(root, "status", "--porcelain", "--untracked-files=all")
    return rc == 0 and not [ln for ln in out.splitlines() if not ln[3:].startswith(".gate/")]


def load_state(logdir):
    try:
        with open(os.path.join(logdir, RUN_STATE), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save_state(logdir, state):
    os.makedirs(logdir, exist_ok=True)
    path = os.path.join(logdir, RUN_STATE)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1)
    os.replace(path + ".tmp", path)


def unfinished_runs(root, level=None):
    """``[(run folder, state)]``, oldest first."""
    out = []
    for logdir in sorted(glob.glob(os.path.join(root, ".gate", "runs", "*"))):
        state = load_state(logdir)
        if state and not state["finished"] and level in (None, state["level"]):
            out.append((logdir, state))
    return out


def resumable(root, level, which):
    """The run folder and state ``--resume`` names, or a SystemExit saying why it cannot be finished."""
    if which == "latest":
        runs = unfinished_runs(root, level)
        if not runs:
            raise SystemExit("--resume: no unfinished %s run in %s" % (level, os.path.join(root, ".gate", "runs")))
        logdir, state = runs[-1]
    else:
        logdir, state = os.path.abspath(which), load_state(which)
    if not state:
        raise SystemExit("--resume: %s has no readable %s" % (logdir, RUN_STATE))
    head = tree_id(root)[0]
    why = ("it is finished" if state["finished"] else
           "it is a %s run" % state["level"] if state["level"] != level else
           "it ran on %s, HEAD is %s" % (state["head"][:10], head[:10]) if state["head"] != head else
           "it started on a tree with uncommitted changes" if not state["clean"] else
           "the tree has uncommitted changes" if not clean_tree(root) else None)
    if why:
        raise SystemExit("--resume: %s cannot be finished: %s" % (logdir, why))
    return logdir, state


def resume_stages(stages, state, logdir):
    """The stages of a later part: ended ones carried as they ended, the browser stage cut to the tests left."""
    carried = []
    for st in stages:
        ended = state["stages"].get(st.name)
        if ended:
            res = Result(st.name, st.lane, ended["status"], rc=ended["rc"], seconds=ended["seconds"], log=ended["log"],
                         note=ended["note"], failed=[tuple(f) for f in ended["failed"]])
            carried.append(res)
        elif st.name == "browser":
            tally = browser_tally(logdir)
            if tally["collected"] and not tally["never"]:
                st.argv = []
            elif tally["collected"]:
                rest = os.path.join(logdir, "rest.txt")
                with open(rest, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(tally["never"]) + "\n")
                st.argv += ["--select-from", rest]      # the last --select-from wins (L1 has its own before it)
    return carried


def run_lanes(stages, cwd, env, logdir, runner, say=say_now, part=1, carried=(), ended=None):
    """Lane threads side by side; within a lane, in order. A failed ``static`` stage stops the other lane.
    ``carried`` results stand for their stages; ``ended(result)`` is called for each stage that ran to its end."""
    os.makedirs(logdir, exist_ok=True)
    cancel = threading.Event()
    lanes, results, lock = {}, list(carried), threading.Lock()
    for res in carried:
        say("[%s] %-10s %-9s (from an earlier part)" % (res.lane, res.name, res.status))
        if res.status == FAIL and res.name in ("static", "preflight", "manifest"):
            cancel.set()
    for st in [s for s in stages if s.name not in {r.name for r in carried}]:
        lanes.setdefault(st.lane, []).append(st)

    def work(lane_stages):
        for st in lane_stages:
            if cancel.is_set():
                res = Result(st.name, st.lane, CANCEL)
            else:
                try:
                    res = run_stage(st, cwd, env, logdir, runner, cancel, part)
                except Exception as exc:    # a lane thread that died would leave its stages out of the verdict
                    res = Result(st.name, st.lane, FAIL, note="the gate could not run it: %r" % (exc,))
                    res.interrupted = True
            with lock:
                results.append(res)
                if ended and res.status != CANCEL and not res.interrupted:
                    ended(res)
                say("[%s] %-10s %-9s %6.0fs%s" % (res.lane, res.name, res.status, res.seconds,
                                                   "  " + clip(res.note, 1500) if res.note else ""))
            if res.status == FAIL and res.name in ("static", "preflight", "manifest"):
                cancel.set()            # the remaining stages are reported as cancelled, not dropped

    threads = [threading.Thread(target=work, args=(s,)) for s in lanes.values()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for st in stages:
        if st.name not in {r.name for r in results}:
            results.append(Result(st.name, st.lane, FAIL, note="no result: its lane stopped"))
            results[-1].interrupted = True
    order = {st.name: i for i, st in enumerate(stages)}
    results.sort(key=lambda r: order.get(r.name, 99))
    return results


# ------------------------------------------------------------------------------------------------- stable ids

MACHINE_PATH = re.compile(r"/private/|/var/folders/|/tmp/|/Users/|/home/|0x[0-9a-f]{6,}|object at ")


def count_shaped_numbers(root):
    """Integers a parametrisation computed from a file count would take (browser files + 0..5): an id like
    ``[325]`` shifts whenever a test file is added, so a manifest must not name it."""
    n = len(glob.glob(os.path.join(root, "annzarro", "tests", "browser", "test_*.py")))
    return {str(n + k) for k in range(0, 6)}


def unstable_id_reason(test_id, root=None, counts=()):
    """Why a node id would not survive another checkout or the next added file, else None."""
    if "[" not in test_id:
        return None
    param = test_id[test_id.index("["):]
    if root and root in test_id:
        return "contains this checkout's path"
    if MACHINE_PATH.search(param):
        return "contains a machine path or an object address"
    if any(len(part) > 100 for part in param[1:-1].split("-")):
        return "a parameter id over 100 characters (pytest 9.2 renames it, 9.1 keeps it)"
    if param[1:-1] in counts:
        return "a bare number that follows a file count (give the parameter an explicit id)"
    return None


def unstable_ids(entries, root):
    counts = count_shaped_numbers(root)
    out = []
    for e in entries:
        why = unstable_id_reason(e["id"], root, counts)
        if why:
            out.append((e["id"], why))
    return out


# --------------------------------------------------------------------------------------------- stage definitions

THROTTLE_PLUGIN = "annzarro.tests.layers.cov_plugin"


def parse_throttle(value):
    """N of ``--cpu-throttle N`` as a float above 1, or a ValueError naming the problem."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError("--cpu-throttle needs a number above 1, got %r" % (value,))
    if not n > 1 or n == float("inf"):
        raise ValueError("--cpu-throttle needs a number above 1 (1 is off), got %s" % value)
    return n


def throttle_args(n):
    """The pytest arguments that slow the browser N times (none when n is unset)."""
    return ["-p", THROTTLE_PLUGIN, "--cpu-throttle", "%g" % n] if n else []


def pytest_cmd(py, *extra):
    return [py, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider"] + list(extra)


def lint_check(cap):
    def check(text):
        m = re.search(r"\((\d+) errors?, (\d+) warnings?\)", text)
        errors, warnings = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        if errors:
            return False, "%d lint errors" % errors
        if warnings > cap:
            return False, "%d lint warnings, cap %d" % (warnings, cap)
        return True, "%d warnings (cap %d)" % (warnings, cap)
    return check


CONSTRAINTS = os.path.join("constraints", "test-toolchain.txt")
_MARKER = re.compile(r'python_version\s*(<|>=)\s*"(\d+)\.(\d+)"')


def read_pins(root, python=None):
    """``{name: version}`` of the pins in constraints/test-toolchain.txt that apply to ``python`` (a (major, minor) tuple)."""
    python = python or sys.version_info[:2]
    pins = {}
    try:
        with open(os.path.join(root, CONSTRAINTS), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return pins
    for line in lines:
        line = line.split("#")[0].strip()
        if not line or "==" not in line:
            continue
        spec, _, marker = line.partition(";")
        name, _, version = spec.partition("==")
        m = _MARKER.search(marker)
        if m and not ((tuple(python) < (int(m.group(2)), int(m.group(3)))) == (m.group(1) == "<")):
            continue
        pins[name.strip().lower()] = version.strip()
    return pins


def toolchain_diffs(root, installed=None, python=None):
    """``[(name, installed or None, pinned)]``: where the interpreter running the gate differs from the pinned test toolchain."""
    import importlib.metadata as md

    def have(name):
        try:
            return md.version(name)
        except md.PackageNotFoundError:
            return None
    out = []
    for name, pinned in sorted(read_pins(root, python).items()):
        got = installed.get(name) if installed is not None else have(name)
        if got is not None and got != pinned:
            out.append((name, got, pinned))       # a package that is not installed at all is not a drift (playwright on the zarr 2 job)
    return out


def preflight(root):
    """Problems that make a gate meaningless (returns a list of messages)."""
    problems = []
    for rel in ("static/vendor", "node_modules"):
        if not os.path.exists(os.path.join(root, rel)):
            problems.append("%s is missing in this worktree" % rel)
    _, deleted = git(root, "ls-files", "-d")
    if deleted.strip():
        problems.append("tracked files are missing from the tree (swept?): " + ", ".join(deleted.split()[:5]))
    rc, _ = git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD")
    if rc == 0:
        problems.append("a merge is in progress")
    return problems


NODE_FAILED_FILE = re.compile(r"(annzarro/tests/js/[^\s:()]+\.test\.mjs):\d+")
NODE_SECTION = "failing tests:"


def node_failure_section(log_text, limit=80):
    """The lines of node's end-of-run "failing tests:" report (each failure with its message and stack), else []."""
    lines = log_text.splitlines()
    for i, line in enumerate(lines):
        if NODE_SECTION in line:
            return lines[i:i + limit]
    return []


def failed_node_suites(log_text):
    """The suite files that FAILED: the paths in node's "failing tests:" section only. A passing suite also prints stack
    paths (console.error of the code under test), and taking every path made nine passing suites look like failures."""
    seen, out = set(), []
    for m in NODE_FAILED_FILE.finditer("\n".join(node_failure_section(log_text, limit=100000))):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            out.append(m.group(1))
    return out


def node_stage(root, config):
    files = sorted(glob.glob(os.path.join(root, "annzarro", "tests", "js", "*.test.mjs")))
    base = ["node", "--max-semi-space-size=64", "--test"]
    return Stage("node", "B", base + ["--test-concurrency=%d" % config.get("node_test_concurrency", 8)]
                 + [os.path.relpath(f, root) for f in files], pytest_base=base, ids_from=failed_node_suites)


def ids_not_collected(text):
    """The ids ``--select-from`` listed as not collected (its message prints them indented, one per line)."""
    out, on = [], False
    for line in text.splitlines():
        if "were not collected" in line:
            on = True
        elif on and line.startswith("  ") and "::" in line:
            out.append(line.strip())
        elif on and not line.startswith("  "):
            on = False
    return out


def manifest_check(text):
    missing = ids_not_collected(text)
    if missing:
        short = lambda i: i if len(i) <= 200 else i[:160] + "...(%d characters)" % len(i)    # one id was 262,000 characters
        return False, "%d listed tests are not collected (renamed or unstable id; re-pick): %s%s" % (
            len(missing), "; ".join(short(i) for i in missing[:5]), " ..." if len(missing) > 5 else "")
    return True, None


def manifest_stage(py, manifest):
    """Every id the manifest lists must exist, checked by the controller in a collect-only run BEFORE any worker starts
    (an xdist worker that finds one missing crashes as an INTERNALERROR that hides the ids)."""
    def collect(lane, paths):
        return " ".join(shlex.quote(a) for a in [py, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                                                  "--select-from", "%s:%s" % (manifest, lane)] + paths)
    # the two collections run side by side (each imports the whole suite), each to its own file: interleaved output
    # would break the list of missing ids
    script = ('d=$(mktemp -d) || exit 2; %s >"$d/python" 2>&1 & p=$!; %s >"$d/browser" 2>&1; b=$?; wait $p; a=$?; '
              'cat "$d/python" "$d/browser"; rm -rf "$d"; [ $a -eq 0 ] && [ $b -eq 0 ]') % (
        collect("python", ["annzarro/tests", "--ignore=annzarro/tests/browser", "--ignore=annzarro/tests/e2e"]),
        collect("browser", ["annzarro/tests/browser", "annzarro/tests/e2e"]))
    return Stage("manifest", "B", ["sh", "-c", script], check=manifest_check)


def level_stages(level, root, config, options, py=None):
    py = py or sys.executable
    py310 = os.environ.get("ANNZARRO_GATE_PY310")
    logdir = options["logdir"]
    record = ["--durations-jsonl", os.path.join(logdir, "durations.jsonl")]
    lanes = config["lanes"]
    py_w, br_w = lanes["python"]["workers"], options.get("browser_workers") or lanes["browser"]["workers"]
    stages = []
    compile310 = Stage("compile310", "B", [py310 or "python3.10", "-m", "compileall", "-q", "annzarro"],
                      skip_reason=None if py310 else "no Python 3.10 (set ANNZARRO_GATE_PY310 to the ci310 python)")
    lint = Stage("lint", "B", ["npx", "eslint", "static/js", "annzarro/tests/js"],
                 check=lint_check(config["lint_warning_cap"]))
    if level == "L1":
        static_base = pytest_cmd(py, "--ignore=annzarro/tests/static/test_eslint.py")
        # -n 3: the pinned tooling tests start about twenty pytest processes between them (a third of the stage's time
        # under load), and the static scans read files; none shares state
        stages.append(Stage("static", "B", static_base + ["-n", "3", "annzarro/tests/static"] + STATIC_PINS,
                            pytest_base=static_base))
        stages.insert(0, manifest_stage(py, os.path.join(root, MANIFEST)))
        stages += [compile310, lint, node_stage(root, config)]
        manifest = os.path.join(root, MANIFEST)
        py_base = pytest_cmd(py)
        # a path argument is needed: without one pytest does not load tests/conftest.py before it parses the options
        stages.append(Stage("python", "B", pytest_cmd(py, "-n", str(py_w), "--select-from", manifest + ":python")
                            + record + ["annzarro/tests", "--ignore=annzarro/tests/browser",
                                        "--ignore=annzarro/tests/e2e"], pytest_base=py_base))
        stages.append(Stage("browser", "A", pytest_cmd(py, "-n", str(br_w), "--dist", lanes["browser"]["dist"],
                                                       "--select-from", manifest + ":browser") + record
                            + ["annzarro/tests/browser", "annzarro/tests/e2e"], pytest_base=py_base))
    elif level == "L3":
        py_base = pytest_cmd(py)
        stages.append(Stage("python", "B", pytest_cmd(py, "-n", str(py_w), "annzarro/tests",
                                                      "--ignore=annzarro/tests/browser",
                                                      "--ignore=annzarro/tests/e2e") + record, pytest_base=py_base))
        stages += [compile310, lint, node_stage(root, config)]
        stages.append(Stage("browser", "A", pytest_cmd(py, "-n", str(br_w), "--dist", lanes["browser"]["dist"],
                                                       "annzarro/tests/browser", "annzarro/tests/e2e") + record,
                            pytest_base=py_base))
    elif level == "L2":
        py_exe = (py310 or py) if options.get("py310") else py
        if options.get("py310") and not py310:
            raise SystemExit("--py310 needs ANNZARRO_GATE_PY310 (the ci310 python)")
        ids = read_l2_ids(root)
        # a Node suite file (a WIDE plan lists them all) is run by node: given to pytest it is "no match in any of
        # [<Package js>]", nothing is collected and the whole python lane fails
        node_ids = [i for i in ids if i.endswith(".test.mjs")]
        python_ids = [i for i in ids if not is_browser(i) and not i.endswith(".test.mjs")]
        browser_ids = [i for i in ids if is_browser(i)]
        if node_ids:
            base = ["node", "--max-semi-space-size=64", "--test"]
            stages.append(Stage("node", "B", base + ["--test-concurrency=%d" % config.get("node_test_concurrency", 8)] + node_ids,
                                pytest_base=base, ids_from=failed_node_suites))
        if python_ids:
            base = pytest_cmd(py_exe)
            stages.append(Stage("python", "B", pytest_cmd(py_exe, "-n", str(py_w)) + python_ids + record,
                                pytest_base=base))
        throttle = throttle_args(options.get("cpu_throttle"))
        if throttle and not browser_ids:
            raise SystemExit("--cpu-throttle slows browser pages and the L2 list has no browser test")
        if browser_ids:
            base = pytest_cmd(py_exe, *throttle)       # a failed id is rerun alone under the same throttle
            stages.append(Stage("browser", "A", pytest_cmd(py_exe, *(throttle + ["-n", str(br_w), "--dist",
                                                                                  lanes["browser"]["dist"]]))
                                + browser_ids + record, pytest_base=base))
    else:
        raise SystemExit("unknown level %s" % level)
    return stages


def is_browser(test_id):
    path = test_id.split("::")[0]
    return "/browser/" in "/" + path or "/e2e/" in "/" + path


def read_l2_ids(root):
    """Node ids or files from .gate/L2-plan.txt and .gate/L2-extra.txt (one per line, ``# reason`` after)."""
    ids = []
    for name in ("L2-plan.txt", "L2-extra.txt"):
        path = os.path.join(root, ".gate", name)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                entry = line.split(" #")[0].strip()
                if entry and not entry.startswith("#") and entry not in ids:
                    ids.append(entry)
    if not ids:
        raise SystemExit("L2: no tests listed (.gate/L2-plan.txt and .gate/L2-extra.txt are missing or empty)")
    return ids


# -------------------------------------------------------------------------------------------------------- levels

def gate_env(root):
    env = dict(os.environ)
    env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    home = env.get("ANNZARRO_HOME")
    if not home or os.path.abspath(home) == os.path.expanduser("~/.annzarro"):
        env["ANNZARRO_HOME"] = os.path.join(root, ".gate", "home")
    os.makedirs(env["ANNZARRO_HOME"], exist_ok=True)
    return env


def run_level(level, root, options=None, runner=subprocess_runner, say=say_now, ledger=True):
    """Run one level; returns (exit code, ledger entry)."""
    options = dict(options or {})
    if options.get("cpu_throttle"):
        if level != "L2":
            raise SystemExit("--cpu-throttle is for L2 and rerun only: %s runs plain (a throttled L1 or L3 is not the gate)"
                             % level)
        try:
            options["cpu_throttle"] = parse_throttle(options["cpu_throttle"])
        except ValueError as exc:
            raise SystemExit(str(exc))
    config = load_config(root)
    repeat = max(1, int(options.get("repeat") or 1)) if level == "L2" else 1
    workers = options.get("browser_workers") or config["lanes"]["browser"]["workers"]
    if workers < 1:
        raise SystemExit("--browser-workers needs a number of 1 or more")
    state = None
    if options.get("resume"):
        if repeat > 1:
            raise SystemExit("--resume finishes one run, not a --repeat")
        logdir, state = resumable(root, level, options["resume"])
    else:
        logdir = os.path.join(root, ".gate", "runs", "%s-%s" % (time.strftime("%Y%m%dT%H%M%S"), level))
        while os.path.exists(os.path.join(logdir, RUN_STATE)):        # two runs in one second keep apart
            logdir += "x"
    options["logdir"] = logdir
    head, diff = tree_id(root)
    started, load_start = time.time(), loadavg()
    say("gate %s on %s (%s, diff %s)" % (level, root, head[:10], diff))
    if options.get("cpu_throttle"):
        say("CPU THROTTLE %g: every browser page runs %gx slower; this is a throttled run, not a plain one"
            % (options["cpu_throttle"], options["cpu_throttle"]))
    problems = preflight(root)
    drift = toolchain_diffs(root)
    for name, got, pinned in drift:
        say("WARNING: %s %s here, %s pinned in %s: a result here can differ from CI's" % (name, got, pinned, CONSTRAINTS))
    results = []
    if problems:
        for p in problems:
            say("[B] preflight  FAIL  " + p)
        results.append(Result("preflight", "B", FAIL, note="; ".join(problems)))
    else:
        for n in range(repeat):
            if repeat > 1:
                say("-- repeat %d of %d" % (n + 1, repeat))
                options["logdir"] = os.path.join(logdir, "repeat%d" % (n + 1))
            stages = level_stages(level, root, config, options)
            if options.get("lane"):
                stages = [s for s in stages if s.lane == options["lane"]]
            carried, ended = [], None
            if repeat == 1:
                listed = read_l2_ids(root) if level == "L2" else None       # .gate/ is not part of the commit
                if state is None:
                    state = dict(level=level, head=head, clean=clean_tree(root), l2=listed, parts=[], stages={},
                                 finished=False)
                elif state["l2"] != listed:
                    raise SystemExit("--resume: the L2 test list is not the one the run started with")
                state["parts"].append(dict(ts=time.strftime("%Y-%m-%dT%H:%M:%S"), browser_workers=workers))
                if len(state["parts"]) > 1:
                    say("part %d of the run in %s; browser before it: %s"
                        % (len(state["parts"]), logdir, tally_line(browser_tally(logdir))))
                    carried = resume_stages(stages, state, logdir)
                save_state(logdir, state)

                def ended(res):
                    state["stages"][res.name] = dict(res.as_dict(), log=res.log, failed=res.failed)
                    save_state(logdir, state)
            results += run_lanes(stages, root, gate_env(root), options["logdir"], runner, say,
                                 part=len(state["parts"]) if state else 1, carried=carried, ended=ended)
        if repeat == 1:
            state["finished"] = not any(r.interrupted for r in results)
            save_state(logdir, state)
    wall = time.time() - started
    parts = len(state["parts"]) if state else 1
    failed = [r for r in results if r.status == FAIL]
    result = PASS if not failed else FAIL
    entry = dict(ts=time.strftime("%Y-%m-%dT%H:%M:%S"), level=level, worktree=root, head=head, diff=diff,
                 manifest=manifest_version(root), wall=round(wall, 1), result=result,
                 stages=[r.as_dict() for r in results], load_start=load_start, load_end=loadavg(),
                 failed=[dict(id=i, label=lab) for r in results for i, lab in r.failed],
                 skipped=[r.name for r in results if r.status == SKIP],
                 toolchain_drift=["%s %s (pinned %s)" % d for d in drift])
    if options.get("lane"):
        entry["lane"] = options["lane"]
    if "browser" in [r.name for r in results]:
        entry["browser_workers"] = workers
    if parts > 1:
        entry.update(parts=state["parts"], run=logdir)
    if options.get("repeat"):
        entry["repeat"] = options["repeat"]
    if options.get("cpu_throttle"):
        entry["cpu_throttle"] = options["cpu_throttle"]
    if ledger:
        append_ledger(entry)
    report(level, results, wall, say, options.get("lane"))
    if parts > 1:
        say("This verdict is put together from %d parts (%s); the seconds are the last part's." % (parts, logdir))
    if state and not state["finished"]:
        say("UNFINISHED: a stage was stopped before its end. What is left runs with: gate %s --resume %s (same commit, "
            "clean tree)" % (level, logdir))
    return (0 if result == PASS else 1), entry


def report(level, results, wall, say, lane=None):
    for r in results:
        if r.status == FAIL:
            say("")
            say("---- %s failed%s" % (r.name, " (" + clip(r.note, 1500) + ")" if r.note else ""))
            for i, lab in r.failed:
                say("  %s  [%s]" % (clip(i, 300), lab))
            excerpt = node_failure_section(read_log(r.log), 60) if r.name == "node" and r.log else []
            if excerpt:
                say("  node's report of the failures (full log: %s):" % r.log)
                for line in excerpt:
                    say("    " + clip(line))
            if not r.failed and not excerpt and r.log:
                say("  last lines of %s:" % r.log)
                for line in read_log(r.log).splitlines()[-15:]:
                    say("    " + clip(line))
    skipped = [r for r in results if r.status == SKIP]
    for r in skipped:
        say("WARNING: stage %s skipped: %s" % (r.name, r.note))
    verdict = "PASS" if not any(r.status == FAIL for r in results) else "FAIL"
    say("GATE %s: %s in %.0fs" % (level, verdict, wall))
    if level == "L1" and wall > BUDGET_P90_S:
        say("WARNING: L1 %stook %.0fs, over the %ds limit (%s)"
            % (LANE_JOBS[lane] + " " if lane else "", wall, BUDGET_P90_S,
               "slow machine or load?" if lane else "machine load? run `gate budget`"))


# ------------------------------------------------------------------------------------------ rerun, status, budget

def cmd_rerun(root, ids, repeat, origin, runner=subprocess_runner, say=say_now, cpu_throttle=None):
    if cpu_throttle:
        try:
            cpu_throttle = parse_throttle(cpu_throttle)
        except ValueError as exc:
            raise SystemExit(str(exc))
        if not any(is_browser(i) for i in ids):
            raise SystemExit("--cpu-throttle slows browser pages and none of the ids is a browser test")
        say("CPU THROTTLE %g: every browser page runs %gx slower; this is a throttled run, not a plain one"
            % (cpu_throttle, cpu_throttle))
    env = gate_env(root)
    logdir = os.path.join(root, ".gate", "runs", "%s-rerun" % time.strftime("%Y%m%dT%H%M%S"))
    os.makedirs(logdir, exist_ok=True)
    config = load_config(root)
    py = sys.executable
    passed = 0
    node_ids = [i for i in ids if i.endswith(".test.mjs")]
    py_ids = [i for i in ids if not i.endswith(".test.mjs")]
    for n in range(repeat):
        browser = any(is_browser(i) for i in py_ids)
        extra = ["-n", str(config["lanes"]["browser"]["workers"] if browser else 1)] if len(py_ids) > 1 else []
        stages = []
        if py_ids:
            stages.append(Stage("rerun", "B", pytest_cmd(py, *throttle_args(cpu_throttle)) + extra + list(py_ids)))
        if node_ids:        # a Node suite file is run by node, not collected by pytest
            stages.append(Stage("rerun-node", "B", ["node", "--max-semi-space-size=64", "--test"] + node_ids))
        ok = True
        for stage in stages:
            log = os.path.join(logdir, "%s%d.log" % (stage.name, n))
            rc = runner(stage, root, env, log, threading.Event())
            if rc != 0:
                ok = False
                text = read_log(log)
                excerpt = node_failure_section(text, 40) if stage.name == "rerun-node" else []
                for line in (excerpt or text.splitlines()[-25:]):
                    say("    " + clip(line))
                say("    (full log: %s)" % log)
        passed += ok
        say("run %d of %d: %s" % (n + 1, repeat, "pass" if ok else "FAIL"))
    head, diff = tree_id(root)
    append_ledger(dict(ts=time.strftime("%Y-%m-%dT%H:%M:%S"), level="rerun", origin=origin, worktree=root, head=head,
                       diff=diff, ids=list(ids), repeat=repeat, passed=passed,
                       result=PASS if passed == repeat else FAIL, **({"cpu_throttle": cpu_throttle} if cpu_throttle else {})))
    say("%d of %d runs passed%s" % (passed, repeat, "" if passed == repeat else "  (not green: a flake suspect that fails"
                                                    " is a race until shown otherwise)"))
    return 0 if passed == repeat else 1


def cmd_status(root, say=say_now):
    head, diff = tree_id(root)
    rows = [r for r in read_ledger() if r.get("worktree") == root and r.get("head") == head and r.get("diff") == diff]
    say("tree %s diff %s: %d ledger entries" % (head[:10], diff, len(rows)))
    for r in rows:
        stages = " ".join("%s=%s" % (s["name"], s["status"]) for s in r.get("stages", []))
        extra = "wall=%ss manifest=%s %s" % (r["wall"], r.get("manifest"), stages) if "wall" in r else \
            "%s x%s passed %s" % (",".join(r.get("ids", [])), r.get("repeat"), r.get("passed"))
        if r.get("lane"):
            extra += " lane=%s only" % r["lane"]
        if r.get("cpu_throttle"):
            extra += " cpu_throttle=%g" % r["cpu_throttle"]
        if r.get("parts"):
            extra += " parts=%d" % len(r["parts"])
        say("%s %s %s %s" % (r["ts"], r["level"], r["result"], extra))
    for logdir, state in unfinished_runs(root):
        if state["head"] == head:
            tally = browser_tally(logdir)
            say("UNFINISHED %s run %s: stages ended: %s; browser %s"
                % (state["level"], logdir, ", ".join("%s=%s" % (n, s["status"]) for n, s in state["stages"].items())
                   or "none", tally_line(tally)))
            for i, error in tally["failed"].items():
                say("  failed: %s  %s" % (clip(i, 300), clip((error.strip().splitlines() or [""])[-1], 200)))
            for i in tally["running"]:
                say("  was running when it stopped: %s" % clip(i, 300))
    return 0 if rows else 1


def percentile(values, q):
    values = sorted(values)
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def budget_verdict(walls):
    """(ok, median, p90) over the wall seconds given."""
    med, p90 = statistics.median(walls), percentile(walls, 0.9)
    return (med <= BUDGET_MEDIAN_S and p90 <= BUDGET_P90_S), med, p90


def cmd_budget(root, say=say_now):
    version = manifest_version(root)
    rows = [r for r in read_ledger() if r.get("level") == "L1" and r.get("manifest") == version and not r.get("lane")
            and not r.get("parts")][-BUDGET_RUNS:]
    if len(rows) < 5:
        say("budget: %d L1 runs of manifest %s in the ledger; need at least 5" % (len(rows), version))
        return 2
    ok, med, p90 = budget_verdict([r["wall"] for r in rows])
    say("budget over %d runs: median %.0fs (limit %d), p90 %.0fs (limit %d): %s"
        % (len(rows), med, BUDGET_MEDIAN_S, p90, BUDGET_P90_S, "OK" if ok else "OVER: re-pick with a smaller budget"))
    return 0 if ok else 1


# ------------------------------------------------------------------------------------------------- flake ledger

FLAKE_STATUSES = ("open", "not reproduced")      # or "fixed <sha>"


def flakes_path():
    return os.environ.get("ANNZARRO_FLAKES") or os.path.expanduser("~/.annzarro-bench-master/flakes.jsonl")


def read_flakes():
    try:
        with open(flakes_path(), encoding="utf-8") as fh:
            return [json.loads(ln) for ln in fh if ln.strip()]
    except OSError:
        return []


def valid_flake_status(status):
    return status in FLAKE_STATUSES or bool(re.fullmatch(r"fixed [0-9a-f]{7,40}", status or ""))


def add_flake(test, commit, level, status="open", load=None, log=None, note=None, ts=None):
    """Append one ledger line: test, commit, level, load average, log path, status (open | fixed <sha> | not reproduced)."""
    if not valid_flake_status(status):
        raise SystemExit("flake status must be open, not reproduced, or fixed <sha>, not %r" % status)
    row = dict(ts=ts or time.strftime("%Y-%m-%dT%H:%M:%S"), test=test, commit=commit, level=level, load=load,
               log=log, status=status, note=note)
    path = flakes_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(row, sort_keys=True) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    return row


def open_flakes(rows):
    """The latest line per test decides its status; the open ones."""
    latest = {}
    for r in rows:
        latest[r["test"]] = r
    return [r for r in latest.values() if r["status"] == "open"]


def evictions(rows, l1_ids):
    """Tests in L1 with two ledger entries (any status) in the rows given: they leave L1 (design 6.4)."""
    seen = {}
    for r in rows:
        seen[r["test"]] = seen.get(r["test"], 0) + 1
    return sorted(t for t, n in seen.items() if n >= 2 and t in l1_ids)


def cmd_flake(args, say=say_now):
    if args.action == "add":
        row = add_flake(args.test, args.commit, args.level, args.status, args.load, args.log, args.note)
        say("ledger %s: %s %s" % (flakes_path(), row["test"], row["status"]))
        return 0
    rows = read_flakes()
    for r in (rows if args.all else open_flakes(rows)):
        say("%s  %-14s %s  [%s %s] %s" % (r["ts"], r["status"], r["test"], r["level"], str(r["commit"])[:10],
                                         r.get("note") or ""))
    return 0


# --------------------------------------------------------------------------------------- provisional L1 manifest

def provisional_manifest(rows, browser_files, browser_seconds, budgets, browser_ids):
    """The provisional L1: Python by duration cut (cheapest first until the lane budget), a hand list of browser files.

    ``rows`` are durations.jsonl records. Tests that passed or failed (a red test stays in: dropping it would hide a regression), outside the browser, e2e, js-suite and static
    trees (those run in their own stages), at most ``max_test_s`` each, and not ``integration/`` subprocess tests.
    """
    skip_dirs = ("annzarro/tests/browser/", "annzarro/tests/e2e/", "annzarro/tests/static/", "annzarro/tests/integration/")
    skip_files = ("annzarro/tests/js/test_js_suites.py",)
    best = {}
    for r in rows:
        if r["outcome"] not in ("passed", "failed") or r["nodeid"].startswith(skip_dirs) or r["nodeid"].split("::")[0] in skip_files:
            continue
        best.setdefault(r["nodeid"], []).append(r["total"])
    costs = sorted(((statistics.median(v), k) for k, v in best.items()))
    budget, used, python = budgets["python_worker_seconds"], 0.0, []
    for cost, nodeid in costs:
        if cost > budgets["max_test_s"] or used + cost > budget:
            break
        used += cost
        python.append(dict(id=nodeid, seconds=round(cost, 3), reason="fill"))
    python.sort(key=lambda e: e["id"])
    browser = []
    for f in browser_files:
        ids = browser_ids.get(f, [])
        each = round(browser_seconds.get(f, 10.0) / max(1, len(ids)), 3)
        browser += [dict(id=i, seconds=each, reason="hand") for i in ids]
    browser.sort(key=lambda e: e["id"])
    return {"version": 1, "provisional": True, "budgets": budgets,
            "python_planned_seconds": round(used, 1), "lanes": {"python": python, "browser": browser}}


def write_manifest(path, manifest):
    """One test per line (a re-pick reads as a diff); reasons: fill = cheapest first, hand = hand-listed file."""
    head = {k: v for k, v in manifest.items() if k != "lanes"}
    lanes = []
    for name, entries in manifest["lanes"].items():
        rows = ",\n".join("   " + json.dumps(e, sort_keys=True) for e in entries)
        lanes.append('  %s: [\n%s\n  ]' % (json.dumps(name), rows))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{\n" + "".join(" %s: %s,\n" % (json.dumps(k), json.dumps(v)) for k, v in head.items()))
        fh.write(' "lanes": {\n' + ",\n".join(lanes) + "\n }\n}\n")


def cmd_l1_provisional(root, durations, say=say_now):
    rows = []
    with open(durations, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
    config = load_config(root)
    # only tests the tree collects now: a recording from another checkout or an older tree names ids that are gone
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                          "annzarro/tests", "--ignore=annzarro/tests/browser", "--ignore=annzarro/tests/e2e"],
                         cwd=root, capture_output=True, text=True, env=gate_env(root))
    collected = {ln.strip() for ln in out.stdout.splitlines() if "::" in ln}
    stale = sum(1 for r in rows if r["nodeid"] not in collected)
    rows = [r for r in rows if r["nodeid"] in collected]
    if stale:
        say("%d recorded tests are no longer collected (renamed, deleted, or another checkout's ids): left out" % stale)
    hand = config.get("provisional_browser_files", [])
    with open(os.path.join(root, "annzarro", "tests", "browser", "durations.json"), encoding="utf-8") as fh:
        file_seconds = json.load(fh)
    py = sys.executable
    ids = {}
    out = subprocess.run([py, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"] + hand,
                         cwd=root, capture_output=True, text=True, env=gate_env(root))
    for line in out.stdout.splitlines():
        if "::" in line:
            ids.setdefault(line.split("::")[0], []).append(line.strip())
    missing = [f for f in hand if f not in ids]
    if missing:
        say("provisional browser files with no tests: %s" % missing)
        return 1
    budgets = dict(python_worker_seconds=config["lanes"]["python"]["workers"] * 250, max_test_s=3.0)
    manifest = provisional_manifest(rows, hand, file_seconds, budgets, ids)
    bad = [x for lane in manifest["lanes"].values() for x in unstable_ids(lane, root)]
    if bad:
        # a test whose id is not stable cannot be listed: it stays out and is named, to be fixed (explicit ids=)
        dropped = {i for i, _ in bad}
        for name in manifest["lanes"]:
            manifest["lanes"][name] = [e for e in manifest["lanes"][name] if e["id"] not in dropped]
        for i, why in bad:
            say("NOT LISTED (unstable id, %s): %s" % (why, i))
    path = os.path.join(root, MANIFEST)
    write_manifest(path, manifest)
    say("wrote %s: %d python, %d browser tests" % (path, len(manifest["lanes"]["python"]),
                                                    len(manifest["lanes"]["browser"])))
    return 0


# ----------------------------------------------------------------------------------- the real pick (S4)

DEFAULT_MAP = os.path.expanduser("~/.annzarro-bench-master/testmap/current.sqlite")


def pick_settings(root):
    cfg = load_config(root).get("l1_pick", {})
    return dict(dict(budget_worker_seconds={"browser": 900, "python": 1200}, load_factor=1.0, node_factor=0.25, churn_cap=10,
                     churn_since=None, default_open_s=3.0, pins={}), **cfg)


def churn_of(root, since):
    if not since:
        return {}
    rc, out = git(root, "log", "--name-only", "--format=%x00", "%s..HEAD" % since)
    from annzarro.tests.layers import l1 as l1lib
    return l1lib.churn_counts(out) if rc == 0 else {}


def lane_universe(root, tm, lane, durations, settings, root_for_ids):
    from annzarro.tests.layers import l1 as l1lib
    flaky = {r["test"] for r in open_flakes(read_flakes())}
    counts = count_shaped_numbers(root_for_ids)

    def skip(nodeid):
        return unstable_id_reason(nodeid, root_for_ids, counts) is not None
    return l1lib.universe(tm, lane, durations, node_factor=settings["node_factor"], excluded=flaky,
                          churn=churn_of(root, settings.get("churn_since")), churn_cap=settings["churn_cap"], skip=skip)


def load_durations_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except OSError:
        raise SystemExit("no durations file %s (build it: gate l1 durations --cov DIR --jsonl FILE --out FILE)" % path)


def cmd_l1(root, args, say=say_now):
    """gate l1 pick | curve | check | evict | rename | durations."""
    sys.path.insert(0, root)
    from annzarro.tests.layers import l1 as l1lib, pick as pk, testmap
    settings = pick_settings(root)
    map_path = args.map or DEFAULT_MAP
    dur_path = args.durations or os.path.join(os.path.dirname(map_path), "durations.json")
    manifest_path = os.path.join(root, MANIFEST)
    if args.action == "durations":
        data = l1lib.build_durations(args.cov, args.jsonl)
        out = args.out or dur_path
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(data, fh, sort_keys=True)
        by_src = {}
        for v in data.values():
            by_src[v["src"]] = by_src.get(v["src"], 0) + 1
        say("wrote %s: %d tests (%s)" % (out, len(data), ", ".join("%s %d" % kv for kv in sorted(by_src.items()))))
        return 0
    factor = float(settings.get("load_factor", 1.0))
    # the config budgets are measured time at the usual load; the picker spends planned seconds (the durations file's)
    budgets = {lane: round(v / factor, 1) for lane, v in settings["budget_worker_seconds"].items()}
    for item in args.budget:                    # --budget lane=planned worker seconds, as given
        lane, _, val = item.partition("=")
        budgets[lane] = float(val)
    durations = load_durations_file(dur_path)
    measured_open, default_open = l1lib.open_costs(args.jsonl, settings["default_open_s"]) if args.jsonl else ({}, settings["default_open_s"])
    pins = settings.get("pins", {})
    with testmap.TestMap(map_path) as tm:
        commit = tm.meta.get("map_commit")
        universes = {lane: lane_universe(root, tm, lane, durations, settings, root) for lane in ("browser", "python")}
    if args.action in ("pick", "curve", "evict"):
        gone = [p for p in pins if not any(p in u.tests for u in universes.values())]
        if gone:
            raise SystemExit("pins that are not pickable tests (renamed, removed, skipped, an open flake or an unstable id): %s"
                             % "; ".join(gone))
    if args.action == "check":
        with open(manifest_path, encoding="utf-8") as fh:
            man = pk.loads(fh.read())
        every = {}
        for u in universes.values():
            every.update(u.tests)
        problems = pk.check(man, every)
        for lane, entries in man["lanes"].items():
            bad = unstable_ids(entries["tests"], root)
            problems += ["%s: unstable id %s (%s)" % (lane, i, why) for i, why in bad]
        for p in problems:
            say("PROBLEM " + p)
        say("%s: %d problems" % (MANIFEST, len(problems)))
        return 1 if problems else 0
    results = {}
    for lane, uni in universes.items():
        opens = l1lib.lane_open_costs(uni, measured_open, default_open)
        if args.action == "pick":
            results[lane] = l1lib.pick_lane(uni, budgets[lane], opens, pins=pins, fill=(lane == "python"),
                                            second_pass=(lane != "python"),
                                            crumb_seconds=float(settings.get("crumb_worker_seconds", {}).get(lane, 0)))
        elif args.action == "curve":
            say("lane %s: budget(worker s) used coverage" % lane)
            for b in (60, 120, 240, 480, 900, 1200, 1800, 3600):
                r = l1lib.pick_lane(uni, b, opens, pins=pins, fill=False)
                say("  %6d %8.0f %6.1f%%  by language %s" % (b, r.seconds, 100 * r.coverage,
                                                           {k: round(100 * v, 1) for k, v in r.by_language.items()}))
        for k in ("dropped", "no_duration", "failed_in_map_run"):
            say("  %s %s: %s" % (lane, k, uni.info[k] if k != "failed_in_map_run" else len(uni.info[k])))
    if args.action == "curve":
        return 0
    if args.action == "pick":
        cliffs = {lane: pk.cliff_problem(r) for lane, r in results.items() if lane == "python"}
        cliffs = {lane: msg for lane, msg in cliffs.items() if msg}
        for lane, msg in cliffs.items():
            say("%s: %s" % (lane, msg))
        if cliffs and not args.allow_cliff:
            say("REFUSED: %s not written (--allow-cliff writes it anyway)" % os.path.basename(MANIFEST))
            return 1
        meta = dict(map_commit=commit, durations=os.path.basename(dur_path), budgets_worker_seconds=budgets, load_factor=factor,
                    node_factor=settings["node_factor"], churn_since=settings.get("churn_since"))
        man = pk.manifest(results, meta)
        with open(manifest_path, "w", encoding="utf-8") as fh:
            fh.write(pk.dumps(man))
        for lane, r in results.items():
            say("%s: %d tests, %.0f of %.0f worker s planned, weighted coverage %.1f%% %s"
                % (lane, len(r.picks), r.seconds, r.budget, 100 * r.coverage,
                   {k: round(100 * v, 1) for k, v in r.by_language.items()}))
        return 0
    with open(manifest_path, encoding="utf-8") as fh:
        man = pk.loads(fh.read())
    if args.action == "evict":
        lanes = {}
        for lane, uni in universes.items():
            gone = [i for i in args.args if any(t["id"] == i for t in man["lanes"][lane]["tests"])]
            if gone:
                lanes[lane] = pk.evict(uni.tests, man, lane, gone, weights=uni.weights,
                                       open_cost=l1lib.lane_open_costs(uni, measured_open, default_open),
                                       fill=(lane == "python"), second_pass=(lane != "python"))
        if not lanes:
            say("none of those ids is in the manifest")
            return 1
        for lane, r in lanes.items():
            man["lanes"][lane] = pk.manifest({lane: r})["lanes"][lane]
            say("%s: evicted, %d tests, %.0f s planned" % (lane, len(r.picks), r.seconds))
    elif args.action == "rename":
        if len(args.args) % 2:
            raise SystemExit("rename takes OLD NEW pairs")
        man = pk.rename(man, dict(zip(args.args[::2], args.args[1::2])))
    with open(manifest_path, "w", encoding="utf-8") as fh:
        fh.write(pk.dumps(man))
    return 0


# -------------------------------------------------------------------------------------------------------- main

def default_map():
    return os.environ.get("ANNZARRO_TESTMAP") or os.path.expanduser("~/.annzarro-bench-master/testmap/current.sqlite")


def green_l1_ids(root):
    """Ids of the L1 manifest when an L1 run of this exact tree passed (the ledger line says so): L2 need not repeat them.
    A run of one lane only (``--lane``) left the other lane's ids unrun, so it does not count."""
    head, diff = tree_id(root)
    if not any(e.get("level") == "L1" and e.get("result") == PASS and not e.get("lane") and e.get("head") == head
               and e.get("diff") == diff and e.get("worktree") == root for e in read_ledger()):
        return set()
    try:
        with open(os.path.join(root, MANIFEST), encoding="utf-8") as fh:
            lanes = json.load(fh).get("lanes", {})
    except (OSError, ValueError):
        return set()
    return {(e["id"] if isinstance(e, dict) else e) for entries in lanes.values() for e in entries}


def _layers(root):
    if root not in sys.path:
        sys.path.insert(0, root)


def cmd_plan(root, args, say=say_now):
    _layers(root)
    from annzarro.tests.layers import plan as planner
    map_path = args.map or default_map()
    if not os.path.exists(map_path):
        say("gate plan: no test map at %s. Pull one (gate map pull <file or CI run id>) or build one (gate map build)." % map_path)
        return 2
    plan = planner.make_plan(root, map_path, base=args.base, budget=args.budget, skip=green_l1_ids(root),
                             declared=args.declare or [])
    say(plan.render())
    out = planner.write_plan(plan, root, "map %s, base %s" % (os.path.basename(os.path.realpath(map_path)), args.base or "map commit"))
    say("wrote " + out + " (gate L2 runs it plus .gate/L2-extra.txt)")
    return 0


def cmd_map(root, args, say=say_now):
    _layers(root)
    from annzarro.tests.layers import testmap
    if args.action == "build":
        say(json.dumps(testmap.build(args.args, args.out, root)))
        return 0
    if args.action == "pull":
        say(testmap.pull(args.args[0]))
        return 0
    path = args.args[0] if args.args else default_map()
    info = testmap.staleness(path, root, None if args.no_collect else testmap.collect_current_tests(root))
    say(testmap.format_info(info))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="gate.py", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for level in ("L1", "L2", "L3"):
        p = sub.add_parser(level)
        p.add_argument("worktree", nargs="?")
        p.add_argument("--repeat", type=int, default=None)
        p.add_argument("--py310", action="store_true")
        if level == "L1":
            p.add_argument("--lane", choices=("A", "B"), help="run one lane only (A: browser, B: the rest)")
        p.add_argument("--cpu-throttle", type=float, default=None, metavar="N",
                       help="L2 only: slow every browser page N times (N > 1); recorded in the log and the ledger")
        p.add_argument("--resume", nargs="?", const="latest", default=None, metavar="RUNDIR",
                       help="finish a killed or timed-out run of this level (default: the latest unfinished one)")
        p.add_argument("--browser-workers", type=int, default=None, metavar="N",
                       help="browser lane workers (default: config.json); recorded in the ledger")
    p = sub.add_parser("rerun")
    p.add_argument("ids", nargs="+")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--from", dest="origin", default=None)
    p.add_argument("--worktree")
    p.add_argument("--cpu-throttle", type=float, default=None, metavar="N",
                   help="slow every browser page N times (N > 1); recorded in the log and the ledger")
    for name in ("status", "budget"):
        p = sub.add_parser(name)
        p.add_argument("worktree", nargs="?")
    p = sub.add_parser("flake")
    p.add_argument("action", choices=["add", "list"])
    p.add_argument("--test")
    p.add_argument("--commit", default="")
    p.add_argument("--level", default="L1")
    p.add_argument("--status", default="open")
    p.add_argument("--load", type=float, default=None)
    p.add_argument("--log", default=None)
    p.add_argument("--note", default=None)
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("plan")
    p.add_argument("worktree", nargs="?")
    p.add_argument("--base")
    p.add_argument("--budget", type=int, default=900)
    p.add_argument("--map")
    p.add_argument("--declare", action="append", help="a reason the change is WIDE (LINUX-SENSITIVE: why; schema change)")
    p = sub.add_parser("map")
    p.add_argument("action", choices=["build", "pull", "info"])
    p.add_argument("args", nargs="*")
    p.add_argument("--out", help="build: the map file to write")
    p.add_argument("--worktree")
    p.add_argument("--no-collect", action="store_true", help="info: skip the pytest collection")
    p = sub.add_parser("l1")
    p.add_argument("action", choices=["provisional", "pick", "curve", "check", "evict", "rename", "durations"])
    p.add_argument("args", nargs="*", help="evict: test ids; rename: OLD NEW pairs")
    p.add_argument("--durations", help="provisional: a recorder jsonl; pick: the durations.json (default: next to the map)")
    p.add_argument("--map", help="the coverage map (default: ~/.annzarro-bench-master/testmap/current.sqlite)")
    p.add_argument("--budget", action="append", default=[], metavar="LANE=WORKER_SECONDS")
    p.add_argument("--allow-cliff", action="store_true",
                   help="pick even when a lane's budget sits within 5%% above where its greedy part completes")
    p.add_argument("--cov", action="append", default=[], help="durations: a coverage shard folder (wall_s)")
    p.add_argument("--jsonl", action="append", default=[], help="durations: a recorder durations.jsonl (uninstrumented)")
    p.add_argument("--out", help="durations: the file to write")
    p.add_argument("--worktree")
    args = parser.parse_args(argv)
    if args.cmd in ("L1", "L2", "L3"):
        if args.cpu_throttle is not None and args.cmd != "L2":
            parser.error("--cpu-throttle is for L2 and rerun only: %s runs plain" % args.cmd)
        if args.cpu_throttle is not None:
            try:
                parse_throttle(args.cpu_throttle)
            except ValueError as exc:
                parser.error(str(exc))
        code, _ = run_level(args.cmd, resolve_root(args.worktree),
                            dict(repeat=args.repeat, py310=args.py310, cpu_throttle=args.cpu_throttle,
                                 lane=getattr(args, "lane", None),
                                 resume=args.resume, browser_workers=args.browser_workers))
        return code
    if args.cmd == "rerun":
        if args.cpu_throttle is not None:
            try:
                parse_throttle(args.cpu_throttle)
            except ValueError as exc:
                parser.error(str(exc))
        return cmd_rerun(resolve_root(args.worktree), args.ids, args.repeat, args.origin, cpu_throttle=args.cpu_throttle)
    if args.cmd == "status":
        return cmd_status(resolve_root(args.worktree))
    if args.cmd == "budget":
        return cmd_budget(resolve_root(args.worktree))
    if args.cmd == "flake":
        if args.action == "add" and not args.test:
            parser.error("flake add needs --test")
        return cmd_flake(args)
    if args.cmd == "plan":
        return cmd_plan(resolve_root(args.worktree), args)
    if args.cmd == "map":
        if args.action == "build" and (not args.out or not args.args):
            parser.error("map build needs --out FILE and one or more shard folders")
        if args.action == "pull" and len(args.args) != 1:
            parser.error("map pull takes one argument: a .sqlite[.gz] file or a CI run id")
        return cmd_map(resolve_root(args.worktree), args)
    if args.cmd == "l1":
        if args.action == "provisional":
            if not args.durations:
                parser.error("l1 provisional needs --durations FILE")
            return cmd_l1_provisional(resolve_root(args.worktree), args.durations)
        return cmd_l1(resolve_root(args.worktree), args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
