#!/usr/bin/env python3
"""Dead definitions and unreachable code in the product Python (M5 inventory, section 3).

    dead_py.py --data DIR [--root DIR/src] [--selftest]

Reads DIR/files.tsv (classes of the Python, JS, CSS and HTML files) and DIR/allfiles.txt (every tracked path, so
that Markdown, YAML, TOML and shell text count as mentions) and the sources under --root. Writes DIR/dead_py.json.
--selftest runs the detector on a planted tree (positives and negative controls); exit 1 when one is missed.

Method. A definition is a top level function, class or constant, or a method of a top level class, in a product
module. A reference is found BY NAME (Python is dynamic, so there is no import resolution here):
  strong   a Name or Attribute load in Python code, a string constant that is exactly the name (registries,
           getattr, __all__), an `import .. as` alias, or the word in product text (JS, HTML, YAML, TOML, shell)
  weak     the word inside a longer string, a docstring, a comment, or design notes and the changelog
A reference counts for the role of the file it is in: product, test (tests and tools) or doc (docs/, README).
References from inside the definition itself are ignored, and so are references whose owner is itself dead (a
fixpoint), which finds helpers that only dead code calls. Classes of result:
  nothing  no strong reference anywhere            tests  strong references only in tests, tools or docs
  own      a public name used only in its own module (no lines to remove; the name could be private)
Never reported: dunder names; definitions under a decorator that registers them (routes, fixtures, hooks: anything
but property, staticmethod, classmethod, functools and dataclass helpers); modules a framework reads by attribute
(IMPLICIT_MODULES). Flagged, and never counted as removable: names in a module's __all__, names the package
__init__ exports, names the user docs mention. A method of a class with a base from outside the project is low
confidence (the base may call it). Collisions make the name rule conservative: a dead `get` hides behind every
other `get`; the summary gives the number of definitions that share their name with another definition.
Also: modules nothing imports, statements after return / raise / break / continue, `if` on a literal, and argparse
options whose destination is read nowhere.
"""
import argparse
import ast
import io
import json
import os
import re
import sys
import tokenize
import warnings

WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
PLAIN_DECORATORS = {"property", "staticmethod", "classmethod", "cached_property", "wraps", "lru_cache", "cache",
                    "contextmanager", "dataclass", "abstractmethod", "override", "total_ordering", "singledispatch",
                    "overload", "final", "asynccontextmanager"}
PROJECT_FREE_BASES = {"object", "Exception", "ValueError", "RuntimeError", "KeyError", "TypeError", "OSError", "LookupError",
                      "IOError", "PermissionError", "FileNotFoundError", "NamedTuple", "Enum", "IntEnum", "StrEnum", "Protocol", "ABC",
                      "TypedDict", "BaseException", "Generic", "NotImplementedError", "AttributeError", "IndexError",
                      "TimeoutError", "ConnectionError", "SystemExit", "ArithmeticError", "Warning", "UserWarning", "dict", "list",
                      "tuple", "str", "int", "float"}
IMPLICIT_MODULES = {"annzarro/server/gunicorn_config.py": "gunicorn reads the module's attributes"}
TEXT_EXT = {".md", ".rst", ".txt", ".yml", ".yaml", ".toml", ".cfg", ".sh", ".json", ".html", ".js", ".mjs", ".cjs", ".in", ".service", ".spec", ""}


def role_of(path, cls):
    if path.startswith(("annzarro/tests/", "tests/")) or cls in ("tpy", "tjs", "tbrowser"):
        return "test"
    if path.startswith(("design/",)) or os.path.basename(path) in ("CHANGELOG.md", "ROADMAP.md") or "/ROADMAP" in path:
        return "notes"
    if path.startswith("docs/_tools/") or path.startswith(("scripts/", "packaging/", ".github/")) or cls == "tool":
        return "doc" if path.endswith((".md", ".rst")) else "test"
    if path.startswith("docs/") or path.endswith((".md", ".rst")):
        return "doc"
    return "product"


def module_name(path):
    p = path[:-3]
    if p.endswith("/__init__"):
        p = p[:-9]
    return p.replace("/", ".")


