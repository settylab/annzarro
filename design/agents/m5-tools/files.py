#!/usr/bin/env python3
"""The file list every M5 measurement reads: files.tsv, and a snapshot of one commit.

    files.py --repo REPO --ref SHA --main origin/main --base SHA --data DIR

Writes DIR/src (git archive of --ref) and DIR/files.tsv with one row per tracked .py/.js/.mjs/.cjs/.css/.html file:
  path, cls, lines, main_owned, hot, churn30, branch_changed
cls            py (product Python), js (product JS), tpy, tjs, tbrowser (tests), tool (scripts, docs tools), web (css, html)
main_owned     1 when the path exists on --main
hot            1 when main changed it in base..main (git log --name-only)
churn30        commits on --main that touched it in the 30 days before its head
branch_changed 1 when base..ref changed it
"""
import argparse
import os
import subprocess

EXT = (".py", ".js", ".mjs", ".cjs", ".css", ".html")


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, stdout=subprocess.PIPE).stdout.decode()


def classify(path):
    if path.startswith(("annzarro/tests/browser/", "annzarro/tests/e2e/")):
        return "tbrowser"
    if path.startswith(("annzarro/tests/", "tests/")):
        return "tjs" if path.endswith((".js", ".mjs", ".cjs")) else "tpy"
    if path.endswith((".css", ".html")):
        return "web"
    if path.startswith(("docs/", "scripts/", "packaging/", "design/")) or "/" not in path:
        return "tool"
    return "py" if path.endswith(".py") else "js"


def load(data):
    """files.tsv as a list of dicts (numbers as int)."""
    with open(os.path.join(data, "files.tsv"), encoding="utf-8") as fh:
        head = fh.readline().rstrip("\n").split("\t")
        rows = [dict(zip(head, line.rstrip("\n").split("\t"))) for line in fh]
    for r in rows:
        for k in head[2:]:
            r[k] = int(r[k])
    return rows


def main():
    ap = argparse.ArgumentParser()
    for a in ("--repo", "--ref", "--main", "--base", "--data"):
        ap.add_argument(a, required=True)
    a = ap.parse_args()
    src = os.path.join(a.data, "src")
    if not os.path.isdir(src):
        os.makedirs(src)
        p = subprocess.Popen(["git", "-C", a.repo, "archive", a.ref], stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", src], stdin=p.stdout, check=True)
        if p.wait():
            raise SystemExit("git archive failed")
    on_main = set(git(a.repo, "ls-tree", "-r", "--name-only", a.main).split("\n"))
    hot = set(git(a.repo, "log", "--name-only", "--format=", a.base + ".." + a.main).split("\n"))
    changed = set(git(a.repo, "diff", "--name-only", a.base, a.ref).split("\n"))
    head_t = int(git(a.repo, "log", "-1", "--format=%ct", a.main))
    churn = {}
    for p in git(a.repo, "log", "--no-merges", "--since=%d" % (head_t - 30 * 86400), "--name-only", "--format=", a.main).split("\n"):
        churn[p] = churn.get(p, 0) + 1
    with open(os.path.join(a.data, "files.tsv"), "w", encoding="utf-8") as out:
        out.write("path\tcls\tlines\tmain_owned\thot\tchurn30\tbranch_changed\n")
        for path in git(a.repo, "ls-tree", "-r", "--name-only", a.ref).split("\n"):
            full = os.path.join(src, path)
            if not path.endswith(EXT) or path.startswith("design/") or os.path.islink(full):
                continue
            with open(full, "rb") as fh:
                n = fh.read().count(b"\n")
            out.write("\t".join(map(str, (path, classify(path), n, int(path in on_main), int(path in hot),
                                          churn.get(path, 0), int(path in changed)))) + "\n")


if __name__ == "__main__":
    main()
