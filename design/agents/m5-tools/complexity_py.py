#!/usr/bin/env python3
"""Cyclomatic complexity of Python files, from the ast (standard library only).

    complexity_py.py --data DIR [--cls py,tpy,tbrowser] [--out FILE] [--mccabe]
    complexity_py.py --selftest

Reads DIR/files.tsv, parses every .py file of the named classes under DIR/src and writes one JSON document
(default: stdout) {"files": {path: {lines, code, comment, doc, top_decisions, constructs, functions: [...]}}, "errors": [...]}.
constructs = decision points of the file by kind (if, loop, catch, ternary, boolean, comprehension, case).

Per function (def, async def; a lambda is NOT a function, its decisions count into the enclosing function):
  cc      1 + decision points in the function's own body. A nested def or class is its own unit: its decisions
          are NOT added to the parent. Decorators, default values and annotations belong to the enclosing scope.
  Decision points (+1 each): if / elif, for / async for, while, except handler, ternary (a if c else b),
          each boolean operator (a and b or c = 2), each comprehension `for` and each comprehension `if`,
          each `case` of a match that is not the bare wildcard `case _`, each case guard.
          Not counted: else, finally, with, assert, try itself, return / break / continue.
  depth   deepest nesting of if / for / while / try / match inside the function; elif does not nest; `with` does not count.
  params  all parameters (positional, keyword only, *args, **kwargs), without a leading self / cls.
  lines   end line - first line + 1 (decorators excluded, nested functions and comments included).
Per file: lines (newline count), code (lines that carry a token other than a comment or a docstring), comment
  (comment only lines), doc (docstring only lines), top_decisions (decision points outside any function: module and class bodies).

--mccabe adds "mccabe": for each top-level function or method the value the `mccabe` package reports and this script's
own emulation of mccabe's rules (if, loop, except handlers + 1 per try, + 1 per nested def, nested bodies folded in,
no boolean operators or comprehensions). It is a cross-check of the walker, not a second definition. mccabe keys its
results by name, so of two methods with one name (a property and its setter) it keeps one: the other has no mccabe value (null).
"""
import argparse
import ast
import io
import json
import os
import sys
import tokenize

NEST = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.Match) + ((ast.TryStar,) if hasattr(ast, "TryStar") else ())
FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)


LABEL = {ast.If: "if", ast.For: "loop", ast.AsyncFor: "loop", ast.While: "loop", ast.ExceptHandler: "catch", ast.IfExp: "ternary"}


def own_decisions(node):
    """(decision points contributed by this node itself, construct label)."""
    if type(node) in LABEL:
        return 1, LABEL[type(node)]
    if isinstance(node, ast.BoolOp):
        return len(node.values) - 1, "boolean"
    if isinstance(node, ast.comprehension):
        return 1 + len(node.ifs), "comprehension"
    if isinstance(node, ast.match_case):
        wild = isinstance(node.pattern, ast.MatchAs) and node.pattern.pattern is None and node.pattern.name is None
        return (0 if wild else 1) + (1 if node.guard is not None else 0), "case"
    return 0, ""


class Walker:
    def __init__(self):
        self.functions = []
        self.top = 0
        self.constructs = {}

    def run(self, tree):
        self.scope(tree.body, None, [], 0)
        self.functions.sort(key=lambda f: (f["line"], f["col"]))
        return self

    def add(self, unit, n):
        if unit is None:
            self.top += n
        else:
            unit["cc"] += n

    def scope(self, body, unit, names, depth):
        for stmt in body:
            self.visit(stmt, unit, names, depth, False)

    def visit(self, node, unit, names, depth, is_elif):
        if isinstance(node, FUNC):
            for d in node.decorator_list:
                self.visit(d, unit, names, depth, False)
            a = node.args
            for d in a.defaults + [k for k in a.kw_defaults if k is not None]:
                self.visit(d, unit, names, depth, False)
            params = [x.arg for x in a.posonlyargs + a.args]
            if params and params[0] in ("self", "cls"):
                params = params[1:]
            n = len(params) + len(a.kwonlyargs) + (a.vararg is not None) + (a.kwarg is not None)
            f = {"name": ".".join(names + [node.name]), "line": node.lineno, "col": node.col_offset, "end": node.end_lineno,
                 "lines": node.end_lineno - node.lineno + 1, "cc": 1, "depth": 0, "params": n, "kind": "def"}
            self.functions.append(f)
            self.scope(node.body, f, names + [node.name], 0)
            return
        if isinstance(node, ast.ClassDef):
            for d in node.decorator_list + node.bases + [k.value for k in node.keywords]:
                self.visit(d, unit, names, depth, False)
            self.scope(node.body, None, names + [node.name], 0)
            return
        n, label = own_decisions(node)
        if n:
            self.add(unit, n)
            self.constructs[label] = self.constructs.get(label, 0) + n
        here = depth
        if isinstance(node, NEST):
            here = depth if is_elif else depth + 1
            if unit is not None and here > unit["depth"]:
                unit["depth"] = here
        for field, value in ast.iter_fields(node):
            if isinstance(value, list):
                elif_here = isinstance(node, ast.If) and field == "orelse" and len(value) == 1 and isinstance(value[0], ast.If)
                for v in value:
                    if isinstance(v, ast.AST):
                        self.visit(v, unit, names, here, elif_here)
            elif isinstance(value, ast.AST):
                self.visit(value, unit, names, here, False)


