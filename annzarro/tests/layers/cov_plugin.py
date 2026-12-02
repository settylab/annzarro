"""pytest plugin for the layered-testing collectors: ``python -m pytest -p annzarro.tests.layers.cov_plugin ...``

Not loaded by default: a plain ``pytest`` run is untouched. Loaded, it does nothing until switched on:

``ANNZARRO_COV_OUT=<dir>``  the output folder (records go to ``<dir>/tests/``, see ``cov_format``)
``ANNZARRO_COV_JS=1``       per-test JS coverage of ``static/js`` through CDP, for every Chromium page a test opens
``ANNZARRO_COV_PY=1``       per-test Python coverage of the ``annzarro`` server subprocess a test starts
``ANNZARRO_COV_OUTCOMES=1`` a record (with the outcome, no coverage) for every test, so a test that ran no measured line still
                            exists in the map; ``cov_cli python-run`` sets it
``ANNZARRO_COV_REPO=<dir>`` the checkout (default: the current directory)
``--cpu-throttle N``        CDP ``Emulation.setCPUThrottlingRate`` for every Chromium page (N > 1 slows the CPU N times);
                            independent of coverage, used by the L2 repeats to make races reproducible

In-process Python tests are not handled here (use ``pytest --cov=annzarro --cov-context=test`` and
``cov_python.harvest``), nor Node suites (``cov_node``). With xdist the plugin runs in every worker; each worker
writes its own tests' records, so no coordination is needed.
"""
import os
import time

import pytest

from annzarro.tests.layers import cov_format

_state = {"tracker": None, "module_dir": None, "module_tests": [], "dirs": []}


def _env():
    return (os.environ.get("ANNZARRO_COV_OUT"), os.environ.get("ANNZARRO_COV_JS") == "1",
            os.environ.get("ANNZARRO_COV_PY") == "1", os.path.realpath(os.environ.get("ANNZARRO_COV_REPO") or os.getcwd()))


def _kind(nodeid):
    return "browser" if nodeid.startswith(("annzarro/tests/browser/", "annzarro/tests/e2e/")) else "python"


def pytest_addoption(parser):
    parser.addoption("--cpu-throttle", type=float, default=1.0, metavar="N",
                     help="slow every Chromium page's CPU N times (CDP Emulation.setCPUThrottlingRate); default 1 = off")


def pytest_configure(config):
    out, js, py, repo = _env()
    throttle = config.getoption("--cpu-throttle")
    if not ((out and js) or throttle > 1):
        return
    try:
        from annzarro.tests.layers.cov_browser import PageTracker
        tracker = PageTracker(repo, coverage=bool(out and js), throttle=throttle)
        tracker.install()
    except ImportError:                 # no playwright: nothing to track
        return
    _state["tracker"] = tracker


_phases = {}


def _outcome(reports):
    """``failed`` if any phase failed, else ``skipped`` if setup or call was skipped (an xfail counts), else ``passed``."""
    if any(r.failed for r in reports):
        return "failed"
    if any(r.skipped for r in reports):
        return "skipped"
    return "passed"


def pytest_runtest_logreport(report):
    """Collect the three phases of a test; at the teardown report write its outcome into the record (merging)."""
    out, js, py, repo = _env()
    if not (out and (js or py or os.environ.get("ANNZARRO_COV_OUTCOMES") == "1")):
        return
    _phases.setdefault(report.nodeid, []).append(report)
    if report.when == "teardown":
        cov_format.write_record(out, report.nodeid, _kind(report.nodeid), outcome=_outcome(_phases.pop(report.nodeid)))


def pytest_unconfigure(config):
    tracker = _state["tracker"]
    if tracker is not None:
        tracker.uninstall()
        _state["tracker"] = None


def _worker():
    return os.environ.get("PYTEST_XDIST_WORKER", "main")


def _record_python(out, repo, folder, tests):
    """Merge the server's contexts found in ``folder`` into the records. Start-up lines (context ``""``) belong to
    every test that used the server, so they are added to each of ``tests``; a named context belongs to its test."""
    from annzarro.tests.layers import cov_server
    got = cov_server.harvest(folder, repo)
    startup = got.pop("", {})
    for nodeid, py in got.items():
        cov_format.write_record(out, nodeid, _kind(nodeid), py=py)
    for nodeid in tests:
        cov_format.write_record(out, nodeid, _kind(nodeid), py=startup)


@pytest.fixture(autouse=True, scope="module")
def _annzarro_cov_module(request):
    out, js, py, repo = _env()
    if not (out and py):
        yield
        return
    from annzarro.tests.layers import cov_server, cov_format as fmt
    folder = os.path.join(out, "pymod", _worker(), fmt.slug(request.node.nodeid))
    mp = pytest.MonkeyPatch()
    for k, v in cov_server.env_for(folder, out, repo).items():
        mp.setenv(k, v)
    _state["module_dir"], _state["module_tests"] = folder, []
    yield
    mp.undo()
    _record_python(out, repo, folder, _state["module_tests"])
    _state["dirs"].append((folder, list(_state["module_tests"])))
    _state["module_dir"] = None


@pytest.fixture(autouse=True)
def _annzarro_cov_test(request, monkeypatch):
    out, js, py, repo = _env()
    tracker = _state["tracker"]
    active = bool(out and (js or py))
    if not active and tracker is None:
        yield
        return
    nodeid = request.node.nodeid
    folder = None
    if active and py:
        from annzarro.tests.layers import cov_server, cov_format as fmt
        if _state["module_dir"]:
            _state["module_tests"].append(nodeid)
            cov_server.switch_context(_state["module_dir"], nodeid)
        folder = os.path.join(out, "py", _worker(), fmt.slug(nodeid))        # a server this test starts itself
        for k, v in cov_server.env_for(folder, out, repo).items():
            monkeypatch.setenv(k, v)
    if tracker is not None and tracker.coverage:
        tracker.begin_test()
    t0 = time.perf_counter()
    yield
    wall = time.perf_counter() - t0
    if not active:
        return
    js_lines, flush_s, incomplete = (tracker.end_test() if tracker is not None and tracker.coverage else ({}, 0.0, []))
    cov_format.write_record(out, nodeid, _kind(nodeid), js=js_lines, wall_s=wall, flush_s=flush_s, incomplete=incomplete)
    if folder:
        monkeypatch.undo()
        _record_python(out, repo, folder, [nodeid])


def pytest_sessionfinish(session, exitstatus):
    """A server that was still saving when its module ended: harvest the module folders once more (union, so safe)."""
    out, js, py, repo = _env()
    if not (out and py):
        return
    for folder, tests in _state["dirs"]:
        _record_python(out, repo, folder, tests)
