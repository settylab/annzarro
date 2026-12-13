"""S4 wiring: the map and the durations feed the picker (layers/l1.py), and ``gate l1 pick|check|evict|rename|durations``
write and keep the manifest. Synthetic coverage in a temporary git repo, no browser."""
import importlib.util
import json
import os
import subprocess
from argparse import Namespace
from pathlib import Path

import pytest

from annzarro.tests.layers import cov_format, l1, pick, selection, testmap

REPO = Path(__file__).resolve().parents[3]


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


B = "annzarro/tests/browser/test_b.py::"
C = "annzarro/tests/core/test_c.py::"
# a.js lines 1-10 (the "boot" set: every browser test), 11-20 (only t_deep), 21-30 (t_other and Node)
COVER = {
    B + "t_boot": ("browser", {"static/js/a.js": list(range(1, 11))}, {}),
    B + "t_deep": ("browser", {"static/js/a.js": list(range(1, 21))}, {"annzarro/s.py": [1, 2]}),
    B + "t_other": ("browser", {"static/js/a.js": list(range(1, 11)) + list(range(21, 31))}, {}),
    B + "t_skipped": ("browser", {"static/js/a.js": list(range(1, 31))}, {}),
    B + "t_webkit[webkit]": ("browser", {"static/js/a.js": list(range(1, 31))}, {}),
    C + "p_one": ("python", {}, {"annzarro/s.py": [1, 2, 3, 4]}),
    C + "p_two": ("python", {}, {"annzarro/s.py": [3, 4, 5]}),
    "annzarro/tests/js/n.test.mjs": ("node-suite", {"static/js/a.js": list(range(21, 31))}, {}),
}


@pytest.fixture
def tree(tmp_path):
    repo = tmp_path / "wt"
    (repo / "static/js").mkdir(parents=True)
    (repo / "annzarro/tests/layers").mkdir(parents=True)
    (repo / "annzarro").mkdir(exist_ok=True)
    (repo / "static/js/a.js").write_text("\n".join("l%d();" % i for i in range(1, 31)) + "\n")
    (repo / "annzarro/s.py").write_text("\n".join("x%d = 1" % i for i in range(1, 11)) + "\n")
    config = json.loads((REPO / "annzarro/tests/layers/config.json").read_text())
    config["l1_pick"] = {"budget_worker_seconds": {"browser": 20, "python": 5}, "node_factor": 0.25, "churn_cap": 10,
                         "churn_since": None, "default_open_s": 1.0, "pins": {}}
    (repo / "annzarro/tests/layers/config.json").write_text(json.dumps(config))
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "m")
    rec = tmp_path / "rec"
    for nodeid, (kind, js, py) in COVER.items():
        cov_format.write_record(str(rec), nodeid, kind, js=js, py=py, wall_s=2.0,
                                outcome="skipped" if nodeid.endswith("t_skipped") else "passed")
    out = str(tmp_path / "map.sqlite")
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    testmap.build(str(rec), out, str(repo), commit=sha)
    return repo, out, rec


@pytest.fixture(scope="module")
def gate():
    spec = importlib.util.spec_from_file_location("gate_for_l1", REPO / "scripts" / "gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DURATIONS = {B + "t_boot": {"s": 1.0}, B + "t_deep": {"s": 4.0}, B + "t_other": {"s": 2.0},
             C + "p_one": {"s": 0.5}, C + "p_two": {"s": 0.5}}


def test_a_lane_has_its_own_tests_units_and_drops_skipped_and_webkit(tree):
    repo, out, _ = tree
    with testmap.TestMap(out) as tm:
        uni = l1.universe(tm, "browser", DURATIONS)
    assert sorted(uni.tests) == [B + "t_boot", B + "t_deep", B + "t_other"]
    assert uni.info["dropped"] == {"skipped": 1, "excluded": 1, "lane-rule": 0}
    assert uni.tests[B + "t_deep"].cost == 4.0
    # three groups of lines (boot, only t_deep, t_other+Node) plus the server line group of t_deep
    assert len(set().union(*(t.cover for t in uni.tests.values()))) == 4
    with testmap.TestMap(out) as tm:
        py = l1.universe(tm, "python", DURATIONS)
    assert sorted(py.tests) == [C + "p_one", C + "p_two"]


