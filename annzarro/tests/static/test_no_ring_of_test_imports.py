"""No test module takes names, as it is loaded, from one that takes some from it, straight or by others.

Such a ring loads or fails by which of its files comes first: "cannot import name ... from partially initialized
module" for one file run alone, nothing at all in the whole run. A helper two of them need goes into a module that
is no test (``browser/waits.py``, ``ui_helpers.py``).
"""
import pathlib
import re

TESTS = pathlib.Path(__file__).resolve().parents[1]
TAKES = re.compile(r"^(?:from|import)\s+(annzarro\.tests[\w.]*)(?:\s+import\s+(\([^)]*\)|[^\n#]*))?", re.M)


def _taken(texts):
    """{module: the modules of `texts` it takes names from as it is loaded}"""
    out = {}
    for name, text in texts.items():
        found = set()
        for source, names in TAKES.findall(text):
            found.update({source} | {f"{source}.{word}" for word in re.findall(r"\w+", names)})
        out[name] = (found & set(texts)) - {name}
    return out


def rings(texts):
    """The modules that reach themselves, sorted."""
    taken = _taken(texts)

    def reached(start):
        seen, todo = set(), [start]
        while todo:
            for nxt in taken[todo.pop()] - seen:
                seen.add(nxt)
                todo.append(nxt)
        return seen
    return sorted(name for name in taken if name in reached(name))


def test_a_ring_is_seen_and_a_line_is_not():
    a, b, c = "annzarro.tests.a", "annzarro.tests.b", "annzarro.tests.c"
    line = {a: "from annzarro.tests.b import x\n", b: "from annzarro.tests import c\n", c: "import json\n"}
    assert rings(line) == []
    assert rings({**line, c: "from annzarro.tests.a import (  # noqa\n    y,\n)\n"}) == [a, b, c]
    assert rings({**line, c: "def f():\n    from annzarro.tests.a import y\n"}) == [], "taken as it runs, not as it is loaded"


def test_no_test_modules_are_taken_in_a_ring():
    texts = {".".join(("annzarro.tests", *path.relative_to(TESTS).with_suffix("").parts)): path.read_text(encoding="utf-8")
             for path in TESTS.rglob("*.py")}
    assert len(texts) > 1000
    found = rings(texts)
    assert not found, "test modules that take from each other in a ring:\n" + "\n".join(found)
