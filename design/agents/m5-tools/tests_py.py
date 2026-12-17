#!/usr/bin/env python3
"""Static inventory of the Python test files (cls tpy and tbrowser in files.tsv), read with ast and tokenize only.

    python tests_py.py --data DATA            -> DATA/tests_py.json
    python tests_py.py --selftest             -> planted positive and negative controls, exit 1 on a miss

Nothing is imported or run from the measured tree. For every file: its tests (test_* functions at module level and in Test*
classes, as pytest's python_functions/python_classes in pyproject.toml), the parametrised case count where the argument list is
a literal (or a module constant that is one), the helper functions, fixtures and module constants (support code), and per test:
  tok       the body's tokens without comments and the docstring; literals are marked (\x01S string, \x01N number) so a reader
            can keep or drop them
  targets   product symbols used: names imported from annzarro.* outside annzarro.tests, through same-file helpers too
  routes    URL paths passed as strings (starting with "/"), digits and {…} parts folded
  jsmods    static/js modules named inside strings (browser tests evaluate JS)
  sels      CSS selectors found inside strings (.class, #id, [data-…]) for tbrowser files
  asserts   one key per assert statement / pytest.raises / expect(...) / assert*(...) call (unittest and numpy.testing too):
            the expression, unparsed
  alits     string (len >= 4) and number literals inside those assertions
  srcread   the source files (js, css, html, py, md) this test reads as text, when it reads any (directly or through a same-file
            helper or module constant)
"""
import argparse
import ast
import hashlib
import io
import json
import os
import re
import sys
import tokenize

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

S, N = "\x01S", "\x01N"
ROUTE = re.compile(r"^/[A-Za-z_][\w\-./{}<>:]*")
JSMOD = re.compile(r"static/js/([\w./-]+\.js)")
SEL = re.compile(r"(?<![\w/])([.#][A-Za-z][\w-]{3,}|\[data-[\w-]+)")
SRCFILE = re.compile(r"[\w./-]+\.(?:js|mjs|css|html|py|md)$")
IS_SOURCE = re.compile(r"static/(js|css)|templates|\.(?:js|mjs|css|html|py)$")
READ_CALLS = {"read_text", "read", "open", "readlines", "read_bytes", "getsource"}
HTTP = {"get", "post", "put", "delete", "patch", "head", "options", "open", "goto", "fetch", "request", "urlopen"}


