"""S5: the L2 planner on a synthetic map in a temporary git repo (every placement rule, every WIDE trigger), the
``gate plan`` / ``gate map`` commands, and one end-to-end on a map built from the real collectors."""
import functools
import importlib.util
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from annzarro.tests.layers import cov_format, plan as planner, testmap

REAL = Path(__file__).resolve().parents[3]
B = "annzarro/tests/browser/test_a.py"
P = "annzarro/tests/core/test_core.py"
NOW = datetime(2026, 12, 2, tzinfo=timezone.utc)


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


def _lines(n, fmt="x%d();"):
    return "".join(fmt % i + "\n" for i in range(1, n + 1))


def _write(repo, rel, text):
    p = Path(repo) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


FILES = {
    "static/js/main.js": _lines(40),
    "static/js/panel.js": _lines(40, "p%d();"),
    "static/js/dead.js": _lines(5, "d%d();"),
    "annzarro/server/core.py": "".join("c%d = %d\n" % (i, i) for i in range(1, 31)),
    "annzarro/server/routes.py": "".join("r%d = %d\n" % (i, i) for i in range(1, 31)),
    "annzarro/server/orphan.py": "o = 1\n",
    B: "".join("def test_b%d():\n    pass\n\n" % i for i in range(8)),
    P: "".join("def test_p%d():\n    pass\n\n" % i for i in range(8)),
    "annzarro/tests/browser/helpers.py": "def h():\n    pass\n",
    "annzarro/tests/browser/uses_helper.py": "x = 1\n",
    "annzarro/tests/js/x.test.mjs": "// node\n",
    "annzarro/tests/utils/test_changelog.py": "def test_c():\n    pass\n",
    "annzarro/tests/utils/test_layers_x.py": "def test_l():\n    pass\n",
    "annzarro/tests/layers/rules.json": (REAL / "annzarro/tests/layers/rules.json").read_text(),
    "docs/index.md": "docs\n",
    "CHANGELOG.md": "# c\n",
    "static/css/app.css": "a{}\n",
    "static/vendor/lib.js": "v\n",
}
FILES[B] = FILES[B].replace("import", "import")      # test_a imports the helper below
FILES[B] = "from annzarro.tests.browser import helpers\n\n" + FILES[B]
FILES["annzarro/tests/browser/__init__.py"] = ""
FILES["annzarro/tests/__init__.py"] = ""
FILES["annzarro/__init__.py"] = ""


def _t(f, name, kind):
    return "%s::%s" % (f, name), kind


def _coverage(out):
    """browser b0..b7, python p0..p7. main.js 1-10 is executed by everything browser (100% fan-out). panel.js: 1-10 by b0,
    11-20 by b1 and b2, 21-25 by b0..b3 (4 of 8). routes.py 1-10 by p0, 11-20 by p1 and p2; core.py 1-30 by all python.
    b7 is incomplete and touched panel.js. panel.js 31-40 is run by nobody."""
    for i in range(8):
        js = {"static/js/main.js": range(1, 11)}
        if i == 0:
            js["static/js/panel.js"] = list(range(1, 11)) + list(range(21, 26))
        if i in (1, 2):
            js["static/js/panel.js"] = range(11, 26)
        if i == 3:
            js["static/js/panel.js"] = range(21, 26)
        if i == 7:
            js["static/js/panel.js"] = [1]
        cov_format.write_record(str(out), "%s::test_b%d" % (B, i), "browser", js=js, outcome="passed",
                                incomplete=["navigation"] if i == 7 else None)
        py = {"annzarro/server/core.py": range(1, 31)}
        if i == 0:
            py["annzarro/server/routes.py"] = range(1, 11)
        if i in (1, 2):
            py["annzarro/server/routes.py"] = range(11, 21)
        cov_format.write_record(str(out), "%s::test_p%d" % (P, i), "python", py=py, outcome="passed")
    cov_format.write_record(str(out), "annzarro/tests/js/x.test.mjs", "node-suite", js={"static/js/main.js": range(1, 41)})


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("plan")
    repo = root / "repo"
    for rel, text in FILES.items():
        _write(repo, rel, text)
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "m")
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    rec = root / "rec"
    _coverage(rec)
    db = str(root / "map.sqlite")
    testmap.build(str(rec), db, str(repo), commit=sha, built_at="2026-12-01T00:00:00Z")
    return SimpleNamespace(repo=repo, db=db, sha=sha)


