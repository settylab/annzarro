"""Source guard: a panel may not draw without stating what it is missing.

## What this exists to prevent

On 2026-08-28 users reported that liver-met samples "show no celltype / sample
columns". For 10 of 33 datasets the reader raised, a bare ``except`` returned
``[], []``, and the API answered HTTP 200 with ``{"celltype": [], "sample": []}``.
The UI drew an empty plot and said nothing. Every layer reported success.

Repairing the reader closes that one hole. It does not stop the NEXT render
path from being silent, and the front end had a dozen places where "no data"
reached the screen as a bare ``alert-warning`` naming a symptom
("Insufficient data for plotting") with no cause, or as nothing at all.

The fix routes every draw through ``static/js/utils/panel-surface.js``, whose
entry points each take a ``Coverage`` (``static/js/utils/coverage.js``) and
render ``Coverage.unreported()`` -- a loud, visible badge -- when handed none.
That makes forgetting VISIBLE. This guard makes routing AROUND it visible too.

## What is checked, and what is not

Three structural invariants, each with an in-test positive control so the
predicate is never merely asserted:

  1. ``Plotly.newPlot`` / ``Plotly.react`` appear only inside the surface
     module. Those two create a plot from nothing; every other Plotly verb
     (``restyle``, ``relayout``, ``addTraces``, ``purge``) mutates a plot that
     already carries its notice, so they are deliberately NOT restricted.
  2. No panel module assigns a raw Bootstrap ``alert-danger`` / ``alert-warning``
     block into a container. That is the "symptom without a cause" idiom the
     incident produced; ``drawPlaceholder`` is the replacement and it cannot be
     called without a reason.
  3. No bare ``except`` handler in ``annzarro/server/routes/`` -- the server-side
     half of the same defect, which answered every reader failure with a single
     wrong sentence ("Cannot handle this file type"). Checked via AST, so a
     docstring quoting the old idiom is documentation rather than an instance.

COVERAGE BOUNDARY, one sentence: this guard is keyed on the two SOURCE
CONSTRUCTS through which pixels reach a panel (the Plotly create verbs and
container ``innerHTML`` assignment) plus one server construct (a bare handler),
so it catches a new render path written in the existing idioms and does NOT
catch one that paints by a mechanism none of those three describe -- e.g. a new
charting library, ``appendChild`` of a pre-built node, or a template rendered
server-side.
"""
import ast
import os
import re

import pytest

_THIS = os.path.abspath(__file__)
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_THIS))))
JS_ROOT = os.path.join(REPO_ROOT, "static", "js")
PANELS_ROOT = os.path.join(JS_ROOT, "panels")
SURFACE = os.path.join(JS_ROOT, "utils", "panel-surface.js")
COVERAGE_MOD = os.path.join(JS_ROOT, "utils", "coverage.js")
ROUTES_ROOT = os.path.join(REPO_ROOT, "annzarro", "server", "routes")

# `newPlot` and `react` build a plot from nothing and so must carry a Coverage.
# Mutating verbs act on a plot that already has its notice and are exempt.
PLOTLY_CREATE = re.compile(r"\bPlotly\.(newPlot|react)\s*\(")

# A create verb reached under another name is the same call. `Plotly` itself, a `_plotly()` accessor, `window.Plotly`, and any name
# the file binds to one of them (`const P = _plotly();`) are all the Plotly handle; the verb may be called, indexed with a string, or
# assigned as a value (`const draw = Plotly.react;`, `const { newPlot } = Plotly;`).
HANDLE = r"(?:Plotly|_plotly\(\)|(?:window|globalThis)\.Plotly)"
ALIAS_BINDING = re.compile(r"\b([A-Za-z_$][\w$]*)\s*=\s*" + HANDLE + r"\s*[;,)\n]")
VERB_VALUE = re.compile(r"\{[^}]*\b(?:newPlot|react)\b[^}]*\}\s*=\s*" + HANDLE)
# A call outside the surface module is allowed only under this marker on the line directly above it, with a reason. The marker count is
# a ratchet (`silent_gap_ok` in frontend_ratchets.json).
MARKER = re.compile(r"^\s*//\s*silent-gap-ok:\s*(\S.*)$")

# The "symptom without a cause" idiom: a Bootstrap alert block written straight
# into a container. `alert-info` is NOT included -- it is used for advisory
# hints appended UNDER a placeholder, which is guidance, not a gap statement.
RAW_ALERT = re.compile(r"innerHTML\s*=(?![=]).{0,400}?alert-(?:danger|warning)", re.S)


# --------------------------------------------------------------------------
# predicates (pure, so they can be exercised on known input below)
# --------------------------------------------------------------------------

def _find(pattern, text):
    """Line numbers in `text` matching `pattern`. 1-indexed."""
    return sorted({text.count("\n", 0, m.start()) + 1 for m in pattern.finditer(text)})


