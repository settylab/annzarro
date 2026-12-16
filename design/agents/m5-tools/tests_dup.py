#!/usr/bin/env python3
"""Redundant tests and duplicated test support code: joins tests_py.json and tests_js.json (run tests_py.py and tests_js.mjs first).

    python tests_dup.py --data DATA            -> DATA/tests_counts.tsv, tests_dup_pairs.tsv, tests_dup_clusters.tsv,
                                                  tests_support.tsv, tests_srcread.tsv, tests_dup.json (the totals)
    python tests_dup.py --selftest             -> planted positives and negative controls for each detector, exit 1 on a miss

Reads only DATA (files.tsv, the two JSON files, tests_collect.txt when present, and from DATA/src the recorded durations
annzarro/tests/layers/l1.json, annzarro/tests/browser/durations.json and the manifest annzarro/tests/static/test_names.json).

Detectors (ids are file::name@line):
  a  near-identical bodies. Token 5-shingles, Jaccard. simN: literals folded to one token; simL: literals kept. The test's own
     name (Python def name, Node title) is not part of the body. Bodies under MIN_TOK tokens are left out.
       identical     simL == 1          the same statements with the same literals
       literal-only  simN == 1 > simL   the same statements, other literals: a parametrise candidate
       near          simN >= 0.8      (weak: 0.6 to 0.8, counted only as a sensitivity band)
  b  same target and same assertion. Within a language the key is the assertion's expression text; a pair is reported when the
     smaller test has >= 2 keys, at least CONTAIN of them are in the other test, and the two share a product target, route,
     JS module or selector (or neither names any). Across languages (Node against Python/browser) and across folders the key
     is the asserted literal (string of >= 4 characters, or a number outside 0, 1, 2, -1, 200) with document frequency <= DF_LIT.
  c  tests that read product source as text (static/js, static/css, templates, annzarro/*.py outside tests), with the number
     of behaviour tests that use the module read.
  support  helpers, fixtures and classes defined in test files: by name, by identical body (name folded), and near-identical
     bodies of the same name (Jaccard >= 0.8); top-level statements repeated verbatim across files.
"""
import argparse
import collections
import hashlib
import json
import os
import re
import statistics
import sys

S, N = "\x01S", "\x01N"
K = 5
MIN_TOK = 30
DF_SHINGLE = 60
DF_KEY = 40
DF_LIT = 25
CONTAIN = 0.75
TRIVIAL_ASSERT = re.compile(r"^(r|res|resp|response|rv)\.status(_code)? == \d+$|^(True|False|None)$|^equal\([\w.]+status\w*, \d+\)$")


def h(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


def suite_of(path, cls):
    return {"tpy": "python", "tjs": "node", "tbrowser": "browser"}[cls]


def folder_of(path):
    return os.path.dirname(path)


def body_tokens(lang, tok):
    """The body without the test's own name: literal-kept and literal-folded forms."""
    tok = list(tok)
    if lang == "py":
        for i, t in enumerate(tok[:-1]):
            if t == "def":
                tok[i + 1] = "_"
                break
    else:
        for i, t in enumerate(tok[:8]):
            if t.startswith(S):
                tok[i] = "_"
                break
    kept = tok
    folded = [S if t.startswith(S) else (N if t.startswith(N) else t) for t in tok]
    return kept, folded


def shingles(tok):
    if len(tok) < K:
        return frozenset([hash(tuple(tok))]) if tok else frozenset()
    return frozenset(hash(tuple(tok[i:i + K])) for i in range(len(tok) - K + 1))


def jaccard(a, b):
    if not a or not b:
        return 0.0
    i = len(a & b)
    return i / (len(a) + len(b) - i)


class UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)

    def groups(self):
        g = collections.defaultdict(list)
        for x in self.p:
            g[self.find(x)].append(x)
        return [sorted(v) for v in g.values() if len(v) > 1]


def candidate_pairs(sets, df_cap, min_share):
    """Pairs of indices sharing >= min_share of the smaller set, counted over shingles with document frequency <= df_cap."""
    index = collections.defaultdict(list)
    for i, s in enumerate(sets):
        for x in s:
            index[x].append(i)
    counts = collections.Counter()
    for x, ids in index.items():
        if 1 < len(ids) <= df_cap:
            for a in range(len(ids)):
                ia = ids[a]
                for b in range(a + 1, len(ids)):
                    counts[(ia, ids[b])] += 1
    out = []
    for (i, j), c in counts.items():
        if c >= min_share * min(len(sets[i]), len(sets[j])):
            out.append((i, j))
    # identical sets made only of frequent shingles are still found through their whole-set hash
    whole = collections.defaultdict(list)
    for i, s in enumerate(sets):
        if s:
            whole[hash(s)].append(i)
    seen = set(out)
    for ids in whole.values():
        if 1 < len(ids) <= 400:
            for a in range(len(ids)):
                for b in range(a + 1, len(ids)):
                    if (ids[a], ids[b]) not in seen:
                        out.append((ids[a], ids[b]))
    return out


