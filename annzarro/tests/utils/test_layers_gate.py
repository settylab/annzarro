"""scripts/gate.py with the stage commands replaced by fakes: exit codes, fail-fast on static, both lanes reported,
classification labels, ledger contents, the tree hash, and the budget arithmetic. No test, browser or node runs here."""
import importlib.util
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "gate.py"


@pytest.fixture(scope="module")
def gate():
    if not SCRIPT.exists():
        pytest.skip("scripts/ is not part of this tree")
    spec = importlib.util.spec_from_file_location("gate_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(root, *args):
    subprocess.run(["git", "-C", str(root)] + list(args), check=True, capture_output=True)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A throwaway git worktree shaped like the repo as far as the gate looks: config, manifest, vendor, modules."""
    root = tmp_path / "wt"
    (root / "annzarro/tests/layers").mkdir(parents=True)
    (root / "annzarro/tests/js").mkdir(parents=True)
    (root / "static/vendor").mkdir(parents=True)
    (root / "node_modules").mkdir()
    (root / "annzarro/tests/js/a.test.mjs").write_text("")
    (root / "annzarro/tests/layers/config.json").write_text((REPO / "annzarro/tests/layers/config.json").read_text())
    (root / "annzarro/tests/layers/l1.json").write_text(json.dumps({"lanes": {"python": [], "browser": []}}))
    (root / "a.txt").write_text("one\n")
    _git(root, "init", "-q")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    monkeypatch.setenv("ANNZARRO_GATE_LEDGER", str(tmp_path / "ledger.jsonl"))
    monkeypatch.setenv("ANNZARRO_GATE_PY310", "python3.10")
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    return root


class Fake(object):
    """A runner: ``plan[name]`` is (rc, log text); a callable plan entry gets the call count. Records every call."""

    def __init__(self, plan, block_on_cancel=()):
        self.plan, self.calls, self.block = plan, [], set(block_on_cancel)

    def __call__(self, stage, cwd, env, log_path, cancel):
        self.calls.append(stage.name + ":" + (stage.argv[-1] if stage.name.endswith("rerun") else ""))
        if stage.name in self.block:
            cancel.wait(5)
            return None if cancel.is_set() else 0
        entry = self.plan.get(stage.name, (0, ""))
        if callable(entry):
            entry = entry(len([c for c in self.calls if c.startswith(stage.name)]))
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        Path(log_path).write_text(entry[1])
        return entry[0]


def by_name(entry):
    return {s["name"]: s for s in entry["stages"]}


def test_all_green_exits_zero_and_writes_a_ledger_line(gate, tree, tmp_path):
    code, entry = gate.run_level("L1", str(tree), runner=Fake({}), say=lambda *_: None)
    assert code == 0 and entry["result"] == "PASS"
    assert [s["name"] for s in entry["stages"]] == ["manifest", "static", "compile310", "lint", "node", "python", "browser"]
    lines = (tmp_path / "ledger.jsonl").read_text().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["level"] == "L1" and row["worktree"] == str(tree) and len(row["head"]) == 40
    assert row["manifest"] == gate.manifest_version(str(tree)) and row["failed"] == []
    assert {"wall", "load_start", "load_end", "diff", "ts", "stages"} <= set(row)


def test_one_lane_runs_only_its_stages_and_the_two_lanes_make_the_whole_gate(gate, tree, tmp_path):
    ran = {}
    for lane in ("A", "B"):
        code, entry = gate.run_level("L1", str(tree), dict(lane=lane), runner=Fake({}), say=lambda *_: None)
        assert code == 0 and entry["lane"] == lane
        ran[lane] = [s["name"] for s in entry["stages"]]
    assert ran == {"A": ["browser"], "B": ["manifest", "static", "compile310", "lint", "node", "python"]}


@pytest.mark.parametrize("lane, name", [("A", "L1 job A (browser) took 601s"), ("B", "L1 job B (static, Node, Python) took 601s"),
                                        (None, "L1 took 601s")])
def test_the_over_limit_warning_names_the_job(gate, lane, name):
    said = []
    gate.report("L1", [], 601.0, said.append, lane)
    assert [line for line in said if line.startswith("WARNING")][0].startswith("WARNING: %s, over the 600s limit" % name)
    said.clear()
    gate.report("L1", [], 599.0, said.append, lane)
    assert not [line for line in said if line.startswith("WARNING")]


def test_both_lanes_are_reported_when_both_fail(gate, tree):
    plan = {"lint": (1, "x\n✖ 3 problems (3 errors, 0 warnings)\n"), "browser": (1, "FAILED t/browser/test_b.py::test_x - boom\n")}
    out = []
    code, entry = gate.run_level("L1", str(tree), runner=Fake(plan), say=out.append)
    assert code == 1
    stages = by_name(entry)
    assert stages["lint"]["status"] == "FAIL" and stages["browser"]["status"] == "FAIL"
    assert stages["node"]["status"] == "PASS" and stages["python"]["status"] == "PASS"     # lane B went on past lint
    assert any("t/browser/test_b.py::test_x" in line for line in out)


def test_a_failed_static_stage_stops_the_other_lane_and_the_rest_of_its_own(gate, tree):
    fake = Fake({"static": (1, "FAILED a/test_s.py::test_one - x\n")}, block_on_cancel=("browser",))
    code, entry = gate.run_level("L1", str(tree), runner=fake, say=lambda *_: None)
    stages = by_name(entry)
    assert code == 1
    assert stages["static"]["status"] == "FAIL"
    assert stages["browser"]["status"] == "CANCELLED"
    assert {stages[n]["status"] for n in ("compile310", "lint", "node", "python")} == {"CANCELLED"}


def test_a_failure_is_reran_once_alone_and_labelled_never_retried_to_green(gate, tree):
    failing = "FAILED p/test_a.py::test_flaky - assert\nFAILED p/test_a.py::test_real[x y] - assert\n"

    fake = Fake({"python": (1, failing)})
    original = fake.__call__

    def runner(stage, cwd, env, log_path, cancel):
        if stage.name == "python-rerun":
            fake.calls.append("rerun:" + stage.argv[-1])
            return 0 if stage.argv[-1].endswith("test_flaky") else 1
        return original(stage, cwd, env, log_path, cancel)

    code, entry = gate.run_level("L1", str(tree), runner=runner, say=lambda *_: None)
    assert code == 1, "a flake suspect still fails the gate"
    labels = {f["id"]: f["label"] for f in entry["failed"]}
    assert labels == {"p/test_a.py::test_flaky": "passed alone: flake suspect",
                      "p/test_a.py::test_real[x y]": "reproduced"}
    assert [c for c in fake.calls if c.startswith("rerun:")] == ["rerun:p/test_a.py::test_flaky",
                                                                  "rerun:p/test_a.py::test_real[x y]"]


def test_lint_cap_is_enforced_on_warnings(gate, tree):
    cap = json.loads((tree / "annzarro/tests/layers/config.json").read_text())["lint_warning_cap"]
    ok = Fake({"lint": (0, "✖ %d problems (0 errors, %d warnings)\n" % (cap, cap))})
    assert gate.run_level("L1", str(tree), runner=ok, say=lambda *_: None, ledger=False)[0] == 0
    over = Fake({"lint": (0, "✖ %d problems (0 errors, %d warnings)\n" % (cap + 1, cap + 1))})
    code, entry = gate.run_level("L1", str(tree), runner=over, say=lambda *_: None, ledger=False)
    assert code == 1 and "cap" in by_name(entry)["lint"]["note"]


def test_a_missing_python39_is_reported_as_skipped_not_passed(gate, tree, monkeypatch):
    monkeypatch.delenv("ANNZARRO_GATE_PY310")
    out = []
    code, entry = gate.run_level("L1", str(tree), runner=Fake({}), say=out.append, ledger=False)
    assert code == 0 and by_name(entry)["compile310"]["status"] == "SKIPPED"
    assert entry["skipped"] == ["compile310"] and any("WARNING" in line and "compile310" in line for line in out)


def test_preflight_stops_a_tree_that_is_not_ready(gate, tree):
    os.rmdir(tree / "node_modules")
    fake = Fake({})
    code, entry = gate.run_level("L1", str(tree), runner=fake, say=lambda *_: None, ledger=False)
    assert code == 1 and entry["stages"][0]["name"] == "preflight" and fake.calls == []
    (tree / "node_modules").mkdir()
    (tree / "a.txt").unlink()                                   # a tracked file swept from the tree
    code, entry = gate.run_level("L1", str(tree), runner=fake, say=lambda *_: None, ledger=False)
    assert code == 1 and "swept" in entry["stages"][0]["note"]


def test_the_tree_hash_changes_with_an_uncommitted_edit_and_an_untracked_file(gate, tree):
    head, clean = gate.tree_id(str(tree))
    assert gate.tree_id(str(tree)) == (head, clean)
    (tree / "a.txt").write_text("two\n")
    _, edited = gate.tree_id(str(tree))
    assert edited != clean
    (tree / "new.py").write_text("x = 1\n")
    _, with_new = gate.tree_id(str(tree))
    assert with_new != edited
    (tree / "new.py").write_text("x = 2\n")
    assert gate.tree_id(str(tree))[1] != with_new
    (tree / ".gate").mkdir()
    (tree / ".gate" / "scratch.txt").write_text("the gate's own files do not count")
    assert gate.tree_id(str(tree))[1] != clean            # the edits still do
    _git(tree, "checkout", "--", "a.txt")
    (tree / "new.py").unlink()
    assert gate.tree_id(str(tree))[1] == clean


def test_status_prints_only_entries_of_this_exact_tree(gate, tree):
    out = []
    gate.run_level("L1", str(tree), runner=Fake({}), say=lambda *_: None)
    assert gate.cmd_status(str(tree), say=out.append) == 0 and "1 ledger entries" in out[0]
    (tree / "a.txt").write_text("changed\n")
    out.clear()
    assert gate.cmd_status(str(tree), say=out.append) == 1 and "0 ledger entries" in out[0]


def test_a_run_of_one_lane_is_not_a_green_l1_and_status_names_the_lane(gate, tree):
    manifest = {"lanes": {"python": ["a/test_x.py::t"], "browser": ["b/test_y.py::t"]}}
    (tree / "annzarro/tests/layers/l1.json").write_text(json.dumps(manifest))
    head, diff = gate.tree_id(str(tree))
    row = dict(level="L1", result=gate.PASS, head=head, diff=diff, worktree=str(tree), ts="t", wall=1)
    gate.append_ledger(dict(row, lane="A"))
    gate.append_ledger(dict(row, lane="B"))
    assert gate.green_l1_ids(str(tree)) == set(), "L2 would skip the other lane's tests"
    out = []
    gate.cmd_status(str(tree), say=out.append)
    assert [("lane=A only" in line, "lane=B only" in line) for line in out[1:]] == [(True, False), (False, True)]
    gate.append_ledger(row)
    assert gate.green_l1_ids(str(tree)) == {"a/test_x.py::t", "b/test_y.py::t"}
    out.clear()
    gate.cmd_status(str(tree), say=out.append)
    assert "lane=" not in out[-1]


def test_budget_arithmetic(gate):
    ok, med, p90 = gate.budget_verdict([400] * 18 + [550, 590])
    assert ok and med == 400 and p90 == pytest.approx(415)       # index 17.1 of 20 sorted values
    ok, med, p90 = gate.budget_verdict([500] * 20)
    assert not ok and med == 500                      # median over 480
    ok, _, p90 = gate.budget_verdict([300] * 17 + [700] * 3)
    assert not ok and p90 > 600                       # p90 over 600
    assert gate.percentile([1, 2, 3, 4, 5], 0.5) == 3


def test_budget_command_uses_the_last_twenty_runs_of_the_current_manifest(gate, tree, tmp_path):
    out = []
    assert gate.cmd_budget(str(tree), say=out.append) == 2                   # not enough runs
    version = gate.manifest_version(str(tree))
    for wall in [900] * 10 + [300] * 20:
        gate.append_ledger(dict(level="L1", manifest=version, wall=wall))
    gate.append_ledger(dict(level="L1", manifest="other", wall=9999))
    gate.append_ledger(dict(level="L3", manifest=version, wall=9999))
    assert gate.cmd_budget(str(tree), say=out.append) == 0 and "OK" in out[-1]


def test_l2_lists_come_from_plan_and_extra_files_and_split_by_lane(gate, tree):
    (tree / ".gate").mkdir()
    (tree / ".gate" / "L2-plan.txt").write_text("annzarro/tests/browser/test_a.py::test_x\nannzarro/tests/core/test_c.py\n")
    (tree / ".gate" / "L2-extra.txt").write_text("annzarro/tests/core/test_c.py  # same as planned\n"
                                                 "annzarro/tests/e2e/test_e.py::test_y # consumes the reply\n")
    assert gate.read_l2_ids(str(tree)) == ["annzarro/tests/browser/test_a.py::test_x", "annzarro/tests/core/test_c.py",
                                           "annzarro/tests/e2e/test_e.py::test_y"]
    fake = Fake({})
    code, entry = gate.run_level("L2", str(tree), {"repeat": 2}, runner=fake, say=lambda *_: None, ledger=False)
    assert code == 0 and [s["name"] for s in entry["stages"]] == ["python", "browser"] * 2


def test_l2_runs_node_suites_of_the_plan_with_node_not_with_pytest(gate, tree):
    """A WIDE plan lists the Node suites (annzarro/tests/js/*.test.mjs) next to the Python files. Given to pytest, a .mjs path
    is "no match in any of [<Package js>]": nothing was collected and the whole python lane failed in 30 s
    (gate L2 on a plan of 1,060 lines, 2026-12-03)."""
    (tree / ".gate").mkdir()
    (tree / ".gate" / "L2-plan.txt").write_text(
        "annzarro/tests/core/test_c.py\nannzarro/tests/js/a.test.mjs  # imports or sits under x\n"
        "annzarro/tests/browser/test_a.py\n")
    options = {"logdir": str(tree / "logs")}
    stages = gate.level_stages("L2", str(tree), json.loads((tree / "annzarro/tests/layers/config.json").read_text()), options)
    by = {s.name: s for s in stages}
    assert set(by) == {"python", "node", "browser"}
    assert not any(a.endswith(".mjs") for st in (by["python"], by["browser"]) for a in st.argv)
    assert by["python"].argv.count("annzarro/tests/core/test_c.py") == 1
    assert by["node"].argv[:3] == ["node", "--max-semi-space-size=64", "--test"]
    assert by["node"].argv[-1] == "annzarro/tests/js/a.test.mjs"


def test_l2_with_only_node_suites_has_no_python_stage(gate, tree):
    (tree / ".gate").mkdir()
    (tree / ".gate" / "L2-plan.txt").write_text("annzarro/tests/js/a.test.mjs\n")
    stages = gate.level_stages("L2", str(tree), json.loads((tree / "annzarro/tests/layers/config.json").read_text()),
                               {"logdir": str(tree / "logs")})
    assert [s.name for s in stages] == ["node"]


def test_l2_without_a_list_is_an_error(gate, tree):
    with pytest.raises(SystemExit):
        gate.run_level("L2", str(tree), runner=Fake({}), say=lambda *_: None, ledger=False)


def test_failed_ids_parse_the_pytest_summary(gate):
    text = ("FAILED a/test_x.py::test_p[one two] - AssertionError: no\nERROR a/test_y.py\n"
            "ERROR a/test_y.py::test_fix - RuntimeError\nsome other line\nFAILED a/test_x.py::test_p[one two] - again\n")
    assert gate.failed_ids(text) == ["a/test_x.py::test_p[one two]", "a/test_y.py", "a/test_y.py::test_fix"]


def test_provisional_manifest_cuts_python_by_duration_and_excludes_other_stages(gate):
    rows = [dict(nodeid="annzarro/tests/core/test_a.py::t%d" % i, total=0.1 * i, outcome="passed") for i in range(1, 6)]
    rows += [dict(nodeid="annzarro/tests/core/test_a.py::slow", total=9.0, outcome="passed"),
             dict(nodeid="annzarro/tests/core/test_a.py::red", total=0.01, outcome="failed"),
             dict(nodeid="annzarro/tests/core/test_a.py::skipped", total=0.01, outcome="skipped"),
             dict(nodeid="annzarro/tests/browser/test_b.py::t", total=0.01, outcome="passed"),
             dict(nodeid="annzarro/tests/js/test_js_suites.py::t", total=0.01, outcome="passed")]
    budgets = dict(python_worker_seconds=0.65, max_test_s=3.0)
    m = gate.provisional_manifest(rows, ["f.py"], {"f.py": 8.0}, budgets, {"f.py": ["f.py::a", "f.py::b"]})
    ids = [e["id"] for e in m["lanes"]["python"]]
    assert ids == ["annzarro/tests/core/test_a.py::red", "annzarro/tests/core/test_a.py::t1",
                   "annzarro/tests/core/test_a.py::t2", "annzarro/tests/core/test_a.py::t3"]
    # a red test stays in (it must fail the gate, not vanish); 0.01 + 0.1 + 0.2 + 0.3 fits 0.65, 0.4 does not
    assert [e["id"] for e in m["lanes"]["browser"]] == ["f.py::a", "f.py::b"]
    assert m["lanes"]["browser"][0]["seconds"] == 4.0 and m["provisional"] is True
    assert all(e["reason"] for lane in m["lanes"].values() for e in lane)


def test_rerun_records_the_pass_count_in_the_ledger(gate, tree):
    results = iter([0, 1, 0])
    calls = []

    def runner(stage, cwd, env, log_path, cancel):
        calls.append(stage.argv[-1])
        return next(results)

    out = []
    assert gate.cmd_rerun(str(tree), ["a/test_x.py::t"], 3, "L3", runner=runner, say=out.append) == 1
    assert calls == ["a/test_x.py::t"] * 3
    row = gate.read_ledger()[-1]
    assert row["level"] == "rerun" and row["passed"] == 2 and row["repeat"] == 3 and row["origin"] == "L3"


def test_the_l1_manifest_is_well_formed_and_within_its_lane_budgets():
    """The committed L1 (gate l1 pick): ids unique and sorted, files exist, every entry has seconds and a reason, planned
    seconds within each lane's budget (pick.check), the lane budgets fit the 8 minute plan, nothing that has its own stage."""
    from annzarro.tests.layers import pick
    manifest = json.loads((REPO / "annzarro/tests/layers/l1.json").read_text())
    config = json.loads((REPO / "annzarro/tests/layers/config.json").read_text())
    assert pick.check(manifest) == []
    for lane in ("python", "browser"):
        entries = manifest["lanes"][lane]["tests"]
        ids = [e["id"] for e in entries]
        assert ids and ids == sorted(ids), "one test per line, sorted, so a re-pick reads as a diff"
        assert all(e["seconds"] >= 0 for e in entries), lane
        missing = sorted({i.split("::")[0] for i in ids if not (REPO / i.split("::")[0]).is_file()})
        assert not missing, "listed files do not exist: %s" % missing[:5]
        workers = config["lanes"][lane]["workers"]
        assert manifest["lanes"][lane]["budget"] / workers <= config["l1_budget_seconds"]["planned"], lane
    budgets = config["l1_budget_seconds"]
    assert budgets["planned"] < budgets["hard"]
    files = {e["id"].split("::")[0] for e in manifest["lanes"]["python"]["tests"]}
    assert not [f for f in files if "test_js_suites" in f or f.startswith("annzarro/tests/static/")]


def test_an_id_with_a_machine_path_or_a_file_count_is_unstable(gate):
    counts = {"322", "323", "324", "325"}
    why = gate.unstable_id_reason
    assert why("a/test_x.py::test_p[/private/tmp/wt/data/f.zarr-2]", None, counts)
    assert why("a/test_x.py::test_p[/Users/me/x]", None, counts)
    assert why("a/test_x.py::test_p[<object at 0x7f12ab34cd>]", None, counts)
    assert why("a/test_x.py::test_p[1]", "/work/tree", counts) is None
    assert why("a/test_x.py::test_p[/work/tree/f]", "/work/tree", counts)
    assert why("a/test_x.py::test_p[325]", None, counts)
    assert why("a/test_x.py::test_p[7]", None, counts) is None                  # a real parameter value
    assert why("a/test_x.py::test_p[/api/v1/status]", None, counts) is None     # a URL, not a path on this machine
    assert why("a/test_x.py::test_plain", None, counts) is None


def test_the_builder_leaves_out_and_names_an_unstable_id(gate, tree, tmp_path):
    (tree / "annzarro/tests/browser").mkdir(parents=True)
    for n in range(3):
        (tree / ("annzarro/tests/browser/test_f%d.py" % n)).write_text("")
    entries = [dict(id="a/test_x.py::test_p[3]"), dict(id="a/test_x.py::test_p[5]"), dict(id="a/test_x.py::test_q[2]")]
    bad = gate.unstable_ids(entries, str(tree))
    assert [i for i, _ in bad] == ["a/test_x.py::test_p[3]", "a/test_x.py::test_p[5]"]     # 3 files: 3..8 follow the count


def test_the_manifest_check_names_ids_that_are_not_collected(gate):
    text = ("ERROR: --select-from: 2 of 9 listed tests were not collected (renamed, deleted, or filtered out by other "
            "arguments):\n  a/test_x.py::test_gone\n  b/test_y.py::test_p[3]\n\nno tests ran\n")
    assert gate.ids_not_collected(text) == ["a/test_x.py::test_gone", "b/test_y.py::test_p[3]"]
    ok, note = gate.manifest_check(text)
    assert not ok and "a/test_x.py::test_gone" in note and "2 listed tests" in note
    assert gate.manifest_check("9 tests collected\n") == (True, None)


def test_a_manifest_with_a_missing_id_is_a_gate_fail_before_any_other_stage(gate, tree):
    log = "ERROR: --select-from: 1 of 3 listed tests were not collected (x):\n  a/test_x.py::test_gone\n"
    fake = Fake({"manifest": (4, log)}, block_on_cancel=("browser",))
    out = []
    code, entry = gate.run_level("L1", str(tree), runner=fake, say=out.append, ledger=False)
    stages = by_name(entry)
    assert code == 1 and stages["manifest"]["status"] == "FAIL"
    assert "a/test_x.py::test_gone" in stages["manifest"]["note"]
    assert stages["python"]["status"] == "CANCELLED" and stages["browser"]["status"] == "CANCELLED"
    assert not [c for c in fake.calls if c.startswith(("python", "static"))], "no worker ran"
    assert any("INTERNALERROR" not in line for line in out)


def test_the_committed_l1_manifest_names_no_unstable_id(gate):
    manifest = json.loads((REPO / "annzarro/tests/layers/l1.json").read_text())
    bad = [x for lane in manifest["lanes"].values() for x in gate.unstable_ids(lane["tests"], str(REPO))]
    assert not bad, "give these parameters explicit ids (ids=...) and re-pick: %s" % bad[:5]


def test_the_flake_ledger_adds_lists_and_reads_the_latest_status(gate, tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_FLAKES", str(tmp_path / "f" / "flakes.jsonl"))
    gate.add_flake("a/test_x.py::t", "c13c60bb", "L1", load=55.2, log="/x/log", note="half-updated ring")
    gate.add_flake("a/test_y.py::t", "c13c60bb", "L2", status="not reproduced")
    assert [r["test"] for r in gate.open_flakes(gate.read_flakes())] == ["a/test_x.py::t"]
    gate.add_flake("a/test_x.py::t", "abcdef1", "L1", status="fixed abcdef1")
    assert gate.open_flakes(gate.read_flakes()) == []
    assert gate.evictions(gate.read_flakes(), {"a/test_x.py::t", "a/test_y.py::t"}) == ["a/test_x.py::t"]
    row = gate.read_flakes()[0]
    assert {"test", "commit", "level", "load", "log", "status", "ts"} <= set(row) and row["load"] == 55.2
    with pytest.raises(SystemExit):
        gate.add_flake("a::b", "c", "L1", status="maybe")


# ---------------------------------------------------------------------------------------------- --cpu-throttle

def _l2_tree(tree):
    (tree / ".gate").mkdir()
    (tree / ".gate" / "L2-plan.txt").write_text("annzarro/tests/browser/test_a.py::test_x\nannzarro/tests/core/test_c.py\n")


class Argv(Fake):
    def __call__(self, stage, cwd, env, log_path, cancel):
        self.calls.append((stage.name, list(stage.argv), list(stage.pytest_base or [])))
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        Path(log_path).write_text("")
        return 0


def test_l2_throttle_reaches_the_browser_stage_only_and_is_recorded(gate, tree):
    _l2_tree(tree)
    fake, out = Argv({}), []
    code, entry = gate.run_level("L2", str(tree), {"cpu_throttle": 4}, runner=fake, say=out.append)
    stages = {c[0]: c for c in fake.calls}
    for token in (["-p", "annzarro.tests.layers.cov_plugin"], ["--cpu-throttle", "4"]):
        joined = " ".join(stages["browser"][1])
        assert " ".join(token) in joined
        assert " ".join(token) in " ".join(stages["browser"][2])        # a failed id is rerun under the same throttle
    assert "--cpu-throttle" not in " ".join(stages["python"][1])
    assert entry["cpu_throttle"] == 4 and gate.read_ledger()[-1]["cpu_throttle"] == 4
    assert any("CPU THROTTLE 4" in line for line in out)


def test_a_plain_l2_run_records_no_throttle(gate, tree):
    _l2_tree(tree)
    fake = Argv({})
    _, entry = gate.run_level("L2", str(tree), {}, runner=fake, say=lambda *_: None)
    assert "cpu_throttle" not in entry and "--cpu-throttle" not in " ".join(" ".join(c[1]) for c in fake.calls)


@pytest.mark.parametrize("level", ["L1", "L3"])
def test_l1_and_l3_refuse_the_throttle(gate, tree, level):
    fake = Argv({})
    with pytest.raises(SystemExit, match="L2 and rerun only"):
        gate.run_level(level, str(tree), {"cpu_throttle": 4}, runner=fake, say=lambda *_: None, ledger=False)
    assert fake.calls == []


@pytest.mark.parametrize("level", ["L1", "L3"])
def test_the_command_line_refuses_the_throttle_on_l1_and_l3(gate, tree, level, capsys):
    with pytest.raises(SystemExit) as exc:
        gate.main([level, str(tree), "--cpu-throttle", "4"])
    assert exc.value.code == 2 and "L2 and rerun only" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["1", "0.5", "-2", "abc", "nan"])
def test_a_throttle_that_slows_nothing_is_refused(gate, tree, bad, capsys):
    _l2_tree(tree)
    with pytest.raises(SystemExit) as exc:
        gate.main(["L2", str(tree), "--cpu-throttle", bad])
    assert exc.value.code == 2 and "--cpu-throttle" in capsys.readouterr().err


def test_l2_throttle_needs_a_browser_test(gate, tree):
    (tree / ".gate").mkdir()
    (tree / ".gate" / "L2-plan.txt").write_text("annzarro/tests/core/test_c.py\n")
    with pytest.raises(SystemExit, match="no browser test"):
        gate.run_level("L2", str(tree), {"cpu_throttle": 4}, runner=Argv({}), say=lambda *_: None, ledger=False)


def test_rerun_throttle_is_passed_on_and_recorded(gate, tree):
    fake, out = Argv({}), []
    ids = ["annzarro/tests/browser/test_a.py::test_x"]
    assert gate.cmd_rerun(str(tree), ids, 2, "L2", runner=fake, say=out.append, cpu_throttle=4) == 0
    assert all(" ".join(["-p", "annzarro.tests.layers.cov_plugin", "--cpu-throttle", "4"]) in " ".join(c[1])
               for c in fake.calls) and len(fake.calls) == 2
    row = gate.read_ledger()[-1]
    assert row["level"] == "rerun" and row["cpu_throttle"] == 4
    assert any("CPU THROTTLE 4" in line for line in out)
    gate.cmd_status(str(tree), say=out.append)
    assert any("cpu_throttle=4" in line for line in out)


def test_a_plain_rerun_has_no_throttle(gate, tree):
    fake = Argv({})
    gate.cmd_rerun(str(tree), ["annzarro/tests/browser/test_a.py::test_x"], 1, None, runner=fake, say=lambda *_: None)
    assert "cpu_throttle" not in gate.read_ledger()[-1] and "--cpu-throttle" not in " ".join(fake.calls[0][1])


def test_rerun_throttle_refuses_ids_with_no_browser_test(gate, tree):
    with pytest.raises(SystemExit, match="none of the ids is a browser test"):
        gate.cmd_rerun(str(tree), ["annzarro/tests/core/test_c.py"], 1, None, runner=Argv({}), say=lambda *_: None,
                       cpu_throttle=4)


def test_a_failed_node_suite_is_rerun_alone_and_labelled(gate, tree):
    log = ("Error loading server configuration: [TypeError: Failed to parse URL from /api/v1/config]\n"
           "    at async load (file:///x/wt/annzarro/tests/js/csrf.test.mjs:41:9)\n"       # a PASSING suite's console.error
           "✔ csrf: a token is sent (1.2ms)\n"
           "✖ a read does no work that grows: the rank is made once (54ms)\n"
           "ℹ tests 4558\nℹ fail 1\n"
           "✖ failing tests:\n\n"
           "test at annzarro/tests/js/group-table-column.test.mjs:279:1\n"
           "✖ a read does no work that grows (54ms)\n"
           "      AssertionError [ERR_ASSERTION]: 1,000 reads at 1M cells 48.4 ms vs 100k 0.3 ms\n"
           "          at TestContext.<anonymous> (file:///x/wt/annzarro/tests/js/group-table-column.test.mjs:294:12)\n"
           "          at Test.run (node:internal/test_runner/test:1258:12)\n")
    assert gate.failed_node_suites(log) == ["annzarro/tests/js/group-table-column.test.mjs"]
    fake = Fake({"node": (1, log)})
    reruns = []

    def runner(stage, cwd, env, log_path, cancel):
        if stage.name == "node-rerun":
            reruns.append(stage.argv[-1])
            return 0
        return fake(stage, cwd, env, log_path, cancel)

    code, entry = gate.run_level("L1", str(tree), runner=runner, say=lambda *_: None, ledger=False)
    assert code == 1 and reruns == ["annzarro/tests/js/group-table-column.test.mjs"]
    assert entry["failed"] == [{"id": "annzarro/tests/js/group-table-column.test.mjs", "label": "passed alone: flake suspect"}]


def test_a_failed_node_stage_prints_what_node_reported_and_never_a_bare_fail(gate, tree):
    log = ("✔ fine (1ms)\n✖ failing tests:\n\ntest at annzarro/tests/js/a.test.mjs:3:1\n✖ it breaks (3ms)\n"
           "      Error: test timed out after 30000ms\n          at file:///x/annzarro/tests/js/a.test.mjs:9:3\n")
    out = []
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "node.log")
    Path(path).write_text(log)
    res = gate.Result("node", "B", gate.FAIL, rc=1, log=path, failed=[("annzarro/tests/js/a.test.mjs", "reproduced")])
    gate.report("L1", [res], 1.0, out.append)
    text = "\n".join(out)
    assert "annzarro/tests/js/a.test.mjs  [reproduced]" in text and "test timed out after 30000ms" in text


def test_rerun_runs_a_node_suite_with_node_and_prints_why_it_failed(gate, tree):
    calls, out = [], []

    def runner(stage, cwd, env, log_path, cancel):
        calls.append(stage.argv)
        Path(log_path).write_text("✖ failing tests:\n\n✖ it breaks (3ms)\n      AssertionError: nope\n"
                                  "          at file:///x/annzarro/tests/js/a.test.mjs:9:3\n")
        return 1

    code = gate.cmd_rerun(str(tree), ["annzarro/tests/js/a.test.mjs"], 1, "L1", runner=runner, say=out.append)
    assert code == 1 and calls == [["node", "--max-semi-space-size=64", "--test", "annzarro/tests/js/a.test.mjs"]]
    assert any("AssertionError: nope" in line for line in out) and any("full log" in line for line in out)


def test_a_long_parameter_id_is_unstable_and_the_suite_gives_it_one_id_on_every_pytest(gate):
    assert gate.unstable_id_reason("a/test_x.py::test_p[v2-fields2-" + "x" * 150 + "-shorten]", None, ()) is not None
    assert gate.unstable_id_reason("a/test_x.py::test_p[v2-fields2-readme262145-e91a3bca-shorten]", None, ()) is None
    from annzarro.tests import conftest
    short = conftest.pytest_make_parametrize_id(None, "x" * 101, "readme")
    assert short == "readme101-" + __import__("hashlib").sha1(b"x" * 101).hexdigest()[:8]
    assert conftest.pytest_make_parametrize_id(None, "x" * 100, "readme") is None       # pytest's own id up to 100
    assert conftest.pytest_make_parametrize_id(None, b"y" * 200, "raw").startswith("raw200-")
    assert conftest.pytest_make_parametrize_id(None, 12345, "n") is None
    assert short != conftest.pytest_make_parametrize_id(None, "x" * 100 + "y", "readme")


def test_the_manifest_note_shortens_a_huge_id(gate):
    log = "ERROR: --select-from: 1 of 9 listed tests were not collected (x):\n  a/test_x.py::test_p[" + "x" * 262145 + "]\n"
    ok, note = gate.manifest_check(log)
    assert not ok and len(note) < 600 and "262" in note and note.count("x") < 300


def test_the_console_never_gets_a_line_of_a_quarter_million_characters(gate, tmp_path):
    huge = "annzarro/tests/x.py::t[" + "x" * 262145 + "]"
    log = tmp_path / "m.log"
    log.write_text("fine\n" + huge + "\n")
    out = []
    note = "1 listed tests are not collected: " + huge
    gate.report("L1", [gate.Result("manifest", "B", gate.FAIL, rc=4, log=str(log), note=note),
                       gate.Result("python", "B", gate.FAIL, rc=1, log=str(log), failed=[(huge, "reproduced")])], 1.0, out.append)
    assert out and max(len(line) for line in out) < 2000
    assert gate.clip("a" * 500).endswith("(500 characters)")


# ------------------------------------------------------------------------------------------ unfinished runs

B = "annzarro/tests/browser/test_b.py::test_%d"


class Recording(object):
    """A runner whose browser stage leaves what the recorder leaves: ``results`` maps a test to passed, failed,
    running (started, never ended) or None (never started); ``rc`` is the stage's exit code."""

    def __init__(self, results, rc=0):
        self.results, self.rc, self.argv = results, rc, []

    def __call__(self, stage, cwd, env, log_path, cancel):
        Path(log_path).write_text("")
        if stage.name != "browser":
            return 0
        self.argv = stage.argv
        record = Path(log_path).parent / "durations.jsonl"
        ids = list(self.results)
        if "--select-from" in stage.argv:
            last = len(stage.argv) - 1 - stage.argv[::-1].index("--select-from")
            if stage.argv[last + 1].endswith("rest.txt"):
                ids = Path(stage.argv[last + 1]).read_text().split()
        self.selected = ids
        with open(str(record) + ".progress", "a") as progress, open(record, "a") as done:
            progress.write(json.dumps({"collected": ids}) + "\n")
            for i in ids:
                outcome = self.results[i]
                if outcome is None:
                    continue
                progress.write(json.dumps({"start": i}) + "\n")
                if outcome != "running":
                    done.write(json.dumps({"nodeid": i, "outcome": outcome, "total": 1.0}) + "\n")
            progress.write('{"start": "half a li')        # a kill can leave half a line
        return self.rc


def l3(gate, tree, runner, **options):
    out = []
    code, entry = gate.run_level("L3", str(tree), options, runner=runner, say=out.append)
    return code, entry, "\n".join(out)


def run_dir(tree):
    (only,) = (tree / ".gate" / "runs").iterdir()
    return only


def test_a_stopped_run_is_finished_with_only_the_tests_left(gate, tree):
    code, _, out = l3(gate, tree, Recording({B % 1: "passed", B % 2: "running", B % 3: None}, rc=-9))
    assert code == 1 and "3 collected: 1 passed, 0 failed, 0 skipped, 2 never ran" in out and "UNFINISHED" in out
    lines = []
    gate.cmd_status(str(tree), say=lines.append)
    assert any("was running when it stopped: " + B % 2 in ln for ln in lines)
    second = Recording({B % 1: "passed", B % 2: "passed", B % 3: "passed"})
    code, entry, out = l3(gate, tree, second, resume="latest")
    assert second.selected == [B % 2, B % 3]
    assert code == 0 and "put together from 2 parts" in out and len(entry["parts"]) == 2
    assert "3 collected: 3 passed" in by_name(entry)["browser"]["note"]
    assert "from an earlier part" in out


def test_a_failure_from_before_the_stop_stays_failed(gate, tree):
    l3(gate, tree, Recording({B % 1: "failed", B % 2: None}, rc=-9))
    second = Recording({B % 1: "passed", B % 2: "passed"})
    code, entry, _ = l3(gate, tree, second, resume="latest")
    assert second.selected == [B % 2], "a failed test is not run again to turn green"
    assert code == 1 and [f["id"] for f in entry["failed"]] == [B % 1]


def test_tests_without_a_result_fail_a_stage_that_exits_zero(gate, tree):
    code, entry, _ = l3(gate, tree, Recording({B % 1: "passed", B % 2: "running"}, rc=0))
    assert code == 1 and "1 never ran" in by_name(entry)["browser"]["note"]


def test_a_resumed_run_without_a_record_of_what_was_collected_never_passes(gate, tree):
    def silent(rc):     # the recorder wrote nothing (not loaded, disk full): only the exit code is left
        def runner(stage, cwd, env, log_path, cancel):
            Path(log_path).write_text("")
            return rc if stage.name == "browser" else 0
        return runner

    l3(gate, tree, silent(-9))
    code, entry, _ = l3(gate, tree, silent(0), resume="latest")
    assert code == 1 and "no record of the collected tests" in by_name(entry)["browser"]["note"]


def test_a_stage_the_gate_cannot_run_fails_the_gate(gate, tree):
    def runner(stage, cwd, env, log_path, cancel):
        if stage.name == "lint":
            raise FileNotFoundError("npx")
        Path(log_path).write_text("")
        return 0

    code, entry, _ = l3(gate, tree, runner)
    assert code == 1 and by_name(entry)["lint"]["status"] == "FAIL"


@pytest.mark.parametrize("case", ["finished", "uncommitted", "new commit", "started uncommitted"])
def test_only_the_same_clean_commit_is_resumed(gate, tree, case):
    if case == "started uncommitted":
        (tree / "a.txt").write_text("two\n")
    l3(gate, tree, Recording({B % 1: "passed"}, rc=0 if case == "finished" else -9))
    if case == "uncommitted":
        (tree / "new.txt").write_text("x\n")
    if case == "new commit":
        _git(tree, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "next", "--allow-empty")
    with pytest.raises(SystemExit) as refusal:
        l3(gate, tree, Recording({B % 1: "passed"}), resume=str(run_dir(tree)))
    assert {"finished": "it is finished", "uncommitted": "uncommitted changes", "new commit": "HEAD is",
            "started uncommitted": "started on a tree with uncommitted"}[case] in str(refusal.value)


def test_the_browser_workers_are_recorded(gate, tree):
    runner = Recording({B % 1: "passed"})
    _, entry, _ = l3(gate, tree, runner, browser_workers=4)
    assert runner.argv[runner.argv.index("-n") + 1] == "4" and entry["browser_workers"] == 4
