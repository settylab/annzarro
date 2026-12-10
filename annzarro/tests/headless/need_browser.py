"""The skip condition of the tests that run ``annzarro export`` for real: a Chrome, Chromium or Edge is found.

``annzarro export`` drives the browser that is on the computer (ANNZARRO_BROWSER, what is installed, or Playwright's
Chromium in its cache). Without one the module is skipped, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a
missing browser is an error.
"""
import os

import pytest


def require_browser() -> None:
    from annzarro.export import find_browser
    if find_browser() is not None:
        return
    message = "no Chrome, Chromium or Edge found (set ANNZARRO_BROWSER, or install one)"
    if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
        pytest.fail(message, pytrace=False)
    pytest.skip(message, allow_module_level=True)
