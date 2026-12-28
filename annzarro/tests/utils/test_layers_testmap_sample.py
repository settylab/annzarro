"""S3 on a small real sample: two browser tests (one module server), three in-process Python tests and two Node suites run
under the real collectors, merged into one map. About 30 s: an L3 test, not an L1 one.

The checks are invariants of the build, not product line numbers: every executed line of every test is found again by
``tests_for`` and by ``lines_of_test``, so the map loses nothing and invents nothing.
"""
import os
import subprocess
import sys

import pytest

from annzarro.tests.layers import cov_format, cov_node, cov_python, testmap

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
BROWSER = "annzarro/tests/browser/test_hover_copy.py"
BROWSER_TESTS = ["%s::test_c_copies_hover[regular]" % BROWSER,
                 "%s::test_c_without_a_label_does_nothing_and_t_toggles[regular]" % BROWSER]
PYTHON = "annzarro/tests/core/test_cell_grid.py"
NODE = ["annzarro/tests/js/about-dialog.test.mjs", "annzarro/tests/js/access-ui.test.mjs"]


def _on_one_processor():
    """Under coverage the server's threads seem to hinder one another: a page took 5 to 18 s to load on four processors, 5 to 7 s on one."""
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})


def _run(args, env, cwd=REPO):
    full = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""), PYTEST_ADDOPTS="", **env)
    full.pop("PYTEST_XDIST_WORKER", None)
    proc = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"] + args, cwd=cwd, env=full,
                          capture_output=True, text=True, encoding="utf-8", timeout=500,
                          preexec_fn=_on_one_processor if hasattr(os, "sched_setaffinity") else None)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-1500:]


def collect(root):
    """Run the real collectors on the sample and build the map under ``root``: ``(shard folders, map path, python count)``-style
    helper for the planner's end-to-end test; returns ``(shards, map path)``."""
    out, shards, summary, n_py = _collect(root)
    return shards, out


def _collect(root):
    browser, python, node = root / "browser", root / "python", root / "node"
    _run(["-p", "annzarro.tests.layers.cov_plugin"] + BROWSER_TESTS,
         {"ANNZARRO_COV_OUT": str(browser), "ANNZARRO_COV_JS": "1", "ANNZARRO_COV_PY": "1", "ANNZARRO_COV_REPO": REPO,
          "ANNZARRO_HOME": str(root / "home")})
    mp = pytest.MonkeyPatch()
    mp.setenv("ANNZARRO_HOME", str(root / "home2"))
    code = cov_python.run(str(python), REPO, [PYTHON, "-q", "-k", "test_every_named_grid_recipe_has_a_mode or test_first_axis_slowest"])
    mp.undo()
    assert code == 0
    n_py = len(cov_format.load_records(str(python)))
    codes = cov_node.run_suites(NODE, str(node), REPO, concurrency=2)
    assert set(codes.values()) == {0}
    out = str(root / "map.sqlite")
    summary = testmap.build([str(browser), str(python), str(node)], out, REPO)
    return out, [str(browser), str(python), str(node)], summary, n_py


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    pytest.importorskip("playwright.sync_api")
    pytest.importorskip("pytest_cov")
    return _collect(tmp_path_factory.mktemp("sample"))


def test_the_sample_builds_a_map_with_every_kind_of_test(sample):
    out, shards, summary, n_py = sample
    with testmap.TestMap(out) as tm:
        kinds = {}
        for nodeid, kind, f in tm.tests:
            kinds[kind] = kinds.get(kind, 0) + 1
        assert kinds == {"browser": 2, "python": n_py, "node-suite": 2} and n_py >= 1
        assert [t[0] for t in tm.tests if t[1] == "browser"] == sorted(BROWSER_TESTS)
        assert tm.meta["map_commit"] == testmap.head_commit(REPO)
        assert tm.outcomes() == {t[0]: "passed" for t in tm.tests if t[1] != "node-suite"}      # Node suites carry none
    assert summary["segments"] > 0 and summary["bytes"] < 5_000_000


def test_every_line_a_test_executed_is_found_again(sample):
    out, shards, summary, n_py = sample
    with testmap.TestMap(out) as tm:
        for rec in cov_format.load_records(shards):
            for which in ("js", "py"):
                for path, runs in rec[which].items():
                    for a, b in runs:
                        assert rec["test"] in tm.tests_for(path, a, b), (rec["test"], path, a, b)
            got = tm.lines_of_test(rec["test"])
            want = {p: s for which in ("js", "py") for p, s in cov_format.to_sets(rec, which).items() if s}
            assert got == want, rec["test"]


def test_the_two_browser_tests_of_one_module_server_differ_and_share_start_up(sample):
    out, shards, summary, n_py = sample
    with testmap.TestMap(out) as tm:
        a, b = (tm.lines_of_test(t) for t in sorted(BROWSER_TESTS))
    server = [p for p in a if p.startswith("annzarro/") and p in b]
    assert server, "the module server's start-up lines belong to both tests"
    assert a != b
