"""Check 11 of the one-source design (`no-type-literals`): the agent layer does not name a panel type or a provider's source type.

A panel type (``cell-gene``) or a provider source type (``gene-score``) written as a string literal in ``annzarro/agent/``,
``annzarro/server/agent/`` or ``static/js/agents/`` is a second list that drifts from the registry: ``render`` once named
``cell-gene-plot`` while the type is ``cell-gene``, so a Cell-Gene tile was not counted as a plot. Ask the schema instead
(``panel-types.json``, ``plot: true``), or put the line in ``type_literals_allowlist.txt`` with the reason it must name the type.

Allow-list lines: ``path | literal | reason`` (``#`` starts a comment). One line allows that literal anywhere in that file.
"""
import ast
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
ALLOW = Path(__file__).with_name("type_literals_allowlist.txt")
SCANNED = [("annzarro/agent", "*.py"), ("annzarro/server/agent", "*.py"), ("static/js/agents", "*.js")]
# a source type a provider registers (`registerSource({type})`): its constant, read from the provider's module
PROVIDER_TYPE = re.compile(r"""(?:const\s+\w*TYPE\s*=|function\s+\w*Type\(\)\s*\{\s*return)\s*'([a-z][a-z-]*)'""")


def panel_types():
    entries = json.loads((ROOT / "static/js/panels/panel-types.json").read_text(encoding="utf-8"))
    return {e["type"] for e in entries}


def provider_types():
    found = set()
    for path in (ROOT / "static/js/utils").glob("*-source.js"):
        found.update(PROVIDER_TYPE.findall(path.read_text(encoding="utf-8")))
    return found


def js_literals(text):
    """``(line, value)`` of each plain string literal of a JS file; comments and template literals are skipped."""
    out, i, line, n = [], 0, 1, len(text)
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            line += text.count("\n", i, end)
            i = end
            continue
        elif c in "'\"":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            out.append((line, text[i + 1:j]))
            i = j + 1
            continue
        elif c == "`":
            j = i + 1
            while j < n and text[j] != "`":
                if text[j] == "\n":
                    line += 1
                j += 2 if text[j] == "\\" else 1
            i = j + 1
            continue
        i += 1
    return out


def py_literals(text):
    """``(line, value)`` of each string constant of a Python file except docstrings."""
    tree = ast.parse(text)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
    return [(n.lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def allowed():
    out = {}
    for number, raw in enumerate(ALLOW.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|", 2)]
        assert len(parts) == 3 and all(parts), f"{ALLOW.name}:{number}: write `path | literal | reason`, each filled in"
        out[(parts[0], parts[1])] = number
    return out


def names_a_type(value, names):
    """A type itself, or a type with a word added (``cell-gene-plot``: the misspelling that hid the Cell-Gene defect)."""
    return value in names or any(value.startswith(t + "-") and re.fullmatch(r"[a-z]+(-[a-z]+)*", value[len(t) + 1:]) for t in names)


def hits():
    names = panel_types() | provider_types()
    found = []
    for folder, pattern in SCANNED:
        for path in sorted((ROOT / folder).rglob(pattern)):
            rel = path.relative_to(ROOT).as_posix()
            text = path.read_text(encoding="utf-8")
            for line, value in (py_literals if pattern == "*.py" else js_literals)(text):
                if names_a_type(value, names):
                    found.append((rel, line, value))
    return found


def test_the_type_sets_are_read_whole():
    """The scan reads the registry and the providers; a regex that stops matching must not turn into a silent pass."""
    assert {"cell-plot", "gene-plot", "cell-gene", "cell-count"} <= panel_types()
    assert provider_types() >= {"gene-score", "cell-group", "group-stat", "table", "table-stat"}


def test_a_type_with_a_word_added_is_named_too():
    names = {"cell-gene", "cell-plot"}
    assert names_a_type("cell-gene-plot", names) and names_a_type("cell-gene", names)
    assert not names_a_type("cell-plot-1", names) and not names_a_type("cell-genes", names) and not names_a_type("x", names)


PROBE_NAMES = {"cell-gene", "gene-plot"}


def _named(literals):
    return [(line, value) for line, value in literals if names_a_type(value, PROBE_NAMES)]


def test_the_scanner_sees_what_the_agent_layer_writes_around_a_type():
    """The probes of the review of lane A: a tile id built in a template, a type inside `${}`, an f-string, a prefix."""
    assert _named(js_literals("const id = `cell-gene-${n}`;")) == [(1, "cell-gene-")], "the static text of a template"
    assert _named(js_literals("const x = `${a === \"gene-plot\" ? 1 : 0}`;")) == [(1, "gene-plot")], "a string inside ${}"
    assert _named(js_literals("const x = `a${`b${'cell-gene'}`}`;")) == [(1, "cell-gene")], "a nested template"
    assert _named(py_literals('x = f"gene-plot-{n}"\n')) == [(1, "gene-plot-")], "an f-string's text"
    assert _named(py_literals('x = "gene-plot-"\n')) == [(1, "gene-plot-")], "a prefix with nothing after"
    assert names_a_type("gene-plot-", PROBE_NAMES)


def test_a_quote_inside_a_regex_or_template_does_not_shift_the_lines():
    text = "const r = /['\"]/g;\nconst t = `a ' ${b} \"`;\nconst v = 'gene-plot';\n"
    assert _named(js_literals(text)) == [(3, "gene-plot")]


def test_a_repeated_allow_list_line_fails(tmp_path, monkeypatch):
    path = tmp_path / "allow.txt"
    path.write_text("a.py | cell-gene | one reason\na.py | cell-gene | another\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "ALLOW", path)
    with pytest.raises(AssertionError, match="twice"):
        allowed()


def test_every_provider_registered_is_a_provider_type_read():
    """A sixth provider written another way must not be missed silently: one `registerSource(` call per type read."""
    calls = 0
    for path in (ROOT / "static/js").rglob("*.js"):
        calls += len(re.findall(r"^\s*registerSource\(", path.read_text(encoding="utf-8"), re.M))
    assert calls == len(provider_types()), f"{calls} registerSource( calls and {sorted(provider_types())} read: teach PROVIDER_TYPE the new one"


def test_the_plot_types_of_the_registry_are_the_stage_plan_s():
    text = (ROOT / "static/js/utils/stage-plan.js").read_text(encoding="utf-8")
    staged = set(re.findall(r"'([a-z-]+)'", re.search(r"PLOT_TYPES = Object\.freeze\(\[([^\]]*)\]", text).group(1)))
    entries = json.loads((ROOT / "static/js/panels/panel-types.json").read_text(encoding="utf-8"))
    assert staged == {e["type"] for e in entries if e.get("plot") is True}


def test_the_scanner_sees_a_literal_in_each_language():
    assert js_literals("const a = 'x'; // 'no'\n/* 'no' */ f(\"cell-gene\", `no`)") == [(1, "x"), (2, "cell-gene")]
    assert py_literals('"""doc"""\nx = "cell-gene"\n') == [(2, "cell-gene")]


def test_no_panel_or_provider_type_literal_outside_the_allow_list():
    allow = allowed()
    used = set()
    bad = []
    for rel, line, value in hits():
        if (rel, value) in allow:
            used.add((rel, value))
        else:
            bad.append(f"{rel}:{line} names '{value}': ask the schema (`plot: true`), or add the line to the allow-list with a reason "
                       f"({ALLOW.name}: `{rel} | {value} | why`)")
    assert not bad, "\n".join(bad)
    stale = sorted(set(allow) - used)
    assert not stale, "allow-list lines that match nothing (delete them): " + ", ".join(f"{p} | {v}" for p, v in stale)
