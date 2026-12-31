"""Run every node suite in this directory from pytest.

Suites are discovered by glob (``*.test.mjs``), not listed by hand: a hand
list silently left new suites out of CI (settylab/annzarro#39), and an omitted
suite is indistinguishable from a passing one. Add a ``*.test.mjs`` here and it
runs; there is nothing else to register.

A missing ``node`` is a failure, not a skip, for the same reason. A suite whose
module under test was removed fails on its own import.
"""
import glob
import os
import shutil
import subprocess
import sys

import pytest

JS_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(JS_TEST_DIR)))
SUITES = sorted(os.path.basename(p) for p in glob.glob(os.path.join(JS_TEST_DIR, "*.test.mjs")))


def test_suites_discovered():
    assert SUITES, f"no *.test.mjs found in {JS_TEST_DIR}"


@pytest.mark.parametrize("suite", SUITES)
def test_js_suite(suite):
    node = shutil.which("node")
    assert node is not None, (
        "node is not on PATH; the JS suites cannot run. Install Node.js 22+ "
        "(see package.json) rather than skipping them."
    )
    # A 64 MB young generation, as in package.json: the scaling tests compare the CPU time of a 4,000-dot build with a
    # 40,000-dot one, and Node 22 (CI) scavenges the larger build's live hover text more than Node 25 does, which is
    # memory pressure and not the work growing (ratio 14 to 16 against the bound of 15; 9 to 10 with this flag).
    proc = subprocess.run(
        [node, "--max-semi-space-size=64", "--test", os.path.join(JS_TEST_DIR, suite)],
        cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120,
        # a suite that asks Python (the result body) asks this one, which has annzarro
        env={"ANNZARRO_PYTHON": sys.executable, **os.environ},
    )
    assert proc.returncode == 0, (
        f"node --test failed for {suite}:\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
