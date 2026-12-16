#!/usr/bin/env python3
"""M5 section 1: duplication by token windows, by function and by module.

    dup.py --data DIR [--root DIR/src] [--exact-window 50] [--renamed-window 70] [--min-variety 0.2]
    dup.py --plant DIR        write a small planted tree (files.tsv + src) for the self test
    dup.py --data DIR --check-plant   run on a planted tree and assert what must and must not be found

Needs DIR/dup_js_tokens.jsonl (dup_js_tokens.mjs) for JavaScript; Python is tokenised here with `tokenize`.
Standard library only. Deterministic (no clock, no random; every list is sorted on explicit keys).

Token stream. Comments, blank lines and Python docstrings are dropped. Python keeps NEWLINE, INDENT and DEDENT as tokens.
Two normalisations:
  exact    every token by kind and text
  renamed  identifiers, strings, numbers, templates and regular expressions become one placeholder per kind
Masked (a masked token matches nothing, so no window crosses it):
  both passes   import statements (JS import/export-from/top-level require; Python import)
  renamed only  data literals: an outermost array/object (list/dict/set/tuple) literal of >= 30 tokens with no function inside
Licence headers are comments and never tokens.

Window pass, per group (js, py product; tjs, tpy tests = tpy + tbrowser) and per normalisation:
  every window of W tokens is hashed; two equal windows whose preceding tokens differ start a pair, which is extended forward
  token by token (a pair in one file stops before it overlaps itself). In the renamed pass a pair is dropped when its
  variety (distinct 6-grams / 6-grams, of the renamed tokens) is below --min-variety: such code is a repeated statement shape.
  Pairs become clusters by union-find: the two ends of a pair, and two ends in one file that overlap by more than half of
  the shorter. An instance is the union of a cluster's overlapping ends in one file.
  lines of an instance = lines that carry one of its tokens. redundant = lines of all instances - lines of the largest.
  duplicated lines of a group = union over files of the lines of every instance (no line twice).
  redundant_union = union of the lines of every instance but the largest of its cluster (no line twice).

Function pass (product only): a function's body is its tokens from the first "(" (name dropped).
  dup_functions_same_body.tsv   bodies equal exactly (>= 8 tokens) or after renaming (>= 25 tokens), in two or more places
  dup_functions_same_name.tsv   one row per name (case and leading underscores ignored) defined in two or more files:
                                definitions, distinct bodies, near-identical groups (difflib ratio >= 0.8 on exact tokens)
  dup_functions_defs.tsv        every definition, of every name (path, lines, tokens, body hashes, near group) for opening
  dup_helpers.tsv, dup_helpers_defs.tsv   definitions whose name matches a helper family (HELPERS below): per family and each one

Module pass (product only): for every pair of files of one language with >= 300 tokens each, the share of renamed
  12-token windows (and exact ones) of the smaller file found in the other, and the shared function names.

Writes DIR/dup_summary.json, dup_clusters_<group>_<mode>.json, dup_clusters_top.txt, the function tables, dup_modules.tsv, and per
group dup_lines_<group>.json (duplicated lines per file), dup_file_pairs_<group>.tsv, dup_low_variety_<group>.tsv.
"""
import argparse
import ast
import bisect
import difflib
import hashlib
import io
import json
import keyword
import os
import re
import sys
import tokenize
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import files as files_mod  # noqa: E402

DATA_MIN = 30
PLACE = {"I": "ID", "S": "STR", "N": "NUM", "T": "TPL", "R": "RE"}


# ---------------------------------------------------------------- tokenising

def py_record(path, cls, src):
    rec = {"path": path, "cls": cls, "k": [], "v": [], "l": [], "fn": [], "imp": [], "data": []}
    try:
        tree = ast.parse(src)
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (SyntaxError, tokenize.TokenError, ValueError) as e:
        rec["err"] = str(e)
        return rec
    doc = []   # (start, end) positions of docstring expressions
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            b = node.body[0]
            if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str):
                doc.append(((b.lineno, b.col_offset), (b.end_lineno, b.end_col_offset)))
    doc.sort()
    doc_starts = [d[0] for d in doc]

    def in_doc(pos):
        i = bisect.bisect_right(doc_starts, pos) - 1
        return i >= 0 and pos < doc[i][1]

    pos = []
    after_doc = False
    for t in toks:
        tt = t.type
        if tt in (tokenize.COMMENT, tokenize.NL, tokenize.ENCODING, tokenize.ENDMARKER):
            continue
        if in_doc(t.start):
            after_doc = True
            continue
        if tt == tokenize.NEWLINE:
            if after_doc:
                after_doc = False
                continue
            kind, val = "P", "\\n"
        elif tt == tokenize.INDENT:
            kind, val = "P", "<IN>"
        elif tt == tokenize.DEDENT:
            kind, val = "P", "<DE>"
        elif tt == tokenize.NAME:
            kind, val = ("K" if keyword.iskeyword(t.string) else "I"), t.string
        elif tt == tokenize.NUMBER:
            kind, val = "N", t.string
        elif tt == tokenize.STRING or tokenize.tok_name[tt] in ("FSTRING_MIDDLE", "TSTRING_MIDDLE"):
            kind, val = "S", t.string
        else:
            kind, val = "P", t.string
        after_doc = False
        rec["k"].append(kind)
        rec["v"].append(val)
        # A DEDENT is reported at the next statement: give it the line of the token before it, so an instance ends where its code ends.
        rec["l"].append(rec["l"][-1] if tt == tokenize.DEDENT and rec["l"] else t.start[0])
        pos.append(t.start)

    def span(node):
        a = bisect.bisect_left(pos, (node.lineno, node.col_offset))
        b = bisect.bisect_left(pos, (node.end_lineno, node.end_col_offset)) - 1
        return a, b

    def has_fn(node):
        return any(isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) for n in ast.walk(node))

    def visit(node, parent, in_data):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a, b = span(node)
            rec["fn"].append([node.name, a, b, node.lineno, node.end_lineno, "method" if isinstance(parent, ast.ClassDef) else "decl"])
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            rec["imp"].append(list(span(node)))
        elif not in_data and isinstance(node, (ast.List, ast.Dict, ast.Set, ast.Tuple)) and hasattr(node, "end_lineno"):
            a, b = span(node)
            if b - a + 1 >= DATA_MIN and not has_fn(node):
                rec["data"].append([a, b])
                in_data = True
        for child in ast.iter_child_nodes(node):
            visit(child, node, in_data)

    visit(tree, None, False)
    rec["fn"].sort(key=lambda f: (f[1], -f[2]))
    rec["imp"].sort()
    rec["data"].sort()
    return rec