@pytest.fixture
def repo(world):
    yield world.repo
    _git(world.repo, "checkout", "-q", "--", ".")
    _git(world.repo, "reset", "-q", "--hard")
    _git(world.repo, "clean", "-qfd")


def plan(world, **kw):
    kw.setdefault("now", NOW)
    return planner.make_plan(str(world.repo), world.db, **kw)


def replace_line(repo, rel, n, text):
    p = Path(repo) / rel
    lines = p.read_text().split("\n")
    lines[n - 1] = text
    p.write_text("\n".join(lines))


def ids(p):
    return sorted(i.split("::")[1] for i in p.tests)


def test_an_edit_selects_the_tests_that_ran_those_lines_and_is_sufficient(world, repo):
    replace_line(repo, "static/js/panel.js", 15, "changed();")
    p = plan(world)
    assert ids(p) == ["test_b1", "test_b2", "test_b7"] and p.verdict == "L2 SUFFICIENT"      # b7: incomplete, touched the file
    assert any(path == "static/js/panel.js" and how == "map" for path, how, _ in p.placed)
    assert p.tests[B + "::test_b1"]["reasons"] == ["static/js/panel.js:15-15"]


def test_a_pure_insertion_uses_the_line_before_and_after(world, repo):
    path = Path(repo) / "static/js/panel.js"
    lines = path.read_text().split("\n")
    lines.insert(10, "inserted();")                      # between old lines 10 and 11
    path.write_text("\n".join(lines))
    assert ids(plan(world)) == ["test_b0", "test_b1", "test_b2", "test_b7"]


def test_a_deletion_uses_the_deleted_lines(world, repo):
    path = Path(repo) / "static/js/panel.js"
    lines = path.read_text().split("\n")
    del lines[10:12]                                     # old lines 11-12
    path.write_text("\n".join(lines))
    assert ids(plan(world)) == ["test_b1", "test_b2", "test_b7"]


def test_a_renamed_and_edited_source_is_followed_through_its_old_path(world, repo):
    _git(repo, "mv", "static/js/panel.js", "static/js/panel2.js")
    replace_line(repo, "static/js/panel2.js", 15, "changed();")
    p = plan(world)
    assert ids(p) == ["test_b1", "test_b2", "test_b7"]
    assert any(path == "static/js/panel2.js" and "was static/js/panel.js" in d for path, _, d in p.placed)


def test_lines_no_test_executes_are_listed_and_choose_nothing(world, repo):
    replace_line(repo, "static/js/panel.js", 35, "untested();")
    p = plan(world)
    assert ids(p) == ["test_b7"] and p.untested == ["static/js/panel.js:35"]            # only the widened incomplete test


def test_a_changed_test_file_runs_whole_and_a_node_suite_is_left_to_the_node_stage(world, repo):
    with open(Path(repo) / B, "a") as fh:
        fh.write("def test_new():\n    pass\n")
    with open(Path(repo) / "annzarro/tests/js/x.test.mjs", "a") as fh:
        fh.write("// more\n")
    p = plan(world)
    assert p.files == {B: "changed test file"} and p.verdict == "L2 SUFFICIENT"
    assert any("Node stage" in d for _, _, d in p.placed)


def test_a_new_test_file_is_run(world, repo):
    _write(repo, "annzarro/tests/core/test_fresh.py", "def test_f():\n    pass\n")
    assert "annzarro/tests/core/test_fresh.py" in plan(world).files


def test_a_helper_runs_the_tests_that_import_it_and_the_plan_is_wide(world, repo):
    with open(Path(repo) / "annzarro/tests/browser/helpers.py", "a") as fh:
        fh.write("def more():\n    pass\n")
    p = plan(world)
    assert B in p.files and p.verdict.startswith("WIDE: test infrastructure changed")


def test_a_conftest_runs_its_directory(world, repo):
    _write(repo, "annzarro/tests/core/conftest.py", "x = 1\n")
    p = plan(world)
    assert P in p.files and B not in p.files and "WIDE" in p.verdict


def test_a_changed_line_executed_by_more_than_a_quarter_of_the_tests_is_wide(world, repo):
    replace_line(repo, "static/js/main.js", 3, "changed();")
    p = plan(world)
    assert p.verdict.startswith("WIDE") and "static/js/main.js:3-3 is executed by 100% of the browser tests" in p.verdict
    replace_line(repo, "static/js/main.js", 3, "x3();")
    replace_line(repo, "annzarro/server/core.py", 5, "c5 = 0")
    assert "100% of the python tests" in plan(world).verdict


