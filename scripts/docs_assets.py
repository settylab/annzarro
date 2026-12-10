#!/usr/bin/env python3
"""Put the docs screenshots and figures where the docs build reads them.

They live in their own repository (settylab/annzarro-docs-assets); ``docs/assets.lock`` pins the commit. This script fetches
that commit and puts its ``docs/_static/screens`` and ``docs/_static/figures`` into this tree. Standard library and git only.

    python scripts/docs_assets.py            fetch if the pinned commit is not in the tree yet (idempotent)
    python scripts/docs_assets.py --force    fetch again, replacing what is there (also local retakes not yet pushed)
    python scripts/docs_assets.py --check    exit 0 only when the pinned commit is in the tree

The lock's ``repo`` can be overridden with ANNZARRO_DOCS_ASSETS_REPO (a local clone, to try a commit before it is pushed).
It exits non-zero, with the reason, when anything fails: a docs build without its screenshots must not pass.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "docs" / "assets.lock"
DIRS = ("screens", "figures")
MARK = ROOT / "docs" / "_static" / ".docs-assets-sha"


def read_lock(path=LOCK):
    """``(repo, sha)`` from the lock file."""
    fields = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition(" ")
            fields[key] = value.strip()
    repo, sha = fields.get("repo"), fields.get("sha")
    if not repo or not sha or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SystemExit(f"{path}: needs 'repo <url>' and 'sha <40 hex characters>'")
    return repo, sha


def in_place(sha):
    return MARK.is_file() and MARK.read_text().strip() == sha and all((ROOT / "docs" / "_static" / d).is_dir() for d in DIRS)


def git(*args, cwd):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(f"docs assets: git {' '.join(args)} failed: {(result.stderr or result.stdout).strip()}")


def fetch(repo, sha):
    repo = os.environ.get("ANNZARRO_DOCS_ASSETS_REPO") or repo
    with tempfile.TemporaryDirectory(prefix="annzarro-docs-assets-") as tmp:
        git("init", "-q", cwd=tmp)
        git("fetch", "-q", "--depth", "1", repo, sha, cwd=tmp)
        git("checkout", "-q", "FETCH_HEAD", cwd=tmp)
        for name in DIRS:
            source = Path(tmp) / "docs" / "_static" / name
            if not source.is_dir():
                raise SystemExit(f"docs assets: commit {sha} of {repo} has no docs/_static/{name}")
            dest = ROOT / "docs" / "_static" / name
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(source, dest)
    MARK.write_text(sha + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--force", action="store_true", help="fetch again even when the pinned commit is in the tree")
    parser.add_argument("--check", action="store_true", help="exit 0 only when the pinned commit is in the tree")
    args = parser.parse_args(argv)
    repo, sha = read_lock()
    if args.check:
        if in_place(sha):
            return 0
        print(f"docs assets: {sha[:12]} is not in the tree; run: python scripts/docs_assets.py", file=sys.stderr)
        return 1
    if in_place(sha) and not args.force:
        print(f"docs assets: {sha[:12]} already in place")
        return 0
    fetch(repo, sha)
    print(f"docs assets: {sha[:12]} fetched into docs/_static/screens and docs/_static/figures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
