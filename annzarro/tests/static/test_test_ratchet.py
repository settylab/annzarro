"""No test leaves the suites unnoticed: ``test_names.json`` lists the tests of every test file. A listed one that is gone fails here, and
so does one the list lacks, since an unlisted test could be taken out again without a trace.

Removing or renaming a test is therefore an edit of the manifest, which a reviewer reads. After adding tests, or a merge:
``python annzarro/tests/static/test_test_ratchet.py --write``, which only ever adds (a deletion that came with the merge still
fails). To take tests out on purpose (a rename too): ``... --lower <file> [<file> ...]``, which prints the names it takes out.
A name is what the source says: a parametrised test or a loop that makes many is one name, and a skip is not seen.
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


def unlisted(listed, now):
    """``{file: names the file holds more often than they are listed}``."""
    return missing(now, listed)


def raised(listed, now):
    """``listed`` with what ``now`` has more of, new files included. Nothing is ever taken out."""
    return {f: sorted((collections.Counter(listed.get(f, [])) | collections.Counter(now.get(f, []))).elements())
            for f in set(listed) | set(now)}


def lowered(listed, now, files):
    """``(manifest, {file: names taken out})``: each of ``files`` set to what it holds now. A named file that lost nothing is a mistake."""
    gone = missing(listed, now)
    idle = [f for f in files if f not in gone]
    if idle or not files:
        raise ValueError("nothing to lower in: %s (files with tests gone: %s)" % (", ".join(idle) or "no file named",
                                                                                  ", ".join(sorted(gone)) or "none"))
    out = dict(listed)
    for f in files:
        if f in now:
            out[f] = sorted(now[f])
        else:
            del out[f]
    return out, {f: gone[f] for f in files}


def report(names, how="fewer"):
    return "\n".join("  %s: %d %s: %s" % (f, len(t), how, "; ".join(t)) for f, t in sorted(names.items()))


def main(argv, manifest=MANIFEST, root=REPO):
    listed = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    now = current(root)
    if argv == ["--write"]:
        new = raised(listed, now)
    elif argv[:1] == ["--lower"]:
        try:
            new, taken = lowered(listed, now, argv[1:])
        except ValueError as exc:
            return str(exc)
        print("taken out of %s:\n%s" % (manifest.name, report(taken)))
    else:
        return "usage: test_test_ratchet.py --write | --lower <file> [<file> ...]"
    manifest.write_text(json.dumps(new, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    if missing(new, now):
        print("still listed and gone (--lower <file> if deliberate):\n%s" % report(missing(new, now)))
    return 0


def test_no_listed_test_is_gone():
    listed = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert len(listed) > 200 and sum(map(len, listed.values())) > 5000, "the manifest lists the suites"
    gone = missing(listed, current())
    assert not gone, "tests gone (deliberate? then --lower <file>):\n%s" % report(gone)


def test_every_test_is_listed():
    new = unlisted(json.loads(MANIFEST.read_text(encoding="utf-8")), current())
    assert not new, "tests the manifest lacks (run test_test_ratchet.py --write and commit test_names.json):\n%s" % report(new, "unlisted")


def test_the_ratchet_sees_a_test_taken_from_a_file_a_twin_and_a_whole_file():
    py = "def test_a():\n    pass\n\nclass TestK:\n    def test_b(self):\n        pass\n\nfrom other import test_c\n"
    assert python_tests(py) == ["test_a", "TestK::test_b", "test_c"]
    js = "test('one', () => {});\nfor (const [name, f] of cases) {\n    test(name, f);\n}\n  it.skip(`two ${x}`, f);\ntest.afterEach(f);\n// test('no', f);\n"
    assert node_tests(js) == ["one", "name", "two ${x}"]
    listed = {"a.py": ["test_a", "test_b"], "b.test.mjs": ["x", "x"], "gone.py": ["test_z"]}
    now = {"a.py": ["test_a", "test_new"], "b.test.mjs": ["x"]}
    assert missing(listed, now) == {"a.py": ["test_b"], "b.test.mjs": ["x"], "gone.py": ["test_z"]}
    assert unlisted(listed, now) == {"a.py": ["test_new"]}
    assert unlisted({}, {"c.py": ["test_q"]}) == {"c.py": ["test_q"]}, "a whole new file"
    assert missing(now, now) == unlisted(now, now) == {}


def test_write_only_adds_and_lower_takes_out_the_named_file_alone(tmp_path, capsys):
    suite = tmp_path / "annzarro" / "tests"
    suite.mkdir(parents=True)
    manifest = tmp_path / "names.json"
    (suite / "test_a.py").write_text("def test_one():\n    pass\n\ndef test_two():\n    pass\n")
    (suite / "test_b.py").write_text("def test_three():\n    pass\n")
    (suite / "test_c.py").write_text("def test_four():\n    pass\n")
    a, b, c = ("annzarro/tests/test_%s.py" % x for x in "abc")

    def listed():
        return json.loads(manifest.read_text())

    assert main(["--write"], manifest, tmp_path) == 0 and listed() == {a: ["test_one", "test_two"], b: ["test_three"], c: ["test_four"]}
    # a merge deletes a test and a file, and brings a new test
    (suite / "test_a.py").write_text("def test_one():\n    pass\n\ndef test_new():\n    pass\n")
    (suite / "test_b.py").unlink()
    capsys.readouterr()
    assert main(["--write"], manifest, tmp_path) == 0
    assert listed() == {a: ["test_new", "test_one", "test_two"], b: ["test_three"], c: ["test_four"]}, "added, nothing taken out"
    said = capsys.readouterr().out
    assert "test_two" in said and "test_three" in said

    before = manifest.read_text()
    for argv in (["--lower"], ["--lower", c], ["--lower", a, "annzarro/tests/test_typo.py"], [], ["--write", a]):
        assert main(argv, manifest, tmp_path) != 0 and manifest.read_text() == before, argv
    capsys.readouterr()
    assert main(["--lower", a], manifest, tmp_path) == 0
    assert listed() == {a: ["test_new", "test_one"], b: ["test_three"], c: ["test_four"]}, "the named file alone"
    assert "test_two" in capsys.readouterr().out
    assert main(["--lower", b], manifest, tmp_path) == 0 and listed() == {a: ["test_new", "test_one"], c: ["test_four"]}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
