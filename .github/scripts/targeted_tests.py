#!/usr/bin/env python3
"""Targeted CI runs (targeted.yml): read ``.github/targeted-tests.txt``, whose format is described at its top and in design/agents/CI.md.

``targeted_tests.py matrix``      the job matrix, one cell per section (``matrix=...`` into $GITHUB_OUTPUT)
``targeted_tests.py run <index>`` pytest on the test ids of that section

An empty or malformed file is an error: a run that tests nothing must not read green.
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILE = os.path.join(ROOT, ".github", "targeted-tests.txt")

#: a label GitHub does not know would leave the job queued for a day, so only these
RUNNERS = ("ubuntu-24.04", "ubuntu-latest", "macos-latest", "macos-15", "macos-14", "macos-15-intel", "windows-latest",
           "windows-2025", "windows-2022")
#: flag -> the runner prefix it needs (None: any)
FLAGS = {"browser": None, "lint": None, "may-skip": None, "lo0-alias": "macos", "second-user": "ubuntu"}
HEADER = re.compile(r"^\[([^\[\]]+)\]$")
#: a whole id line: a path, then ``::name`` parts, then one ``[params]`` of a strict set (no space, quote, bracket or shell
#: character). A case whose params hold something else is run by naming its function
TEST_ID = re.compile(r"annzarro(/[A-Za-z0-9_.-]+)*/?((::[A-Za-z_]\w*)+(\[[A-Za-z0-9_.,:=+/@%-]+\])?)?", re.ASCII)
#: caps that keep a targeted run small (chosen)
MAX_IDS, MAX_RUNNERS, MAX_SECTIONS = 50, 3, 6


class Malformed(ValueError):
    pass


def _browser_path(path):
    """Ids that hold browser tests whatever the flags say."""
    path = path.rstrip("/")
    return path in ("annzarro", "annzarro/tests") or (path + "/").startswith(("annzarro/tests/browser/", "annzarro/tests/e2e/"))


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
            for flag in flags:
                if flag not in FLAGS:
                    bad(f"unknown flag {flag!r} (known: {', '.join(FLAGS)})")
                if FLAGS[flag] and not runner.startswith(FLAGS[flag]):
                    bad(f"flag {flag!r} needs a {FLAGS[flag]} runner")
            sections.append({"os": runner, "flags": flags, "ids": [], "line": number})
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


def is_browser(section):
    return "browser" in section["flags"] or any(_browser_path(i.split("::", 1)[0]) for i in section["ids"])


def matrix(sections):
    return {"include": [{"index": n, "os": s["os"], "flags": " ".join(s["flags"]), "browser": is_browser(s),
                         "lint": "lint" in s["flags"], "lo0": "lo0-alias" in s["flags"], "second_user": "second-user" in s["flags"]}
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
        args, env = command(sections[int(argv[1])])
        print(env, args, flush=True)
        return subprocess.call(args, cwd=ROOT, env={**os.environ, **env})
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
