"""A text file names its encoding: ``open()`` and ``read_text()`` alone take the system's, which on Windows is a code page that lacks most
characters, while AnnZarro reads and writes UTF-8. The scripts that build the desktop app run on the build machines only and are left out."""
import ast
import pathlib
import re

PACKAGE = pathlib.Path(__file__).resolve().parents[2]


def unnamed_files(source):
    """The lines that open, read or write a file as text with no ``encoding``: ``open``, ``os.fdopen``, ``Path.read_text``, ``Path.write_text``,
    ``Path.open`` where its mode is written out, and a log's handler."""
    found = []
    for node in (node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)):
        given = {k.arg: k.value for k in node.keywords}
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


def test_every_text_file_names_its_encoding():
    names = "open(a)\nopen(a, 'w')\np.read_text()\np.write_text(t)\np.open('a')\nos.fdopen(f, 'w')\nlogging.FileHandler(a)\n"
    assert unnamed_files(names) == [1, 2, 3, 4, 5, 6, 7]
    assert unnamed_files("open(a, 'rb')\nopen(a, mode='wb')\nopen(a, encoding='utf-8')\np.read_text('utf-8')\np.open('rb')\nImage.open(a)\nos.open(a, f)\nopen(a, m)\n") == []
    program = [path for path in PACKAGE.rglob("*.py") if not {"tests", "desktop", "node_modules"} & set(path.relative_to(PACKAGE).parts)]
    assert len(program) > 80, "the files were not found"
    found = [f"{path.relative_to(PACKAGE).as_posix()}:{line}" for path in sorted(program) for line in unnamed_files(path.read_text(encoding="utf-8"))]
    assert not found, 'add encoding="utf-8": ' + ", ".join(found)