def load_tests(py, js):
    tests, helpers, stmts, files = [], [], [], []
    for lang, doc in (("py", py), ("js", js)):
        for f in doc["files"]:
            suite = suite_of(f["path"], f["cls"])
            files.append({"path": f["path"], "suite": suite, "folder": folder_of(f["path"]), "lines": f["lines"],
                          "is_test_file": f["is_test_file"], "n_tests": len(f["tests"]),
                          "cases": sum(t.get("cases", 1) for t in f["tests"]), "main_owned": f["main_owned"], "churn30": f["churn30"],
                          "hot": f["hot"], "count2": f.get("count2"), "lang": lang,
                          "nonliteral": sum(1 for t in f["tests"] if not t.get("cases_literal", True)),
                          "test_lines": sum(t["lines"] for t in f["tests"]),
                          "helper_lines": sum(x["lines"] for x in f["helpers"])})
            for t in f["tests"]:
                name = (t.get("class") + "::" if t.get("class") else "") + t["name"]
                kept, folded = body_tokens(lang, t["tok"])
                tests.append({"id": "%s::%s@%d" % (f["path"], name, t["line"]), "file": f["path"], "name": name, "line": t["line"],
                              "lines": t["lines"], "lang": lang, "suite": suite, "folder": folder_of(f["path"]),
                              "kept": kept, "folded": folded, "targets": set(t["targets"]), "routes": set(t.get("routes", [])),
                              "jsmods": set(t.get("jsmods", [])), "sels": set(t.get("sels", [])), "asserts": t["asserts"],
                              "alits": set(t["alits"]), "srcread": t["srcread"], "cases": t.get("cases", 1),
                              "main_owned": f["main_owned"], "churn30": f["churn30"], "helpers": t.get("helpers", []),
                              "args": t.get("args", [])})
            for x in f["helpers"]:
                helpers.append({"file": f["path"], "name": x["name"], "line": x["line"], "lines": x["lines"], "lang": lang,
                                "suite": suite, "fixture": bool(x.get("fixture")), "kind": x.get("kind", "function"),
                                "tok": x["tok"], "main_owned": f["main_owned"], "churn30": f["churn30"],
                                "is_test_file": f["is_test_file"], "klass": x.get("class", "")})
            for x in f["stmts"]:
                hh = x.get("hash") or h(" ".join(x["tok"]))
                stmts.append({"file": f["path"], "name": x["name"], "line": x["line"], "lines": x["lines"], "hash": hh, "lang": lang, "suite": suite})
    return files, tests, helpers, stmts


def modules_of(t):
    """Language-neutral module keys: static/js modules a test uses."""
    mods = set(t["jsmods"])
    if t["lang"] == "js":
        mods |= {x.split(":")[0] for x in t["targets"]}
    return mods


def detect_a(tests):
    idx = [i for i, t in enumerate(tests) if len(t["folded"]) >= MIN_TOK]
    setsN = [shingles(tests[i]["folded"]) for i in idx]
    pairs = candidate_pairs(setsN, DF_SHINGLE, 0.5)
    setsL = {}
    out = []
    for a, b in pairs:
        simN = jaccard(setsN[a], setsN[b])
        if simN < 0.6:
            continue
        i, j = idx[a], idx[b]
        if tests[i]["lang"] != tests[j]["lang"]:
            continue
        for k, ii in ((a, i), (b, j)):
            if k not in setsL:
                setsL[k] = shingles(tests[ii]["kept"])
        simL = jaccard(setsL[a], setsL[b])
        if tests[i]["folded"] == tests[j]["folded"]:
            simN = 1.0
            if tests[i]["kept"] == tests[j]["kept"]:
                simL = 1.0
        elif simN == 1.0:
            simN = 0.999
        if simL == 1.0 and tests[i]["kept"] != tests[j]["kept"]:
            simL = 0.999
        kind = "identical" if simL == 1.0 else ("literal-only" if simN == 1.0 else ("near" if simN >= 0.8 else "weak"))
        out.append({"det": "a", "kind": kind, "a": i, "b": j, "simN": round(simN, 3), "simL": round(simL, 3)})
    return out


