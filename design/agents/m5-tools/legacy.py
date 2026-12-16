#!/usr/bin/env python3
"""M5 section 5: legacy paths kept only for old versions (product code).

    legacy.py --data DIR                 keyword survey  -> DIR/legacy_survey.tsv, DIR/legacy_survey.json
    legacy.py --data DIR --check         also validate m5-tools/legacy_register.tsv against DIR/src
                                         -> DIR/legacy_register_check.tsv, DIR/legacy_register.json; rc 1 when a row fails
    legacy.py --data DIR --find REGEX [--cls tpy,tjs,tbrowser,docs] [--files-only]
                                         search the files files.tsv lists (no tree walk) for a regex: used to find the tests
                                         that pin a legacy path; cls docs = CHANGELOG, README and docs/, config/ text; prints file:line:text
    legacy.py --selftest                 planted positive and negative control for the survey and the validator

Survey: every product file of files.tsv (cls py, js, web) plus pyproject.toml, setup.py and package.json is read line by
line; a line is a hit when it matches one of the keyword patterns below. Each hit gets a kind: comment, string (includes
docstrings) or code (identifiers), by tokenize for Python and by a small scanner for JS/HTML/CSS. Output is grouped per file.

Register (legacy_register.tsv next to this script, tab separated, hand made, one row per legacy path):
    id  kind  file  lines  anchor  supports  since_until  producer  tests  promise  verdict  rule
  lines   = comma list of START-END ranges (1-based, inclusive) in DIR/src/<file>; their total is the row's line cost.
  anchor  = literal text that must occur inside the FIRST range (so a slice that moves the code fails the check).
  tests   = comma list of path::name; the path must exist under DIR/src and contain the name ("-" = no test found).
  verdict = keep | remove | ask ; rule = support window rule that would release it ("-" = none).
  The check output carries main_owned and churn30 of each row's file (from DIR/files.tsv, when it is there).
The check fails a row when: file missing, a range outside the file, anchor absent, overlapping ranges inside one row or
between rows, a test path or test name absent, or an unknown verdict. Totals per verdict, per rule and per kind are printed.
Deterministic; standard library only.
"""
import argparse
import collections
import io
import json
import os
import re
import sys
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PATTERNS = [
    ("legacy", r"legacy"),
    ("deprecated", r"deprecat"),
    ("backward", r"backwards?\b|back-?compat"),
    ("compat", r"compat"),
    ("migrate", r"migrat"),
    ("old", r"\bold(?:er)?[- ](?:format|layout|style|store|version|client|server|page|key|name|link|url|set|schema|file|app|desktop|browser|build|recipe|config|install|reader|release|spelling|form|call|interface)s?\b|\bolder\b|\bpre-?\d|\bprevious (?:version|release|format)"),
    ("version", r"\bbefore (?:v|version )?\d|\b(?:since|until|as of|from|in|after|prior to|pre) v?0\.\d+|(?<![\d.])v?0\.\d{1,2}\.\d+(?![\d.])|(?<![\d.])v0\.\d{1,2}\b(?![\d.])"),
    ("shim", r"\bshims?\b|polyfill"),
    ("fallback", r"fall(?:s|ing)?[- ]?back|fallback"),
    ("alias", r"alias"),
    ("renamed", r"\brenamed?\b|formerly|used to be|no longer|obsolete|superseded|\bremoved in\b|will be removed|remove (?:in|after|once)"),
    ("format_v", r"\bv[12]\b|\bversion\s*[=:]+\s*[\"']?\d|schema_?version|format_?version|layout_?version|_version\b|\bVERSION\b"),
    ("zarr", r"zarr[ _-]?(?:v|format|version)?[ _=]*[23]\b|zarr_version|zarr_format|\.zarray|\.zgroup|\.zattrs|\.zmetadata|consolidated"),
    ("python_ver", r"sys\.version_info|python_requires|requires-python|importlib_metadata|typing_extensions"),
    ("browser", r"typeof \w+(?:\.\w+)* ?[!=]==? ?[\"']undefined[\"']|webkit[A-Z]\w+|\bmoz[A-Z]\w+|\bms[A-Z]\w+|structuredClone|requestIdleCallback|navigator\.(?:clipboard|userAgent)|in (?:window|navigator|document)\b|not supported|unsupported browser"),
    ("upgrade", r"upgrad|normali[sz]e_?(?:set|layout|state|session|panel|config)|coerce_old|\bcoerc"),
]
RX = [(n, re.compile(p, re.I if n not in ("browser", "format_v") else 0)) for n, p in PATTERNS]
# 0.5 as opacity or a float is not a version: the version pattern needs a context word or three parts, except in comments
EXTRA = ("pyproject.toml", "setup.py", "package.json")