class Def:
    __slots__ = ("path", "name", "qual", "kind", "line", "start", "end", "decorators", "ext_base", "public_all", "exempt", "cls_name")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    @property
    def key(self):
        return self.path + "::" + self.qual


def dec_name(d):
    if isinstance(d, ast.Call):
        d = d.func
    if isinstance(d, ast.Attribute):
        return d.attr
    if isinstance(d, ast.Name):
        return d.id
    return "?"


def dec_text(d):
    try:
        return ast.unparse(d)
    except Exception:  # pragma: no cover
        return "?"


def analyse(path, text):
    """One Python file -> (defs, refs, info). refs: (name, strength, owner key or None)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(text)
    lines = text.split("\n")
    defs, refs = [], []
    info = {"imports": [], "all": [], "unreachable": [], "constcond": [], "main_guard": False, "argparse": [], "import_names": [],
            "getattr_prefixes": []}

    def start_of(node):
        first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        while first > 1 and lines[first - 2].lstrip().startswith("#"):
            first -= 1
        return first

    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            b = node.body[0]
            if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str):
                docstrings.add(id(b.value))

    def add_def(node, name, qual, kind, cls=None):
        decs = [dec_text(d) for d in getattr(node, "decorator_list", [])]
        registering = [dec_name(d) for d in getattr(node, "decorator_list", []) if dec_name(d) not in PLAIN_DECORATORS
                       and not (isinstance(d, ast.Attribute) and d.attr in ("setter", "getter", "deleter"))]
        exempt = None
        if name.startswith("__") and name.endswith("__"):
            exempt = "dunder"
        elif any(isinstance(d, ast.Attribute) and d.attr in ("setter", "getter", "deleter") for d in getattr(node, "decorator_list", [])):
            exempt = "property accessor"
        elif registering:
            exempt = "decorator @" + registering[0]
        elif path in IMPLICIT_MODULES:
            exempt = IMPLICIT_MODULES[path]
        d = Def(path=path, name=name, qual=qual, kind=kind, line=node.lineno, start=start_of(node), end=node.end_lineno,
                decorators=decs, exempt=exempt, cls_name=cls)
        defs.append(d)
        return d

    class V(ast.NodeVisitor):
        def __init__(self):
            self.owner = None       # key of the enclosing top level definition
            self.depth = 0

        def ref(self, name, strength):
            refs.append((name, strength, self.owner))

        def visit_Name(self, node):
            if isinstance(node.ctx, (ast.Load, ast.Del)):
                self.ref(node.id, "strong")

        def visit_Attribute(self, node):
            if isinstance(node.ctx, (ast.Load, ast.Del)):
                self.ref(node.attr, "strong")
            self.generic_visit(node)

        def visit_Constant(self, node):
            if isinstance(node.value, str):
                s = node.value
                if id(node) in docstrings:
                    for w in set(WORD.findall(s)):
                        self.ref(w, "weak")
                elif WORD.fullmatch(s):
                    self.ref(s, "strong")
                else:
                    words = WORD.findall(s)
                    dotted = set(re.findall(r"[A-Za-z_][\w.]*[:.]([A-Za-z_]\w*)\b", s)) if len(s) < 200 else set()
                    for w in set(words):
                        self.ref(w, "strong" if (w in dotted and re.fullmatch(r"[\w.:]+", s)) else "weak")

        def visit_Import(self, node):
            for a in node.names:
                info["imports"].append((a.name, 0, None))

        def visit_ImportFrom(self, node):
            for a in node.names:
                info["imports"].append((node.module or "", node.level, a.name))
                info["import_names"].append(a.name)
                if a.asname and a.asname != a.name:
                    self.ref(a.name, "strong")

        def visit_Call(self, node):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr == "add_argument":
                opts = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                dest = None
                for kw in node.keywords:
                    if kw.arg == "dest" and isinstance(kw.value, ast.Constant):
                        dest = kw.value.value
                if dest is None and opts:
                    longs = [o for o in opts if o.startswith("--")]
                    dest = (longs[0][2:] if longs else opts[0].lstrip("-")).replace("-", "_")
                action = next((kw.value.value for kw in node.keywords if kw.arg == "action" and isinstance(kw.value, ast.Constant)), None)
                if dest and action not in ("help", "version"):
                    info["argparse"].append({"dest": dest, "options": opts, "line": node.lineno})
            if isinstance(f, ast.Name) and f.id in ("getattr", "hasattr", "setattr") and len(node.args) >= 2:
                a = node.args[1]
                if isinstance(a, ast.JoinedStr) and a.values and isinstance(a.values[0], ast.Constant):
                    info["getattr_prefixes"].append(str(a.values[0].value))
                elif isinstance(a, ast.BinOp) and isinstance(a.left, ast.Constant) and isinstance(a.left.value, str):
                    info["getattr_prefixes"].append(a.left.value)
            self.generic_visit(node)

        def body_checks(self, body):
            for i, s in enumerate(body):
                if isinstance(s, (ast.Return, ast.Raise, ast.Break, ast.Continue)) and i + 1 < len(body):
                    info["unreachable"].append({"line": body[i + 1].lineno, "end": body[-1].end_lineno, "after": type(s).__name__})
                    break

        def generic_visit(self, node):
            for field in ("body", "orelse", "finalbody"):
                b = getattr(node, field, None)
                if isinstance(b, list) and b and isinstance(b[0], ast.stmt):
                    self.body_checks(b)
            if isinstance(node, (ast.If, ast.While, ast.IfExp)):
                t = node.test
                if isinstance(t, ast.Constant) and not (isinstance(node, ast.While) and t.value in (True, 1)):
                    info["constcond"].append({"line": node.lineno, "text": repr(t.value)})
            super().generic_visit(node)

        def visit_FunctionDef(self, node):
            self.scoped(node)

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_ClassDef(self, node):
            self.scoped(node)

        def scoped(self, node):
            top = self.depth == 0
            in_class = self.depth == 1 and self.cls is not None and not isinstance(node, ast.ClassDef)
            prev_owner, prev_cls = self.owner, getattr(self, "cls", None)
            if top:
                d = add_def(node, node.name, node.name, "class" if isinstance(node, ast.ClassDef) else "function")
                if isinstance(node, ast.ClassDef):
                    bases = [dec_text(b.value if isinstance(b, ast.Subscript) else b) for b in node.bases]
                    d.ext_base = bases
                    self.cls = node.name
                else:
                    self.cls = None
                self.owner = d.key
            elif in_class:
                d = add_def(node, node.name, self.cls + "." + node.name, "method", cls=self.cls)
                self.owner = d.key
                self.cls = None
            # decorators and defaults run in the enclosing scope
            for dnode in getattr(node, "decorator_list", []):
                o = self.owner
                self.owner = prev_owner
                self.visit(dnode)
                self.owner = o
            self.depth += 1
            for field, value in ast.iter_fields(node):
                if field == "decorator_list":
                    continue
                if isinstance(value, list):
                    for x in value:
                        if isinstance(x, ast.AST):
                            self.visit(x)
                elif isinstance(value, ast.AST):
                    self.visit(value)
            if isinstance(node.body, list):
                self.body_checks(node.body)
            self.depth -= 1
            self.owner, self.cls = prev_owner, prev_cls

    v = V()
    v.cls = None
    # module level constants and __all__
    for node in tree.body:
        targets = []
        if isinstance(node, ast.Assign):
            targets = [t for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            targets = [node.target]
        for t in targets:
            if t.id == "__all__":
                try:
                    info["all"] = [x for x in ast.literal_eval(node.value) if isinstance(x, str)]
                except Exception:
                    pass
            elif not (t.id.startswith("__") and t.id.endswith("__")) and t.id != "_":
                d = add_def(node, t.id, t.id, "constant")
                d.line = node.lineno
        if isinstance(node, ast.If) and "__name__" in ast.dump(node.test) and "__main__" in ast.dump(node.test):
            info["main_guard"] = True
    # a constant's value expression runs at import: its references are module level, except lambdas and comprehensions (kept simple: all module level)
    v.visit(tree)
    # constants assigned at module level: references inside the assigned value belong to the constant when it is a pure container of names
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                for w in set(WORD.findall(tok.string)):
                    refs.append((w, "weak", None))
    except (tokenize.TokenError, IndentationError):
        pass
    # duplicate constant definitions (assigned twice): keep the first
    seen, out = set(), []
    for d in defs:
        if d.key in seen:
            continue
        seen.add(d.key)
        out.append(d)
    return out, refs, info


def run(files, read):
    """files: list of (path, cls). Returns the result dict."""
    roles = {p: role_of(p, c) for p, c in files}
    product_py = [p for p, c in files if p.endswith(".py") and roles[p] == "product"]
    all_py = [p for p, c in files if p.endswith(".py")]
    defs, by_name = [], {}
    refs_by_name = {}      # name -> list of (path, role, strength, owner)
    infos, errors = {}, []
    for p in sorted(all_py):
        text = read(p)
        if text is None:
            continue
        try:
            d, r, info = analyse(p, text)
        except SyntaxError as e:
            errors.append({"path": p, "error": str(e)})
            continue
        infos[p] = info
        if roles[p] == "product":
            defs.extend(d)
        for name, strength, owner in r:
            refs_by_name.setdefault(name, []).append((p, roles[p], strength, owner))
    for d in defs:
        by_name.setdefault(d.name, []).append(d)
    wanted = set(by_name)
    text_mentions = {}
    for p, c in sorted(files):
        if p.endswith(".py"):
            continue
        ext = os.path.splitext(p)[1]
        if ext not in TEXT_EXT or p.endswith(("package-lock.json", ".min.js")) or "/vendor/" in p or p.endswith("test_names.json"):
            continue
        text = read(p)
        if text is None or len(text) > 3_000_000:
            continue
        role = roles[p]
        strength = "weak" if role == "notes" else "strong"
        text_mentions[p] = text
        for w in set(WORD.findall(text)) & wanted:
            refs_by_name.setdefault(w, []).append((p, "doc" if role == "notes" else role, strength, None))

    # public API
    public = {}
    for p in product_py:
        info = infos.get(p)
        if not info:
            continue
        for n in info["all"]:
            public.setdefault(n, set()).add("__all__ of " + p)
    root_init = next((p for p in product_py if p.count("/") == 1 and p.endswith("/__init__.py")), None)
    package_api = set(infos[root_init]["all"]) | set(infos[root_init]["import_names"]) if root_init and root_init in infos else set()
    init_exports = {}
    for p in product_py:
        if p.endswith("/__init__.py") and p in infos:
            for n in infos[p]["import_names"]:
                init_exports.setdefault(n, set()).add(p)

    # modules: who imports them
    mod_of = {module_name(p): p for p in all_py}
    importers = {p: {"product": set(), "test": set()} for p in product_py}
    for p in all_py:
        info = infos.get(p)
        if not info:
            continue
        pkg = module_name(p) if p.endswith("/__init__.py") else module_name(p).rpartition(".")[0]
        for mod, level, name in info["imports"]:
            if level:
                parts = pkg.split(".") if pkg else []
                base = ".".join(parts[:len(parts) - (level - 1)] if level > 1 else parts)
                full = base + ("." + mod if mod else "")
            else:
                full = mod
            cands = [full] + ([full + "." + name] if name else [])
            parts = full.split(".")
            cands += [".".join(parts[:i]) for i in range(1, len(parts))]
            for c in cands:
                t = mod_of.get(c)
                if t and t != p and t in importers:
                    importers[t]["test" if roles[p] != "product" else "product"].add(p)
    all_text = dict(text_mentions)
    py_text = {p: read(p) for p in all_py}
    modules = []
    for p in sorted(product_py):
        if importers[p]["product"]:
            continue
        dotted, base = module_name(p), os.path.basename(p)
        mention = {"product": [], "test": [], "doc": [], "notes": []}
        for q, text in list(all_text.items()) + [(q, t) for q, t in py_text.items() if t and q != p]:
            if dotted in text or p in text or (base != "__init__.py" and re.search(r"(?<![\w.])" + re.escape(base) + r"\b", text)):
                mention[roles.get(q, "doc")].append(q)
        modules.append({"path": p, "lines": (py_text[p] or "").count("\n"), "test_importers": sorted(importers[p]["test"])[:5],
                        "n_test_importers": len(importers[p]["test"]), "main_guard": infos[p]["main_guard"] if p in infos else None,
                        "mentions": {k: sorted(v)[:5] for k, v in mention.items()}, "n_mentions": {k: len(v) for k, v in mention.items()}})

    prefixes = sorted({x for p in product_py if p in infos for x in infos[p]["getattr_prefixes"] if x})
    project_classes = {d.name for d in defs if d.kind == "class"}
    class_bases = {(d.path, d.name): d.ext_base or [] for d in defs if d.kind == "class"}

    # fixpoint
    dead, tests_only = set(), set()
    def_keys = {d.key for d in defs}

    def classify(d):
        strong = {"product": 0, "test": 0, "doc": 0, "own": 0}
        weak = 0
        examples = []
        for path, role, strength, owner in refs_by_name.get(d.name, ()):
            if owner == d.key or (d.kind == "class" and owner and owner.startswith(d.key + ".")):
                continue
            if strength == "weak":
                if not (path == d.path and owner is None and False):
                    weak += 1
                continue
            if owner in dead:
                continue
            if role == "product" and owner in tests_only:
                role = "test"
            if role == "product" and path == d.path:
                strong["own"] += 1
            else:
                strong[role] += 1
                if len(examples) < 4 and path not in examples:
                    examples.append(path)
        return strong, weak, examples

    changed = True
    rounds = 0
    while changed:
        changed = False
        rounds += 1
        for d in defs:
            if d.exempt or d.key in dead:
                continue
            strong, weak, _ = classify(d)
            if not (strong["product"] or strong["own"]):
                if not (strong["test"] or strong["doc"]):
                    if d.key in tests_only:
                        tests_only.discard(d.key)
                    dead.add(d.key)
                    changed = True
                elif d.key not in tests_only:
                    tests_only.add(d.key)
                    changed = True
    # methods of a dead class go with the class
    dead_classes = {(d.path, d.name) for d in defs if d.kind == "class" and d.key in dead}
    test_classes = {(d.path, d.name) for d in defs if d.kind == "class" and d.key in tests_only}

    items, own_only, exempt_count, collisions = [], [], {}, 0
    for d in defs:
        if len(by_name[d.name]) > 1:
            collisions += 1
        if d.exempt:
            k = d.exempt if not d.exempt.startswith("decorator") else d.exempt
            exempt_count[k] = exempt_count.get(k, 0) + 1
            continue
        if d.kind == "method" and ((d.path, d.cls_name) in dead_classes or (d.path, d.cls_name) in test_classes):
            continue
        strong, weak, examples = classify(d)
        cls = "nothing" if d.key in dead else "tests" if d.key in tests_only else None
        flags = []
        if d.name in package_api:
            flags.append("package API")
        if d.name in public and any(x.endswith(d.path) for x in public[d.name]):
            flags.append("__all__")
        if d.name in init_exports:
            flags.append("re-exported by " + sorted(init_exports[d.name])[0])
        if strong["doc"]:
            flags.append("documented")
        if d.kind == "method" and d.cls_name in package_api and not d.name.startswith("_"):
            flags.append("public method of the API class " + d.cls_name)
        if cls is None:
            if not strong["product"] and not strong["test"] and not strong["doc"] and strong["own"] and not d.name.startswith("_") and d.kind != "method":
                own_only.append({"path": d.path, "name": d.qual, "kind": d.kind, "line": d.line, "flags": flags})
            continue
        ext = []
        if d.kind == "method":
            ext = [b for b in class_bases.get((d.path, d.cls_name), []) if "." in b or (b not in project_classes and b not in PROJECT_FREE_BASES)]
        dyn = [x for x in prefixes if d.name.startswith(x)]
        if ext or dyn:
            conf, why = "low", ("base class from outside the project: " + ", ".join(ext)) if ext else ("getattr builds names with the prefix " + dyn[0])
        elif weak or d.kind == "method" or len(by_name[d.name]) > 1:
            conf = "medium"
            why = ("named in strings, comments or notes (%d)" % weak) if weak else "a method: matched by attribute name only" if d.kind == "method" else "name defined more than once"
        else:
            conf, why = "high", "no occurrence of the name outside its definition"
        items.append({"path": d.path, "name": d.qual, "kind": d.kind, "line": d.line, "start": d.start, "end": d.end, "lines": d.end - d.start + 1,
                      "cls": cls, "confidence": conf, "why": why, "flags": flags, "weak": weak, "strong": strong, "examples": examples,
                      "decorators": d.decorators})
    # argparse destinations
    flags_unused = []
    for p in product_py:
        for a in infos.get(p, {}).get("argparse", []):
            n = 0
            for path, role, strength, owner in refs_by_name.get(a["dest"], ()):
                if role == "product" and strength == "strong":
                    n += 1
            if n == 0:
                flags_unused.append({"path": p, "line": a["line"], "dest": a["dest"], "options": a["options"]})
    unreachable = [{"path": p, **u, "lines": u["end"] - u["line"] + 1} for p in product_py for u in infos.get(p, {}).get("unreachable", [])]
    constcond = [{"path": p, **u} for p in product_py for u in infos.get(p, {}).get("constcond", [])]

    def total(sel):
        xs = [i for i in items if sel(i)]
        return {"n": len(xs), "lines": sum(i["lines"] for i in xs)}
    removable = lambda i: not i["flags"]   # noqa: E731
    totals = {"product_py_files": len(product_py), "product_py_lines": sum((py_text[p] or "").count("\n") for p in product_py),
              "definitions": len(defs), "by_kind": {k: sum(1 for d in defs if d.kind == k) for k in ("function", "class", "method", "constant")},
              "exempt": dict(sorted(exempt_count.items(), key=lambda kv: -kv[1])), "name_collisions": collisions, "fixpoint_rounds": rounds,
              "own_module_only_public": len(own_only), "modules_without_product_importer": len(modules),
              "argparse_options": sum(len(infos.get(p, {}).get("argparse", [])) for p in product_py), "argparse_unread": len(flags_unused),
              "unreachable": len(unreachable), "constcond": len(constcond), "getattr_prefixes": prefixes}
    for cls in ("nothing", "tests"):
        for conf in ("high", "medium", "low"):
            totals["%s_%s" % (cls, conf)] = total(lambda i: i["cls"] == cls and i["confidence"] == conf and removable(i))
        totals["%s_flagged_public_or_documented" % cls] = total(lambda i: i["cls"] == cls and not removable(i))
    items.sort(key=lambda i: (i["cls"], i["path"], i["line"]))
    return {"totals": totals, "items": items, "own_only": own_only, "modules": modules, "argparse_unread": flags_unused,
            "unreachable": unreachable, "constcond": constcond, "errors": errors}


def selftest():
    tree = {
        "annzarro/__init__.py": "from .a import api_fn\n__all__ = ['api_fn']\n",
        "annzarro/a.py": (
            "import functools\nfrom flask import Blueprint\nbp = Blueprint('x', __name__)\n"
            "def api_fn():\n    return used() + _own()\n"
            "def used():\n    return 1\n"
            "def _own():\n    return 2\n"
            "def dead_fn():\n    return dead_helper()\n"
            "def dead_helper():\n    return 3\n"
            "def test_only_fn():\n    return 4\n"
            "def doc_only_fn():\n    return 5\n"
            "def by_string():\n    return 6\n"
            "REGISTRY = {'k': 'by_string'}\n"
            "DEAD_CONST = 7\n"
            "def mentioned_in_message():\n    return 8\n"
            "MESSAGE = 'call mentioned_in_message first'\n"
            "@bp.route('/x')\ndef route_fn():\n    return REGISTRY, MESSAGE\n"
            "class K:\n    def live(self):\n        return 1\n    def dead_method(self):\n        return 2\n    def __repr__(self):\n        return ''\n"
            "class Handler(logging.Handler):\n    def emit(self, record):\n        pass\n    def never(self):\n        pass\n"
            "def after():\n    return 1\n    x = 2\n"
            "def flags(p):\n    p.add_argument('--used-flag')\n    p.add_argument('--dead-flag')\n    return p.parse_args().used_flag\n"
            "def do_thing_a():\n    pass\n"
            "def dispatch(n):\n    return getattr(sys.modules[__name__], 'do_thing_' + n)\n"
            "api_fn(); K().live(); Handler(); after(); flags(None); dispatch('a')\n"
        ),
        "annzarro/orphan.py": "def lonely():\n    return 1\n",
        "annzarro/b.py": "from .a import used\nused()\n",
        "annzarro/tests/test_a.py": "from annzarro.a import test_only_fn\nimport annzarro.b\ntest_only_fn()\n",
        "docs/guide.md": "Call `doc_only_fn` to do it.\n",
    }
    files = [(p, "tpy" if "/tests/" in p else "py" if p.endswith(".py") else "other") for p in tree]
    out = run(files, lambda p: tree.get(p))
    it = {i["name"]: i for i in out["items"]}
    def got(n):
        return (it[n]["cls"], it[n]["confidence"]) if n in it else ("live", "")
    checks = [
        ("dead_fn", ("nothing", "high")), ("dead_helper", ("nothing", "high")), ("DEAD_CONST", ("nothing", "high")),
        ("test_only_fn", ("tests", "high")), ("doc_only_fn", ("tests", "high")), ("K.dead_method", ("nothing", "medium")),
        ("mentioned_in_message", ("nothing", "medium")), ("Handler.never", ("nothing", "low")), ("Handler.emit", ("nothing", "low")),
        ("lonely", ("nothing", "high")), ("do_thing_a", ("nothing", "low")),
        # negative controls
        ("used", ("live", "")), ("_own", ("live", "")), ("api_fn", ("live", "")), ("by_string", ("live", "")), ("route_fn", ("live", "")),
        ("K.live", ("live", "")), ("K.__repr__", ("live", "")), ("K", ("live", "")), ("REGISTRY", ("live", "")),
    ]
    bad = 0
    for name, exp in checks:
        ok = got(name) == exp
        bad += not ok
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else ": got %s, expected %s" % (got(name), exp)))
    extra = [
        ("documented flag on doc_only_fn", "documented" in it["doc_only_fn"]["flags"]),
        ("orphan module listed", any(m["path"] == "annzarro/orphan.py" for m in out["modules"])),
        ("b.py has only a test importer", any(m["path"] == "annzarro/b.py" and m["n_test_importers"] == 1 for m in out["modules"])),
        ("a.py has a product importer", not any(m["path"] == "annzarro/a.py" for m in out["modules"])),
        ("code after return", len(out["unreachable"]) == 1), ("unread flag", [f["dest"] for f in out["argparse_unread"]] == ["dead_flag"]),
    ]
    for what, ok in extra:
        bad += not ok
        print(("ok   " if ok else "FAIL ") + what)
    print("selftest: %d/%d passed" % (len(checks) + len(extra) - bad, len(checks) + len(extra)))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--root")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if not a.data:
        ap.error("--data is required")
    root = a.root or os.path.join(a.data, "src")
    files, known = [], set()
    with open(os.path.join(a.data, "files.tsv"), encoding="utf-8") as fh:
        fh.readline()
        for line in fh:
            c = line.rstrip("\n").split("\t")
            files.append((c[0], c[1]))
            known.add(c[0])
    allp = os.path.join(a.data, "allfiles.txt")
    if os.path.exists(allp):
        with open(allp, encoding="utf-8") as fh:
            for p in fh.read().split("\n"):
                if p and p not in known:
                    files.append((p, "other"))

    def read(p):
        full = os.path.join(root, p)
        if os.path.islink(full) or not os.path.isfile(full):
            return None
        try:
            with open(full, encoding="utf-8") as fh:
                return fh.read()
        except (UnicodeDecodeError, OSError):
            return None
    out = run(files, read)
    with open(os.path.join(a.data, "dead_py.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps(out["totals"], indent=1))


if __name__ == "__main__":
    main()
