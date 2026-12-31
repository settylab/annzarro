"""Text names its encoding: ``text=True``, ``open()`` and ``read_text()`` alone take the system's, which on Windows is a code page that lacks most
characters, while AnnZarro reads and writes UTF-8. Pipes in every test; files in AnnZarro itself and in the tests that run on Windows."""
import ast
import pathlib
import re

TESTS = pathlib.Path(__file__).resolve().parents[1]
PACKAGE = TESTS.parent
WORKFLOW = PACKAGE.parent / ".github" / "workflows" / "full-suite.yml"


def _calls(source):
    return [(node, {k.arg: k.value for k in node.keywords}) for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]


def unnamed(source):
    """The lines of the calls with ``text=True`` (or its older name) and no ``encoding``."""
    return [node.lineno for node, given in _calls(source) if "encoding" not in given
            and any(getattr(given.get(name), "value", None) is True for name in ("text", "universal_newlines"))]


def unnamed_files(source):
    """The lines that open, read or write a file as text with no ``encoding``: ``open``, ``os.fdopen``, ``Path.read_text``, ``Path.write_text``,
    ``Path.open`` where its mode is written out, and a log's handler."""
    found = []
    for node, given in _calls(source):
        method = getattr(node.func, "attr", "")
        called = method or getattr(node.func, "id", "")
        if "encoding" in given or None in given or called not in ("open", "fdopen", "read_text", "write_text", "FileHandler", "PrivateFileHandler"):
            continue
        name = ast.unparse(node.func)
        if called.endswith("FileHandler"):
            text = True
        elif method in ("read_text", "write_text"):
            text = len(node.args) <= (method == "write_text")
        elif name in ("open", "io.open", "os.fdopen"):
            mode = given.get("mode") or (node.args[1] if len(node.args) > 1 else None)
            text = mode is None or "b" not in str(getattr(mode, "value", "b"))
        else:
            mode = given.get("mode") or (node.args[0] if node.args else None)
            text = method == "open" and bool(re.fullmatch(r"[rwax]\+?t?", str(getattr(mode, "value", ""))))
        if text:
            found.append(node.lineno)
    return sorted(found)


def _named(paths, lines, root):
    return [f"{path.relative_to(root).as_posix()}:{line}" for path in sorted(paths) for line in lines(path.read_text(encoding="utf-8"))]


def _run_on_windows():
    """The test files of the Windows jobs, and the helpers beside them."""
    job = WORKFLOW.read_text(encoding="utf-8").split("\n  windows-agents:\n", 1)[1]
    job = re.split(r"\n  [\w-]+:\n", job)[0]
    paths = {path for pattern in re.findall(r"annzarro/tests/([\w/*.]+\.py)\b", job) for path in TESTS.glob(pattern)}
    helpers = {path for folder in ("server", "utils", "headless") for path in (TESTS / folder).glob("*.py") if not path.name.startswith("test_")}
    return paths | helpers | set((TESTS / "agent" / "bridge").rglob("*.py")) | set(TESTS.glob("*.py"))


def test_every_text_pipe_names_its_encoding():
    assert unnamed("run(a,\n text=True)\nrun(a, universal_newlines=True)\nrun(a, text=True, encoding='utf-8')\nrun(a)") == [1, 3]
    found = _named(TESTS.rglob("*.py"), unnamed, TESTS)
    assert not found, 'add encoding="utf-8": ' + ", ".join(found)


def test_every_text_file_names_its_encoding():
    names = "open(a)\nopen(a, 'w')\np.read_text()\np.write_text(t)\np.open('a')\nos.fdopen(f, 'w')\nlogging.FileHandler(a)\n"
    assert unnamed_files(names) == [1, 2, 3, 4, 5, 6, 7]
    assert unnamed_files("open(a, 'rb')\nopen(a, mode='wb')\nopen(a, encoding='utf-8')\np.read_text('utf-8')\np.open('rb')\nImage.open(a)\nos.open(a, f)\nopen(a, m)\n") == []
    program = [path for path in PACKAGE.rglob("*.py") if TESTS not in path.parents and "node_modules" not in path.parts]
    tests = _run_on_windows()
    assert len(program) > 100 and len(tests) > 100, "the files were not found"
    found = _named(program, unnamed_files, PACKAGE) + _named(tests, unnamed_files, PACKAGE)
    assert not found, 'add encoding="utf-8": ' + ", ".join(found)