def _bare_handler_lines(source):
    """Line numbers of bare `except:` HANDLERS, via AST -- not text matching."""
    tree = ast.parse(source)
    return sorted(
        h.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Try)
        for h in node.handlers
        if h.type is None
    )


def _create_lines(text):
    """Line numbers where Plotly.newPlot/react is called, indexed or taken, through `Plotly` or any alias of it."""
    handles = {HANDLE}
    for m in ALIAS_BINDING.finditer(text):
        handles.add(re.escape(m.group(1)))
    handle = "(?:" + "|".join(sorted(handles)) + ")"
    verb = r"(?:\.\s*(?:newPlot|react)|\[\s*['\"](?:newPlot|react)['\"]\s*\])"
    # called, or handed on as a value (`const draw = Plotly.react;`); prose in a comment that names the verb is neither
    lines = set(_find(re.compile(r"(?<![\w$.])" + handle + r"\s*" + verb + r"\s*\("), text))
    lines.update(_find(re.compile(r"=\s*" + handle + r"\s*" + verb + r"\s*[;,\n]"), text))
    lines.update(_find(VERB_VALUE, text))
    return sorted(lines)


def _unmarked_creates(text):
    """(line, why) for each create call that does not stand directly under a `// silent-gap-ok: <reason>` line."""
    rows = text.splitlines()
    out = []
    for n in _create_lines(text):
        above = rows[n - 2] if n >= 2 else ""
        if not MARKER.match(above):
            out.append((n, "no marker (or an empty reason) on the line above"))
    return out


def _js_files(root):
    for dirpath, _dirs, files in os.walk(root):
        for f in sorted(files):
            if f.endswith(".js"):
                yield os.path.join(dirpath, f)


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _rel(path):
    return os.path.relpath(path, REPO_ROOT)


# --------------------------------------------------------------------------
# 0. the mechanism itself must be present and must fail loud
# --------------------------------------------------------------------------

def test_the_chokepoint_exists_and_defaults_loudly():
    """A guard whose subject is absent proves nothing; assert the subject first.

    This is not ceremony. The rest of this file checks that nobody ROUTES
    AROUND `panel-surface.js`; if that module were deleted or its loud default
    quietly removed, every other test here would still pass while the UI went
    back to drawing silently.
    """
    assert os.path.isfile(COVERAGE_MOD), f"missing {_rel(COVERAGE_MOD)}"
    assert os.path.isfile(SURFACE), f"missing {_rel(SURFACE)}"

    surface = _read(SURFACE)
    assert "Coverage.unreported(" in surface, (
        f"{_rel(SURFACE)} no longer falls back to Coverage.unreported(). "
        "A missing coverage must render a visible badge, not nothing -- that "
        "loud default is the entire mechanism."
    )
    cov = _read(COVERAGE_MOD)
    for reason in ("EMPTY", "FAILED", "FILTERED", "UNAVAILABLE", "CAPPED", "UNREPORTED"):
        assert f"{reason}:" in cov, f"GAP.{reason} missing from {_rel(COVERAGE_MOD)}"


# --------------------------------------------------------------------------
# 1. Plotly create verbs are confined to the surface module
# --------------------------------------------------------------------------

def test_plotly_create_predicate_flags_a_bypass():
    """Positive control: the predicate must actually fire on the bad shape."""
    bad = "function draw(el, t, l) {\n  Plotly.newPlot(el, t, l, {});\n}\n"
    assert _find(PLOTLY_CREATE, bad) == [2]
    assert _find(PLOTLY_CREATE, "  Plotly.react(el, t, l);\n") == [1]


def test_plotly_create_predicate_ignores_mutating_verbs():
    """Negative control: the exemptions are exemptions, not oversights."""
    ok = ("Plotly.restyle(el, u, [0]);\nPlotly.relayout(el, u);\n"
          "Plotly.addTraces(el, t);\nPlotly.deleteTraces(el, 0);\nPlotly.purge(el);\n")
    assert _find(PLOTLY_CREATE, ok) == []
    assert _create_lines(ok) == []


MARK = "// silent-gap-ok: export copy; the figure already carries the coverage notice\n"


def test_marker_legitimises_only_the_call_under_it():
    assert _unmarked_creates(MARK + "await Plotly.react(gd, d, l);\n") == []
    assert [n for n, _ in _unmarked_creates("await Plotly.react(gd, d, l);\n")] == [1]
    assert [n for n, _ in _unmarked_creates("// silent-gap-ok:\nawait Plotly.react(gd, d, l);\n")] == [2], "an empty reason is no reason"
    assert [n for n, _ in _unmarked_creates("// silent-gap-ok:   \nawait Plotly.react(gd, d, l);\n")] == [2]
    assert [n for n, _ in _unmarked_creates(MARK + "\nawait Plotly.react(gd, d, l);\n")] == [3], "the marker is on the line directly above"
    assert [n for n, _ in _unmarked_creates(MARK + "await Plotly.react(a);\nawait Plotly.react(b);\n")] == [3], "a marker covers one call"


