"""Ratchet guards for the front end (0.8.4, M0): freeze today's counts of the idioms the review found.

Each check counts regex matches per file over ``static/js/**/*.js`` (``vendor/`` excluded, comments included) and
compares them with ``frontend_ratchets.json``. A file not listed has ceiling 0. A number may fall, never rise: a
commit that removes occurrences lowers the ceiling in the same commit (``python test_frontend_ratchets.py --write``
regenerates the JSON from the tree; run it only to lower numbers). A ceiling higher than the live count is
harmless, only a count above its ceiling fails.

The structural checks (names, import cycles, upward imports, file length, closure state) are described beside their
functions. Every check has a positive control: a planted string that the predicate must flag.

``utils/load-scope.js`` is the one home of the abort vocabulary and is not counted by the abort checks.
"""
import json
import pathlib
import re
import sys

import pytest

JS_ROOT = pathlib.Path(__file__).resolve().parents[3] / "static" / "js"
CEILINGS = pathlib.Path(__file__).with_name("frontend_ratchets.json")

#: files that are the vocabulary itself; the abort checks do not count them
ABORT_HOME = "utils/load-scope.js"

#: per-file count checks: id -> (pattern, files not counted)
COUNT_CHECKS = {
    "raw_fetch": (re.compile(r"(?<![.\w$])fetch\("), set()),
    "abort_controller": (re.compile(r"\bnew AbortController\b"), {ABORT_HOME}),
    "dom_exception": (re.compile(r"\bnew DOMException\("), {ABORT_HOME}),
    "abort_name_test": (re.compile(r"""[!=]==?\s*['"]AbortError['"]"""), {ABORT_HOME}),
    "window_assign": (re.compile(r"\b(?:window|globalThis)\.[A-Za-z_$][\w$]*\s*=(?!=)"), set()),
    "manager_globals": (re.compile(r"\bwindow\.(?:PanelManager|sessionManager)\b"), set()),
    "plotly_mutation": (re.compile(
        r"\bPlotly\.(?:restyle|relayout|update|addTraces|deleteTraces|extendTraces|redraw)\("), set()),
    "supersede_counter": (re.compile(
        r"(?:\+\+\s*(?:this\.)?[\w.$]*(?:Seq|Token|Epoch|Serial|Generation)\b"
        r"|\b[\w.$]*(?:Seq|Token|Epoch|Serial|Generation)\s*(?:\+\+|\+=\s*1\b))"), set()),
    "is_connected": (re.compile(r"\.isConnected\b"), set()),
    # the view history writes the browser's history in one place (app/view-history.js `_writeEntry`)
    "history_write": (re.compile(r"\bhistory\.(?:pushState|replaceState)\("), set()),
    "event_literal": (re.compile(r"""new CustomEvent\(\s*['"]"""), set()),
    "body_swallow_chain": (re.compile(r"\.(?:json|text|arrayBuffer|blob)\(\)\s*\.catch\("), {ABORT_HOME}),
    # a Plotly.newPlot/react outside utils/panel-surface.js is allowed only under this marker (test_no_silent_gap.py)
    "silent_gap_ok": (re.compile(r"//\s*silent-gap-ok:"), set()),
}

#: one-line `try { ... .json() ... } catch`, the line holding neither a throw nor an isAbort test
BODY_TRY = re.compile(r"try\s*\{[^\n]*\.(?:json|text|arrayBuffer|blob)\(\)[^\n]*\}\s*catch\b")
EXPANDO = re.compile(r"\.(__[A-Za-z]\w*)")
EXPANDO_SKIP = {"__proto__", "__esModule"}
EVENT_NAME = re.compile(r"""new CustomEvent\(\s*['"]([^'"]+)""")
LET4 = re.compile(r"(?m)^    let \w")
CLOSURE_FILES = ("data-manager.js", "panel-manager.js", "session-manager.js")
VIEW_HISTORY = "app/view-history.js"
LINE_FLOOR = 600
IMPORT_FROM = re.compile(r"""(?:\bimport|\bexport)\s[^;'"]*?\bfrom\s*['"]([^'"]+)['"]""")
IMPORT_BARE = re.compile(r"""(?m)^\s*import\s*['"]([^'"]+)['"]""")
#: root modules a utility or an ui module may import
ROOT_OK = {"config.js", "policy.js"}


# ---------------------------------------------------------------------------
# predicates (pure, so the positive controls can drive them)
# ---------------------------------------------------------------------------

def count_matches(pattern, text):
    return len(pattern.findall(text))


def body_try_count(text):
    return sum(1 for line in text.splitlines()
               if BODY_TRY.search(line) and "throw" not in line and "isAbort" not in line)


