"""In-process Python tests: per-test records from a ``pytest --cov=annzarro --cov-context=test`` data file.

coverage.py names the contexts ``<nodeid>|setup``, ``<nodeid>|run`` and ``<nodeid>|teardown``; they are merged by
stripping the suffix. Lines run at import time (context ``""``: ``def`` lines, constants) are added to every test that
ran any line of the same file. Lines are restricted to ``annzarro/`` outside ``annzarro/tests/``.
"""
import os
import subprocess
import sys

from annzarro.tests.layers import cov_format

_PHASES = ("|setup", "|run", "|teardown")


def test_id(context):
    for ph in _PHASES:
        if context.endswith(ph):
            return context[:-len(ph)]
    return context


def harvest(db, out, repo, kind="python", known=()):
    """Write one record per test found in the coverage data file ``db``. Returns the number of tests.

    A test that ran no line of ``annzarro/`` leaves no trace in the data file; pass the node ids of the run as ``known``
    (from the junit file or the collection) to give those an empty record too."""
    from coverage import CoverageData
    data = CoverageData(basename=db)
    data.read()
    root = os.path.realpath(os.path.join(repo, "annzarro")) + os.sep
    repo_real = os.path.realpath(repo)
    per, startup = {}, {}               # startup: lines run at import time, under no test's context
    for f in data.measured_files():
        real = os.path.realpath(f)
        if not real.startswith(root) or os.sep + "tests" + os.sep in real[len(root) - 1:]:
            continue
        rel = os.path.relpath(real, repo_real).replace(os.sep, "/")
        for line, ctxs in data.contexts_by_lineno(f).items():
            for c in ctxs:
                if c:
                    per.setdefault(test_id(c), {}).setdefault(rel, set()).add(line)
                else:
                    startup.setdefault(rel, set()).add(line)
    for tid in known:
        per.setdefault(tid, {})
    for py in per.values():             # import-time lines of a file belong to every test that ran code in it
        for rel in py:
            py[rel] |= startup.get(rel, set())
    for tid, py in per.items():
        cov_format.write_record(out, tid, kind, py=py)
    return len(per)


def command(out, args):
    """The pytest command line of the in-process collection (``args`` after ``--`` are passed through)."""
    args = [a for a in args if a != "--"]
    return [sys.executable, "-m", "pytest", "-p", "annzarro.tests.layers.cov_plugin", "-p", "no:cacheprovider",
            "--cov=annzarro", "--cov-context=test", "--cov-report="] + args


def run(out, repo, args):
    """Run the in-process tests under coverage with the plugin's outcome mode, then harvest the contexts into the records.

    The plugin writes a record (with the outcome) for every test, so a test that touched no measured line is in the map
    without anyone passing a list of ids. Returns pytest's exit code (a failing test does not stop the harvest)."""
    os.makedirs(out, exist_ok=True)
    db = os.path.join(out, "py.cov")
    env = dict(os.environ, ANNZARRO_COV_OUT=out, ANNZARRO_COV_OUTCOMES="1", ANNZARRO_COV_REPO=repo, COVERAGE_FILE=db)
    code = subprocess.run(command(out, args), cwd=repo, env=env).returncode
    if os.path.exists(db):
        print("%d tests with coverage" % harvest(db, out, repo))
    return code
