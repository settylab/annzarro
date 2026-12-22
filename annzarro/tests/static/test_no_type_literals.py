"""Check 11 of the one-source design (`no-type-literals`): the agent layer does not name a panel type or a provider's source type.

A panel type (``cell-gene``) or a provider source type (``gene-score``) written as a string literal in ``annzarro/agent/``,
``annzarro/server/agent/`` or ``static/js/agents/`` is a second list that drifts from the registry: ``render`` once named
``cell-gene-plot`` while the type is ``cell-gene``, so a Cell-Gene tile was not counted as a plot. Ask the schema instead
(``panel-types.json``, ``plot: true``; the source registry for a provider type), or put the line in ``type_literals_allowlist.txt`` with the reason it must name the type.

Allow-list lines: ``path | literal | reason`` (``#`` starts a comment). One line allows that literal anywhere in that file.
"""
import ast
import json
import os
import re
import shutil
import subprocess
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


def require_js():
    """The JS half needs node and espree (``npm ci``). Missing: skip with the reason, like test_eslint.py; fail where ANNZARRO_REQUIRE_LINT=1."""
    node = shutil.which("node") or os.environ.get("PLAYWRIGHT_NODEJS_PATH")
    missing = ("node is not on PATH; install Node.js 22+ and run `npm ci`." if not node
               else None if (ROOT / "node_modules/espree/package.json").is_file()
               else f"espree is not installed in {ROOT / 'node_modules'}. Run `npm ci` in {ROOT}.")
    if missing:
        if os.environ.get("ANNZARRO_REQUIRE_LINT") == "1":
            pytest.fail(missing)
        pytest.skip(missing)
    return node


def js_literals_of(files):
    """``{name: [(line, value)]}``: each string literal and each template literal's static text, tokenised by espree (js_string_literals.mjs)."""
    node = require_js()
    done = subprocess.run([node, str(Path(__file__).with_name("js_string_literals.mjs"))], input=json.dumps(files), capture_output=True,
                          text=True, encoding="utf-8", timeout=300, cwd=str(ROOT))
    assert done.returncode == 0, done.stderr[-2000:]
    return {name: [(line, value) for line, value in found] for name, found in json.loads(done.stdout).items()}


def js_literals(text):
    """``(line, value)`` of each string literal of one JS text."""
    return js_literals_of({"x": text})["x"]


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
        key = (parts[0], parts[1])
        assert key not in out, f"{ALLOW.name}:{number}: `{parts[0]} | {parts[1]}` is written twice (first at line {out[key]}): one line per literal and file"
        out[key] = number
    return out


def names_a_type(value, names):
    """A type itself, a type with a word added (``cell-gene-plot``: the misspelling that hid the Cell-Gene defect), or a type and a dash (``cell-gene-``: a tile id built from it)."""
    return value in names or any(value.startswith(t + "-") and re.fullmatch(r"([a-z]+(-[a-z]+)*)?", value[len(t) + 1:]) for t in names)


def hits(pattern_wanted):
    """``(path, line, value)`` of every named literal in the scanned folders of one language (``*.py`` or ``*.js``)."""
    names = panel_types() | provider_types()
    found = []
    for folder, pattern in SCANNED:
        if pattern != pattern_wanted:
            continue
        paths = sorted((ROOT / folder).rglob(pattern))
        texts = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8") for p in paths}
        literals = js_literals_of(texts) if pattern == "*.js" else {rel: py_literals(text) for rel, text in texts.items()}
        for rel, found_here in literals.items():
            found.extend((rel, line, value) for line, value in found_here if names_a_type(value, names))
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
    """No second list: the stage plan filters panel-types.json on ``plot: true`` (the Node test holds the four types it yields)."""
    text = (ROOT / "static/js/utils/stage-plan.js").read_text(encoding="utf-8")
    assert "panel-types.json" in text and re.search(r"PLOT_TYPES = Object\.freeze\(panelTypes\.filter\(\(t\) => t\.plot === true\)", text)
    assert not re.search(r"PLOT_TYPES = Object\.freeze\(\[", text)


def test_the_scanner_sees_a_literal_in_each_language():
    assert js_literals("const a = 'x'; // 'no'\n/* 'no' */ f(\"cell-gene\", `no`)") == [(1, "x"), (2, "cell-gene"), (2, "no")]
    assert py_literals('"""doc"""\nx = "cell-gene"\n') == [(2, "cell-gene")]


def _check(pattern, suffix):
    allow = {key: n for key, n in allowed().items() if key[0].endswith(suffix)}
    used = set()
    bad = []
    for rel, line, value in hits(pattern):
        if (rel, value) in allow:
            used.add((rel, value))
        else:
            bad.append(f"{rel}:{line} names '{value}': ask the registry (panel-types.json, the source registry), or add the line to the allow-list with a reason "
                       f"({ALLOW.name}: `{rel} | {value} | why`)")
    assert not bad, "\n".join(bad)
    stale = sorted(set(allow) - used)
    assert not stale, "allow-list lines that match nothing (delete them): " + ", ".join(f"{p} | {v}" for p, v in stale)


def test_no_panel_or_provider_type_literal_in_the_python_outside_the_allow_list():
    _check("*.py", ".py")


def test_no_panel_or_provider_type_literal_in_the_js_outside_the_allow_list():
    """Needs node and espree: skipped without them (failed under ANNZARRO_REQUIRE_LINT=1)."""
    _check("*.js", ".js")
