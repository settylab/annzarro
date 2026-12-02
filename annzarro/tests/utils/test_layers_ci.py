"""The CI workflows and the Linux canary set stay consistent with each other and with the suite."""
import json
import os
import re
import subprocess
import sys

import pytest
import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
WF = os.path.join(ROOT, ".github", "workflows")
CANARY = os.path.join(ROOT, "annzarro", "tests", "layers", "canary-linux.json")

# every cell the old tests.yml matrix ran, now owned by full-suite.yml (L3)
L3_CELLS = [
    ("pytest + JS + ESLint (Python 3.9)", "3.9", "-n auto annzarro/tests"),
    ("pytest + JS + ESLint (Python 3.13)", "3.13", "-n auto annzarro/tests --ignore=annzarro/tests/browser"),
    ("browser tests 1/4 (Python 3.13)", "3.13", "annzarro/tests/browser --shard 1/4"),
    ("browser tests 2/4 (Python 3.13)", "3.13", "annzarro/tests/browser --shard 2/4"),
    ("browser tests 3/4 (Python 3.13)", "3.13", "annzarro/tests/browser --shard 3/4"),
    ("browser tests 4/4 (Python 3.13)", "3.13", "annzarro/tests/browser --shard 4/4"),
]


def load(name):
    with open(os.path.join(WF, name), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def test_full_suite_keeps_every_l3_cell():
    cells = [(c["name"], c["python"], c["pytest"]) for c in load("full-suite.yml")["jobs"]["test"]["strategy"]["matrix"]["include"]]
    assert cells == L3_CELLS


def test_full_suite_shard_count_matches_the_shard_test():
    src = open(os.path.join(ROOT, "annzarro", "tests", "utils", "test_browser_shards.py"), encoding="utf-8").read()
    shards = int(re.search(r"^SHARDS = (\d+)", src, re.M).group(1))
    for c in load("full-suite.yml")["jobs"]["test"]["strategy"]["matrix"]["include"]:
        m = re.search(r"--shard \d+/(\d+)", c["pytest"])
        if m:
            assert int(m.group(1)) == shards


def test_l3_is_not_triggered_by_ordinary_pull_requests_alone():
    on = load("full-suite.yml")[True]           # PyYAML reads the key `on` as True
    assert "pull_request" in on and "schedule" in on and "workflow_dispatch" in on


def test_tests_yml_l1_jobs_call_the_gate_and_the_canary():
    jobs = load("tests.yml")["jobs"]
    assert set(jobs) == {"l1", "l1-py39", "import"}
    l1 = json.dumps(jobs["l1"])
    assert "scripts/gate.py L1" in l1
    assert "canary-linux.json" in l1
    l39 = json.dumps(jobs["l1-py39"])
    assert "compileall" in l39 and "--select-from" in l39 and "l1.json:python" in l39 and "--test" in l39


def test_tests_yml_matrix_cells_are_not_the_old_ones_but_all_moved():
    jobs = load("tests.yml")["jobs"]
    assert "test" not in jobs                    # the old matrix lives in full-suite.yml only
    assert jobs["import"]["strategy"]["matrix"]["python"] == ["3.10", "3.11", "3.12"]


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
    ids = [t["id"] for t in canary()["tests"]]
    files = sorted({i.split("::")[0] for i in ids})
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"] + files,
                         cwd=ROOT, capture_output=True, text=True)
    collected = set(out.stdout.split())
    missing = [i for i in ids if i not in collected]
    assert not missing, missing