def h(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


def tokens(src):
    """The tokens of a code fragment: no comments, layout or docstring; strings and numbers marked."""
    out = []
    try:
        for t in tokenize.generate_tokens(io.StringIO(src).readline):
            if t.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
                continue
            if t.type == tokenize.STRING:
                out.append(S + t.string)
            elif t.type == tokenize.NUMBER:
                out.append(N + t.string)
            elif getattr(tokenize, "FSTRING_START", -1) == t.type or getattr(tokenize, "FSTRING_END", -1) == t.type:
                out.append(t.string)
            elif getattr(tokenize, "FSTRING_MIDDLE", -1) == t.type:
                out.append(S + t.string)
            else:
                out.append(t.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return out


def fold_route(s):
    s = s.split("?")[0].split("#")[0]
    s = re.sub(r"\{[^}]*\}", "{}", s)
    s = re.sub(r"(?<=/)\d+(?=/|$)", "{}", s)
    return s.rstrip("/") or "/"


def str_value(node):
    """The text of a string constant or f-string ({} for the formatted parts), else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{}" for v in node.values)
    return None


def strings_in(node):
    seen = []
    for n in ast.walk(node):
        if isinstance(n, ast.JoinedStr):
            seen.append(str_value(n))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            seen.append(n.value)
    return seen


def literal_len(node, consts):
    """Number of parametrised cases when the value list is literal, else None."""
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        if any(isinstance(e, ast.Starred) for e in node.elts):
            return None
        return len(node.elts)
    if isinstance(node, ast.Name) and node.id in consts:
        return literal_len(consts[node.id], {})
    if isinstance(node, ast.Dict):
        return len(node.keys)
    return None


def param_cases(decorators, consts):
    """(cases, literal) from stacked pytest.mark.parametrize decorators."""
    cases, literal = 1, True
    for d in decorators:
        if not isinstance(d, ast.Call):
            continue
        f = d.func
        if isinstance(f, ast.Attribute) and f.attr == "parametrize" and len(d.args) >= 2:
            n = literal_len(d.args[1], consts)
            if n is None:
                literal = False
            else:
                cases *= n
    return cases, literal


def is_fixture(node):
    for d in node.decorator_list:
        f = d.func if isinstance(d, ast.Call) else d
        if (isinstance(f, ast.Attribute) and f.attr == "fixture") or (isinstance(f, ast.Name) and f.id == "fixture"):
            return True
    return False


def fixture_params(node, consts):
    for d in node.decorator_list:
        if isinstance(d, ast.Call):
            for kw in d.keywords:
                if kw.arg == "params":
                    return literal_len(kw.value, consts)
    return 0


def body_source(lines, node):
    start = min([node.lineno] + [d.lineno for d in node.decorator_list]) if hasattr(node, "decorator_list") else node.lineno
    return start, "\n".join(lines[start - 1:node.end_lineno])


def strip_docstring(node, toks, text):
    """Drop the docstring token (the first string after the def's colon) when the function has one."""
    if ast.get_docstring(node, clean=False) is None:
        return toks
    doc = node.body[0].value
    raw = ast.get_source_segment(text, doc)
    if raw is None:
        return toks
    try:
        i = toks.index(S + raw)
    except ValueError:
        return toks
    return toks[:i] + toks[i + 1:]



class Module:
    def __init__(self, path, text):
        self.path, self.text = path, text
        self.lines = text.split("\n")
        self.tree = ast.parse(text)
        self.imports = {}      # local name -> dotted product symbol
        self.test_imports = {}  # local name -> dotted annzarro.tests symbol (shared support)
        self.consts = {}       # module-level NAME -> value node
        self.funcs = {}        # module-level def name -> node
        self._collect_top(self.tree.body)

    def _collect_top(self, body):
        for node in body:
            if isinstance(node, ast.ImportFrom) and node.module:
                mod = ("." * node.level) + node.module
                for a in node.names:
                    name = a.asname or a.name
                    if mod.startswith("annzarro.tests") or node.level:
                        self.test_imports[name] = mod + "." + a.name
                    elif mod.startswith("annzarro"):
                        self.imports[name] = mod + "." + a.name
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.startswith("annzarro") and not a.name.startswith("annzarro.tests"):
                        self.imports[a.asname or a.name] = a.name
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        self.consts[t.id] = node.value
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.funcs[node.name] = node
            elif isinstance(node, (ast.If, ast.Try, ast.With)):
                for part in ("body", "orelse", "finalbody"):
                    self._collect_top(getattr(node, part, []))


def dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


class Features:
    """What one function uses and asserts; closed over same-file helpers and module constants by Analyzer."""

    def __init__(self):
        self.targets, self.routes, self.jsmods, self.sels = set(), set(), set(), set()
        self.asserts, self.alits, self.srcread = [], set(), set()
        self.names, self.reads = set(), False
        self.strs = []


def direct_features(mod, node, browser):
    f = Features()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            f.names.add(n.id)
            if n.id in mod.imports and "." in mod.imports[n.id] and not isinstance(getattr(n, "ctx", None), ast.Store):
                f.targets.add(mod.imports[n.id])
        elif isinstance(n, ast.Attribute):
            d = dotted(n)
            if d:
                head = d.split(".")[0]
                if head in mod.imports:
                    f.targets.add(mod.imports[head] + d[len(head):])
        elif isinstance(n, ast.Call):
            fn = n.func
            name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if name in READ_CALLS:
                f.reads = True
            if name in HTTP and n.args:
                s = str_value(n.args[0])
                if s and ROUTE.match(s):
                    f.routes.add(fold_route(s))
            if name == "raises" and n.args:
                f.asserts.append("raises:" + ast.unparse(n.args[0]) + "".join(
                    "," + ast.unparse(k.value) for k in n.keywords if k.arg == "match"))
                for k in n.keywords:
                    add_lits(f, k.value)
            elif name == "expect" or name.startswith("assert") or name.startswith("_assert"):
                f.asserts.append(" ".join(ast.unparse(n).split()))
                add_lits(f, n)
        elif isinstance(n, ast.Assert):
            f.asserts.append(" ".join(ast.unparse(n.test).split()))
            add_lits(f, n.test)
    f.strs = strings_in(node)
    scan_strings(f, f.strs, browser)
    return f


def add_lits(f, node):
    for n in ast.walk(node):
        if isinstance(n, ast.Constant):
            v = n.value
            if isinstance(v, str) and len(v) >= 4:
                f.alits.add("s:" + v[:200])
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and v not in (0, 1, 2, -1, 200):
                f.alits.add("n:" + repr(v))


def scan_strings(f, strs, browser):
    for s in strs:
        if "/api/" in s or "/admin" in s:
            for m in re.finditer(r"/(?:api|admin)[\w\-./{}]*", s):
                f.routes.add(fold_route(m.group(0)))
        for m in JSMOD.finditer(s):
            f.jsmods.add(m.group(1))
        if SRCFILE.search(s) and "\n" not in s and len(s) < 200:
            f.srcread.add(s)
        if browser:
            for m in SEL.finditer(s):
                f.sels.add(m.group(1))


class Analyzer:
    def __init__(self, mod, browser):
        self.mod, self.browser = mod, browser
        self.func_feats = {name: direct_features(mod, node, browser) for name, node in mod.funcs.items()}
        self.const_feats = {}
        for name, value in mod.consts.items():
            f = Features()
            f.strs = strings_in(value)
            scan_strings(f, f.strs, browser)
            for n in ast.walk(value):
                if isinstance(n, ast.Name):
                    f.names.add(n.id)
                elif isinstance(n, ast.Call):
                    fn = n.func
                    if (fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")) in READ_CALLS:
                        f.reads = True
            self.const_feats[name] = f

    def _call_name(self, n):
        fn = n.func
        return fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")

    def _const_strings(self, name, seen):
        """Every string in a module constant's value, through the constants it names."""
        if name in seen or name not in self.mod.consts:
            return []
        seen.add(name)
        value = self.mod.consts[name]
        out = strings_in(value)
        for n in ast.walk(value):
            if isinstance(n, ast.Name):
                out += self._const_strings(n.id, seen)
        return out

    def readers(self):
        """Same-file helpers that read a file (directly or through another such helper)."""
        if not hasattr(self, "_readers"):
            found, grew = set(), True
            while grew:
                grew = False
                for name, node in self.mod.funcs.items():
                    if name in found:
                        continue
                    if any(isinstance(n, ast.Call) and (self._call_name(n) in READ_CALLS or self._call_name(n) in found)
                           for n in ast.walk(node)):
                        found.add(name)
                        grew = True
            self._readers = found
        return self._readers

    def read_strings(self, node, seen=None):
        """Strings that name what ``node`` reads: those inside a reading call (or a call of a reading helper), with the
        constants named there, and what a reading helper it calls reads itself."""
        seen = set() if seen is None else seen
        out, readers = [], self.readers()
        for n in ast.walk(node):
            if not isinstance(n, ast.Call):
                continue
            name = self._call_name(n)
            if name in READ_CALLS or name in readers:
                out += strings_in(n)
                for m in ast.walk(n):
                    if isinstance(m, ast.Name):
                        out += self._const_strings(m.id, set())
                if name == "getsource" and n.args:
                    out.append("getsource:" + ast.unparse(n.args[0]) + ".py")
            if name in readers and name not in seen:
                seen.add(name)
                out += self.read_strings(self.mod.funcs[name], seen)
        return out

    def source_reads(self, node, names):
        out = self.read_strings(node)
        for name in names:
            if name in self.mod.consts:
                out += self.read_strings(self.mod.consts[name])
                for n in ast.walk(self.mod.consts[name]):
                    if isinstance(n, ast.Name) and n.id in self.mod.consts:
                        out += self.read_strings(self.mod.consts[n.id])
        return sorted({x for x in out if IS_SOURCE.search(x) and "\n" not in x and len(x) < 200})

    def closed(self, f, own_name=None):
        """f's features with those of the same-file helpers and constants it names (transitively)."""
        seen, todo = set(), [n for n in f.names]
        targets, routes, jsmods, sels, srcread = set(f.targets), set(f.routes), set(f.jsmods), set(f.sels), set(f.srcread)
        reads, helpers = f.reads, set()
        while todo:
            name = todo.pop()
            if name in seen or name == own_name:
                continue
            seen.add(name)
            g = self.func_feats.get(name) if not name.startswith("test_") else None
            if g is not None:
                helpers.add(name)
            else:
                g = self.const_feats.get(name)
            if g is None:
                continue
            targets |= g.targets
            routes |= g.routes
            jsmods |= g.jsmods
            sels |= g.sels
            srcread |= g.srcread
            reads = reads or g.reads
            todo.extend(g.names)
        return targets, routes, jsmods, sels, (srcread if reads else set()), helpers


def analyse(path, text, cls):
    """One file -> dict with tests, helpers, consts, statements."""
    mod = Module(path, text)
    browser = cls == "tbrowser"
    an = Analyzer(mod, browser)
    is_test_file = os.path.basename(path).startswith("test_")
    out = {"path": path, "cls": cls, "lines": len(mod.lines) - (1 if text.endswith("\n") else 0), "is_test_file": is_test_file,
           "tests": [], "helpers": [], "consts": [], "stmts": [], "imported_tests": [],
           "test_imports": sorted(set(mod.test_imports.values()))}
    fixtures = {}

    def record_helper(node, klass):
        start, src = body_source(mod.lines, node)
        toks = strip_docstring(node, tokens(src), text)
        fx = is_fixture(node)
        if fx:
            fixtures[node.name] = fixture_params(node, mod.consts)
        out["helpers"].append({"name": node.name, "class": klass, "line": start, "end": node.end_lineno,
                               "lines": node.end_lineno - start + 1, "fixture": fx, "tok": toks,
                               "fixture_params": fixtures.get(node.name, 0) if fx else 0})

    def record_test(node, klass, class_cases, class_literal):
        start, src = body_source(mod.lines, node)
        toks = strip_docstring(node, tokens(src), text)
        cases, literal = param_cases(node.decorator_list, mod.consts)
        f = direct_features(mod, node, browser)
        targets, routes, jsmods, sels, srcread, helpers = an.closed(f, node.name)
        args = [a.arg for a in node.args.args + node.args.kwonlyargs if a.arg not in ("self", "cls")]
        out["tests"].append({
            "name": node.name, "class": klass, "line": start, "end": node.end_lineno, "lines": node.end_lineno - start + 1,
            "cases": cases * class_cases, "cases_literal": literal and class_literal, "args": args, "tok": toks,
            "targets": sorted(targets), "routes": sorted(routes), "jsmods": sorted(jsmods), "sels": sorted(sels),
            "asserts": f.asserts, "alits": sorted(f.alits),
            "srcread": an.source_reads(node, set(f.names) | {n for hname in helpers for n in an.func_feats[hname].names} | set(helpers)),
            "helpers": sorted(helpers),
            "n_assert_direct": len(f.asserts)})

    def walk(body, klass, class_cases, class_literal):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("test_") and is_test_file and not is_fixture(node):
                    record_test(node, klass, class_cases, class_literal)
                else:
                    record_helper(node, klass)
            elif isinstance(node, ast.ClassDef):
                if node.name.startswith("Test"):
                    c, lit = param_cases(node.decorator_list, mod.consts)
                    walk(node.body, node.name, class_cases * c, class_literal and lit)
                else:
                    start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                    src = "\n".join(mod.lines[start - 1:node.end_lineno])
                    out["helpers"].append({"name": node.name, "class": "", "line": start, "end": node.end_lineno,
                                           "lines": node.end_lineno - start + 1, "fixture": False, "tok": tokens(src),
                                           "fixture_params": 0, "kind": "class"})
            elif isinstance(node, ast.ImportFrom):
                if not klass:
                    out["imported_tests"].extend((a.asname or a.name) for a in node.names if (a.asname or a.name).startswith("test_"))
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For)) and not klass:
                for part in ("body", "orelse", "finalbody"):
                    walk(getattr(node, part, []), klass, class_cases, class_literal)
                for handler in getattr(node, "handlers", []):
                    walk(handler.body, klass, class_cases, class_literal)
                if not any(isinstance(x, (ast.FunctionDef, ast.ClassDef)) for x in ast.walk(node)):
                    record_stmt(node)
            elif not klass and not isinstance(node, (ast.Import, ast.Expr)):
                record_stmt(node)

    def record_stmt(node):
        src = "\n".join(mod.lines[node.lineno - 1:node.end_lineno])
        name = ""
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        out["stmts"].append({"name": name, "line": node.lineno, "lines": node.end_lineno - node.lineno + 1,
                             "hash": h(" ".join(tokens(src)))})

    walk(mod.tree.body, "", 1, True)
    out["fixtures"] = fixtures
    return out


def selftest():
    src = '''
import pytest
from annzarro.core import thing
from annzarro.tests.ui_helpers import open_page
JS = "static/js/utils/x.js"
SRC = open(JS).read()
GOLDEN = json.load(open("annzarro/tests/data/golden.json"))
CASES = [1, 2, 3]

def _helper(c):
    return c.get("/api/datasets/12/obs?x=1")

@pytest.fixture(params=["a", "b"])
def world():
    return 1

@pytest.mark.parametrize("a", CASES)
@pytest.mark.parametrize("b", [(1, 2), (3, 4)])
def test_one(a, b, client):
    """doc"""
    r = _helper(client)
    assert thing.run(a) == "expected value"
    with pytest.raises(ValueError, match="bad"):
        thing.fail()

def test_reads():
    assert "function draw(" in SRC

def test_reads_a_fixture_and_names_a_module():
    assert GOLDEN["module"] == "static/js/utils/y.js"

@pytest.mark.parametrize("a", make())
def test_dynamic(a):
    assert a

class TestBox:
    def test_in_class(self):
        assert 5 == 5

def not_a_test():
    pass
'''
    r = analyse("annzarro/tests/server/test_x.py", src, "tpy")
    by = {t["name"]: t for t in r["tests"]}
    checks = [
        (sorted(by) == ["test_dynamic", "test_in_class", "test_one", "test_reads", "test_reads_a_fixture_and_names_a_module"], "test names"),
        (by["test_reads_a_fixture_and_names_a_module"]["srcread"] == [], "source read (negative control: a fixture read beside a module name)"),
        (by["test_one"]["cases"] == 6 and by["test_one"]["cases_literal"], "literal parametrize 3x2"),
        (not by["test_dynamic"]["cases_literal"], "dynamic parametrize flagged"),
        (by["test_one"]["routes"] == ["/api/datasets/{}/obs"], "route through helper, folded: %r" % by["test_one"]["routes"]),
        ("annzarro.core.thing.run" in by["test_one"]["targets"], "target"),
        (by["test_one"]["asserts"] == ["thing.run(a) == 'expected value'", "raises:ValueError,'bad'"], "asserts %r" % by["test_one"]["asserts"]),
        ("s:expected value" in by["test_one"]["alits"], "assert literal"),
        (by["test_reads"]["srcread"] == ["static/js/utils/x.js"], "source read (positive) %r" % by["test_reads"]["srcread"]),
        (by["test_one"]["srcread"] == [], "source read (negative control)"),
        (S + '"""doc"""' not in by["test_one"]["tok"], "docstring dropped"),
        (by["test_in_class"]["class"] == "TestBox", "class"),
        ({x["name"] for x in r["helpers"]} == {"_helper", "world", "not_a_test"}, "helpers"),
        (r["fixtures"] == {"world": 2}, "fixture params"),
    ]
    bad = [msg for ok, msg in checks if not ok]
    print("selftest: %d checks, %d failed %s" % (len(checks), len(bad), bad))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    import files
    rows = [r for r in files.load(a.data) if r["cls"] in ("tpy", "tbrowser") and r["path"].endswith(".py")]
    out, failed = [], []
    for r in sorted(rows, key=lambda r: r["path"]):
        with open(os.path.join(a.data, "src", r["path"]), encoding="utf-8") as fh:
            text = fh.read()
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                rec = analyse(r["path"], text, r["cls"])
        except SyntaxError as e:
            failed.append([r["path"], str(e)])
            continue
        for k in ("main_owned", "hot", "churn30", "branch_changed"):
            rec[k] = r[k]
        out.append(rec)
    with open(os.path.join(a.data, "tests_py.json"), "w", encoding="utf-8") as fh:
        json.dump({"files": out, "parse_failed": failed}, fh, sort_keys=True)
    nt = sum(len(f["tests"]) for f in out)
    print("files=%d test_files=%d tests=%d cases=%d helpers=%d parse_failed=%d" % (
        len(out), sum(1 for f in out if f["is_test_file"]), nt, sum(t["cases"] for f in out for t in f["tests"]),
        sum(len(f["helpers"]) for f in out), len(failed)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
