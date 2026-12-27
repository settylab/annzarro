"""No test file gives a name twice at its top or in a class: the later one hides the earlier, and a test asks something else or never runs.

Allowed: a second one that uses the first (``INIT = INIT + SLOW``, ``@size.setter``), overloads, and the branches of an if or a try.
"""
import ast
import warnings
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]


def _given(node):
    """The names a statement gives, and the names it reads as it does so (the body of a function is read later)."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [a.asname or a.name for a in node.names], []
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        names, read = [node.name], node.decorator_list + getattr(node, "bases", [])
    elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names, read = [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)], [node.value]
    else:
        return [], []
    parts = [n for r in read for n in ast.walk(r)]
    return names, [n.id for n in parts if isinstance(n, ast.Name)] + [n.attr for n in parts if isinstance(n, ast.Attribute) and n.attr == "overload"]


def _twice(body):
    first, found = {}, []
    for node in body:
        names, read = _given(node)
        for name in names:
            if name in first and name not in read:
                found.append(f"{node.lineno}: {name}, first given in line {first[name]}")
            if "overload" not in read:
                first[name] = node.lineno
        if isinstance(node, ast.ClassDef):
            found += _twice(node.body)
    return found


def test_no_test_file_gives_a_name_twice():
    found, files = [], sorted(TESTS.rglob("*.py"))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        for path in files:
            found += [f"{path.relative_to(TESTS)}:{line}" for line in _twice(ast.parse(path.read_bytes()).body)]
    assert len(files) > 1000 and not found, "the later one hides the earlier; give it a name of its own:\n" + "\n".join(found)


@pytest.mark.parametrize("text, wanted", [
    ("def test_a(): pass\ndef test_a(): pass", 1), ("PASSES = 'a'\ndef test_a(): PASSES\nPASSES = 'b'", 1), ("class T:\n def test_a(self): pass\n def test_a(self): pass", 1),
    ("from m import A\nA = 1", 1), ("A = 1\nA = m.A", 1), ("A = 1\nA = 2\nB = A", 1), ("A = 1\ndef A(): return A", 1), ("A, B = 1, 2\nB: int = 3", 1),
    ("A = 1\nA = A + 1", 0), ("from m import A\nA = copy(A)", 0), ("import urllib.parse\nimport urllib.request", 0), ("if x:\n A = 1\nelse:\n A = 2", 0),
    ("try:\n import a as A\nexcept ImportError:\n A = None", 0), ("class T:\n @property\n def a(self): pass\n @a.setter\n def a(self, v): pass", 0),
    ("@overload\ndef a(x: int): ...\n@typing.overload\ndef a(x: str): ...\ndef a(x): pass", 0)])
def test_the_search_knows_what_hides_and_what_does_not(text, wanted):
    assert len(_twice(ast.parse(text).body)) == wanted
