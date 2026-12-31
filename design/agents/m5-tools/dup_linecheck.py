#!/usr/bin/env python3
"""M5 section 1: a line-based duplicate count, as an independent check on dup.py's token windows (no shared code with it).

    dup_linecheck.py --data DIR [--root DIR/src] [--min-lines 6] [--min-chars 120]

For each of js, py (product) and tjs, tpy (tests = tpy + tbrowser): every file's lines are stripped; blank lines, lines that
are only a comment (// # * /* */ ''' \"\"\" openers are NOT parsed: only lines that start with // # * /*), and import lines
are dropped. A window of --min-lines consecutive kept lines with --min-chars characters or more that occurs twice or more
(anywhere, also in one file) marks its lines duplicated. Counted: the marked lines, each once.
Differences from dup.py to expect: no renaming; a clone must agree on whole lines (dup.py: on 50 tokens, wherever the lines
break); docstrings and multi-line comments are text here.  Writes DIR/dup_linecheck.json and, when DIR/dup_lines_<group>.json
exists, how many of the marked lines dup.py's exact pass also marks.
Standard library only; deterministic.
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import files as files_mod  # noqa: E402

GROUPS = {"js": ((".js", ".mjs", ".cjs"), ("js",)), "py": ((".py",), ("py",)),
          "tjs": ((".js", ".mjs", ".cjs"), ("tjs", "tbrowser")), "tpy": ((".py",), ("tpy", "tbrowser"))}
SKIP = re.compile(r"^(//|#|\*|/\*|import\b|from\s+\S+\s+import\b|export\s+\{[^}]*\}\s+from\b)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--root")
    ap.add_argument("--min-lines", type=int, default=6)
    ap.add_argument("--min-chars", type=int, default=120)
    a = ap.parse_args()
    root = a.root or os.path.join(a.data, "src")
    rows = files_mod.load(a.data)
    out = {"min_lines": a.min_lines, "min_chars": a.min_chars, "groups": {}}
    for g, (exts, classes) in GROUPS.items():
        kept = {}
        for r in rows:
            if r["cls"] in classes and r["path"].endswith(exts):
                with open(os.path.join(root, r["path"]), encoding="utf-8", errors="replace") as fh:
                    kept[r["path"]] = [(n + 1, s) for n, s in ((n, line.strip()) for n, line in enumerate(fh)) if s and not SKIP.match(s)]
        seen = defaultdict(list)
        for p in sorted(kept):
            ls = kept[p]
            for i in range(len(ls) - a.min_lines + 1):
                text = "\n".join(s for _, s in ls[i:i + a.min_lines])
                if len(text) >= a.min_chars:
                    seen[hash(text)].append((p, i))
        marked = defaultdict(set)
        for where in seen.values():
            if len(where) > 1:
                for p, i in where:
                    marked[p].update(n for n, _ in kept[p][i:i + a.min_lines])
        total = sum(len(s) for s in marked.values())
        res = {"files": len(kept), "kept_lines": sum(len(v) for v in kept.values()), "duplicated_lines": total,
               "files_with_duplicates": len(marked)}
        mine = os.path.join(a.data, f"dup_lines_{g}.json")
        if os.path.exists(mine):
            with open(mine, encoding="utf-8") as fh:
                m = json.load(fh)
            ex = {p: set(v.get("exact", ())) for p, v in m.items()}
            either = {p: set(v.get("exact", ())) | set(v.get("renamed", ())) for p, v in m.items()}
            res["also_in_dup_exact"] = sum(len(s & ex.get(p, set())) for p, s in marked.items())
            res["also_in_dup_either"] = sum(len(s & either.get(p, set())) for p, s in marked.items())
            res["dup_exact_lines"] = sum(len(s) for s in ex.values())
            res["dup_exact_lines_also_here"] = sum(len(s & marked.get(p, set())) for p, s in ex.items())
        out["groups"][g] = res
    with open(os.path.join(a.data, "dup_linecheck.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
