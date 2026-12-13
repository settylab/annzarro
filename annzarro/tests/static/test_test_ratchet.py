"""No test leaves the suites unnoticed: ``test_names.json`` lists the tests of every test file, and a listed one that is gone fails here.

Removing or renaming a test is therefore an edit of the manifest, which a reviewer reads. After adding, renaming or (deliberately)
removing tests: ``python annzarro/tests/static/test_test_ratchet.py --write``. A name is what the source says: a parametrised test
or a loop that makes many is one name, and a skip is not seen.
"""
import ast
import collections
import json
import re
import sys
import warnings
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MANIFEST = Path(__file__).with_name("test_names.json")
#: ``test(``, ``it(`` and their ``.only``/``.skip``/``.todo``, with the first argument as written: a string, or an expression
NODE_TEST = re.compile(r"""^\s*(?:test|it)(?:\.(?:only|skip|todo))?\(\s*(?:(['"`])((?:\\.|(?!\1).)*)\1|([^,()\s][^,()]*))""", re.M)


def python_tests(source):
    """The test functions a module defines or takes over from another by import (those are collected and run again), in ``Test*``
    classes as ``Class::name``."""
    found = []

    def walk(body, prefix):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("test_"):
                    found.append(prefix + node.name)
            elif isinstance(node, ast.ClassDef):
                if node.name.startswith("Test"):
                    walk(node.body, prefix + node.name + "::")
            elif isinstance(node, ast.ImportFrom):
                found.extend(prefix + (a.asname or a.name) for a in node.names if (a.asname or a.name).startswith("test_"))
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For)):
                for part in ("body", "orelse", "finalbody"):
                    walk(getattr(node, part, []), prefix)
                for handler in getattr(node, "handlers", []):
                    walk(handler.body, prefix)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)       # an old test's escape is not this test's subject
        walk(ast.parse(source).body, "")
    return found


def node_tests(source):
    return [m.group(2) if m.group(1) else m.group(3).strip() for m in NODE_TEST.finditer(source)]


def current(root=REPO):
    """``{file: sorted names}`` of every Python and Node test file under ``annzarro/tests``."""
    out = {}
    for pattern, read in (("test_*.py", python_tests), ("*.test.mjs", node_tests)):
        for path in (root / "annzarro" / "tests").rglob(pattern):
            names = read(path.read_text(encoding="utf-8"))
            if names:
                out[path.relative_to(root).as_posix()] = sorted(names)
    return out


def missing(listed, now):
    """``{file: names listed more often than the file holds them}``."""
    gone = {}
    for name, tests in listed.items():
        lost = collections.Counter(tests) - collections.Counter(now.get(name, []))
        if lost:
            gone[name] = sorted(lost.elements())
    return gone


def test_no_listed_test_is_gone():
    listed = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert len(listed) > 200 and sum(map(len, listed.values())) > 5000, "the manifest lists the suites"
    gone = missing(listed, current())
    assert not gone, "tests gone (deliberate? then edit %s):\n%s" % (
        MANIFEST.name, "\n".join("  %s: %d fewer: %s" % (f, len(t), "; ".join(t)) for f, t in sorted(gone.items())))


def test_the_ratchet_sees_a_test_taken_from_a_file_a_twin_and_a_whole_file():
    py = "def test_a():\n    pass\n\nclass TestK:\n    def test_b(self):\n        pass\n\nfrom other import test_c\n"
    assert python_tests(py) == ["test_a", "TestK::test_b", "test_c"]
    js = "test('one', () => {});\nfor (const [name, f] of cases) {\n    test(name, f);\n}\n  it.skip(`two ${x}`, f);\ntest.afterEach(f);\n// test('no', f);\n"
    assert node_tests(js) == ["one", "name", "two ${x}"]
    listed = {"a.py": ["test_a", "test_b"], "b.test.mjs": ["x", "x"], "gone.py": ["test_z"]}
    now = {"a.py": ["test_a", "test_new"], "b.test.mjs": ["x"]}
    assert missing(listed, now) == {"a.py": ["test_b"], "b.test.mjs": ["x"], "gone.py": ["test_z"]}
    assert missing(now, now) == {}


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit("usage: test_test_ratchet.py --write")
    MANIFEST.write_text(json.dumps(current(), indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