def load_records(data, root, rows):
    recs = []
    js = {}
    jp = os.path.join(data, "dup_js_tokens.jsonl")
    if os.path.exists(jp):
        with open(jp, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                js[r["path"]] = r
    for r in rows:
        p = r["path"]
        if p.endswith(".py"):
            with open(os.path.join(root, p), encoding="utf-8", errors="replace") as fh:
                rec = py_record(p, r["cls"], fh.read())
            rec["lang"] = "py"
        elif p.endswith((".js", ".mjs", ".cjs")):
            if p not in js:
                raise SystemExit(f"{p}: not in dup_js_tokens.jsonl; run dup_js_tokens.mjs first")
            rec = js[p]
            rec["lang"] = "js"
        else:
            continue
        rec["row"] = r
        recs.append(rec)
    return recs


GROUPS = {"js": ("js", ("js",)), "py": ("py", ("py",)), "tjs": ("js", ("tjs", "tbrowser")), "tpy": ("py", ("tpy", "tbrowser"))}


def group_of(rec):
    for g, (lang, classes) in GROUPS.items():
        if rec["lang"] == lang and rec["cls"] in classes:
            return g
    return None


class Vocab:
    def __init__(self):
        self.ids = {}

    def __call__(self, key):
        i = self.ids.get(key)
        if i is None:
            i = self.ids[key] = len(self.ids) + 1
        return i


def sequences(recs, mode, vocab):
    """Per record a list of ints; a masked token gets a unique negative id."""
    out = []
    mask_id = 0
    for rec in recs:
        k, v = rec["k"], rec["v"]
        if mode == "exact":
            seq = [vocab((a, b)) for a, b in zip(k, v)]
        else:
            seq = [vocab(PLACE[a]) if a in PLACE else vocab((a, b)) for a, b in zip(k, v)]
        spans = list(rec["imp"]) + (list(rec["data"]) if mode == "renamed" else [])
        for a, b in spans:
            for i in range(a, b + 1):
                mask_id -= 1
                seq[i] = mask_id
        out.append(seq)
    return out


# ---------------------------------------------------------------- window pass

def find_pairs(seqs, W, stats):
    first = {}
    dups = defaultdict(list)
    for fi, seq in enumerate(seqs):
        n = len(seq)
        if n < W:
            continue
        last_mask = -1
        for i in range(min(W - 1, n)):
            if seq[i] < 0:
                last_mask = i
        for i in range(n - W + 1):
            j = i + W - 1
            if seq[j] < 0:
                last_mask = j
            if last_mask >= i:
                continue
            key = hash(tuple(seq[i:j + 1]))
            code = (fi << 24) | i
            if key in first:
                dups[key].append(code)
            else:
                first[key] = code
    stats["windows"] = len(first) + sum(len(x) for x in dups.values())
    stats["windows_repeated"] = sum(len(x) + 1 for x in dups.values())
    pairs = []
    big = 0
    for key in sorted(dups, key=lambda k: first[k]):
        members = [first[key]] + dups[key]
        if len(members) > 1500:
            big += 1
            members = members[:1500]
        info = []
        for code in members:
            fi, i = code >> 24, code & 0xFFFFFF
            prev = seqs[fi][i - 1] if i > 0 else None
            info.append((fi, i, prev))
        for x in range(len(info)):
            f1, i1, p1 = info[x]
            s1 = seqs[f1]
            for y in range(x + 1, len(info)):
                f2, i2, p2 = info[y]
                if p1 is not None and p2 is not None and p1 == p2 and p1 > 0:
                    continue
                if f1 == f2 and abs(i1 - i2) < W:
                    continue
                s2 = seqs[f2]
                if s1[i1:i1 + W] != s2[i2:i2 + W]:
                    continue  # hash collision
                n1, n2 = len(s1), len(s2)
                limit = min(n1 - i1, n2 - i2)
                if f1 == f2:
                    limit = min(limit, abs(i1 - i2))
                m = W
                while m < limit and s1[i1 + m] == s2[i2 + m] and s1[i1 + m] > 0:
                    m += 1
                pairs.append((f1, i1, f2, i2, m))
    stats["buckets_capped"] = big
    stats["pairs_raw"] = len(pairs)
    return pairs


def variety(seq, a, n):
    if n < 7:
        return 1.0
    grams = {tuple(seq[i:i + 6]) for i in range(a, a + n - 5)}
    return len(grams) / (n - 5)


class UF:
    def __init__(self):
        self.p = []

    def add(self):
        self.p.append(len(self.p))
        return len(self.p) - 1

    def find(self, x):
        p = self.p
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            if a > b:
                a, b = b, a
            self.p[b] = a


def cluster(recs, seqs, pairs, min_variety, stats):
    kept = []
    dropped = 0
    for f1, i1, f2, i2, m in pairs:
        if min_variety and variety(seqs[f1], i1, m) < min_variety:
            dropped += 1
            ra, rb = recs[f1], recs[f2]
            stats.setdefault("_low", []).append((round(variety(seqs[f1], i1, m), 3), m, ra["path"], ra["l"][i1], ra["l"][i1 + m - 1],
                                                 rb["path"], rb["l"][i2], rb["l"][i2 + m - 1]))
            continue
        kept.append((f1, i1, f2, i2, m))
    stats["pairs_low_variety"] = dropped
    stats["pairs"] = len(kept)
    uf = UF()
    node = {}

    def nid(f, a, b):
        key = (f, a, b)
        if key not in node:
            node[key] = uf.add()
        return node[key]

    for f1, i1, f2, i2, m in kept:
        uf.union(nid(f1, i1, i1 + m), nid(f2, i2, i2 + m))
    byfile = defaultdict(list)
    for (f, a, b), n in node.items():
        byfile[f].append((a, b, n))
    for f in byfile:
        iv = sorted(byfile[f])
        for x in range(len(iv)):
            a1, b1, n1 = iv[x]
            for y in range(x + 1, len(iv)):
                a2, b2, n2 = iv[y]
                if a2 >= b1:
                    break
                ov = min(b1, b2) - a2
                if ov * 2 > min(b1 - a1, b2 - a2):
                    uf.union(n1, n2)
    comp = defaultdict(list)
    for (f, a, b), n in node.items():
        comp[uf.find(n)].append((f, a, b))
    clusters = []
    for members in comp.values():
        members.sort()
        inst = []
        for f, a, b in members:
            if inst and inst[-1][0] == f and a < inst[-1][2]:
                inst[-1][2] = max(inst[-1][2], b)
            else:
                inst.append([f, a, b])
        rows = []
        for f, a, b in inst:
            rec = recs[f]
            lines = sorted(set(rec["l"][a:b]))
            names = [fn[0] for fn in rec["fn"] if fn[1] < b and fn[2] >= a][:6]
            rows.append({"path": rec["path"], "l1": lines[0], "l2": lines[-1], "tokens": b - a, "lines": len(lines),
                         "main_owned": rec["row"]["main_owned"], "churn30": rec["row"]["churn30"], "funcs": names,
                         "_f": f, "_lines": lines})
        rows.sort(key=lambda r: (-r["lines"], -r["tokens"], r["path"], r["l1"]))
        total = sum(r["lines"] for r in rows)
        f0, a0, b0 = inst[0]
        clusters.append({"instances": rows, "n": len(rows), "files": len({r["path"] for r in rows}),
                         "tokens_max": max(r["tokens"] for r in rows), "tokens_total": sum(r["tokens"] for r in rows),
                         "lines_total": total, "lines_max": rows[0]["lines"], "redundant": total - rows[0]["lines"],
                         "variety": round(variety(seqs[f0], a0, b0 - a0), 3)})
    clusters.sort(key=lambda c: (-c["redundant"], -c["tokens_total"], c["instances"][0]["path"], c["instances"][0]["l1"]))
    return clusters


def totals(recs, clusters):
    dup = defaultdict(set)
    red = defaultdict(set)
    cross = defaultdict(set)
    for c in clusters:
        for n, r in enumerate(c["instances"]):
            dup[r["_f"]].update(r["_lines"])
            if c["files"] > 1:
                cross[r["_f"]].update(r["_lines"])
            if n:
                red[r["_f"]].update(r["_lines"])
    # A line kept as the largest instance of one cluster may be redundant in another: redundant_union counts it once.
    lines_all = sum(r["row"]["lines"] for r in recs)
    code = sum(len(set(r["l"])) for r in recs)
    d = sum(len(s) for s in dup.values())
    return {"files": len(recs), "lines": lines_all, "code_lines": code, "tokens": sum(len(r["k"]) for r in recs),
            "clusters": len(clusters), "duplicated_lines": d, "pct_of_lines": round(100.0 * d / max(lines_all, 1), 2),
            "pct_of_code_lines": round(100.0 * d / max(code, 1), 2),
            "redundant_sum": sum(c["redundant"] for c in clusters), "redundant_union": sum(len(s) for s in red.values()),
            "files_with_duplicates": len(dup), "clusters_in_one_file": sum(1 for c in clusters if c["files"] == 1),
            "duplicated_lines_in_clusters_across_files": sum(len(s) for s in cross.values())}, dup


def strip(clusters):
    out = []
    for i, c in enumerate(clusters):
        c = dict(c)
        c["id"] = i + 1
        c["instances"] = [dict({k: v for k, v in r.items() if not k.startswith("_")}, _l=r["_lines"]) for r in c["instances"]]
        out.append(c)
    return out


def write_group_extras(data, g, grecs, res, covered, lowv):
    """dup_lines_<g>.json (duplicated lines per file and pass), dup_file_pairs_<g>.tsv (lines two files share, either pass;
    a file paired with itself is duplication inside it), dup_low_variety_<g>.tsv (renamed pairs dropped as repeated shapes)."""
    lines = {}
    for mode in ("exact", "renamed"):
        for f, s in covered[mode].items():
            lines.setdefault(grecs[f]["path"], {})[mode] = sorted(s)
    with open(os.path.join(data, f"dup_lines_{g}.json"), "w", encoding="utf-8") as fh:
        json.dump(lines, fh, sort_keys=True)
    row = {r["path"]: r["row"] for r in grecs}
    pair = defaultdict(lambda: [set(), set(), 0])
    for mode in ("exact", "renamed"):
        for c in res[mode]["clusters"]:
            by = defaultdict(set)
            for i in c["instances"]:
                by[i["path"]].update(i["_l"])
            names = sorted(by)
            for x in range(len(names)):
                for y in range(x, len(names)):
                    a, b = names[x], names[y]
                    if a == b and c["n"] - sum(1 for i in c["instances"] if i["path"] != a) < 2:
                        continue
                    p = pair[(a, b)]
                    p[0].update(by[a])
                    p[1].update(by[b])
                    p[2] += 1
    rows = []
    for (a, b), (la, lb, n) in pair.items():
        rows.append((a, b, len(la), len(lb), min(len(la), len(lb)) if a != b else len(la), n, row[a]["lines"], row[b]["lines"],
                     row[a]["main_owned"], row[b]["main_owned"], row[a]["churn30"], row[b]["churn30"]))
    rows.sort(key=lambda r: (-r[4], r[0], r[1]))
    with open(os.path.join(data, f"dup_file_pairs_{g}.tsv"), "w", encoding="utf-8") as fh:
        fh.write("file_a\tfile_b\tdup_lines_a\tdup_lines_b\tshared(min; whole for one file)\tclusters\tlines_a\tlines_b\tmain_a\tmain_b\tchurn30_a\tchurn30_b\n")
        for r in rows:
            fh.write("\t".join(map(str, r)) + "\n")
    with open(os.path.join(data, f"dup_low_variety_{g}.tsv"), "w", encoding="utf-8") as fh:
        fh.write("variety\ttokens\tfile_a\tfirst_a\tlast_a\tfile_b\tfirst_b\tlast_b\n")
        for r in sorted(lowv, key=lambda r: (-r[1], r[2], r[3], r[5], r[6])):
            fh.write("\t".join(map(str, r)) + "\n")
    for mode in ("exact", "renamed"):
        for c in res[mode]["clusters"]:
            for i in c["instances"]:
                i.pop("_l", None)


# ---------------------------------------------------------------- function pass

# Small helpers that are often written again per module; the pattern is matched on the name, lower case, outer underscores dropped.
HELPERS = [
    ("escape", r"^(esc|escape|esc_?html|escape_?html|escape_?attr|esc_?attr|html_?escape|escape_?xml|escape_?reg_?exp?|esc_?re|quote_?attr)$"),
    ("clamp", r"^clamp\w*$"),
    ("debounce", r"^(debounce\w*|throttle\w*|raf_?throttle|coalesce\w*)$"),
    ("format", r"^(fmt\w*|format\w*|pretty\w*|human\w*|plural\w*|capitali[sz]e\w*|title_?case|round_?to|sig_?fig\w*|to_?precision)$"),
    ("equal", r"^(deep_?equal|is_?equal|equal|eq|shallow_?equal|arrays?_?equal|same_?\w*|stable_?stringify|canonical_?json|norm)$"),
    ("typecheck", r"^(is_?object|is_?plain_?object|is_?obj|is_?num|is_?number|finite|is_?finite\w*|is_?string|is_?str|is_?int\w*|is_?array|is_?record|is_?bool)$"),
    ("element", r"^(el|h|elt|mk|make|node|tag|create_?(el|element|node|button|option|icon|svg)\w*|svg_?el|qs|qsa|q|by_?id|opt|option|button|btn|icon|span|div)$"),
    ("http", r"^(post_?json|get_?json|fetch_?json|json_?fetch|post|api|api_?(get|post|fetch)|request_?json|send_?json|fetch_?with\w*)$"),
    ("atomic_write", r"^(atomic\w*|write_?atomic\w*|\w*atomic_?write\w*|fsync\w*|write_?json\w*|save_?json\w*|replace_?file|write_?text_?atomic)$"),
    ("safe_path", r"^(safe_?join|\w*safe_?path\w*|is_?within\w*|within|under_?root|resolve_?under|is_?inside|contained\w*)$"),
    ("clock", r"^(now|utc_?now|now_?iso|iso_?now|stamp|timestamp|ts)$"),
    ("refuse", r"^(bad|err|fail|refuse|json_?error|error_?response|error_?frame|json_?err)$"),
    ("collection", r"^(uniq\w*|unique|sum|mean|median|range|pick|omit|clone|deep_?clone|copy|noop|identity|sleep|delay|next_?tick|lerp)$"),
]


def canon(name):
    return name.strip("_").lower()


def digest(seq):
    return hashlib.sha1(",".join(map(str, seq)).encode()).hexdigest()[:12]


def functions(recs, ex, rn):
    out = []
    for fi, rec in enumerate(recs):
        v = rec["v"]
        for name, a, b, l1, l2, kind in rec["fn"]:
            s = a
            if kind in ("decl", "method") or v[a] in ("function", "def", "async"):
                while s <= b and v[s] != "(":
                    s += 1
                if s > b:
                    s = a
            body_e = ex[fi][s:b + 1]
            body_r = rn[fi][s:b + 1]
            out.append({"name": name, "canon": canon(name), "path": rec["path"], "l1": l1, "l2": l2, "kind": kind,
                        "tokens": len(body_e), "lines": len(set(rec["l"][a:b + 1])), "he": digest(body_e), "hr": digest(body_r),
                        "_e": body_e, "main_owned": rec["row"]["main_owned"], "churn30": rec["row"]["churn30"], "lang": rec["lang"]})
    return out


def near_groups(defs, threshold=0.8, cap=60):
    """Single-link groups of near-identical bodies among the definitions of one name."""
    ds = defs[:cap]
    n = len(ds)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(n):
        a = ds[i]["_e"]
        for j in range(i + 1, n):
            if find(i) == find(j):
                continue
            b = ds[j]["_e"]
            la, lb = len(a), len(b)
            if min(la, lb) < 0.6 * max(la, lb) or max(la, lb) > 3000:
                continue
            if ds[i]["he"] == ds[j]["he"]:
                same = True
            else:
                sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
                same = sm.real_quick_ratio() >= threshold and sm.quick_ratio() >= threshold and sm.ratio() >= threshold
            if same:
                parent[find(j)] = find(i)
    groups = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(ds[i])
    return [g for g in groups.values() if len(g) > 1]


def function_tables(data, fns):
    key = lambda d: (d["path"], d["l1"], d["name"])
    # same body
    rows = []
    for mode, h, mn in (("exact", "he", 8), ("renamed", "hr", 25)):
        groups = defaultdict(list)
        for d in fns:
            if d["tokens"] >= mn:
                groups[(d["lang"], d[h])].append(d)
        for (lang, hh), g in groups.items():
            if len(g) < 2:
                continue
            if mode == "renamed" and len({d["he"] for d in g}) == 1:
                continue  # already an exact row
            g.sort(key=key)
            lines = sum(d["lines"] for d in g)
            rows.append((mode, lang, len(g), len({d["path"] for d in g}), g[0]["tokens"], lines, lines - max(d["lines"] for d in g),
                         ",".join(sorted({d["name"] for d in g}))[:120], " ".join(f'{d["path"]}:{d["l1"]}-{d["l2"]}' for d in g[:12])))
    rows.sort(key=lambda r: (-r[6], -r[2], r[0], r[8]))
    with open(os.path.join(data, "dup_functions_same_body.tsv"), "w", encoding="utf-8") as fh:
        fh.write("mode\tlang\tdefs\tfiles\ttokens\tlines_total\tredundant\tnames\twhere(first 12)\n")
        for r in rows:
            fh.write("\t".join(map(str, r)) + "\n")
    same_body = rows
    # same name
    byname = defaultdict(list)
    for d in fns:
        byname[(d["lang"], d["canon"])].append(d)
    rows = []
    defs_out = []
    for (lang, name), g in byname.items():
        if len({d["path"] for d in g}) < 2:
            for d in g:
                defs_out.append((lang, name, d["name"], d["path"], d["l1"], d["l2"], d["kind"], d["tokens"], d["lines"], d["he"], d["hr"],
                                 0, d["main_owned"], d["churn30"]))
            continue
        g.sort(key=key)
        near = near_groups(g)
        red = sum(sum(d["lines"] for d in grp) - max(d["lines"] for d in grp) for grp in near)
        in_near = sum(len(grp) for grp in near)
        gid = {}
        for n, grp in enumerate(sorted(near, key=lambda grp: key(grp[0]))):
            for d in grp:
                gid[id(d)] = n + 1
        toks = sorted(d["tokens"] for d in g)
        rows.append((lang, name, len(g), len({d["path"] for d in g}), len({d["he"] for d in g}), len({d["hr"] for d in g}),
                     len(near), in_near, toks[len(toks) // 2], sum(d["lines"] for d in g), red))
        for d in g:
            defs_out.append((lang, name, d["name"], d["path"], d["l1"], d["l2"], d["kind"], d["tokens"], d["lines"], d["he"], d["hr"],
                             gid.get(id(d), 0), d["main_owned"], d["churn30"]))
    rows.sort(key=lambda r: (-r[10], -r[7], r[0], r[1]))
    with open(os.path.join(data, "dup_functions_same_name.tsv"), "w", encoding="utf-8") as fh:
        fh.write("lang\tname\tdefs\tfiles\texact_bodies\trenamed_bodies\tnear_groups\tdefs_in_near_groups\tmedian_tokens\tlines_total\tredundant\n")
        for r in rows:
            fh.write("\t".join(map(str, r)) + "\n")
    defs_out.sort()
    with open(os.path.join(data, "dup_functions_defs.tsv"), "w", encoding="utf-8") as fh:
        fh.write("lang\tcanon\tname\tpath\tl1\tl2\tkind\ttokens\tlines\thash_exact\thash_renamed\tnear_group\tmain_owned\tchurn30\n")
        for r in defs_out:
            fh.write("\t".join(map(str, r)) + "\n")
    fam_rows = []
    fam_sum = []
    for fam, pattern in HELPERS:
        rx = re.compile(pattern)
        for lang in ("js", "py"):
            g = sorted((d for d in fns if d["lang"] == lang and rx.match(d["canon"])), key=key)
            if not g:
                continue
            fam_sum.append((fam, lang, len(g), len({d["path"] for d in g}), len({d["he"] for d in g}), len({d["hr"] for d in g}),
                            sum(d["lines"] for d in g), ",".join(sorted({d["name"] for d in g}))[:200]))
            for d in g:
                fam_rows.append((fam, lang, d["name"], d["path"], d["l1"], d["l2"], d["tokens"], d["lines"], d["he"], d["hr"], d["main_owned"], d["churn30"]))
    with open(os.path.join(data, "dup_helpers.tsv"), "w", encoding="utf-8") as fh:
        fh.write("family\tlang\tdefs\tfiles\texact_bodies\trenamed_bodies\tlines_total\tnames\n")
        for r in fam_sum:
            fh.write("\t".join(map(str, r)) + "\n")
    with open(os.path.join(data, "dup_helpers_defs.tsv"), "w", encoding="utf-8") as fh:
        fh.write("family\tlang\tname\tpath\tl1\tl2\ttokens\tlines\thash_exact\thash_renamed\tmain_owned\tchurn30\n")
        for r in fam_rows:
            fh.write("\t".join(map(str, r)) + "\n")
    res = {}
    for lang in ("js", "py"):
        sn = [r for r in rows if r[0] == lang]
        sb = [r for r in same_body if r[1] == lang]
        res[lang] = {"functions": sum(1 for d in fns if d["lang"] == lang),
                     "names_in_two_or_more_files": len(sn), "names_with_near_group": sum(1 for r in sn if r[6]),
                     "same_name_near_redundant_lines": sum(r[10] for r in sn),
                     "same_body_exact_groups": sum(1 for r in sb if r[0] == "exact"),
                     "same_body_exact_redundant_lines": sum(r[6] for r in sb if r[0] == "exact"),
                     "same_body_renamed_groups": sum(1 for r in sb if r[0] == "renamed"),
                     "same_body_renamed_redundant_lines": sum(r[6] for r in sb if r[0] == "renamed")}
    return res


# ---------------------------------------------------------------- module pass

def shingles(seq, n=12):
    out = set()
    last_mask = -1
    for i in range(len(seq)):
        if seq[i] < 0:
            last_mask = i
        if i >= n - 1 and last_mask <= i - n:
            out.add(hash(tuple(seq[i - n + 1:i + 1])))
    return out


def module_table(data, recs, ex, rn):
    rows = []
    for lang in ("js", "py"):
        idx = [i for i, r in enumerate(recs) if r["lang"] == lang and len(r["k"]) >= 300]
        sr = {i: shingles(rn[i]) for i in idx}
        se = {i: shingles(ex[i]) for i in idx}
        names = {i: {canon(f[0]) for f in recs[i]["fn"]} for i in idx}
        for x in range(len(idx)):
            a = idx[x]
            for y in range(x + 1, len(idx)):
                b = idx[y]
                small = min(len(sr[a]), len(sr[b]))
                if not small:
                    continue
                cr = len(sr[a] & sr[b]) / small
                if cr < 0.3:
                    continue
                ce = len(se[a] & se[b]) / max(min(len(se[a]), len(se[b])), 1)
                shared = names[a] & names[b]
                nm = len(shared) / max(min(len(names[a]), len(names[b])), 1)
                ra, rb = recs[a], recs[b]
                rows.append((lang, round(cr, 3), round(ce, 3), round(nm, 3), len(shared), ra["path"], ra["row"]["lines"], rb["path"], rb["row"]["lines"],
                             min(ra["row"]["lines"], rb["row"]["lines"]), ra["row"]["main_owned"], rb["row"]["main_owned"],
                             ra["row"]["churn30"], rb["row"]["churn30"]))
    rows.sort(key=lambda r: (-r[1] * r[9], r[5], r[7]))
    with open(os.path.join(data, "dup_modules.tsv"), "w", encoding="utf-8") as fh:
        fh.write("lang\trenamed_share\texact_share\tname_share\tshared_names\tfile_a\tlines_a\tfile_b\tlines_b\tlines_smaller\tmain_a\tmain_b\tchurn30_a\tchurn30_b\n")
        for r in rows:
            fh.write("\t".join(map(str, r)) + "\n")
    return {"pairs_renamed_share_ge_0.3": len(rows), "pairs_renamed_share_ge_0.5": sum(1 for r in rows if r[1] >= 0.5)}


# ---------------------------------------------------------------- self test

PLANT_PY_A = '''"""Module A."""
import os
import json


def load_table(path, limit):
    """Read a table."""
    rows = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh):
            if n >= limit:
                break
            parts = line.rstrip().split(",")
            if len(parts) < 3 or not parts[0]:
                continue
            key, value, weight = parts[0], float(parts[1]), int(parts[2])
            if weight > 0 and value == value:
                rows.append({"key": key, "value": value * weight, "rank": len(rows) + 1})
    rows.sort(key=lambda r: (-r["value"], r["key"]))
    return rows[:limit]


def alpha(x):
    return x + 1
'''
PLANT_PY_UNRELATED = '''import re


class Walker:
    def __init__(self, root):
        self.root = root
        self.seen = set()

    def walk(self, node, depth=0):
        if id(node) in self.seen or depth > 40:
            return []
        self.seen.add(id(node))
        found = [node] if re.match(r"^x", getattr(node, "name", "")) else []
        for child in getattr(node, "children", ()):
            found.extend(self.walk(child, depth + 1))
        return found


def gamma(values):
    total = 0.0
    for v in values:
        total += v * v if v > 0 else -v
    while total > 100:
        total /= 3
    return total
'''
PLANT_PY_TABLE = "TABLE_%s = [\n" + "".join('    {"name": "n%d", "kind": "k", "size": %d, "on": True},\n' % (i, i) for i in range(30)) + "]\n"
PLANT_JS_A = '''import { a } from './x.js';
// a comment that must not count
export function drawRows(host, rows, opts) {
    const frag = document.createDocumentFragment();
    for (let i = 0; i < rows.length; i++) {
        const row = rows[i];
        if (!row || row.hidden) continue;
        const tr = document.createElement('tr');
        tr.className = i % 2 ? 'odd' : 'even';
        for (const key of opts.columns) {
            const td = document.createElement('td');
            td.textContent = row[key] === undefined ? '' : String(row[key]);
            if (opts.numeric.has(key)) td.classList.add('num');
            tr.appendChild(td);
        }
        frag.appendChild(tr);
    }
    host.replaceChildren(frag);
    return rows.length;
}
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
'''
PLANT_JS_UNRELATED = '''export class Queue {
    constructor(limit) { this.limit = limit; this.items = []; this.waiting = new Map(); }
    push(item) {
        if (this.items.length >= this.limit) throw new Error('full');
        this.items.push(item);
        const w = this.waiting.get(item.kind);
        if (w) { this.waiting.delete(item.kind); w(item); }
    }
    async take(kind, ms) {
        const at = this.items.findIndex((x) => x.kind === kind);
        if (at >= 0) return this.items.splice(at, 1)[0];
        return await new Promise((resolve, reject) => {
            this.waiting.set(kind, resolve);
            setTimeout(() => reject(new Error('timeout')), ms);
        });
    }
}
'''
PLANT_JS_TABLE = "export const T%s = [\n" + "".join("    { name: 'n%d', kind: 'k', size: %d, on: true },\n" % (i, i) for i in range(30)) + "];\n"


def renamed_copy(src, pairs):
    for a, b in pairs:
        src = src.replace(a, b)
    return src


def plant(d):
    src = os.path.join(d, "src")
    tree = {
        "p/a.py": PLANT_PY_A,
        "p/b.py": "import sys\n\n\ndef beta(y):\n    return y * 2\n\n" + PLANT_PY_A.split("\n\n\n")[1] + "\n",          # exact copy of load_table
        "p/c.py": renamed_copy(PLANT_PY_A, [("load_table", "read_grid"), ("rows", "items"), ("parts", "cells"), ("weight", "mass"),
                                             ("limit", "cap"), ('"key"', '"id"'), ('"value"', '"amount"'), ("alpha", "delta")]),
        "p/d.py": PLANT_PY_UNRELATED,                                                                              # negative control
        "p/t1.py": PLANT_PY_TABLE % "ONE",
        "p/t2.py": (PLANT_PY_TABLE % "TWO").replace('"n', '"m'),                                                   # data table: masked when renamed
        "j/a.js": PLANT_JS_A,
        "j/b.js": "export const one = 1;\n" + PLANT_JS_A.split("\n", 2)[2],
        "j/c.js": renamed_copy(PLANT_JS_A, [("drawRows", "paintList"), ("rows", "items"), ("row", "item"), ("frag", "piece"), ("opts", "o"),
                                             ("'odd'", "'a'"), ("'even'", "'b'"), ("clamp", "bound")]),
        "j/d.js": PLANT_JS_UNRELATED,
        "j/t1.js": PLANT_JS_TABLE % "1",
        "j/t2.js": (PLANT_JS_TABLE % "2").replace("'n", "'m"),
    }
    with open(os.path.join(d, "files.tsv"), "w", encoding="utf-8") as fh:
        fh.write("path\tcls\tlines\tmain_owned\thot\tchurn30\tbranch_changed\n")
        for p in sorted(tree):
            full = os.path.join(src, p)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as out:
                out.write(tree[p])
            fh.write(f"{p}\t{'py' if p.endswith('.py') else 'js'}\t{tree[p].count(chr(10))}\t1\t0\t0\t0\n")
    print(f"planted {len(tree)} files in {d}")


def check_plant(result, fn_res):
    def files_in(group, mode):
        return [sorted(i["path"] for i in c["instances"]) for c in result[group][mode]["clusters"]]

    problems = []
    for g, d in (("py", "p"), ("js", "j")):
        ext = ".py" if g == "py" else ".js"
        want_exact = [[f"{d}/a{ext}", f"{d}/b{ext}"]]
        want_renamed = [[f"{d}/a{ext}", f"{d}/b{ext}", f"{d}/c{ext}"]]
        got_e, got_r = files_in(g, "exact"), files_in(g, "renamed")
        # the exact pass must find the copy (a, b) and the identical-but-for-names table only if exact; tables differ, so not
        if want_exact[0] not in got_e:
            problems.append(f"{g} exact: planted copy a/b not found: {got_e}")
        if any(f"{d}/c{ext}" in c or f"{d}/d{ext}" in c for c in got_e):
            problems.append(f"{g} exact: renamed copy or negative control reported: {got_e}")
        if want_renamed[0] not in got_r:
            problems.append(f"{g} renamed: planted a/b/c not found: {got_r}")
        if any(f"{d}/d{ext}" in c for c in got_r):
            problems.append(f"{g} renamed: negative control reported: {got_r}")
        if any(f"{d}/t1{ext}" in c for c in got_r):
            problems.append(f"{g} renamed: data table reported: {got_r}")
        for c in result[g]["exact"]["clusters"]:
            for i in c["instances"]:
                if i["path"] == f"{d}/a{ext}":
                    want = (6, 20) if g == "py" else (3, 21)   # b.js also holds the one-line clamp after the function
                    if (i["l1"], i["l2"]) != want:
                        problems.append(f"{g} exact: a{ext} lines {i['l1']}-{i['l2']}, wanted {want[0]}-{want[1]}")
    for p in problems:
        print("SELFTEST FAIL:", p)
    print("SELFTEST", "FAILED" if problems else "ok: planted exact copy, renamed copy found; unrelated file and data table not reported; line ranges exact")
    return 1 if problems else 0


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--root")
    ap.add_argument("--exact-window", type=int, default=50)
    ap.add_argument("--renamed-window", type=int, default=70)
    ap.add_argument("--min-variety", type=float, default=0.2)
    ap.add_argument("--plant")
    ap.add_argument("--check-plant", action="store_true")
    ap.add_argument("--product-only", action="store_true")
    a = ap.parse_args()
    if a.plant:
        plant(a.plant)
        return 0
    if not a.data:
        ap.error("--data is required")
    data = a.data
    root = a.root or os.path.join(data, "src")
    rows = files_mod.load(data)
    recs = load_records(data, root, rows)
    errors = [(r["path"], r["err"]) for r in recs if r.get("err")]
    summary = {"params": {"exact_window": a.exact_window, "renamed_window": a.renamed_window, "min_variety": a.min_variety,
                          "data_literal_min_tokens": DATA_MIN}, "parse_errors": errors, "groups": {}}
    result = {}
    top = []
    for g in GROUPS:
        if a.product_only and g.startswith("t"):
            continue
        grecs = [r for r in recs if group_of(r) == g]
        if not grecs:
            continue
        result[g] = {}
        summary["groups"][g] = {}
        covered = {}
        lowv = []
        windows = {}
        for mode, W, mv in (("exact", a.exact_window, 0.0), ("renamed", a.renamed_window, a.min_variety)):
            vocab = Vocab()
            seqs = sequences(grecs, mode, vocab)
            stats = {}
            pairs = find_pairs(seqs, W, stats)
            clusters = cluster(grecs, seqs, pairs, mv, stats)
            tot, dup = totals(grecs, clusters)
            lowv.extend(stats.pop("_low", []))
            tot.update(stats)
            tot["masked_tokens"] = sum(1 for s in seqs for t in s if t < 0)
            covered[mode] = dup
            out = strip(clusters)
            result[g][mode] = {"totals": tot, "clusters": out}
            summary["groups"][g][mode] = tot
            windows[mode] = W
            top.append(f"== {g} {mode} window={W}: {json.dumps(tot, sort_keys=True)}")
            for c in out[:150]:
                top.append(f"  #{c['id']} redundant={c['redundant']} n={c['n']} files={c['files']} tokens_max={c['tokens_max']} lines_max={c['lines_max']} variety={c['variety']}")
                for i in c["instances"][:10]:
                    top.append(f"      {i['path']}:{i['l1']}-{i['l2']} tok={i['tokens']} lines={i['lines']} mo={i['main_owned']} ch={i['churn30']} {','.join(i['funcs'])}")
                if c["n"] > 10:
                    top.append(f"      ... {c['n'] - 10} more")
        write_group_extras(data, g, grecs, result[g], covered, lowv)
        for mode in ("exact", "renamed"):
            with open(os.path.join(data, f"dup_clusters_{g}_{mode}.json"), "w", encoding="utf-8") as fh:
                json.dump({"group": g, "mode": mode, "window": windows[mode], "totals": result[g][mode]["totals"],
                           "clusters": result[g][mode]["clusters"]}, fh, indent=1)
        both = 0
        for f in set(covered["exact"]) | set(covered["renamed"]):
            both += len(covered["exact"].get(f, set()) | covered["renamed"].get(f, set()))
        lines_all = summary["groups"][g]["exact"]["lines"]
        summary["groups"][g]["either"] = {"duplicated_lines": both, "pct_of_lines": round(100.0 * both / max(lines_all, 1), 2),
                                          "pct_of_code_lines": round(100.0 * both / max(summary["groups"][g]["exact"]["code_lines"], 1), 2)}
        top.append(f"== {g} either: {json.dumps(summary['groups'][g]['either'], sort_keys=True)}")
    with open(os.path.join(data, "dup_clusters_top.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(top) + "\n")
    prod = [r for r in recs if group_of(r) in ("js", "py")]
    ex = sequences(prod, "exact", Vocab())
    rn = sequences(prod, "renamed", Vocab())
    fns = functions(prod, ex, rn)
    summary["functions"] = function_tables(data, fns)
    summary["modules"] = module_table(data, prod, ex, rn)
    with open(os.path.join(data, "dup_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, sort_keys=True)
    print(json.dumps(summary, indent=1, sort_keys=True))
    if a.check_plant:
        return check_plant(result, summary["functions"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
