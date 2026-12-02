"""The rule of annzarro/tests/conftest.py, seen from a bare page: Playwright polls a plain-expression predicate with eval()."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.conftest import _FUNCTION_SOURCE  # noqa: E402


@pytest.mark.parametrize("source", ["() => 1", "async () => 1", "(a) => a", "([a, b]) => a", "x => x", "function () { return 1; }",
                                    "\n  () => 1"])
def test_a_function_is_taken(source):
    assert _FUNCTION_SOURCE.match(source)


@pytest.mark.parametrize("source", ["document.title === 'x'", "window.ready", "!document.body", "typeof Plotly === 'object'",
                                    "/re/.test(document.title)"])
def test_a_plain_expression_is_refused(source):
    assert not _FUNCTION_SOURCE.match(source)


def test_playwright_gets_a_plain_expression_refused_before_it_is_sent():
    from playwright.sync_api import Page
    with pytest.raises(AssertionError, match="needs a function"):
        Page.wait_for_function(object(), "window.ready")
