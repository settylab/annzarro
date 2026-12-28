"""The engine of the browser tests is asked for in one place (engine.py), and the end of a run names the browsers it started."""
import os
import subprocess
import sys

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright


def test_a_browser_started_as_any_file_does_is_the_one_asked_for(request):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        assert browser.browser_type.name == request.config.getoption("--engine", "chromium")
        browser.close()


@pytest.mark.parametrize("name", ["chromium", "webkit"])
def test_a_case_that_names_its_engine_runs_in_that_one_or_not_at_all(name):
    with sync_playwright() as p:
        browser = getattr(p, name).launch()
        assert browser.browser_type.name == name
        browser.close()


@pytest.mark.parametrize("workers", ["0", "2"], ids=["one process", "two workers"])
def test_a_run_in_another_engine_says_so_by_the_browsers_own_word(workers):
    ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-n", workers, "--engine", "webkit", __file__, "-k", "as_any_file_does or names_its_engine"],
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "2 passed, 1 skipped" in ran.stdout, ran.stdout
    [line] = [said for said in ran.stdout.splitlines() if said.startswith("browsers started: ")]
    assert line.startswith("browsers started: webkit ") and "chromium" not in line
