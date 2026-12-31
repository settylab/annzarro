#!/usr/bin/env python3
"""Targeted CI runs (targeted.yml): read ``.github/targeted-tests.txt``, whose format is described at its top and in design/agents/CI.md.

``targeted_tests.py matrix``      the job matrix, one cell per section (``matrix=...`` into $GITHUB_OUTPUT)
``targeted_tests.py run <index>`` pytest on the test ids of that section, ``repeat=N`` times if it has the flag (any failure fails)

An empty or malformed file is an error: a run that tests nothing must not read green.
"""
import ast
import json
import os
import re
import subprocess
import sys
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILE = os.path.join(ROOT, ".github", "targeted-tests.txt")

#: a label GitHub does not know would leave the job queued for a day, so only these
RUNNERS = ("ubuntu-24.04", "ubuntu-latest", "macos-latest", "macos-15", "macos-14", "macos-15-intel", "windows-latest",
           "windows-2025", "windows-2022")
#: flag -> the runner prefix it needs (None: any)
FLAGS = {"browser": None, "lint": None, "may-skip": None, "lo0-alias": "macos", "second-user": "ubuntu", "zarr2": None}
HEADER = re.compile(r"^\[([^\[\]]+)\]$")
#: a whole id line: a path, then ``::name`` parts, then one ``[params]`` of a strict set (no space, quote, bracket or shell
#: character). A case whose params hold something else is run by naming its function
TEST_ID = re.compile(r"annzarro(/[A-Za-z0-9_.-]+)*/?((::[A-Za-z_]\w*)+(\[[A-Za-z0-9_.,:=+/@%-]+\])?)?", re.ASCII)
#: caps that keep a targeted run small (chosen)
MAX_IDS, MAX_RUNNERS, MAX_SECTIONS = 50, 3, 6
#: ``repeat=N`` runs a section's pytest N times, for flake rates; capped (chosen) so it stays within the job's 60 minutes
REPEAT = re.compile(r"repeat=([1-9][0-9]?)")
MAX_REPEAT = 40


class Malformed(ValueError):
    pass


def parse(text, root=ROOT):
    """``[{"os", "flags", "ids"}]``. A line is blank, a ``#`` comment, a section header ``[runner flag ...]`` or one test id."""
    sections = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        def bad(why):
            raise Malformed(f"line {number}: {why}: {line!r}")

        header = HEADER.match(line)
        if header:
            words = header.group(1).split()
            if not words:
                bad("a section header names a runner")
            runner, flags = words[0], words[1:]
            if runner not in RUNNERS:
                bad(f"unknown runner (known: {', '.join(RUNNERS)})")
            repeat = 1
            for flag in flags:
                times = REPEAT.fullmatch(flag)
                if times:
                    if repeat != 1 or not 2 <= int(times.group(1)) <= MAX_REPEAT:
                        bad(f"repeat=N takes N from 2 to {MAX_REPEAT}, once")
                    repeat = int(times.group(1))
                    continue
                if flag not in FLAGS:
                    bad(f"unknown flag {flag!r} (known: {', '.join(FLAGS)})")
                if FLAGS[flag] and not runner.startswith(FLAGS[flag]):
                    bad(f"flag {flag!r} needs a {FLAGS[flag]} runner")
            sections.append({"os": runner, "flags": flags, "repeat": repeat, "ids": [], "line": number})
            continue
        if not sections:
            bad("a test id before the first section header")
        path = line.split("::", 1)[0]
        if not path.startswith("annzarro/") or ".." in path.split("/"):
            bad("a test id starts with annzarro/ (pytest options are not taken)")
        if not TEST_ID.fullmatch(line):
            bad("not a test id (one a line; path::name[params], params of A-Za-z0-9_.,:=+/@%- only)")
        if not os.path.exists(os.path.join(root, path)):
            bad("no such file in this commit")
        sections[-1]["ids"].append(line)
    if not sections:
        raise Malformed("no section: the file lists nothing to run")
    for section in sections:
        if not section["ids"]:
            raise Malformed(f"line {section['line']}: a section without test ids")
    for found, most, what in ((sum(len(s["ids"]) for s in sections), MAX_IDS, "test ids"),
                              (len({s["os"] for s in sections}), MAX_RUNNERS, "runners"), (len(sections), MAX_SECTIONS, "sections")):
        if found > most:
            raise Malformed(f"more than {most} {what} ({found}): a targeted run is small; the full suite is full-suite.yml")
    return sections


#: a test function that asks for one of these has a browser (pytest-playwright's names, and this suite's own fixtures)
BROWSER_FIXTURES = {"browser", "page", "playwright"}
#: modules whose import alone says a browser is driven
BROWSER_MODULES = ("playwright", "annzarro.tests.headless.need_browser")