def py_kinds(text):
    """line -> set of kinds present on it (comment, string), from tokenize; lines without either are code."""
    kinds = collections.defaultdict(set)
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                kinds[tok.start[0]].add(("comment", tok.start[1], tok.end[1]))
            elif tok.type == tokenize.STRING or tok.type in (getattr(tokenize, "FSTRING_MIDDLE", -1),):
                for ln in range(tok.start[0], tok.end[0] + 1):
                    a = tok.start[1] if ln == tok.start[0] else 0
                    b = tok.end[1] if ln == tok.end[0] else 10 ** 9
                    kinds[ln].add(("string", a, b))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return kinds


def js_kinds(text):
    """Small scanner for // and /* */ comments, <!-- --> and quoted strings (template literals as strings)."""
    kinds = collections.defaultdict(set)
    i, n, ln, col = 0, len(text), 1, 0
    state, start = None, 0

    def mark(kind, ln, a, b):
        kinds[ln].add((kind, a, b))
    while i < n:
        c = text[i]
        two = text[i:i + 2]
        if state is None:
            if two == "//" and (i == 0 or text[i - 1] != ":"):
                j = text.find("\n", i)
                j = n if j < 0 else j
                mark("comment", ln, col, col + j - i)
                col += j - i
                i = j
                continue
            if two == "/*" or text[i:i + 4] == "<!--":
                state, start = ("block", "*/") if two == "/*" else ("block", "-->"), col
                i += 2
                col += 2
                continue
            if c in "\"'`":
                state, start = ("str", c), col
        elif state[0] == "block":
            if text.startswith(state[1], i):
                mark("comment", ln, start, col + len(state[1]))
                state = None
        elif state[0] == "str":
            if c == "\\":
                i += 2
                col += 2
                continue
            if c == state[1] or (c == "\n" and state[1] != "`"):
                mark("string", ln, start, col + 1)
                state = None
        if c == "\n":
            if state is not None:
                mark("comment" if state[0] == "block" else "string", ln, start, 10 ** 9)
                start = 0
            ln += 1
            col = 0
        else:
            col += 1
        i += 1
    return kinds


def kind_at(kinds, ln, col):
    best = "code"
    for k, a, b in kinds.get(ln, ()):
        if a <= col < b:
            if k == "comment":
                return "comment"
            best = k
    return best


def scan_text(path, text):
    kinds = py_kinds(text) if path.endswith(".py") else ({} if path.endswith((".toml", ".json")) else js_kinds(text))
    hits = []
    for ln, line in enumerate(text.split("\n"), 1):
        if len(line) > 2000:  # minified or data line
            continue
        for name, rx in RX:
            m = rx.search(line)
            if not m:
                continue
            kind = kind_at(kinds, ln, m.start())
            if name == "version" and kind == "code" and not path.endswith((".toml", ".json")):
                continue  # a bare 0.5 in code is a number
            hits.append((ln, name, kind, m.group(0), line.strip()[:160]))
    return hits


def product_files(data):
    import files
    rows = [r for r in files.load(data) if r["cls"] in ("py", "js", "web")]
    meta = {r["path"]: r for r in rows}
    paths = sorted(meta)
    for e in EXTRA:
        if os.path.exists(os.path.join(data, "src", e)) and e not in meta:
            paths.append(e)
    return paths, meta


