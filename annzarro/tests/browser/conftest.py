"""Every browser test also checks that the app page's script policy refused nothing.

The app page says ``script-src 'self'`` (no ``'unsafe-eval'``: the bundled Plotly has precompiled regl) (annzarro/server/policy/csp.py). A feature that needed an inline
script, an event-handler attribute or another host's script would fail under it, and often silently: a plot that does not
draw, a button that does nothing. Chromium reports each refusal as a console error ("Refused to ... because it violates the
following Content Security Policy directive: script-src ..."), so each page a test opens is listened to, and the test fails at
its end if one was reported. Refusals of other directives (the outbound-host tests make connect-src ones on purpose) are not
counted. A test that injects a script to see it refused says so with ``@pytest.mark.expects_script_refusal``.

A row that starts Firefox is skipped where Firefox is not installed: the public suite installs Chromium and WebKit alone. It
stays an error where the run is asked for Firefox (ANNZARRO_BROWSERS names it), and so does a missing Chromium or WebKit.
"""
import os

import pytest

try:
    from playwright.sync_api import Browser, BrowserContext, BrowserType
except ImportError:      # no Playwright: the tests skip themselves
    Browser = BrowserContext = None
else:
    _start = BrowserType.launch

    def _launch(self, *args, **kwargs):
        if self.name == "firefox" and "firefox" not in os.environ.get("ANNZARRO_BROWSERS", "") and not os.path.exists(self.executable_path):
            pytest.skip("NOT ASKED: Firefox is not installed here")
        return _start(self, *args, **kwargs)

    BrowserType.launch = _launch

SCRIPT_REFUSAL = ("script-src", "Refused to execute", "Refused to evaluate", "Refused to load the script")


def pytest_configure(config):
    config.addinivalue_line("markers", "expects_script_refusal: the test injects a script to see the page's policy refuse it")


@pytest.fixture(autouse=True)
def _the_page_policy_refused_nothing(request, monkeypatch):
    found = []
    if Browser is not None:
        for cls in (Browser, BrowserContext):
            original = cls.new_page

            def new_page(self, *args, _original=original, **kwargs):
                page = _original(self, *args, **kwargs)
                page.on("console", lambda m: found.append(m.text) if "Content Security Policy" in m.text
                        and any(k in m.text for k in SCRIPT_REFUSAL) else None)
                return page

            monkeypatch.setattr(cls, "new_page", new_page)
    yield
    if request.node.get_closest_marker("expects_script_refusal"):
        return
    assert not found, "the page's script policy refused something the app needs:\n" + "\n".join(found[:5])