def test_a_line_four_of_eight_tests_run_is_wide_but_three_is_not(world, repo):
    replace_line(repo, "static/js/panel.js", 22, "changed();")                    # b0..b3 = 50% of the browser tests
    assert "50% of the browser tests" in plan(world).verdict
    _git(repo, "checkout", "-q", "--", ".")
    replace_line(repo, "annzarro/server/routes.py", 12, "r12 = 0")               # p1, p2 = 25%: not above the limit
    assert plan(world).verdict == "L2 SUFFICIENT"


def test_the_budget_cuts_by_specificity_and_the_plan_says_so(world, repo):
    for n in (5, 15):
        replace_line(repo, "static/js/panel.js", n, "changed();")
    p = plan(world, budget=5)                                                       # 4 s per browser test by default
    assert len(p.tests) == 1 and p.dropped == 3 and "cut at the 5 s budget" in p.verdict
    assert list(p.tests)[0].endswith("test_b0")                                     # the only test that ran line 5 alone ranks first


def test_an_unmapped_source_file_is_wide_and_an_unmapped_server_file_adds_the_server_suite(world, repo):
    replace_line(repo, "static/js/dead.js", 2, "changed();")
    p = plan(world)
    assert "UNMAPPED: static/js/dead.js" in "\n".join(p.warnings) and p.verdict.startswith("WIDE: unmapped")
    assert not p.files
    replace_line(repo, "annzarro/server/orphan.py", 1, "o = 2")
    assert planner.SERVER_SUITE in plan(world).files


def test_a_new_source_file_follows_its_importer_and_is_unmapped_without_one(world, repo):
    _write(repo, "static/js/newmod.js", "export const a = 1;\n")
    assert plan(world).verdict.startswith("WIDE: unmapped source file static/js/newmod.js")
    replace_line(repo, "static/js/panel.js", 15, "import { a } from './newmod.js';")
    p = plan(world)
    assert p.verdict == "L2 SUFFICIENT" and ids(p) == ["test_b1", "test_b2", "test_b7"]
    assert any(path == "static/js/newmod.js" and how == "new source" for path, how, _ in p.placed)


def test_path_rules_docs_changelog_css_vendor_and_the_layer_tooling(world, repo):
    replace_line(repo, "docs/index.md", 1, "more docs")
    p = plan(world)
    assert p.verdict == "L2 SUFFICIENT" and not p.files and not p.tests
    replace_line(repo, "CHANGELOG.md", 1, "# changed")
    assert "annzarro/tests/utils/test_changelog.py" in plan(world).files
    replace_line(repo, "static/css/app.css", 1, "b{}")
    assert "global CSS" in plan(world).verdict
    replace_line(repo, "static/vendor/lib.js", 1, "w")
    assert "vendored bundle" in plan(world).verdict
    _git(repo, "checkout", "-q", "--", ".")
    replace_line(repo, "annzarro/tests/layers/rules.json", 2, ' "version": 2,')
    p = plan(world)
    assert "annzarro/tests/utils/test_layers_x.py" in p.files and p.verdict == "L2 SUFFICIENT"


def test_a_stale_map_is_wide_and_adds_the_server_suite(world, repo):
    p = plan(world, now=datetime(2027, 1, 20, tzinfo=timezone.utc))
    assert p.verdict.startswith("WIDE: STALE MAP") and planner.SERVER_SUITE in p.files


def test_more_than_25_source_files_is_wide(world, repo):
    for i in range(26):
        _write(repo, "static/js/gen%d.js" % i, "x();\n")
    assert "26 source files changed (limit 25)" in plan(world).verdict


def test_a_declared_reason_makes_the_plan_wide(world, repo):
    replace_line(repo, "static/js/panel.js", 15, "changed();")
    assert plan(world, declared=["LINUX-SENSITIVE: font heights"]).verdict == "WIDE: declared: LINUX-SENSITIVE: font heights"


def test_tests_already_green_in_l1_are_not_run_again_and_a_vanished_test_is_not_planned(world, repo):
    replace_line(repo, "static/js/panel.js", 15, "changed();")
    p = plan(world, skip={B + "::test_b1"})
    assert ids(p) == ["test_b2", "test_b7"] and p.skipped_green == 1
    _git(repo, "reset", "-q", "--hard")
    replace_line(repo, "annzarro/server/routes.py", 5, "r5 = 0")                    # p0 only
    _git(repo, "rm", "-q", P)
    p = plan(world)
    assert not p.tests and any("GONE" in w and "test_p0" in w for w in p.warnings)