def line_classes(text, tree):
    """(code, comment, doc) line counts from the token stream."""
    doc_starts = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef) + FUNC) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                doc_starts.add((first.value.lineno, first.value.col_offset))
    skip = {tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER}
    code, comment, doc = set(), set(), set()
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type in skip:
            continue
        span = range(tok.start[0], tok.end[0] + 1)
        if tok.type == tokenize.COMMENT:
            comment.update(span)
        elif tok.type == tokenize.STRING and tok.start in doc_starts:
            doc.update(span)
        else:
            code.update(span)
    return len(code), len(comment - code), len(doc - code)


def mccabe_emulation(tree):
    """{(line, col): value} for top-level functions and methods, by mccabe's rules."""
    def count(body):
        n = 0
        for stmt in body:
            if isinstance(stmt, FUNC):
                n += 1 + count(stmt.body)
            elif isinstance(stmt, ast.ClassDef):
                n += count(stmt.body)
            elif isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While)):
                n += 1 + count(stmt.body) + count(stmt.orelse)
            elif isinstance(stmt, ast.Try):
                n += len(stmt.handlers) + 1 + count(stmt.body) + count(stmt.orelse) + sum(count(h.body) for h in stmt.handlers)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                n += count(stmt.body)
        return n

    out = {}

    def top(body):
        for stmt in body:
            if isinstance(stmt, FUNC):
                out[(stmt.lineno, stmt.col_offset)] = 1 + count(stmt.body)
            elif isinstance(stmt, ast.ClassDef):
                top(stmt.body)
    top(tree.body)
    return out


def mccabe_real(tree):
    import mccabe
    v = mccabe.PathGraphingAstVisitor()
    v.preorder(tree, v)
    return {(g.lineno, g.column): g.complexity() for g in v.graphs.values() if isinstance(g.entity, str) and not g.entity.startswith(("If ", "Loop ", "TryExcept "))}


def measure(text, with_mccabe=False):
    tree = ast.parse(text)
    w = Walker().run(tree)
    code, comment, doc = line_classes(text, tree)
    rec = {"lines": text.count("\n"), "code": code, "comment": comment, "doc": doc, "top_decisions": w.top, "constructs": w.constructs, "functions": w.functions}
    if with_mccabe:
        emu, real = mccabe_emulation(tree), mccabe_real(tree)
        rec["mccabe"] = [[k[0], k[1], emu.get(k), real.get(k)] for k in sorted(set(emu) | set(real))]
    return rec


SELFTEST = '''
"""module doc
second line"""
import os  # trailing comment is code
# comment only

X = [a for a in range(3) if a]            # top: for + if = 2
class C:
    """doc"""
    Y = 1 if X else 2                     # top: 1
    def m(self, a, b=1, *args, k, **kw):  # params 5
        if a and b or k:                  # if + 2 operators = 3
            for i in args:                # 1, depth 2
                while i:                  # 1, depth 3
                    pass
        elif b:                           # 1, no extra depth
            pass
        else:
            try:
                pass
            except ValueError:            # 1
                pass
            except (KeyError, OSError):   # 1
                pass
            finally:
                pass
        def inner(x):                     # own unit, cc 2
            return x if x else None
        f = lambda q: q or 1              # lambda folds into m: 1
        return [z for z in a if z if b]   # for + 2 ifs = 3

def plain():
    with open(os.devnull) as fh:
        assert fh
    match X:
        case [1]:                         # 1
            pass
        case [2] if X:                    # 2
            pass
        case _:                           # 0
            pass
'''


def selftest():
    r = measure(SELFTEST, with_mccabe=True)
    f = {x["name"]: x for x in r["functions"]}
    want = {"C.m": (13, 3, 5), "C.m.inner": (2, 0, 1), "plain": (4, 1, 0)}
    got = {k: (v["cc"], v["depth"], v["params"]) for k, v in f.items()}
    assert got == want, got
    assert r["top_decisions"] == 3, r["top_decisions"]
    assert r["constructs"] == {"if": 2, "loop": 2, "catch": 2, "ternary": 2, "boolean": 3, "comprehension": 5, "case": 3}, r["constructs"]
    assert sum(r["constructs"].values()) == sum(x["cc"] - 1 for x in r["functions"]) + r["top_decisions"]
    assert (r["lines"], r["code"], r["comment"], r["doc"]) == (41, 34, 1, 3)  # 3 blank, (r["lines"], r["code"], r["comment"], r["doc"])
    assert all(e == m for _, _, e, m in r["mccabe"]), r["mccabe"]
    print("selftest ok", got, "mccabe", r["mccabe"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--cls", default="py")
    ap.add_argument("--out")
    ap.add_argument("--mccabe", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import files
    want = set(a.cls.split(","))
    out = {"files": {}, "errors": []}
    for row in files.load(a.data):
        if row["cls"] not in want or not row["path"].endswith(".py"):
            continue
        with open(os.path.join(a.data, "src", row["path"]), encoding="utf-8") as fh:
            text = fh.read()
        try:
            rec = measure(text, a.mccabe)
        except (SyntaxError, tokenize.TokenError) as exc:
            out["errors"].append([row["path"], str(exc)])
            continue
        rec["cls"] = row["cls"]
        out["files"][row["path"]] = rec
    doc = json.dumps(out, sort_keys=True, separators=(",", ":"))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(doc + "\n")
    else:
        sys.stdout.write(doc + "\n")


if __name__ == "__main__":
    main()