def survey(data):
    paths, meta = product_files(data)
    out, per_file, per_kw = [], collections.OrderedDict(), collections.Counter()
    lines_hit = 0
    for p in paths:
        try:
            with open(os.path.join(data, "src", p), encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        hits = scan_text(p, text)
        if not hits:
            continue
        per_file[p] = {"hits": len(hits), "lines": len({h[0] for h in hits}),
                       "main_owned": meta.get(p, {}).get("main_owned", ""), "churn30": meta.get(p, {}).get("churn30", "")}
        lines_hit += per_file[p]["lines"]
        for ln, name, kind, tok, line in hits:
            per_kw[name] += 1
            out.append((p, ln, name, kind, tok, line))
    with open(os.path.join(data, "legacy_survey.tsv"), "w", encoding="utf-8") as fh:
        fh.write("file\tline\tkeyword\tkind\tmatch\ttext\n")
        for row in out:
            fh.write("\t".join(str(x).replace("\t", " ") for x in row) + "\n")
    summary = {"files_scanned": len(paths), "files_with_hits": len(per_file), "hits": len(out), "lines_with_hits": lines_hit,
               "per_keyword": dict(sorted(per_kw.items())),
               "per_kind": dict(sorted(collections.Counter(r[3] for r in out).items())), "per_file": per_file}
    with open(os.path.join(data, "legacy_survey.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, sort_keys=False)
    print("survey: files_scanned=%d files_with_hits=%d hits=%d lines_with_hits=%d" %
          (len(paths), len(per_file), len(out), lines_hit))
    print("  per keyword:", " ".join("%s=%d" % kv for kv in sorted(per_kw.items())))
    print("  per kind:", " ".join("%s=%d" % kv for kv in summary["per_kind"].items()))
    return out


COLS = ["id", "kind", "file", "lines", "anchor", "supports", "since_until", "producer", "tests", "promise", "verdict", "rule"]


def parse_ranges(spec):
    out = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        out.append((int(a), int(b or a)))
    return out


def check_register(data, register, survey_rows=None):
    src = os.path.join(data, "src")
    rows, problems, taken = [], [], {}
    with open(register, encoding="utf-8") as fh:
        head = fh.readline().rstrip("\n").split("\t")
        if head != COLS:
            raise SystemExit("register header is %r, expected %r" % (head, COLS))
        for n, line in enumerate(fh, 2):
            if not line.strip() or line.startswith("#"):
                continue
            cells = line.rstrip("\n").split("\t")
            if len(cells) != len(COLS):
                problems.append(("line %d" % n, "has %d cells, expected %d" % (len(cells), len(COLS))))
                continue
            rows.append(dict(zip(COLS, cells)))
    cache = {}

    def read(p):
        if p not in cache:
            full = os.path.join(src, p)
            cache[p] = open(full, encoding="utf-8", errors="replace").read().split("\n") if os.path.isfile(full) else None
        return cache[p]
    seen_ids = set()
    for r in rows:
        bad = []
        if r["id"] in seen_ids:
            bad.append("duplicate id")
        seen_ids.add(r["id"])
        if r["verdict"] not in ("keep", "remove", "ask"):
            bad.append("verdict %r" % r["verdict"])
        text = read(r["file"])
        r["n_lines"] = 0
        if text is None:
            bad.append("file missing")
        else:
            try:
                ranges = parse_ranges(r["lines"])
            except ValueError:
                ranges, _ = [], bad.append("bad range %r" % r["lines"])
            nfile = len(text) - (1 if text and text[-1] == "" else 0)
            for a, b in ranges:
                if not (1 <= a <= b <= nfile):
                    bad.append("range %d-%d outside 1-%d" % (a, b, nfile))
                    continue
                r["n_lines"] += b - a + 1
                for ln in range(a, b + 1):
                    other = taken.setdefault((r["file"], ln), r["id"])
                    if other != r["id"] or (ln in r.setdefault("_own", set())):
                        bad.append("line %d also claimed by %s" % (ln, other))
                        break
                    r["_own"].add(ln)
            if ranges and not any("outside" in b for b in bad):
                a, b = ranges[0]
                if r["anchor"] not in "\n".join(text[a - 1:b]):
                    bad.append("anchor %r not in %d-%d" % (r["anchor"], a, b))
        if r["tests"] != "-":
            for t in r["tests"].split(","):
                tp, _, tn = t.strip().partition("::")
                tt = read(tp)
                if tt is None:
                    bad.append("test file missing %s" % tp)
                elif tn and tn not in "\n".join(tt):
                    bad.append("test name %s not in %s" % (tn, tp))
        r.pop("_own", None)
        r["problems"] = bad
        for b in bad:
            problems.append((r["id"], b))
    tot = collections.Counter()
    by_v, by_rule, by_kind = collections.Counter(), collections.Counter(), collections.Counter()
    n_v = collections.Counter()
    for r in rows:
        tot["rows"] += 1
        tot["lines"] += r["n_lines"]
        by_v[r["verdict"]] += r["n_lines"]
        n_v[r["verdict"]] += 1
        by_kind[r["kind"]] += r["n_lines"]
        for rule in r["rule"].split(","):
            if rule.strip() != "-":
                by_rule[rule.strip()] += r["n_lines"]
    covered = None
    if survey_rows is not None:
        hit_lines = {(p, ln) for p, ln, *_ in survey_rows}
        covered = len(hit_lines & set(taken))
    meta = {}
    if os.path.isfile(os.path.join(data, "files.tsv")):          # main_owned and churn30 of each row's file, for the section's tables
        import files
        meta = {m["path"]: m for m in files.load(data)}
    with open(os.path.join(data, "legacy_register_check.tsv"), "w", encoding="utf-8") as fh:
        fh.write("id\tkind\tfile\tlines\tn_lines\tverdict\trule\tmain_owned\tchurn30\tproblems\n")
        for r in rows:
            m = meta.get(r["file"], {})
            fh.write("\t".join([r["id"], r["kind"], r["file"], r["lines"], str(r["n_lines"]), r["verdict"], r["rule"],
                                str(m.get("main_owned", "")), str(m.get("churn30", "")),
                                "; ".join(r["problems"]) or "ok"]) + "\n")
    with open(os.path.join(data, "legacy_register.json"), "w", encoding="utf-8") as fh:
        json.dump({"rows": tot["rows"], "lines": tot["lines"], "by_verdict_lines": dict(sorted(by_v.items())),
                   "by_verdict_rows": dict(sorted(n_v.items())), "by_rule_lines": dict(sorted(by_rule.items())),
                   "by_kind_lines": dict(sorted(by_kind.items())), "survey_lines_inside_register": covered,
                   "problems": problems}, fh, indent=1)
    print("register: rows=%d lines=%d problems=%d" % (tot["rows"], tot["lines"], len(problems)))
    print("  lines by verdict:", " ".join("%s=%d(%d rows)" % (k, v, n_v[k]) for k, v in sorted(by_v.items())))
    print("  lines by rule:", " ".join("%s=%d" % kv for kv in sorted(by_rule.items())))
    print("  lines by kind:", " ".join("%s=%d" % kv for kv in sorted(by_kind.items())))
    if covered is not None:
        print("  survey hit lines inside a register range: %d" % covered)
    n_rule = collections.Counter(rule.strip() for r in rows for rule in r["rule"].split(",") if rule.strip() != "-")
    print("  rows by rule:", " ".join("%s=%d" % kv for kv in sorted(n_rule.items())))
    for p in problems:
        print("  PROBLEM %s: %s" % p)
    return rows, problems


def selftest():
    import tempfile
    pos = '# kept for backward compatibility with sets saved before 0.8\nLEGACY_KEY = "x"  # alias\ndef f():\n    """Old format (v1)."""\n'
    neg = 'def area(w, h):\n    opacity = 0.5\n    return w * h * opacity\n'
    js = '// legacy share links\nconst a = "deprecated";\nconst n = 0.25; /* shim */\n'
    hp, hn, hj = scan_text("a.py", pos), scan_text("b.py", neg), scan_text("c.js", js)
    assert {h[1] for h in hp} >= {"backward", "compat", "legacy", "alias", "version", "format_v"}, hp
    assert ("comment" in {h[2] for h in hp}) and ("string" in {h[2] for h in hp}) and ("code" in {h[2] for h in hp}), hp
    assert hn == [], hn
    assert [(h[0], h[1], h[2]) for h in hj] == [(1, "legacy", "comment"), (2, "deprecated", "string"), (3, "shim", "comment")], hj
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "src", "t"))
        with open(os.path.join(d, "src", "a.py"), "w") as fh:
            fh.write(pos)
        with open(os.path.join(d, "src", "t", "test_a.py"), "w") as fh:
            fh.write("def test_old():\n    pass\n")
        reg = os.path.join(d, "reg.tsv")
        good = ["ok1", "k", "a.py", "1-2", "LEGACY_KEY", "s", "u", "p", "t/test_a.py::test_old", "-", "keep", "-"]
        bads = [
            ["b1", "k", "a.py", "3-4", "LEGACY_KEY", "s", "u", "p", "-", "-", "keep", "-"],        # anchor moved
            ["b2", "k", "a.py", "2-9", "alias", "s", "u", "p", "-", "-", "ask", "r1"],             # range outside
            ["b3", "k", "a.py", "4-4", "Old", "s", "u", "p", "t/test_a.py::test_gone", "-", "ask", "r1"],  # test missing
            ["b4", "k", "gone.py", "1-1", "x", "s", "u", "p", "-", "-", "keep", "-"],              # file missing
            ["b5", "k", "a.py", "2-2", "alias", "s", "u", "p", "-", "-", "maybe", "-"],            # overlap + verdict
        ]
        with open(reg, "w") as fh:
            fh.write("\t".join(COLS) + "\n")
            for r in [good] + bads:
                fh.write("\t".join(r) + "\n")
        rows, problems = check_register(d, reg)
        bad_ids = {p[0] for p in problems}
        assert bad_ids == {"b1", "b2", "b3", "b4", "b5"}, problems
        assert rows[0]["n_lines"] == 2 and not rows[0]["problems"]
    print("selftest ok: planted positives found (py %d hits, js %d hits), negative control 0 hits, "
          "validator passed 1 good row and failed 5 planted bad rows" % (len(hp), len(hj)))


def doc_files(data):
    """CHANGELOG.md, README.md, ROADMAP.md and every .md/.rst/.txt/.yaml below DIR/src/docs and DIR/src/config."""
    src = os.path.join(data, "src")
    out = [p for p in ("CHANGELOG.md", "README.md", "ROADMAP.md", "CONTRIBUTING.md") if os.path.isfile(os.path.join(src, p))]
    for top in ("docs", "config"):
        for root, dirs, names in os.walk(os.path.join(src, top)):
            dirs.sort()
            for nm in sorted(names):
                if nm.endswith((".md", ".rst", ".txt", ".yaml", ".yml")):
                    out.append(os.path.relpath(os.path.join(root, nm), src))
    return out


def find(data, pattern, classes, files_only):
    import files
    rx = re.compile(pattern)
    n = 0
    rows = sorted(files.load(data), key=lambda r: r["path"])
    if "docs" in classes:
        rows += [{"path": p, "cls": "docs"} for p in doc_files(data)]
    for r in rows:
        if classes and r["cls"] not in classes:
            continue
        try:
            with open(os.path.join(data, "src", r["path"]), encoding="utf-8", errors="replace") as fh:
                lines = fh.read().split("\n")
        except OSError:
            continue
        got = [(i, l) for i, l in enumerate(lines, 1) if len(l) < 2000 and rx.search(l)]
        n += len(got)
        if got and files_only:
            print("%s\t%d" % (r["path"], len(got)))
        elif got:
            for i, l in got:
                print("%s:%d:%s" % (r["path"], i, l.strip()[:170]))
    print("find: %d matching lines" % n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--find")
    ap.add_argument("--cls", default="")
    ap.add_argument("--files-only", action="store_true")
    ap.add_argument("--data")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--register", default=os.path.join(HERE, "legacy_register.tsv"))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return 0
    if not a.data:
        ap.error("--data is required")
    if a.find:
        find(a.data, a.find, set(filter(None, a.cls.split(","))), a.files_only)
        return 0
    rows = survey(a.data)
    if a.check:
        _, problems = check_register(a.data, a.register, rows)
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