def assert_keys(t):
    return {a for a in t["asserts"] if not TRIVIAL_ASSERT.match(a) and len(a) >= 12}


def shared_subject(x, y):
    """What two tests have in common as their subject, or None when they name different things."""
    for key in ("targets", "routes", "sels"):
        c = x[key] & y[key]
        if c:
            return key + ":" + sorted(c)[0]
    c = modules_of(x) & modules_of(y)
    if c:
        return "jsmod:" + sorted(c)[0]
    if not (x["targets"] or x["routes"] or x["sels"] or modules_of(x) or y["targets"] or y["routes"] or y["sels"] or modules_of(y)):
        return "none-named"
    return None


def detect_b(tests):
    out = []
    # b1: same language, assertion expression keys
    keys = [assert_keys(t) for t in tests]
    index = collections.defaultdict(list)
    for i, ks in enumerate(keys):
        for k in ks:
            index[(tests[i]["lang"], k)].append(i)
    counts = collections.Counter()
    for (lang, k), ids in index.items():
        if 1 < len(ids) <= DF_KEY:
            for a in range(len(ids)):
                for b in range(a + 1, len(ids)):
                    counts[(ids[a], ids[b])] += 1
    for (i, j), c in counts.items():
        small = min(len(keys[i]), len(keys[j]))
        if small < 2 or c < 2:
            continue
        inter = len(keys[i] & keys[j])
        cont = inter / small
        if cont < CONTAIN:
            continue
        subj = shared_subject(tests[i], tests[j])
        if subj is None:
            continue
        out.append({"det": "b1", "kind": "same-file" if tests[i]["file"] == tests[j]["file"] else
                    ("cross-folder" if tests[i]["folder"] != tests[j]["folder"] else "cross-file"),
                    "a": i, "b": j, "shared": inter, "small": small, "cont": round(cont, 3), "subject": subj})
    # b2: asserted literals, across suites or folders
    lit_index = collections.defaultdict(list)
    for i, t in enumerate(tests):
        for k in t["alits"]:
            lit_index[k].append(i)
    counts = collections.Counter()
    for k, ids in lit_index.items():
        if 1 < len(ids) <= DF_LIT:
            for a in range(len(ids)):
                for b in range(a + 1, len(ids)):
                    x, y = tests[ids[a]], tests[ids[b]]
                    if x["suite"] != y["suite"] or x["folder"] != y["folder"]:
                        counts[(ids[a], ids[b])] += 1
    for (i, j), c in counts.items():
        if c < 2:
            continue
        x, y = tests[i], tests[j]
        small = min(len(x["alits"]), len(y["alits"]))
        inter = len(x["alits"] & y["alits"])
        cont = inter / small
        if cont < 0.5:
            continue
        subj = shared_subject(x, y)
        if subj is None or subj == "none-named":
            continue
        out.append({"det": "b2", "kind": "cross-suite" if x["suite"] != y["suite"] else "cross-folder", "a": i, "b": j,
                    "shared": inter, "small": small, "cont": round(cont, 3), "subject": subj, "rare": c})
    return out


PRODUCT_SRC = re.compile(r"(static/(js|css)/|templates/|\.js$|\.css$|\.html$)")


def detect_c(tests):
    """Tests that read product source text; behaviour tests on the same static/js module are counted."""
    by_mod = collections.defaultdict(set)
    for i, t in enumerate(tests):
        if not t["srcread"]:
            for m in modules_of(t):
                by_mod[m].add(i)
                by_mod[os.path.basename(m)].add(i)
    out = []
    for i, t in enumerate(tests):
        reads = [s for s in t["srcread"] if PRODUCT_SRC.search(s) and "/tests/" not in s and not s.endswith((".test.mjs", ".md"))]
        if not reads:
            continue
        behaviour = set()
        for s in reads:
            m = re.search(r"static/js/(.+)$", s)
            behaviour |= by_mod.get(m.group(1) if m else os.path.basename(s), set())
        shared = sorted(behaviour, key=lambda j: -len(tests[j]["alits"] & t["alits"]))
        best = shared[0] if shared and tests[shared[0]]["alits"] & t["alits"] else None
        out.append({"i": i, "reads": reads, "n_behaviour": len(behaviour), "best": best,
                    "best_shared": len(tests[best]["alits"] & t["alits"]) if best is not None else 0})
    return out


