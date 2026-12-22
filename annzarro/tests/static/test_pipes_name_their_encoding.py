"""A test that reads or writes a program's pipes as text names the encoding: ``text=True`` alone takes the system's, which on Windows is a
code page that lacks most characters, while AnnZarro reads UTF-8."""
import ast
import pathlib

TESTS = pathlib.Path(__file__).resolve().parents[1]


def unnamed(source):
    """The lines of the calls with ``text=True`` (or its older name) and no ``encoding``."""
    calls = [(node.lineno, {k.arg: k.value for k in node.keywords}) for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]
    return [line for line, given in calls if "encoding" not in given
            and any(getattr(given.get(name), "value", None) is True for name in ("text", "universal_newlines"))]


def test_every_text_pipe_names_its_encoding():
    assert unnamed("run(a,\n text=True)\nrun(a, universal_newlines=True)\nrun(a, text=True, encoding='utf-8')\nrun(a)") == [1, 3]
    found = [f"{path.relative_to(TESTS).as_posix()}:{line}" for path in sorted(TESTS.rglob("*.py")) for line in unnamed(path.read_text(encoding="utf-8"))]
    assert not found, 'add encoding="utf-8": ' + ", ".join(found)
