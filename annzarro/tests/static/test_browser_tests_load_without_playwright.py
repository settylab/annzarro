"""A browser test must load where Playwright is not installed: the job with Python 3.11 and zarr 2 collects every test file and skips these."""
import ast
from pathlib import Path

BROWSER = Path(__file__).resolve().parents[1] / "browser"


def _loads_it_unasked(source):
    """The line of a Playwright import that the file runs as it loads, with no `importorskip` for Playwright before it; else None."""
    for node in ast.parse(source).body:
        names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names] if isinstance(node, ast.Import) else []
        if any(name.split(".")[0] == "playwright" for name in names):
            return node.lineno
        for call in ast.walk(node) if not isinstance(node, (ast.FunctionDef, ast.ClassDef)) else ():
            if (isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "importorskip" and call.args
                    and str(getattr(call.args[0], "value", "")).split(".")[0] == "playwright"):
                return None
    return None


def test_every_browser_test_asks_for_playwright_before_it_imports_it():
    found = {path.name: line for path in sorted(BROWSER.glob("*.py")) if (line := _loads_it_unasked(path.read_text(encoding="utf-8")))}
    assert not found, f'write `playwright = pytest.importorskip("playwright.sync_api")` before the import: {found}'


def test_the_rule_sees_the_import_it_is_about():
    assert _loads_it_unasked("import pytest\nfrom playwright.sync_api import expect\n") == 2
    assert _loads_it_unasked('import pytest\npytest.importorskip("playwright.sync_api")\nfrom playwright.sync_api import expect\n') is None
    assert _loads_it_unasked("def f():\n    from playwright.sync_api import expect\n") is None