def support(helpers, stmts):
    rows, totals = [], collections.Counter()
    def norm(x):
        tok = list(x["tok"])
        for i, t in enumerate(tok[:12]):
            if t == x["name"]:
                tok[i] = "_"
                break
        return tok
    for x in helpers:
        x["norm"] = norm(x)
        x["bodyhash"] = h(" ".join(x["norm"]))
    # identical bodies, whatever the name
    by_hash = collections.defaultdict(list)
    for x in helpers:
        if x["lines"] >= 3:
            by_hash[(x["lang"], x["bodyhash"])].append(x)
    identical_members = set()
    for (lang, hh), xs in sorted(by_hash.items()):
        nfiles = len({x["file"] for x in xs})
        if nfiles < 2:
            continue
        lines = xs[0]["lines"]
        save = (len(xs) - 1) * lines - nfiles     # one import line per using file
        names = collections.Counter(x["name"] for x in xs)
        rows.append({"kind": "identical", "lang": lang, "name": names.most_common(1)[0][0], "defs": len(xs), "files": nfiles,
                     "lines_each": lines, "lines_all": sum(x["lines"] for x in xs), "save": max(save, 0),
                     "fixture": int(any(x["fixture"] for x in xs)), "main_owned": sum(1 for x in xs if x["main_owned"]),
                     "churn30": sum(x["churn30"] for x in xs), "where": ";".join("%s:%d" % (x["file"], x["line"]) for x in xs[:6])})
        totals["identical_save_" + lang] += max(save, 0)
        totals["identical_defs_" + lang] += len(xs)
        for x in xs:
            identical_members.add(id(x))
    # same name, near-identical body (Jaccard >= 0.8), the identical ones aside
    by_name = collections.defaultdict(list)
    for x in helpers:
        if x["lines"] >= 3 and not x["klass"]:
            by_name[(x["lang"], x["name"])].append(x)
    name_rows = []
    for (lang, name), xs in sorted(by_name.items()):
        nfiles = len({x["file"] for x in xs})
        if nfiles < 2:
            continue
        name_rows.append((lang, name, len(xs), nfiles, sum(x["lines"] for x in xs)))
        sets = [shingles(x["norm"]) for x in xs]
        uf = UF()
        for a in range(len(xs)):
            for b in range(a + 1, len(xs)):
                if xs[a]["file"] != xs[b]["file"] and xs[a]["bodyhash"] != xs[b]["bodyhash"] and jaccard(sets[a], sets[b]) >= 0.8:
                    uf.union(a, b)
        for g in uf.groups():
            members = [xs[k] for k in g]
            # members that are also in an identical cluster are counted there once already: count distinct bodies here
            bodies = {}
            for m in members:
                bodies.setdefault(m["bodyhash"], m)
            distinct = list(bodies.values())
            lines = int(statistics.median(m["lines"] for m in distinct))
            save = (len(distinct) - 1) * lines - len(distinct)
            rows.append({"kind": "near", "lang": lang, "name": name, "defs": len(members), "files": len({m["file"] for m in members}),
                         "lines_each": lines, "lines_all": sum(m["lines"] for m in members), "save": max(save, 0),
                         "fixture": int(any(m["fixture"] for m in members)), "main_owned": sum(1 for m in members if m["main_owned"]),
                         "churn30": sum(m["churn30"] for m in members), "where": ";".join("%s:%d" % (m["file"], m["line"]) for m in members[:6])})
            totals["near_save_" + lang] += max(save, 0)
            totals["near_defs_" + lang] += len(members)
    # top-level statements repeated verbatim in >= 3 files (>= 2 lines)
    by_stmt = collections.defaultdict(list)
    for x in stmts:
        by_stmt[(x["lang"], x["hash"])].append(x)
    for (lang, hh), xs in sorted(by_stmt.items()):
        nfiles = len({x["file"] for x in xs})
        if nfiles < 3 or xs[0]["lines"] < 2:
            continue
        save = (len(xs) - 1) * xs[0]["lines"] - nfiles
        rows.append({"kind": "statement", "lang": lang, "name": xs[0]["name"] or "(statement)", "defs": len(xs), "files": nfiles,
                     "lines_each": xs[0]["lines"], "lines_all": sum(x["lines"] for x in xs), "save": max(save, 0), "fixture": 0,
                     "main_owned": 0, "churn30": 0, "where": ";".join("%s:%d" % (x["file"], x["line"]) for x in xs[:6])})
        totals["statement_save_" + lang] += max(save, 0)
        totals["statement_defs_" + lang] += len(xs)
    rows.sort(key=lambda r: (-r["save"], r["kind"], r["name"], r["where"]))
    name_rows.sort(key=lambda r: (-r[2], r[0], r[1]))
    return rows, dict(totals), name_rows


