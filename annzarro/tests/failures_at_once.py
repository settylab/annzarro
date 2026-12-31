"""``-p annzarro.tests.failures_at_once``: print each failure, with its traceback, when it happens.

pytest prints the failures at the end of a run; one that is stopped at its time limit has said nothing but ``F`` and ``E``. The
Windows job (full-suite.yml) loads this. pytest's own summary stays as it is.
"""
import pytest

_config = None


def pytest_configure(config):
    global _config
    _config = config


@pytest.hookimpl(trylast=True)          # after the reporter's own line for the test
def pytest_runtest_logreport(report):
    out = _config.pluginmanager.get_plugin("terminalreporter")          # an xdist worker has none: the controller prints
    if out is None or not report.failed:
        return
    out.ensure_newline()
    out.write_line(f"--- {'failed' if report.when == 'call' else 'error at ' + report.when}: {report.nodeid}")
    out.write_line(report.longreprtext)
    out.flush()