def test_the_plan_file_is_what_gate_l2_reads(world, repo, tmp_path):
    replace_line(repo, "static/js/panel.js", 15, "changed();")
    p = plan(world)
    planner.write_plan(p, str(repo), "test")
    spec = importlib.util.spec_from_file_location("gate_for_plan", str(REAL / "scripts" / "gate.py"))
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    assert sorted(gate.read_l2_ids(str(repo))) == sorted(p.tests)
    assert (Path(repo) / ".gate" / "L2-plan.txt").read_text().startswith("# L2 plan")


def test_glob_matching():
    assert planner.glob_match("docs/**", "docs/a/b.md") and planner.glob_match("*.md", "README.md")
    assert not planner.glob_match("*.md", "docs/a.md") and planner.glob_match("static/css/**", "static/css/x/y.css")
    assert planner.glob_match("**/*.py", "a/b/c.py") and not planner.glob_match("scripts/gate.py", "scripts/gate.pyc")


def test_the_commands_plan_and_map_info(world, repo, capsys, monkeypatch):
    spec = importlib.util.spec_from_file_location("gate_cmds", str(REAL / "scripts" / "gate.py"))
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    monkeypatch.setenv("ANNZARRO_GATE_LEDGER", str(repo.parent / "ledger.jsonl"))
    # the fixture's map is dated 2026-12-01 and cmd_plan reads the real clock: unpinned, the map turns stale (older than 14 days)
    # and the plan WIDE on 2026-12-15, whatever the code does
    monkeypatch.setattr(planner, "make_plan", functools.partial(planner.make_plan, now=NOW))
    replace_line(repo, "static/js/panel.js", 15, "changed();")
    # the command reads the real clock, so the map it plans from is built now: a map of a fixed date goes stale on its 15th day
    fresh = str(repo.parent / "map-now.sqlite")
    _coverage(repo.parent / "rec-now")
    testmap.build(str(repo.parent / "rec-now"), fresh, str(repo), commit=world.sha)
    args = SimpleNamespace(map=fresh, base=None, budget=900, declare=None)
    assert gate.cmd_plan(str(repo), args) == 0
    out = capsys.readouterr().out
    assert "L2 SUFFICIENT" in out and "wrote" in out and (Path(repo) / ".gate/L2-plan.txt").exists()
    assert gate.cmd_plan(str(repo), SimpleNamespace(map=str(repo.parent / "none.sqlite"), base=None, budget=900, declare=None)) == 2
    assert gate.cmd_map(str(repo), SimpleNamespace(action="info", args=[fresh], no_collect=True)) == 0
    assert "map commit" in capsys.readouterr().out


def test_the_committed_rules_file_is_well_formed():
    rules = planner.load_rules(str(REAL))
    assert rules and all(r["action"] in ("note", "files", "wide", "grep") and r["glob"] for r in rules)


# ---------------------------------------------------------------- end to end on a map from the real collectors

def test_end_to_end_on_a_real_sample_map(tmp_path_factory):
    pytest.importorskip("playwright.sync_api")
    pytest.importorskip("pytest_cov")
    from annzarro.tests.utils import test_layers_testmap_sample as sample_mod
    root = tmp_path_factory.mktemp("e2e")
    shards, db = sample_mod.collect(root)
    with testmap.TestMap(db) as tm:
        target = sample_mod.BROWSER_TESTS[0]
        covered = tm.lines_of_test(target)
        path = next(p for p in sorted(covered) if p.startswith("static/js/") and len(covered[p]) > 20)
        line = sorted(covered[path])[len(covered[path]) // 2]
        want = set(tm.tests_for(path, line, widen=False))
    wt = root / "wt"
    subprocess.run(["git", "-C", str(REAL), "worktree", "add", "--detach", str(wt), tm_commit(db)], check=True, capture_output=True)
    try:
        p = Path(wt) / path
        lines = p.read_text().split("\n")
        lines[line - 1] += " "
        p.write_text("\n".join(lines))
        got = planner.make_plan(str(wt), db, budget=100000, now=datetime.now(timezone.utc))
        planned = set(got.tests) | {t for t in want if t.split("::")[0] in got.files}
        assert target in planned or any(target.split("::")[0] == f for f in got.files)
        assert want & planned, (want, got.render())
    finally:
        subprocess.run(["git", "-C", str(REAL), "worktree", "remove", "--force", str(wt)], capture_output=True)


def tm_commit(db):
    with testmap.TestMap(db) as tm:
        return tm.meta["map_commit"]