def test_lines_node_runs_anyway_weigh_a_quarter_in_the_browser_lane_only(tree):
    repo, out, _ = tree
    with testmap.TestMap(out) as tm:
        br = l1.universe(tm, "browser", DURATIONS, node_factor=0.25)
    by_cover = {frozenset(t for t, v in br.tests.items() if k in v.cover): w for k, w in br.weights.items() if k.startswith("js:")}
    assert by_cover[frozenset([B + "t_other"])] == pytest.approx(10 * 0.25)      # lines 21-30: Node covers them too
    assert by_cover[frozenset([B + "t_deep"])] == pytest.approx(10)             # lines 11-20: only the browser
    assert by_cover[frozenset(br.tests)] == pytest.approx(10)                   # the boot lines: every browser test
    with testmap.TestMap(out) as tm:
        py_lane = l1.universe(tm, "python", DURATIONS, node_factor=0.25)
    assert all(k.startswith("py:") for k in py_lane.weights)                    # no JS in the Python lane


def test_churn_raises_a_files_weight_up_to_twice(tree):
    repo, out, _ = tree
    with testmap.TestMap(out) as tm:
        plain = l1.universe(tm, "python", DURATIONS)
        busy = l1.universe(tm, "python", DURATIONS, churn={"annzarro/s.py": 50}, churn_cap=10)
    assert sum(busy.weights.values()) == pytest.approx(2 * sum(plain.weights.values()))
    assert l1.churn_counts("\0a.js\nb.js\n\0a.js\n\0") == {"a.js": 2, "b.js": 1}


def test_durations_prefer_a_recorded_run_over_an_instrumented_one(tree, tmp_path):
    repo, out, rec = tree
    jsonl = tmp_path / "d.jsonl"
    jsonl.write_text("\n".join(json.dumps(r) for r in [
        dict(nodeid=B + "t_boot", setup=0.5, call=0.2, teardown=0.0, total=0.7, outcome="passed"),
        dict(nodeid=B + "t_boot", setup=0.5, call=0.4, teardown=0.0, total=0.9, outcome="passed"),
        dict(nodeid=B + "t_deep", setup=3.0, call=0.2, teardown=0.0, total=3.2, outcome="skipped")]) + "\n")
    d = l1.build_durations([str(rec)], [str(jsonl)])
    assert d[B + "t_boot"] == {"s": 0.8, "src": "jsonl"}                 # median of the recorded totals
    assert d[B + "t_deep"] == {"s": round(2.0 / 1.2, 4), "src": "cov"}   # a skipped record is not a duration
    assert "annzarro/tests/js/n.test.mjs" not in d


def test_the_open_cost_of_a_file_is_its_slowest_setup_beyond_the_median(tmp_path):
    jsonl = tmp_path / "d.jsonl"
    rows = [dict(nodeid="f.py::t%d" % i, setup=s, outcome="passed") for i, s in enumerate([4.0, 0.2, 0.3, 0.2])]
    rows += [dict(nodeid="g.py::t%d" % i, setup=0.1, outcome="passed") for i in range(2)]     # too few to say
    jsonl.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    costs, default = l1.open_costs([str(jsonl)], default=3.0)
    assert costs == {"f.py": pytest.approx(3.75)} and default == 3.0


def _args(**kw):
    base = dict(action="pick", args=[], durations=None, map=None, budget=[], cov=[], jsonl=[], out=None, worktree=None)
    base.update(kw)
    return Namespace(**base)


