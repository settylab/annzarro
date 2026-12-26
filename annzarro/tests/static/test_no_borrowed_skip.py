"""A test file that skips itself as a whole, for a module that is not installed, must not take another file with it that only borrowed a
helper: pytest reports one skip then, and no line names the tests that did not run. Shared helpers go into a file that skips nothing."""
import ast
import warnings
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
BROWSER = ("annzarro.tests.browser.", "annzarro.tests.e2e.")        # every test there needs the browser its file asks for


def _loaded(body):
    """The statements that run when the file is loaded."""
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield node
        for part in ("body", "orelse", "finalbody", "handlers"):
            yield from _loaded(getattr(node, part, []))


def _reads(source):
    """What a file asks for as it loads, ``{module: the name it is kept under}``, and what it imports, ``[(module, name)]``."""
    asks, imports = {}, []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(source)
    for node in _loaded(tree.body):
        if isinstance(node, ast.ImportFrom):
            imports += [(node.module or "", alias.name) for alias in node.names]
        elif isinstance(node, ast.Import):
            imports += [(alias.name, "") for alias in node.names]
        elif isinstance(node, (ast.Assign, ast.Expr)):
            call = node.value
            if isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "importorskip":
                asks[ast.literal_eval(call.args[0])] = node.targets[0].id if isinstance(node, ast.Assign) else None
    return asks, imports


def _borrowed(files):
    """``{file: {module: the file that skips for it}}`` for the test files in ``{dotted name: source}``. A file that asks for the module
    itself, or imports the very name it is kept under, says so and is not named."""
    read = {name: _reads(source) for name, source in files.items()}

    def through(name, seen):
        found = {}
        for module, item in read[name][1]:
            for other in (module, f"{module}.{item}"):
                if other in read and other not in seen:
                    seen.add(other)
                    found |= {what: other for what, kept in read[other][0].items() if (other, kept) not in read[name][1]}
                    found |= through(other, seen)
        return found
    out = {}
    for name in read:
        if name.rsplit(".", 1)[-1].startswith("test_") and not name.startswith(BROWSER):
            if found := {what: other for what, other in through(name, {name}).items() if what not in read[name][0]}:
                out[name] = found
    return out


def test_no_test_file_is_skipped_for_another_ones_module():
    files = {"annzarro.tests." + ".".join(path.relative_to(TESTS).with_suffix("").parts): path.read_text(encoding="utf-8")
             for path in TESTS.rglob("*.py")}
    assert len(files) > 1000, "the files were not found"
    found = _borrowed(files)
    assert not found, f"move the helpers into a file that skips nothing, or ask for the module where a test needs it: {found}"


def test_the_rule_sees_what_it_is_about():
    asks = 'import pytest\npytest.importorskip("m")\ndef helper(): pass\n'
    takes = "from annzarro.tests.a.test_asks import helper\n"
    asked, way = "annzarro.tests.a.test_asks", "annzarro.tests.a.helpers"

    def named(**files):
        return _borrowed({asked: asks} | {f"annzarro.tests.a.{name}": source for name, source in files.items()})
    red = {"annzarro.tests.a.test_takes": {"m": asked}}
    assert named(test_takes=takes) == red
    assert named(test_takes=f"from {way} import helper\n", helpers=takes) == red, "through a file between them"
    assert named(test_takes="try:\n    " + takes + "except ImportError:\n    pass\n") == red
    assert named(test_takes=asks + takes) == {}, "it asks itself"
    assert named(test_takes="def test_x():\n    " + takes) == {}, "only that test is skipped"
    assert _borrowed({asked: 'import pytest\nm = pytest.importorskip("m")\n', "annzarro.tests.a.test_takes": f"from {asked} import m\n"}) == {}
