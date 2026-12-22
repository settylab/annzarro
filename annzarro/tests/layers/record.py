"""``--durations-jsonl FILE``: one JSON line per test with its phase times, for the layered-test tooling.

Fields: nodeid, setup, call, teardown (seconds, null when the phase did not run), total, outcome
(passed, failed, error, skipped, xfailed, xpassed), worker (``main`` or the xdist worker id), pid.
The line is appended with one ``os.write`` on O_APPEND, so xdist workers writing to one file do not
interleave. The xdist controller records nothing (the workers do), so a test is never written twice.
A failed or errored test's line also holds ``error`` (the end of its failure text).

Beside FILE, ``FILE.progress`` gets what a run that is killed would otherwise lose, one JSON line each:
``{"collected": [ids]}`` (each worker, after selection), ``{"start": id}``, ``{"failed": id, "error": text}``
as soon as a phase fails (the teardown may never come), and ``{"crashed": id, "error": text}`` from the
controller when a worker died in a test (no worker is left to write its line). The gate reads both.

Off unless the option, or ``ANNZARRO_DURATIONS_JSONL``, is set.
"""
import json
import os

OPTION = "--durations-jsonl"
ENV = "ANNZARRO_DURATIONS_JSONL"
PROGRESS = ".progress"
MAX_ERROR = 4000
_PHASES = ("setup", "call", "teardown")


def target(config):
    return config.getoption("durations_jsonl") or os.environ.get(ENV) or None


def _is_xdist_controller(config):
    return config.pluginmanager.hasplugin("dsession") and not hasattr(config, "workerinput")


def _outcome(reports):
    for phase in ("setup", "call", "teardown"):
        rep = reports.get(phase)
        if rep is not None and rep.outcome == "failed":
            return "failed" if phase == "call" else "error"
    setup = reports.get("setup")
    if setup is not None and setup.outcome == "skipped":
        return "skipped"
    call = reports.get("call")
    if call is None:
        return "passed"
    if hasattr(call, "wasxfail"):
        return "xfailed" if call.outcome == "skipped" else "xpassed"
    return call.outcome


def _append(path, row):
    line = (json.dumps(row, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def _error(report):
    return str(report.longrepr)[-MAX_ERROR:]


def _progress(config, row):
    state = getattr(config, "_annzarro_durations", None)
    if state:
        _append(state[0] + PROGRESS, row)


def collected(config, items):
    if not _is_xdist_controller(config):
        _progress(config, {"collected": [item.nodeid for item in items]})


def logstart(config, nodeid):
    if not _is_xdist_controller(config):
        _progress(config, {"start": nodeid})


def configure(config):
    path = target(config)
    if not path:
        config._annzarro_durations = None
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    config._annzarro_durations = (path, {})


def logreport(config, report):
    state = getattr(config, "_annzarro_durations", None)
    if not state:
        return
    if _is_xdist_controller(config):    # (the controller's dsession plugin is registered after configure, so ask now)
        if report.when not in _PHASES and report.outcome == "failed":      # xdist's report of a dead worker
            _progress(config, {"crashed": report.nodeid, "error": _error(report)})
        return
    if report.when not in _PHASES:
        return
    if report.outcome == "failed":
        _progress(config, {"failed": report.nodeid, "error": _error(report)})
    path, pending = state
    reports = pending.setdefault(report.nodeid, {})
    reports[report.when] = report
    if report.when != "teardown":
        return
    del pending[report.nodeid]
    times = {p: (round(reports[p].duration, 6) if p in reports else None) for p in _PHASES}
    worker = getattr(config, "workerinput", {}).get("workerid", "main")
    row = dict(nodeid=report.nodeid, **times, total=round(sum(v for v in times.values() if v), 6),
               outcome=_outcome(reports), worker=worker, pid=os.getpid())
    failed = [r for r in reports.values() if r.outcome == "failed"]
    if failed:
        row["error"] = _error(failed[0])
    _append(path, row)
