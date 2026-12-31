#!/usr/bin/env python3
"""Judge the macOS listener run made before 127.0.0.2 exists: ``check_no_alias_run.py <junit.xml> <pytest exit code>``.

The result is recorded (log and job summary). A failure is expected only where the test needs 127.0.0.2 and says so: its failure text
holds ``needs 127.0.0.2``. Anything else, a run that did not finish, or one with no tests, fails.
"""
import os
import sys
import xml.etree.ElementTree as ET

SAYS_SO = "needs 127.0.0.2"


def judge(xml_path, rc):
    """``(lines to record, ok)``."""
    if rc not in (0, 1):
        return [f"pytest ended with exit code {rc}: the run did not finish"], False
    cases = list(ET.parse(xml_path).getroot().iter("testcase"))
    expected, unexpected = [], []
    for case in cases:
        for bad in case.findall("failure") + case.findall("error"):
            name = f"{case.get('classname')}::{case.get('name')}"
            text = (bad.get("message") or "") + (bad.text or "")
            (expected if SAYS_SO in text else unexpected).append(name)
    lines = [f"without the alias: {len(cases)} tests, {len(expected)} expected failures, {len(unexpected)} unexpected"]
    lines += [f"expected (needs 127.0.0.2): {n}" for n in expected] + [f"UNEXPECTED: {n}" for n in unexpected]
    ok = bool(cases) and not unexpected and (rc == 0 or bool(expected))
    return lines, ok


def main(argv):
    lines, ok = judge(argv[0], int(argv[1]))
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(f"- {line}" for line in lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