def durations(data):
    per_test, per_file = {}, {}
    base = os.path.join(data, "src", "annzarro", "tests")
    try:
        with open(os.path.join(base, "layers", "l1.json"), encoding="utf-8") as fh:
            for lane in json.load(fh)["lanes"].values():
                for t in lane["tests"]:
                    per_test[t["id"]] = t["seconds"]
    except OSError:
        pass
    try:
        with open(os.path.join(base, "browser", "durations.json"), encoding="utf-8") as fh:
            per_file = json.load(fh)
    except OSError:
        pass
    return per_test, per_file


def seconds_of(t, per_test, per_file, n_in_file):
    """Recorded seconds of a test: l1.json's per-test value (sum over its parametrised ids), else the browser file's seconds
    divided by its test count, else None."""
    base = t["file"] + "::" + t["name"]
    vals = [v for k, v in per_test.items() if k == base or k.startswith(base + "[")] if base in per_test or True else []
    if vals:
        return round(sum(vals), 2), "l1"
    if t["file"] in per_file:
        return round(per_file[t["file"]] / max(n_in_file.get(t["file"], 1), 1), 2), "file/n"
    return None, ""


def write_tsv(path, head, rows):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\t".join(head) + "\n")
        for r in rows:
            fh.write("\t".join(str(r.get(k, "")) if isinstance(r, dict) else str(k) for k in head) + "\n" if isinstance(r, dict)
                     else "\t".join(str(x) for x in r) + "\n")


def run(py, js, data=None):
    files, tests, helpers, stmts = load_tests(py, js)
    res = {"n_tests": len(tests)}
    pa = detect_a(tests)
    pb = detect_b(tests)
    pc = detect_c(tests)
    sup_rows, sup_totals, name_rows = support(helpers, stmts)
    return files, tests, helpers, stmts, pa, pb, pc, sup_rows, sup_totals, name_rows, res


def clusters_a(tests, pa):
    """Clusters for the estimates: identical (simL 1), literal-only (simN 1), near (simN >= 0.9), each within one file and across."""
    out = []
    for label, pred in (("identical", lambda p: p["simL"] == 1.0), ("literal-only", lambda p: p["simN"] == 1.0),
                        ("near90", lambda p: p["simN"] >= 0.9)):
        for scope in ("same-file", "any"):
            uf = UF()
            for p in pa:
                if pred(p) and (scope == "any" or tests[p["a"]]["file"] == tests[p["b"]]["file"]):
                    uf.union(p["a"], p["b"])
            for g in uf.groups():
                lines = [tests[i]["lines"] for i in g]
                if label == "identical":
                    save = sum(lines) - max(lines)
                else:
                    save = sum(lines) - max(lines) - len(g) - 1      # one case row per test and the decorator line
                out.append({"label": label, "scope": scope, "n": len(g), "files": len({tests[i]["file"] for i in g}),
                            "lines": sum(lines), "save": max(save, 0), "members": g})
    return out