def _signals(source, package):
    """``(uses a browser itself, modules of the tests it imports)`` of one Python file of ``package``, read and not run."""
    uses, imported = False, []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)       # an old test's escape is not this reader's subject
        tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            # ``from .beside import x`` and ``from .. import y`` are read against the file's own package
            above = package[:len(package) - node.level + 1] if node.level else []
            module = ".".join(above + ([node.module] if node.module else []))
            names = [module] + [f"{module}.{a.name}" for a in node.names]
        else:
            names = []
        uses = uses or any(n == m or n.startswith(m + ".") for n in names for m in BROWSER_MODULES)
        imported += [n for n in names if n.startswith("annzarro.tests.")]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            uses = uses or bool(BROWSER_FIXTURES & {a.arg for a in node.args.args + node.args.kwonlyargs})
        elif isinstance(node, ast.Attribute) and node.attr == "asks_before_links":
            uses = True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # importorskip("playwright.sync_api"), and a script a test runs in another process
            uses = uses or "playwright.sync_api" in node.value or "from playwright" in node.value
    return uses, imported


def _uses_browser(path, root, seen):
    """``path`` or a test module it imports drives a browser. ``conftest.py`` is not followed: the root one patches Playwright
    for whoever has it."""
    if path in seen or os.path.basename(path) == "conftest.py":
        return False
    seen.add(path)
    with open(path, encoding="utf-8") as fh:
        uses, imported = _signals(fh.read(), os.path.relpath(os.path.dirname(path), root).split(os.sep))
    if uses:
        return True
    for module in imported:
        file = os.path.join(root, *module.split(".")) + ".py"
        if os.path.isfile(file) and _uses_browser(file, root, seen):
            return True
    return False


def _test_files(path):
    if os.path.isfile(path):
        return [path]
    return [os.path.join(folder, name) for folder, _, names in os.walk(path) for name in names
            if name.startswith("test_") and name.endswith(".py")]


def is_browser(section, root=ROOT):
    """The ``browser`` flag, or a listed file (a directory: any test file under it) that drives a browser, wherever it lives.
    By file, not by case: one browser test in a listed file is enough."""
    if "browser" in section["flags"]:
        return True
    seen = set()
    return any(_uses_browser(file, root, seen) for i in section["ids"]
               for file in _test_files(os.path.join(root, i.split("::", 1)[0])))


def matrix(sections):
    return {"include": [{"index": n, "os": s["os"], "flags": " ".join(s["flags"]), "browser": is_browser(s),
                         "lint": "lint" in s["flags"], "lo0": "lo0-alias" in s["flags"], "second_user": "second-user" in s["flags"],
                         "zarr2": "zarr2" in s["flags"]}
                        for n, s in enumerate(sections)]}


def command(section):
    """``(argv, environment additions)`` of one section."""
    argv = [sys.executable, "-m", "pytest", "-v", "-rsxfE", "-p", "no:cacheprovider"]
    env = {}
    if "may-skip" not in section["flags"]:
        env["ANNZARRO_FAIL_ON_SKIP"] = "1"
    if is_browser(section):
        env["ANNZARRO_REQUIRE_BROWSER"] = "1"
        argv += ["-n", "2", "--dist", "loadfile"]
    if "lint" in section["flags"]:
        env["ANNZARRO_REQUIRE_LINT"] = "1"
    return argv + section["ids"], env


def run(section):
    """pytest on the section, ``repeat`` times; every run is made, and the job fails if any one failed."""
    args, env = command(section)
    times = section.get("repeat", 1)
    print(env, args, flush=True)
    failed = []
    for number in range(1, times + 1):
        rc = subprocess.call(args, cwd=ROOT, env={**os.environ, **env})
        if times == 1:
            return rc
        print(f"REPEAT run {number} of {times}: exit {rc}", flush=True)
        if rc:
            failed.append(rc)
    print(f"REPEAT passed {times - len(failed)} of {times}", flush=True)
    return failed[0] if failed else 0


def main(argv):
    with open(FILE, encoding="utf-8") as fh:
        text = fh.read()
    try:
        sections = parse(text)
    except Malformed as exc:
        print(f"::error file=.github/targeted-tests.txt::{exc}")
        return 2
    if argv == ["matrix"]:
        out = "matrix=" + json.dumps(matrix(sections))
        print(out)
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
                fh.write(out + "\n")
        return 0
    if len(argv) == 2 and argv[0] == "run":
        return run(sections[int(argv[1])])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
