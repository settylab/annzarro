"""Command line for the collectors that run outside pytest.

``python -m annzarro.tests.layers.cov_cli node OUT [SUITE ...] [--concurrency 8]``
    Node suites under V8 coverage, one record per suite (default: every ``annzarro/tests/js/*.test.mjs``).
``python -m annzarro.tests.layers.cov_cli python DB OUT``
    Records from a coverage data file made by ``pytest --cov=annzarro --cov-context=test``.
``python -m annzarro.tests.layers.cov_cli python-run OUT [PYTEST ARGS ...]``
    The whole in-process collection in one command: runs pytest with ``--cov=annzarro --cov-context=test`` and the plugin's
    outcome mode (so every test has a record with its outcome, also one that ran no measured line), then harvests the
    coverage into the same records. Wrap it in ``run-test`` like any test run.
``python -m annzarro.tests.layers.cov_cli info OUT [OUT ...]``
    Count the records per kind.
Run from the repo root (or set ``ANNZARRO_COV_REPO``).
"""
import argparse
import glob
import os
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cov_cli", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("node")
    n.add_argument("out")
    n.add_argument("suites", nargs="*")
    n.add_argument("--concurrency", type=int, default=8)
    p = sub.add_parser("python")
    p.add_argument("db")
    p.add_argument("out")
    r = sub.add_parser("python-run")
    r.add_argument("out")
    r.add_argument("pytest_args", nargs=argparse.REMAINDER)
    i = sub.add_parser("info")
    i.add_argument("out", nargs="+")
    a = ap.parse_args(argv)
    repo = os.path.realpath(os.environ.get("ANNZARRO_COV_REPO") or os.getcwd())
    sys.path.insert(0, repo)
    if a.cmd == "node":
        from annzarro.tests.layers import cov_node
        suites = a.suites or sorted(glob.glob(os.path.join(repo, "annzarro/tests/js/*.test.mjs")))
        reports = {}
        codes = cov_node.run_suites(suites, a.out, repo, a.concurrency, reports=reports)
        bad = [s for s, c in codes.items() if c]
        for s in bad:
            print("FAILED %s (exit %d)" % (os.path.relpath(s, repo) if os.path.isabs(s) else s, codes[s]))
            for line in reports.get(s, "").splitlines():
                print("    " + line)
        print("%d suites, %d failed%s" % (len(codes), len(bad), ": " + ", ".join(os.path.basename(s) for s in bad) if bad else ""))
        return 1 if bad else 0
    if a.cmd == "python":
        from annzarro.tests.layers import cov_python
        print("%d tests" % cov_python.harvest(a.db, a.out, repo))
        return 0
    if a.cmd == "python-run":
        from annzarro.tests.layers import cov_python
        return cov_python.run(a.out, repo, a.pytest_args)
    from annzarro.tests.layers import cov_format
    recs = cov_format.load_records(a.out)
    kinds = {}
    for r in recs:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print("%d records: %s" % (len(recs), ", ".join("%s %d" % kv for kv in sorted(kinds.items()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
