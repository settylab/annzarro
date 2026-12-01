"""Guard: a browser test's wait does not read a plot's figure raw.

A plot is purged and drawn again when its table, grouping or kind changes; between the purge and the next draw `plot.data` and
`plot.layout` are undefined. A wait predicate that reads ``el.data.filter(...)`` or ``el.layout.xaxis`` raw then raises
"Cannot read properties of undefined" when it polls in that window, which a busy run hits.

Two safe ways: ``until(...)`` (browser/test_memory_guard.py) retries a predicate that raises that error, so it is safe by
construction; and ``browser/figure_reads.py`` (``DATA_OF``, ``BARS_OF``, ``TICKS_OF``, ...) reads the figure and answers null while
there is none, which also keeps the predicate's meaning exact. A Playwright ``wait_for_function`` is neither: it rejects on the
first raise. So this guard fails a ``wait_for_function`` string that reads ``.data.`` or ``.layout.`` raw (convert it to
``until``). Reads after a settled draw, outside a wait, are fine. Files that did this when the guard was added are listed in
``figure_reads_legacy.json`` with their count as a ceiling; it may fall, never rise, and a file not listed has a ceiling of 0.
"""
import ast
import json
import pathlib
import re

TESTS = pathlib.Path(__file__).resolve().parents[1]
LEGACY = json.loads(pathlib.Path(__file__).with_name("figure_reads_legacy.json").read_text())["ceilings"]
WAITS = ("wait_for_function",)
READ = re.compile(r"((?:[A-Za-z_$][\w$]*|\))(?:\.[A-Za-z_$][\w$]*|\([^()]*\))*?)\.(data|layout)(?=\.|\[)")


def _guarded(text, read):
    expr, field = re.escape(read.group(1)), read.group(2)
    around = text[:read.end() + 40]
    return bool(re.search(expr + r"\." + field + r"\s*(&&|\?|\|\|)|!\s*" + expr + r"\." + field + r"|\(\s*" + expr + r"\." + field + r"\s*\|\|", around))


def raw_reads(source):
    """The line of every `wait_for_function` in `source` whose predicate reads `.data.` or `.layout.` of something with no guard of its own."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
        if name not in WAITS:
            continue
        # the string parts of the call: a name (BARS_OF) joined in by `+` is not one, which is the point
        text = " ".join(c.value for a in node.args for c in ast.walk(a) if isinstance(c, ast.Constant) and isinstance(c.value, str))
        if any(not _guarded(text, m) for m in READ.finditer(text)):
            lines.append(node.lineno)
    return lines


def violations(root, legacy):
    found = []
    for path in sorted((root / "browser").glob("**/*.py")):
        rel = path.relative_to(root).as_posix()
        n = len(raw_reads(path.read_text()))
        if n > legacy.get(rel, 0):
            found.append(f"{rel}: {n} waits read a figure raw, ceiling {legacy.get(rel, 0)}")
    return found


def test_no_new_raw_figure_reads_in_waits():
    found = violations(TESTS, LEGACY)
    assert not found, ("Read the figure through browser/figure_reads.py (DATA_OF, BARS_OF, TICKS_OF...) or guard the read, so a wait "
                       "retries while the plot is between a purge and its next draw:\n" + "\n".join(found))


def test_every_legacy_file_still_exists_and_still_needs_its_ceiling():
    gone = [rel for rel in LEGACY if not (TESTS / rel).is_file()]
    assert not gone, "figure_reads_legacy.json lists files that are gone; remove the entries: " + ", ".join(gone)
    loose = [f"{rel}: {len(raw_reads((TESTS / rel).read_text()))} < ceiling {c}" for rel, c in LEGACY.items()
             if len(raw_reads((TESTS / rel).read_text())) < c]
    assert not loose, "Lower these ceilings in figure_reads_legacy.json (they only fall):\n" + "\n".join(loose)


def test_planted_reads_are_found_and_guarded_or_helper_reads_are_not():
    flagged = [
        "page.wait_for_function(\"(s) => document.querySelector(s).data.some(d => d.name === 'a')\", arg=s)",
        "page.wait_for_function(\"(s) => { const gd = document.querySelector(s); return gd.layout.xaxis.ticktext.length > 1; }\")",
        "page.wait_for_function(\"(s) => { const gd = document.querySelector(s); return !!gd && gd.data.some(d => d.x); }\", arg=s)",
    ]
    for src in flagged:
        assert raw_reads(src), src
    clean = [
        "page.wait_for_function(\"(s) => { const gd = document.querySelector(s); return !!gd && gd.data && gd.data.some(d => d.x); }\", arg=s)",
        "until(page, \"(s) => document.querySelector(s).data.some(d => d.x)\", s)",        # until retries a raise: safe by construction
        "page.evaluate(\"(s) => document.querySelector(s).data.some(d => d.x)\", s)",
        "until(page, \"() => document.querySelectorAll('.cgg-row').length === 3\")",
    ]
    for src in clean:
        assert not raw_reads(src), src


def test_until_retries_a_predicate_that_reads_a_missing_figure_and_reports_it_on_timeout():
    """`until` is what makes a raw read in its predicate safe: it takes "Cannot read properties of undefined" for "not yet"."""
    from annzarro.tests.browser.test_memory_guard import until

    class Page:
        def __init__(self, answers):
            self.answers = list(answers)

        def evaluate(self, js, arg=None):
            a = self.answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a

    gone = Exception("Page.evaluate: TypeError: Cannot read properties of undefined (reading 'filter')")
    assert until(Page([gone, gone, True]), "js") is True
    for other in (Exception("Page.evaluate: SyntaxError: Unexpected token"),):
        try:
            until(Page([other]), "js")
        except Exception as error:                       # a real error is not swallowed
            assert error is other
        else:
            raise AssertionError("a real error must be raised")
    try:
        until(Page([gone] * 1000), "js", timeout=0.3)
    except AssertionError as error:
        assert "it last raised" in str(error) and "reading 'filter'" in str(error)
    else:
        raise AssertionError("a wait that never gets a figure times out")
