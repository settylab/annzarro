#!/usr/bin/env python3
"""M5 section 1: pylint's duplicate-code checker over the product Python, as an independent check on dup.py.

    dup_pylint.py --data DIR [--root DIR/src] [--min-lines 6] [--cls py]

Runs `python -m pylint --disable=all --enable=duplicate-code --min-similarity-lines=N --ignore-imports=y
--ignore-docstrings=y --ignore-signatures=y --ignore-comments=y --reports=y --persistent=n -j 1` on the files of
files.tsv whose cls is in --cls (comma list), from --root. pylint parses the files (astroid); it does not import them.
Writes DIR/dup_pylint.txt (pylint's raw output), DIR/dup_pylint.tsv (one row per instance of each R0801 message:
message number, files in the message, module, first line, last line, lines) and DIR/dup_pylint.json:
  messages                  R0801 messages
  lines_union               lines covered by any instance, each line once (pylint prints [first:last] counted from 0 with
                            last exclusive, blank and comment lines inside included; the table gives lines first+1..last counted from 1)
  redundant_sum             per message, lines of all instances minus the longest
  pylint_duplicated_lines   pylint's own "nb duplicated lines" and percentage, from its Duplication report (it counts the
                            common lines of each message once, so it is nearer to redundant_sum than to lines_union)
  compare                   when DIR/dup_lines_py.json (dup.py) exists: pylint's lines that carry code, how many of them dup.py
                            marks too, and how many of dup.py's exact lines pylint marks (pylint compares files pairwise and
                            never a file with itself, so duplication inside one file is outside its reach)
Standard library only; deterministic for a fixed pylint version (printed in the json).
"""
import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import files as files_mod  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--root")
    ap.add_argument("--min-lines", type=int, default=6)
    ap.add_argument("--cls", default="py")
    a = ap.parse_args()
    root = a.root or os.path.join(a.data, "src")
    classes = set(a.cls.split(","))
    paths = sorted(r["path"] for r in files_mod.load(a.data) if r["cls"] in classes and r["path"].endswith(".py"))
    cmd = [sys.executable, "-m", "pylint", "--disable=all", "--enable=duplicate-code", f"--min-similarity-lines={a.min_lines}",
           "--ignore-imports=y", "--ignore-docstrings=y", "--ignore-signatures=y", "--ignore-comments=y", "--reports=y",
           "--persistent=n", "-j", "1", "--rcfile=/dev/null"] + paths
    run = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    version = subprocess.run([sys.executable, "-m", "pylint", "--version"], stdout=subprocess.PIPE, text=True).stdout.split("\n")[0]
    suffix = "" if a.cls == "py" else "_" + a.cls.replace(",", "_")
    with open(os.path.join(a.data, f"dup_pylint{suffix}.txt"), "w", encoding="utf-8") as fh:
        fh.write(run.stdout)
        if run.stderr:
            fh.write("\n--- stderr ---\n" + run.stderr)
    spans = []
    msg = 0
    cur = []
    msgs = []
    for line in run.stdout.split("\n"):
        if "R0801" in line and "Similar lines in" in line:
            msg += 1
            cur = []
            msgs.append(cur)
            continue
        m = re.match(r"^==(.+):\[(\d+):(\d+)\]$", line)
        if m and msgs:
            cur.append((m.group(1), int(m.group(2)), int(m.group(3))))
    union = {}
    redundant = 0
    rows = []
    for n, inst in enumerate(msgs):
        sizes = []
        for mod, s, e in inst:
            union.setdefault(mod, set()).update(range(s + 1, e + 1))
            sizes.append(e - s)
            rows.append((n + 1, len(inst), mod, s + 1, e, e - s))
        if sizes:
            redundant += sum(sizes) - max(sizes)
    with open(os.path.join(a.data, f"dup_pylint{suffix}.tsv"), "w", encoding="utf-8") as fh:
        fh.write("message\tinstances\tmodule\tfirst\tlast\tlines\n")
        for r in rows:
            fh.write("\t".join(map(str, r)) + "\n")
    own = re.search(r"nb duplicated lines\s*\|\s*([\d.]+)", run.stdout)
    pct = re.search(r"percent duplicated lines\s*\|\s*([\d.]+)", run.stdout)
    res = {"pylint": version, "returncode": run.returncode, "files": len(paths), "min_similarity_lines": a.min_lines,
           "messages": len(msgs), "instances": len(rows), "modules_with_duplicates": len(union),
           "lines_union": sum(len(s) for s in union.values()), "redundant_sum": redundant,
           "pylint_duplicated_lines": float(own.group(1)) if own else None, "pylint_percent": float(pct.group(1)) if pct else None,
           "stderr_lines": len(run.stderr.splitlines())}
    # Compare with dup.py, when its line sets are there: how many of pylint's lines dup.py also marks, and the reverse.
    mine_path = os.path.join(a.data, "dup_lines_py.json")
    if a.cls == "py" and os.path.exists(mine_path):
        with open(mine_path, encoding="utf-8") as fh:
            mine = json.load(fh)
        by_mod = {}
        for p in paths:
            mod = p[:-3].replace("/", ".")
            if mod.endswith(".__init__"):
                mod = mod[:-9]
            by_mod[mod] = p
            by_mod.setdefault(mod.rsplit(".", 1)[-1], p)
        code = {}
        for p in {by_mod[m] for m in union if m in by_mod}:
            with open(os.path.join(root, p), encoding="utf-8", errors="replace") as fh:
                code[p] = {n + 1 for n, line in enumerate(fh) if line.strip() and not line.strip().startswith("#")}
        got = {"exact": 0, "either": 0}
        total = 0
        unmapped = sorted(m for m in union if m not in by_mod)
        pyl_by_path = {}
        for m, ls in union.items():
            if m not in by_mod:
                continue
            p = by_mod[m]
            ls = ls & code[p]
            pyl_by_path[p] = ls
            total += len(ls)
            ex = set(mine.get(p, {}).get("exact", ()))
            either = ex | set(mine.get(p, {}).get("renamed", ()))
            got["exact"] += len(ls & ex)
            got["either"] += len(ls & either)
        mine_cross = 0
        res["compare"] = {"pylint_code_lines": total, "also_in_dup_exact": got["exact"], "also_in_dup_either": got["either"],
                          "modules_not_mapped": unmapped,
                          "dup_exact_lines_all_files": sum(len(v.get("exact", ())) for v in mine.values()),
                          "dup_exact_lines_also_in_pylint": sum(len(set(v.get("exact", ())) & pyl_by_path.get(p, set())) for p, v in mine.items())}
    with open(os.path.join(a.data, f"dup_pylint{suffix}.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    print(json.dumps(res, indent=1, sort_keys=True))
    return 0 if msgs or run.returncode in (0, 8) else 1


if __name__ == "__main__":
    sys.exit(main())