def test_gate_l1_pick_writes_a_manifest_the_gate_can_select_from(gate, tree, tmp_path, monkeypatch):
    repo, out, rec = tree
    monkeypatch.setenv("ANNZARRO_FLAKES", str(tmp_path / "no-flakes.jsonl"))
    dur = tmp_path / "durations.json"
    dur.write_text(json.dumps(DURATIONS))
    says = []
    assert gate.cmd_l1(str(repo), _args(map=out, durations=str(dur)), say=says.append) == 0
    man = json.loads((repo / "annzarro/tests/layers/l1.json").read_text())
    assert pick.check(man) == []
    assert set(man["lanes"]) == {"browser", "python"} and man["meta"]["map_commit"]
    # the selection option reads the new shape, one lane at a time
    ids = selection.read_manifest("%s:python" % (repo / "annzarro/tests/layers/l1.json"))
    assert sorted(ids) == [C + "p_one", C + "p_two"]
    assert selection.read_manifest("%s:browser" % (repo / "annzarro/tests/layers/l1.json"))
    assert gate.cmd_l1(str(repo), _args(action="check", map=out, durations=str(dur)), say=says.append) == 0


def test_check_names_an_unknown_and_an_unstable_id_and_evict_and_rename_change_only_what_they_name(gate, tree, tmp_path, monkeypatch):
    repo, out, rec = tree
    monkeypatch.setenv("ANNZARRO_FLAKES", str(tmp_path / "no-flakes.jsonl"))
    dur = tmp_path / "durations.json"
    dur.write_text(json.dumps(DURATIONS))
    say = []
    gate.cmd_l1(str(repo), _args(map=out, durations=str(dur), budget=["browser=7"]), say=say.append)
    path = repo / "annzarro/tests/layers/l1.json"
    man = json.loads(path.read_text())
    browser = [t["id"] for t in man["lanes"]["browser"]["tests"]]
    assert B + "t_deep" not in browser or sum(t["seconds"] for t in man["lanes"]["browser"]["tests"]) <= 7
    victim = browser[0]
    before = {t["id"] for t in man["lanes"]["python"]["tests"]}
    assert gate.cmd_l1(str(repo), _args(action="evict", args=[victim], map=out, durations=str(dur)), say=say.append) == 0
    after = json.loads(path.read_text())
    assert victim not in [t["id"] for t in after["lanes"]["browser"]["tests"]]
    assert {t["id"] for t in after["lanes"]["python"]["tests"]} == before
    new = C + "p_renamed"
    assert gate.cmd_l1(str(repo), _args(action="rename", args=[C + "p_one", new], map=out, durations=str(dur)), say=say.append) == 0
    renamed = [t["id"] for t in json.loads(path.read_text())["lanes"]["python"]["tests"]]
    assert new in renamed and C + "p_one" not in renamed
    say.clear()
    assert gate.cmd_l1(str(repo), _args(action="check", map=out, durations=str(dur)), say=say.append) == 1    # p_renamed is not in the map
    assert any("unknown test " + new in line for line in say)


def test_the_durations_command_writes_the_file_the_pick_reads(gate, tree, tmp_path):
    repo, out, rec = tree
    target = tmp_path / "d.json"
    assert gate.cmd_l1(str(repo), _args(action="durations", cov=[str(rec)], out=str(target), map=out), say=lambda *_: None) == 0
    data = json.loads(target.read_text())
    assert data[B + "t_boot"] == {"s": round(2.0 / 1.2, 4), "src": "cov"}