def test_an_alias_of_plotly_is_the_same_call():
    for text in ("const P = _plotly();\nawait P.newPlot(el, d, l);\n",
                 "const P = window.Plotly;\nP.react(el, d, l);\n",
                 "let P;\nP = Plotly;\nP['newPlot'](el, d, l);\n",
                 "_plotly().newPlot(el, d, l);\n",
                 "window.Plotly.react(el, d, l);\n",
                 "const { newPlot } = Plotly;\nnewPlot(el, d, l);\n",
                 "const draw = Plotly.react;\n"):
        assert _unmarked_creates(text), text
    assert _unmarked_creates("const P = _plotly();\nP.Snapshot.svgToImg({});\nP.relayout(el, u);\n") == []
    assert _unmarked_creates("const Q = 3;\nQ.react(1);\nthis.react(2);\nobj.Plotly.react(3);\n") == []


def test_no_plotly_create_outside_the_surface_module():
    offenders = []
    for path in _js_files(JS_ROOT):
        if os.path.abspath(path) == os.path.abspath(SURFACE):
            continue
        offenders += [f"{_rel(path)}:{n}" for n, _ in _unmarked_creates(_read(path))]
    assert not offenders, (
        "Plotly.newPlot/react (called under any name) creates a plot from nothing and so must state the panel's Coverage. "
        "Draw through drawPlot() from static/js/utils/panel-surface.js. A copy that is not a panel (an export copy whose figure "
        "already carries the coverage notice) may instead have the line directly above it read "
        "`// silent-gap-ok: <reason>`, with a reason, and raise `silent_gap_ok` in "
        "annzarro/tests/static/frontend_ratchets.json (a reviewed decision):\n  " + "\n  ".join(offenders)
    )


# --------------------------------------------------------------------------
# 2. no raw alert block written into a panel container
# --------------------------------------------------------------------------

def test_raw_alert_predicate_flags_the_old_idiom():
    """Positive control, using the exact text this guard was written against."""
    bad = (
        "plotContainer.innerHTML =\n"
        "  '<div class=\"alert alert-warning\">Insufficient data for plotting</div>';\n"
    )
    assert _find(RAW_ALERT, bad) == [1], "the predicate missed the incident's own idiom"
    bad2 = '_tableContainer.innerHTML = `<div class="alert alert-danger">Error: ${e}</div>`;\n'
    assert _find(RAW_ALERT, bad2) == [1]


def test_raw_alert_predicate_ignores_advisory_hints_and_comparisons():
    """Negative control: advisory `alert-info` and equality tests are not gaps."""
    ok = (
        'extra.innerHTML = `${errorDetails}${suggestedActions}`;\n'
        "suggestedActions = '<div class=\"alert alert-info mt-3\">Try this</div>';\n"
        'if (el.innerHTML === wanted) { return; }\n'
    )
    assert _find(RAW_ALERT, ok) == []


def test_no_raw_alert_blocks_in_panel_modules():
    offenders = []
    for path in _js_files(PANELS_ROOT):
        for lineno in _find(RAW_ALERT, _read(path)):
            offenders.append(f"{_rel(path)}:{lineno}")
    assert not offenders, (
        "A raw alert block states a SYMPTOM with no cause -- exactly what left "
        "users unable to tell an empty column from a broken one. Use "
        "drawPlaceholder(container, coverage) from "
        "static/js/utils/panel-surface.js, which requires a reason:\n  "
        + "\n  ".join(offenders)
    )


# --------------------------------------------------------------------------
# 3. no bare except handler in the API routes
# --------------------------------------------------------------------------

def test_bare_handler_predicate_flags_and_exempts_correctly():
    """Positive AND negative control for the AST predicate in one place.

    The negative half matters as much as the positive: a text-matching version
    of this check flagged its own docstring, which is how a guard ends up being
    weakened to make itself pass.
    """
    bad = "def f():\n    try:\n        g()\n    except:\n        return None\n"
    assert _bare_handler_lines(bad) == [4]

    ok = (
        'def f():\n'
        '    """Replaces a bare handler written as except: with a typed one."""\n'
        '    try:\n'
        '        g()\n'
        '    except (ValueError, TypeError):\n'
        '        return None\n'
        '    except Exception as exc:\n'
        '        raise RuntimeError(str(exc))\n'
    )
    assert _bare_handler_lines(ok) == []


def test_no_bare_except_in_api_routes():
    offenders = []
    for f in sorted(os.listdir(ROUTES_ROOT)):
        if not f.endswith(".py"):
            continue
        path = os.path.join(ROUTES_ROOT, f)
        for lineno in _bare_handler_lines(_read(path)):
            offenders.append(f"{_rel(path)}:{lineno}")
    assert not offenders, (
        "A bare except in a route destroys the reason the front end needs to "
        "tell 'empty' from 'broken' -- every one of these used to answer "
        "'Cannot handle this file type' regardless of what actually happened. "
        "Catch the type you mean and return a `reason` code:\n  "
        + "\n  ".join(offenders)
    )


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
