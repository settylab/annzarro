"""Node suites: V8 coverage per suite file (``NODE_V8_COVERAGE``), not per test.

All Node suites run in L1, so L2 never selects among them; the per-suite data feeds the report of which JS lines only
Node, only the browser, or nothing reaches. The record's ``test`` is the suite path relative to the repo.
"""
import glob
import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urlparse

from annzarro.tests.layers import cov_format, cov_v8


def lines_from_v8_dir(folder, repo):
    """``{rel path: set(lines)}`` of ``static/js`` from the JSON files ``NODE_V8_COVERAGE`` wrote into ``folder``."""
    repo_real = os.path.realpath(repo)
    out = {}
    for f in glob.glob(os.path.join(folder, "*.json")):
        with open(f) as fh:
            result = json.load(fh).get("result", [])
        for script in result:
            url = script["url"]
            if not url.startswith("file://"):
                continue
            path = os.path.realpath(unquote(urlparse(url).path))
            if not path.startswith(os.path.join(repo_real, "static", "js") + os.sep) or not os.path.isfile(path):
                continue
            rel = os.path.relpath(path, repo_real).replace(os.sep, "/")
            out.setdefault(rel, set()).update(cov_v8.covered_lines(path, script["functions"]))
    return out


def failure_report(output, limit=60, width=300):
    """What a failed suite said: node's "failing tests:" section (each failure with its message and stack), else the last
    lines of the run. Lines are cut at ``width`` characters, so one huge value cannot flood a CI log."""
    lines = output.splitlines()
    for i, line in enumerate(lines):
        if "failing tests:" in line:
            lines = lines[i:i + limit]
            break
    else:
        lines = lines[-30:]
    return "\n".join(l if len(l) <= width else l[:width] + "...(%d characters)" % len(l) for l in lines)


def run_suite_detailed(suite, out, repo, node="node"):
    """Run one ``*.test.mjs`` under V8 coverage and write its record. Returns ``(return code, report of the failure or "")``."""
    rel = os.path.relpath(os.path.realpath(suite) if os.path.isabs(suite) else os.path.realpath(os.path.join(repo, suite)),
                          os.path.realpath(repo)).replace(os.sep, "/")
    work = tempfile.mkdtemp(prefix="v8cov-")
    try:
        proc = subprocess.run([node, "--max-semi-space-size=64", "--test", os.path.join(repo, rel)], cwd=repo,
                              capture_output=True, env=dict(os.environ, NODE_V8_COVERAGE=work))
        cov_format.write_record(out, rel, "node-suite", js=lines_from_v8_dir(work, repo))
        report = ""
        if proc.returncode:
            report = failure_report((proc.stdout + b"\n" + proc.stderr).decode("utf-8", "replace"))
        return proc.returncode, report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_suite(suite, out, repo, node="node"):
    """As ``run_suite_detailed``, the return code only."""
    return run_suite_detailed(suite, out, repo, node)[0]


def run_suites(suites, out, repo, concurrency=8, node="node", reports=None):
    """``{suite: return code}``; ``concurrency`` processes at once (8 is the L1 point). ``reports``, a dict, is filled with
    ``{suite: what the failed suite said}``."""
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(lambda s: run_suite_detailed(s, out, repo, node), suites))
    if reports is not None:
        reports.update({s: r[1] for s, r in zip(suites, results) if r[0]})
    return {s: r[0] for s, r in zip(suites, results)}