def selftest():
    def py_test(name, body, line, **kw):
        tok = ["def", name, "(", "client", ")", ":"] + body
        d = {"name": name, "class": "", "line": line, "end": line + 9, "lines": 10, "cases": 1, "cases_literal": True, "args": [],
             "tok": tok, "targets": [], "routes": [], "jsmods": [], "sels": [], "asserts": [], "alits": [], "srcread": [], "helpers": []}
        d.update(kw)
        return d
    body = []
    for k in range(12):
        body += ["x%d" % k, "=", "make", "(", S + "'v%d'" % k, ",", N + str(k + 3), ")"]
    other = [("y%d" % k) for k in range(100)]
    lit = [t.replace("'v", "'w") if t.startswith(S) else t for t in body]
    asserts = ["thing.run(a) == 'expected value'", "thing.size(a) == 4217", "thing.name(a) == 'alpha beta'"]
    f1 = {"path": "annzarro/tests/server/test_a.py", "cls": "tpy", "lines": 100, "is_test_file": True, "main_owned": 1, "churn30": 0,
          "hot": 0, "stmts": [], "helpers": [{"name": "_open", "line": 1, "lines": 5, "tok": ["def", "_open", "(", ")", ":", "return", "a", "+", "b", "+", "c"]}],
          "tests": [py_test("test_one", body, 10), py_test("test_same", body, 30), py_test("test_literal", lit, 50),
                    py_test("test_other", other, 70),
                    py_test("test_asserts", other[:50], 90, targets=["annzarro.core.thing"], asserts=asserts, alits=["s:expected value", "n:4217"])]}
    f2 = {"path": "annzarro/tests/integration/test_b.py", "cls": "tpy", "lines": 100, "is_test_file": True, "main_owned": 0, "churn30": 0,
          "hot": 0, "stmts": [], "helpers": [{"name": "_open", "line": 1, "lines": 5, "tok": ["def", "_open", "(", ")", ":", "return", "a", "+", "b", "+", "c"]},
                                              {"name": "_close", "line": 9, "lines": 5, "tok": ["def", "_close", "(", ")", ":", "return", "zz"]}],
          "tests": [py_test("test_asserts_again", other[50:], 10, targets=["annzarro.core.thing"], asserts=asserts + ["extra == 'more text'"], alits=["s:expected value", "n:4217"]),
                    py_test("test_asserts_elsewhere", [("z%d" % k) for k in range(60)], 30, targets=["annzarro.core.unrelated"], asserts=asserts, alits=["s:expected value", "n:4217"])]}
    files, tests, helpers, stmts, pa, pb, pc, sup_rows, sup_totals, name_rows, res = run({"files": [f1, f2]}, {"files": []})
    name = lambda i: tests[i]["name"]
    kinds = {(name(p["a"]), name(p["b"])): p["kind"] for p in pa}
    b1 = {(name(p["a"]), name(p["b"])) for p in pb if p["det"] == "b1"}
    b2 = {(name(p["a"]), name(p["b"])) for p in pb if p["det"] == "b2"}
    checks = [
        (kinds.get(("test_one", "test_same")) == "identical", "a: identical pair found %r" % kinds),
        (kinds.get(("test_one", "test_literal")) == "literal-only", "a: literal-only pair found"),
        (not any("test_other" in k for k in kinds), "a: negative control (unrelated body) not reported"),
        (("test_asserts", "test_asserts_again") in b1, "b1: same target, contained assertions found %r" % b1),
        (not any("test_asserts_elsewhere" in k for k in b1), "b1: negative control (same assertions, other target) not reported"),
        (("test_asserts", "test_asserts_again") in b2, "b2: cross-folder literal pair found %r" % b2),
        (not any("test_asserts_elsewhere" in k for k in b2), "b2: negative control"),
        (any(r["kind"] == "identical" and r["name"] == "_open" and r["defs"] == 2 for r in sup_rows), "support: identical helper found"),
        (not any(r["name"] == "_close" for r in sup_rows), "support: negative control"),
    ]
    bad = [m for ok, m in checks if not ok]
    print("selftest: %d checks, %d failed %s" % (len(checks), len(bad), bad))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    D = a.data
    with open(os.path.join(D, "tests_py.json"), encoding="utf-8") as fh:
        py = json.load(fh)
    with open(os.path.join(D, "tests_js.json"), encoding="utf-8") as fh:
        js = json.load(fh)
    files, tests, helpers, stmts, pa, pb, pc, sup_rows, sup_totals, name_rows, res = run(py, js, D)
    per_test, per_file = durations(D)
    n_in_file = collections.Counter(t["file"] for t in tests)
    l1_by_base = collections.defaultdict(float)
    for k, v in per_test.items():
        l1_by_base[k.split("[")[0]] += v

    def secs(t):
        base = t["file"] + "::" + t["name"]
        if base in l1_by_base:
            return round(l1_by_base[base], 2), "l1"
        if t["file"] in per_file:
            return round(per_file[t["file"]] / max(n_in_file[t["file"]], 1), 2), "file/n"
        return "", ""

    # ---- counts per suite and folder, with the cross-checks
    collected = collections.Counter()
    collected_fn = collections.defaultdict(set)
    cpath = os.path.join(D, "tests_collect.txt")
    have_collect = os.path.exists(cpath)
    if have_collect:
        with open(cpath, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("annzarro/tests/") and "::" in line:
                    f, rest = line.rstrip("\n").split("::", 1)
                    collected[f] += 1
                    collected_fn[f].add(rest.split("[")[0])
    try:
        with open(os.path.join(D, "src", "annzarro", "tests", "static", "test_names.json"), encoding="utf-8") as fh:
            manifest = json.load(fh)
    except OSError:
        manifest = {}
    agg = collections.defaultdict(collections.Counter)
    for f in files:
        k = (f["suite"], f["folder"])
        c = agg[k]
        c["files"] += 1
        c["test_files"] += int(f["is_test_file"])
        c["lines"] += f["lines"]
        c["tests"] += f["n_tests"]
        c["cases"] += f["cases"]
        c["nonliteral"] += f["nonliteral"]
        c["test_lines"] += f["test_lines"]
        c["helper_lines"] += f["helper_lines"]
        c["collected"] += collected.get(f["path"], 0)
        c["collected_fn"] += len(collected_fn.get(f["path"], ()))
        c["manifest"] += len(manifest.get(f["path"], ()))
        c["count2"] += f["count2"] or 0
        c["main_owned"] += f["main_owned"]
        c["churn30"] += f["churn30"]
    head = ["suite", "folder", "files", "test_files", "lines", "tests", "cases", "nonliteral", "test_lines", "helper_lines",
            "collected", "collected_fn", "manifest", "count2", "main_owned", "churn30"]
    rows = [dict(suite=k[0], folder=k[1], **{x: c[x] for x in head[2:]}) for k, c in sorted(agg.items())]
    write_tsv(os.path.join(D, "tests_counts.tsv"), head, rows)
    suites = collections.defaultdict(collections.Counter)
    for r in rows:
        for x in head[2:]:
            suites[r["suite"]][x] += r[x]

    # per-file disagreements between the static count and the two cross-checks
    py_fn_diff, not_collected, manifest_diff, js_count2_diff = [], [], [], []
    for f in files:
        if f["lang"] == "py" and f["is_test_file"]:
            if have_collect and f["n_tests"] and f["path"] not in collected:
                not_collected.append([f["path"], f["n_tests"]])
            elif have_collect and len(collected_fn.get(f["path"], ())) != f["n_tests"]:
                py_fn_diff.append([f["path"], f["n_tests"], len(collected_fn.get(f["path"], ()))])
        if f["is_test_file"] and len(manifest.get(f["path"], ())) != f["n_tests"]:
            manifest_diff.append([f["path"], f["n_tests"], len(manifest.get(f["path"], ()))])
        if f["lang"] == "js" and f["is_test_file"] and f["count2"] != f["n_tests"]:
            js_count2_diff.append([f["path"], f["n_tests"], f["count2"]])

    # ---- pairs
    def row(p):
        x, y = tests[p["a"]], tests[p["b"]]
        sx, sy = secs(x), secs(y)
        return {"det": p["det"], "kind": p["kind"], "score": p.get("simL", p.get("cont")), "simN": p.get("simN", ""),
                "shared": p.get("shared", ""), "small": p.get("small", ""), "subject": p.get("subject", ""),
                "a": x["id"], "b": y["id"], "lines_a": x["lines"], "lines_b": y["lines"], "suite_a": x["suite"], "suite_b": y["suite"],
                "same_file": int(x["file"] == y["file"]), "sec_a": sx[0], "sec_b": sy[0],
                "main_owned": "%d%d" % (x["main_owned"], y["main_owned"]), "churn30": "%d,%d" % (x["churn30"], y["churn30"])}
    prow = [row(p) for p in pa + pb]
    prow.sort(key=lambda r: (r["det"], -float(r["score"]), -min(r["lines_a"], r["lines_b"]), r["a"], r["b"]))
    phead = ["det", "kind", "score", "simN", "shared", "small", "subject", "a", "b", "lines_a", "lines_b", "suite_a", "suite_b",
             "same_file", "sec_a", "sec_b", "main_owned", "churn30"]
    write_tsv(os.path.join(D, "tests_dup_pairs.tsv"), phead, prow)

    cl = clusters_a(tests, pa)
    chead = ["label", "scope", "n", "files", "lines", "save", "suite", "seconds", "members"]
    crow = []
    for c in sorted(cl, key=lambda c: (c["label"], c["scope"], -c["save"], tests[c["members"][0]]["id"])):
        ss = [secs(tests[i])[0] for i in c["members"]]
        crow.append({"label": c["label"], "scope": c["scope"], "n": c["n"], "files": c["files"], "lines": c["lines"], "save": c["save"],
                     "suite": ",".join(sorted({tests[i]["suite"] for i in c["members"]})),
                     "seconds": round(sum(s for s in ss if s != ""), 2) if any(s != "" for s in ss) else "",
                     "members": ";".join(tests[i]["id"] for i in c["members"][:12])})
    write_tsv(os.path.join(D, "tests_dup_clusters.tsv"), chead, crow)

    shead = ["kind", "lang", "name", "defs", "files", "lines_each", "lines_all", "save", "fixture", "main_owned", "churn30", "where"]
    write_tsv(os.path.join(D, "tests_support.tsv"), shead, sup_rows)

    srows = []
    for c in pc:
        t = tests[c["i"]]
        srows.append({"suite": t["suite"], "folder": t["folder"], "id": t["id"], "lines": t["lines"], "reads": ";".join(c["reads"][:4]),
                      "n_behaviour": c["n_behaviour"], "best": tests[c["best"]]["id"] if c["best"] is not None else "",
                      "best_shared": c["best_shared"], "n_asserts": len(t["asserts"]), "main_owned": t["main_owned"], "churn30": t["churn30"]})
    srows.sort(key=lambda r: (-r["best_shared"], -r["n_behaviour"], r["id"]))
    write_tsv(os.path.join(D, "tests_srcread.tsv"), ["suite", "folder", "id", "lines", "reads", "n_behaviour", "best", "best_shared",
                                                     "n_asserts", "main_owned", "churn30"], srows)

    # ---- totals
    def cluster_total(label, scope):
        xs = [c for c in cl if c["label"] == label and c["scope"] == scope]
        by_suite = collections.Counter()
        for c in xs:
            by_suite[tests[c["members"][0]]["suite"]] += c["save"]
        return {"clusters": len(xs), "tests": sum(c["n"] for c in xs), "lines": sum(c["lines"] for c in xs),
                "save": sum(c["save"] for c in xs), "save_by_suite": dict(by_suite)}
    pair_kinds = collections.Counter((p["det"], p["kind"]) for p in pa + pb)
    src_by = collections.Counter((r["suite"], r["folder"]) for r in srows)
    helper_stats = collections.defaultdict(collections.Counter)
    for x in helpers:
        c = helper_stats[x["suite"]]
        c["defs"] += 1
        c["lines"] += x["lines"]
        c["fixtures"] += int(x["fixture"])
        c["in_test_files"] += int(x["is_test_file"])
        c["lines_in_test_files"] += x["lines"] if x["is_test_file"] else 0
    total = {
        "suites": {k: dict(v) for k, v in suites.items()},
        "tests_total": len(tests), "python_collected_ids": sum(collected.values()), "python_collected_files": len(collected),
        "python_collected_functions": sum(len(v) for v in collected_fn.values()),
        "not_collected_files": not_collected, "python_function_count_differs": py_fn_diff, "manifest_differs": manifest_diff,
        "node_count2_differs": js_count2_diff, "manifest_files": len(manifest), "manifest_names": sum(len(v) for v in manifest.values()),
        "pairs": {"%s/%s" % k: v for k, v in sorted(pair_kinds.items())},
        "clusters": {"%s/%s" % (l, s): cluster_total(l, s) for l in ("identical", "literal-only", "near90") for s in ("same-file", "any")},
        "support_totals": sup_totals, "support_rows": len(sup_rows),
        "helpers": {k: dict(v) for k, v in helper_stats.items()},
        "names_defined_in_many_files": [list(r) for r in name_rows[:60]],
        "srcread_tests": len(srows), "srcread_by_folder": {"%s %s" % k: v for k, v in sorted(src_by.items())},
        "durations": {"l1_tests": len(per_test), "l1_seconds": round(sum(per_test.values()), 1), "browser_files": len(per_file),
                      "browser_file_seconds": round(sum(per_file.values()), 1)},
        "parameters": {"K": K, "MIN_TOK": MIN_TOK, "DF_SHINGLE": DF_SHINGLE, "DF_KEY": DF_KEY, "DF_LIT": DF_LIT, "CONTAIN": CONTAIN},
    }
    with open(os.path.join(D, "tests_dup.json"), "w", encoding="utf-8") as fh:
        json.dump(total, fh, indent=1, sort_keys=True)
    print(json.dumps({k: total[k] for k in ("tests_total", "python_collected_ids", "python_collected_functions", "pairs", "clusters",
                                             "support_totals", "srcread_tests", "durations")}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
