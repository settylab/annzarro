"""The CI workflows and the Linux canary set stay consistent with each other and with the suite."""
import importlib.util
import json
import os
import re
import subprocess
import sys

import pytest
import yaml

from annzarro.tests.utils.test_browser_shards import RELEASE_ZARR_SHARDS, SERVER_SHARDS, SHARDS

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
WF = os.path.join(ROOT, ".github", "workflows")
CANARY = os.path.join(ROOT, "annzarro", "tests", "layers", "canary-linux.json")

# every cell the old tests.yml matrix ran, now owned by full-suite.yml (L3)
L3_CELLS = [
    ("pytest + JS + ESLint (Python 3.11, zarr 2)", "3.11", "-n auto annzarro/tests"),
    *((f"pytest + JS + ESLint {i}/4 (Python 3.13)", "3.13", f"-n auto annzarro/tests --ignore=annzarro/tests/browser --shard {i}/4") for i in range(1, 5)),
    *((f"browser tests {i}/8 (Python 3.13)", "3.13", f"annzarro/tests/browser --shard {i}/8") for i in range(1, 9)),
]


def load(name):
    with open(os.path.join(WF, name), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def test_full_suite_keeps_every_l3_cell():
    cells = [(c["name"], c["python"], c["pytest"]) for c in load("full-suite.yml")["jobs"]["test"]["strategy"]["matrix"]["include"]]
    assert cells == L3_CELLS


def test_full_suite_shard_count_matches_the_shard_test():
    jobs = load("full-suite.yml")["jobs"]
    cells = [c["pytest"] for c in jobs["test"]["strategy"]["matrix"]["include"]]
    for tests, n in (("annzarro/tests/browser", SHARDS), ("-n auto annzarro/tests --ignore=annzarro/tests/browser", SERVER_SHARDS)):
        assert [c for c in cells if c.startswith(f"{tests} --shard ")] == [f"{tests} --shard {i}/{n}" for i in range(1, n + 1)]
    release = jobs["release-zarr"]
    assert release["strategy"]["matrix"]["shard"] == [f"{i}/{RELEASE_ZARR_SHARDS}" for i in range(1, RELEASE_ZARR_SHARDS + 1)]
    assert "--shard ${{ matrix.shard }}" in release["steps"][-1]["run"]
    assert release["timeout-minutes"] == 90, "the slowest of three parts took more than 60"


def test_l3_is_not_triggered_by_ordinary_pull_requests_alone():
    on = load("full-suite.yml")[True]           # PyYAML reads the key `on` as True
    assert "pull_request" in on and "schedule" in on and "workflow_dispatch" in on


def test_l3_workflow_run_starts_only_when_tests_succeeded():
    plan = load("full-suite.yml")["jobs"]["plan"]
    cond = " ".join(str(plan["if"]).split())
    assert "github.event_name != 'workflow_run'" in cond, "other triggers are unaffected"
    assert "github.event.workflow_run.conclusion == 'success'" in cond
    assert "github.event.workflow_run.event == 'push'" in cond
    assert "github.event.workflow_run.head_repository.full_name == github.repository" in cond
    jobs = load("full-suite.yml")["jobs"]
    for name in ("test", "release-zarr", "partial"):
        assert "plan" in jobs[name]["needs"], "a skipped plan job skips these too"
    assert "needs.plan.outputs.run == 'true'" in jobs["verdict"]["if"], "no verdict when plan was skipped"
    assert jobs["verdict"]["name"] == "L3 verdict" and plan["name"] == "Should L3 run?"


def test_tests_yml_l1_jobs_call_the_gate_and_the_canary():
    jobs = load("tests.yml")["jobs"]
    assert set(jobs) == {"l1-browser", "l1-rest", "l1", "l1-zarr2", "import"}
    assert "scripts/gate.py L1 --lane A" in json.dumps(jobs["l1-browser"])
    assert "scripts/gate.py L1 --lane B" in json.dumps(jobs["l1-rest"])
    assert "canary-linux.json" in json.dumps(jobs["l1-rest"])
    # the required check keeps its name, runs whatever the lanes did (a skipped check counts as passed) and needs both
    l1 = jobs["l1"]
    assert l1["name"] == "L1 (Python 3.13)" and l1["needs"] == ["l1-browser", "l1-rest"] and l1["if"] == "always()"
    step = json.dumps(l1["steps"])
    assert "needs.l1-browser.result" in step and "needs.l1-rest.result" in step
    assert step.count("= success") == 2
    zarr2 = json.dumps(jobs["l1-zarr2"])
    assert '"python": "3.11"' in zarr2 and "zarr<3" in zarr2 and "--select-from" in zarr2 and "l1.json:python" in zarr2 and "--test" in zarr2


def test_the_release_zarr_job_runs_the_python_suite_on_3_11_with_the_pinned_zarr():
    jobs = load("full-suite.yml")["jobs"]
    job = jobs["release-zarr"]
    assert "release-zarr" in jobs["verdict"]["needs"], "the tag guard reads the verdict, which must wait for it"
    assert "partial != 'true'" in job["if"], "dispatched partial runs skip it"
    assert "release-zarr" not in load("tests.yml")["jobs"], "too slow for L1"
    assert job["name"] == "pytest ${{ matrix.shard }} (Python 3.11, release zarr)"
    text = json.dumps(job)
    assert '"python": "3.11"' in text and "zarr==${RELEASE_ZARR}" in text and job["env"]["RELEASE_ZARR"] == "3.1.6"
    assert "--ignore=annzarro/tests/browser" in text and "--ignore=annzarro/tests/e2e" in text, "no browsers in this job"
    assert '"browser": "false"' in text


def test_tests_yml_matrix_cells_are_not_the_old_ones_but_all_moved():
    jobs = load("tests.yml")["jobs"]
    assert "test" not in jobs                    # the old matrix lives in full-suite.yml only
    assert jobs["import"]["strategy"]["matrix"]["python"] == ["3.11", "3.12", "3.13", "3.14"]


@pytest.mark.parametrize("name", ["release.yml", "build.yml"])
def test_the_tag_guard_precedes_every_publishing_job(name):
    jobs = load(name)["jobs"]
    assert "l3-green" in jobs
    assert "check-l3-green.sh" in json.dumps(jobs["l3-green"])
    for job, spec in jobs.items():
        if job == "l3-green":
            continue
        needs = spec.get("needs") or []
        needs = [needs] if isinstance(needs, str) else needs
        # a job reaches l3-green directly or through another job that does
        assert "l3-green" in needs or any(n != "l3-green" and "l3-green" in (
            jobs[n].get("needs") if isinstance(jobs[n].get("needs"), list) else [jobs[n].get("needs")]) for n in needs), job


def test_testmap_workflow_uploads_the_map_artifact():
    wf = load("testmap.yml")
    text = json.dumps(wf)
    assert "testmap.sqlite.gz" in text and '"name": "testmap"' in text
    assert "annzarro.tests.layers.testmap" in text and "cov_cli" in text
    assert "full-suite" not in text


def test_the_map_is_built_from_every_shard_and_can_be_started_by_a_push():
    """A map without the browser or the Node shard looks fine and is not: the merge checks that every matrix shard arrived.
    The workflow is not on the default branch, so it cannot be dispatched by name; a push to testmap/* runs it."""
    wf = load("testmap.yml")
    slugs = [m["slug"] for m in wf["jobs"]["shard"]["strategy"]["matrix"]["include"]]
    assert sorted(slugs) == ["browser-1", "browser-2", "browser-3", "browser-4", "e2e", "node", "python"]
    merge = json.dumps(wf["jobs"]["merge"])
    checked = re.search(r"for s in ([a-z0-9 \\-]+); do", merge.replace("\\n", " "))
    assert checked and sorted(checked.group(1).split()) == sorted(slugs)
    triggers = wf.get(True) or wf.get("on")           # PyYAML reads the key `on` as True
    assert triggers["push"]["branches"] == ["testmap/**"] and "workflow_dispatch" in triggers


def canary():
    with open(CANARY, encoding="utf-8") as fh:
        return json.load(fh)


def test_canary_entries_have_reasons_and_no_duplicates():
    tests = canary()["tests"]
    ids = [t["id"] for t in tests]
    assert ids and len(ids) == len(set(ids))
    assert all(t["reason"].strip() for t in tests)
    assert canary()["budget_seconds"] <= 180


def test_canary_ids_exist_in_the_suite():
    # the canary tests are browser tests: a job that installs no Playwright (the map's Python shard) cannot import their
    # modules, so nothing is collected there. Where the browser is required, a missing Playwright fails as it does everywhere.
    if importlib.util.find_spec("playwright") is None:
        if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
            pytest.fail("playwright is not installed but ANNZARRO_REQUIRE_BROWSER=1")
        pytest.skip("playwright is not installed: the canary tests (browser tests) cannot be collected here")
    ids = [t["id"] for t in canary()["tests"]]
    files = sorted({i.split("::")[0] for i in ids})
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"] + files,
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    collected = set(out.stdout.split())
    missing = [i for i in ids if i not in collected]
    assert not missing, missing

