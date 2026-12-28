"""One place for the engine of every browser test: ``pytest --engine firefox`` (or ``webkit``) with files of this folder;
without one of them on the command line pytest does not know the option, and says so.

Some hundred files start their own browser with ``chromium.launch()``, and others take one from there, so a file does not show in which engine it runs.
With the option ``chromium`` is the engine asked for, whichever file starts it. A file that wants several in every run names them (``getattr(p, "webkit")``)
and has them without the option; with it, a case with ``chromium`` among its parameters is skipped. Not seen by that: a file that takes its engines from a
loop or a constant, where ``chromium`` too is the engine asked for.
The end of the run says which browsers were started, by their own word."""
from collections import Counter

ENGINES = ("chromium", "firefox", "webkit")
started = Counter()


def use(name):
    """From now on ``Playwright.chromium`` is the engine ``name``, and each start is counted."""
    from playwright import sync_api

    if name != "chromium":
        sync_api.Playwright.chromium = property(lambda self: getattr(self, name))
    launch = sync_api.BrowserType.launch

    def counted(self, *args, **kwargs):
        browser = launch(self, *args, **kwargs)
        started[f"{browser.browser_type.name} {browser.version}"] += 1
        return browser

    sync_api.BrowserType.launch = counted


def told():
    return ", ".join(f"{name} ({n})" for name, n in sorted(started.items())) or "none"