def test_pins_come_first_with_their_reason_and_a_pin_that_is_not_a_test_stops_the_pick(gate, tree, tmp_path, monkeypatch):
    repo, out, rec = tree
    monkeypatch.setenv("ANNZARRO_FLAKES", str(tmp_path / "no-flakes.jsonl"))
    dur = tmp_path / "durations.json"
    dur.write_text(json.dumps(DURATIONS))
    cfg_path = repo / "annzarro/tests/layers/config.json"
    cfg = json.loads(cfg_path.read_text())
    cfg["l1_pick"]["budget_worker_seconds"] = {"browser": 5, "python": 5}
    cfg["l1_pick"]["pins"] = {B + "t_deep": "operator flow"}                  # 4 s of the 5 s budget
    cfg_path.write_text(json.dumps(cfg))
    assert gate.cmd_l1(str(repo), _args(map=out, durations=str(dur)), say=lambda *_: None) == 0
    man = json.loads((repo / "annzarro/tests/layers/l1.json").read_text())
    picked = {t["id"]: t["reason"] for t in man["lanes"]["browser"]["tests"]}
    assert picked[B + "t_deep"] == "pin: operator flow"
    cfg["l1_pick"]["pins"] = {B + "t_gone": "renamed since"}
    cfg_path.write_text(json.dumps(cfg))
    with pytest.raises(SystemExit) as exc:
        gate.cmd_l1(str(repo), _args(map=out, durations=str(dur)), say=lambda *_: None)
    assert B + "t_gone" in str(exc.value)


#: the agent suites L1 runs, security first: what a token reaches, off means absent, the Host rule, the guards, the owner, tokens
#: and pairing, limits, error text, then what else fits under the Python lane's planned time. The other agent suites run at L3
#: (DECISIONS, "L1 and the agent suites")
AGENT_SUITES = ["annzarro/tests/server/test_%s.py" % name for name in (
    "route_reach", "agents_off_means_absent", "host_rule", "agent_guards", "agent_owner", "agent_owner_lifetime",
    "agent_owner_settings", "agent_grants", "agent_account_end", "agent_prove", "agent_limits", "agent_unknown_keys",
    "agent_values_off", "listeners", "agent_exposed", "agent_state_dir", "agent_may_draw", "agent_poisoned", "agent_svg",
    "agent_liveness", "agent_desktop", "agent_view_form", "agent_render_tools")]
AGENT_SUITES += ["annzarro/tests/agent/test_%s.py" % name for name in (
    "error_text", "describe", "check", "check_render_cli", "handoff_3h", "help_pointer", "stories", "schema", "docs_3h")]
AGENT_SUITES += ["annzarro/tests/agent/bridge/test_%s.py" % name for name in (
    "local_with_sign_in", "app", "figures", "prompt_vs_bridge", "handshake_vectors")]


def test_l1_lists_the_agent_security_suites():
    """The coverage map the manifest is picked from predates these files, so a re-pick drops them without a word."""
    listed = {i.split("::")[0] for i in selection.read_manifest("%s:python" % (REPO / "annzarro/tests/layers/l1.json"))}
    assert [f for f in AGENT_SUITES if f not in listed] == []


#: the page side of the channel that L1 runs (the rest of the agent browser files stay L3: DECISIONS, "L1 and the agent suites")
AGENT_PAGE_TESTS = ["annzarro/tests/browser/test_agents_real_routes.py::test_the_agents_get_view_never_holds_a_cancelled_link_and_holds_the_applied_view_after_open"]
AGENT_PAGE_TESTS += ["annzarro/tests/browser/test_agents_page.py::" + name for name in (
    "test_the_panel_shows_waiting_agents_framed_as_text_and_allow_asks_for_the_dataset", "test_allow_needs_a_dataset_the_user_has_open",
    "test_locked_page_shows_only_a_lock_and_unlocks_with_a_pasted_key",
    "test_wrong_keys_are_not_counted_the_page_says_the_key_did_not_work_and_the_right_one_still_unlocks",
    "test_owner_proof_is_a_header_never_a_cookie_and_never_a_bearer_token", "test_lock_ends_the_token_on_the_server_then_forgets_it",
    "test_lock_locks_an_unlocked_page_of_another_browser_too", "test_off_the_page_loads_no_agent_script_and_sends_no_agent_request",
    "test_on_but_the_server_has_no_agent_interface_shows_nothing")]


def test_l1_lists_the_agent_page_tests():
    listed = set(selection.read_manifest("%s:browser" % (REPO / "annzarro/tests/layers/l1.json")))
    assert [i for i in AGENT_PAGE_TESTS if i not in listed] == []