def expando_names(text):
    return {m for m in EXPANDO.findall(text) if m not in EXPANDO_SKIP}


def event_names(text):
    return set(EVENT_NAME.findall(text))


def let_counts(text):
    """The closure-level `let` count of a file."""
    return len(LET4.findall(text))


def imports_of(rel, text):
    """Static import targets of one file as paths relative to the js root (dynamic import() is ignored)."""
    out = []
    for spec in IMPORT_FROM.findall(text) + IMPORT_BARE.findall(text):
        if not spec.startswith("."):
            continue
        target = (pathlib.PurePosixPath(rel).parent / spec)
        parts = []
        for part in target.parts:
            if part == "..":
                if parts:
                    parts.pop()
            elif part != ".":
                parts.append(part)
        out.append("/".join(parts))
    return out


def sccs(graph):
    """Strongly connected components of size above 1 (Tarjan), each a sorted list."""
    index, low, on, stack, out, counter = {}, {}, set(), [], [], [0]

    def visit(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in graph.get(v, ()):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(sorted(comp))

    for v in sorted(graph):
        if v not in index:
            visit(v)
    return sorted(out)


def is_upward(src, dst):
    """A utility or ui module importing a panel, or a root module other than config.js and policy.js."""
    if not (src.startswith("utils/") or src.startswith("ui/")):
        return False
    if dst.startswith("panels/"):
        return True
    return "/" not in dst and dst not in ROOT_OK


# ---------------------------------------------------------------------------
# the tree
# ---------------------------------------------------------------------------

def tree(root=JS_ROOT):
    files = {}
    for path in sorted(root.glob("**/*.js")):
        rel = path.relative_to(root).as_posix()
        if rel.startswith("vendor/"):
            continue
        files[rel] = path.read_text(encoding="utf-8")
    return files


def compute(files):
    """Everything the JSON holds, from a {rel: text} mapping."""
    out = {}
    for check, (pattern, skip) in COUNT_CHECKS.items():
        out[check] = {rel: n for rel, text in files.items()
                      if rel not in skip and (n := count_matches(pattern, text))}
    out["body_swallow_try"] = {rel: n for rel, text in files.items() if (n := body_try_count(text))}
    out["expando_names"] = sorted(set().union(*(expando_names(t) for t in files.values())))
    out["event_names"] = sorted(set().union(*(event_names(t) for t in files.values())))
    graph = {rel: sorted({d for d in imports_of(rel, text) if d in files}) for rel, text in files.items()}
    out["import_cycles"] = sccs(graph)
    out["upward_imports"] = sorted(f"{s} -> {d}" for s, ds in graph.items() for d in ds if is_upward(s, d))
    lines = {rel: len(text.splitlines()) for rel, text in files.items()}
    out["file_lines"] = {rel: n for rel, n in lines.items() if n > LINE_FLOOR}
    closure = {}
    for rel in CLOSURE_FILES:
        text = files.get(rel)
        if text is not None:
            closure[rel] = len(LET4.findall(text))
    closure["main.js"] = let_counts(files.get("main.js", ""))
    out["closure_lets"] = closure
    return out


def over_ceiling(found, ceiling, default=0):
    return [f"{rel}: {n}, ceiling {ceiling.get(rel, default)}"
            for rel, n in sorted(found.items()) if n > ceiling.get(rel, default)]


def new_cycles(found, allowed):
    return [c for c in found if not any(set(c) <= set(a) for a in allowed)]


def write():
    CEILINGS.write_text(json.dumps(compute(tree()), indent=1, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# the checks
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def live():
    return compute(tree())


@pytest.fixture(scope="module")
def ceilings():
    return json.loads(CEILINGS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("check", sorted(COUNT_CHECKS) + ["body_swallow_try"])
def test_count_does_not_rise(check, live, ceilings):
    bad = over_ceiling(live[check], ceilings[check])
    assert not bad, f"{check} may not rise (lower the number when you remove one):\n" + "\n".join(bad)


def test_expando_names_are_known(live, ceilings):
    new = sorted(set(live["expando_names"]) - set(ceilings["expando_names"]))
    assert not new, f"new expando property names (declare state properly, or list the name): {new}"


def test_event_names_are_known_and_new_ones_are_namespaced(live, ceilings):
    new = sorted(set(live["event_names"]) - set(ceilings["event_names"]))
    assert not new, f"new CustomEvent names must start with 'annzarro:' and be listed: {new}"
    assert not [n for n in new if not n.startswith("annzarro:")]


def test_no_new_import_cycle(live, ceilings):
    bad = new_cycles(live["import_cycles"], ceilings["import_cycles"])
    assert not bad, f"new import cycle: {bad}"


def test_no_new_upward_import(live, ceilings):
    new = sorted(set(live["upward_imports"]) - set(ceilings["upward_imports"]))
    assert not new, f"utils/ and ui/ may not import panels or root modules: {new}"


def test_files_do_not_grow_past_their_length(live, ceilings):
    bad = over_ceiling(live["file_lines"], ceilings["file_lines"], default=LINE_FLOOR)
    assert not bad, "file length ceiling (600 lines, or the length on the base):\n" + "\n".join(bad)


def test_manager_closure_state_does_not_grow(live, ceilings):
    bad = over_ceiling(live["closure_lets"], ceilings["closure_lets"])
    assert not bad, ("closure-level `let` in the managers and main.js may not rise:\n"
                     + "\n".join(bad))


def test_view_history_left_main_js():
    """The history state and its writes live in app/view-history.js: main.js listens to no popstate and writes no entry itself
    (its one bare-address write is counted by `history_write`)."""
    files = tree()
    text = files.get("main.js", "")
    assert VIEW_HISTORY in files
    assert "// >>> view-history" not in text and "'popstate'" not in text and "pushState(" not in text


# ---------------------------------------------------------------------------
# positive controls: each predicate must flag a planted string
# ---------------------------------------------------------------------------

CONTROLS = {
    "raw_fetch": "const r = await fetch('/x');",
    "abort_controller": "const c = new AbortController();",
    "dom_exception": "throw new DOMException('x', 'AbortError');",
    "abort_name_test": "if (e.name === 'AbortError') return;",
    "window_assign": "window.thing = 1;",
    "manager_globals": "window.PanelManager.open();",
    "plotly_mutation": "Plotly.restyle(div, {}, [0]);",
    "supersede_counter": "const mySeq = ++this._loadSeq;",
    "is_connected": "if (!el.isConnected) return;",
    "history_write": "history.pushState({}, '', url);",
    "event_literal": "new CustomEvent('x', {});",
    "body_swallow_chain": "const b = await r.json().catch(() => ({}));",
    "silent_gap_ok": "// silent-gap-ok: export copy",
}


@pytest.mark.parametrize("check", sorted(CONTROLS))
def test_control_flags_planted_string(check):
    assert count_matches(COUNT_CHECKS[check][0], CONTROLS[check]) == 1


def test_control_negatives():
    assert not COUNT_CHECKS["raw_fetch"][0].search("await DataManager.fetch(x); this.fetch(y); prefetch(z)")
    assert not COUNT_CHECKS["window_assign"][0].search("if (window.x == 1) {}")
    assert not COUNT_CHECKS["supersede_counter"][0].search("const seq = 1;")


def test_control_body_try():
    planted = "try { body = await r.json(); } catch { body = null; }"
    assert body_try_count(planted) == 1
    assert body_try_count("try { body = await r.json(); } catch (e) { throw e; }") == 0
    assert body_try_count("try { body = await r.json(); } catch (e) { if (isAbort(e)) throw e; }") == 0


def test_control_names():
    assert expando_names("el.__azThing = 1; el.__proto__; m.__esModule") == {"__azThing"}
    assert event_names("new CustomEvent('x:y', {}); new CustomEvent(\"z\")") == {"x:y", "z"}


def test_control_cycles_and_upward():
    assert sccs({"a": ["b"], "b": ["a"], "c": ["a"]}) == [["a", "b"]]
    assert sccs({"a": ["b"], "b": []}) == []
    assert new_cycles([["a", "b", "c"]], [["a", "b"]]) == [["a", "b", "c"]]
    assert new_cycles([["a", "b"]], [["a", "b", "c"]]) == []
    assert imports_of("utils/x.js", "import { a } from '../panels/p.js';\nimport './y.js';\nexport * from './z.js';") \
        == ["panels/p.js", "utils/z.js", "utils/y.js"]
    assert imports_of("utils/x.js", "import {\n a,\n b\n} from '../main.js';") == ["main.js"]
    assert is_upward("utils/x.js", "panels/p.js") and is_upward("ui/x.js", "main.js")
    assert not is_upward("utils/x.js", "config.js") and not is_upward("panels/x.js", "main.js")


def test_control_closure_lets_and_ceiling():
    text = "    let a;\n    let b;\n    let d;\n        let nope;\n"
    assert let_counts(text) == 3
    assert over_ceiling({"a.js": 3, "b.js": 1}, {"a.js": 3}) == ["b.js: 1, ceiling 0"]


if __name__ == "__main__":
    if "--write" in sys.argv:
        write()
        print(f"wrote {CEILINGS}")
    else:
        print(__doc__)
