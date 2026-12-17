"""``ANNZARRO_FAIL_ON_SKIP=1``: a skip is a failure.

The CI jobs that exist to run one precondition-dependent test (full-suite.yml, targeted.yml) would otherwise read green when the test
never ran. A skip in a test, a fixture or at module level (``importorskip``) is reported failed, with its reason. An xfail stays an
xfail. Unset, nothing here does anything. ``tests/conftest.py`` takes these hooks over; ``-p annzarro.tests.skip_fails`` loads them alone.
"""
import os

import pytest


def _on():
    return os.environ.get("ANNZARRO_FAIL_ON_SKIP") == "1"


def _fail(report):
    report.longrepr = f"skipped while ANNZARRO_FAIL_ON_SKIP=1: {report.longrepr}"
    report.outcome = "failed"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if _on() and report.skipped and not hasattr(report, "wasxfail"):
        _fail(report)


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    outcome = yield
    report = outcome.get_result()
    if _on() and report.skipped:
        _fail(report)
