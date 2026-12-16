#!/usr/bin/env python3
"""Complexity per module: joins complexity_py.py and complexity_js.mjs, and diffs two data directories.

  MEASURE   complexity.py --data DIR [--check] [--report N] [--node NODE] [--modules NODE_MODULES]
      Runs both analysers over the product files of DIR/files.tsv (cls py and js) and writes
        DIR/complexity.json          {"meta", "functions": [one row per function], "tests_total"}
        DIR/complexity-modules.tsv   one row per product module
        DIR/complexity-areas.tsv     totals by area
      Tests (cls tpy, tjs, tbrowser) are measured only as one total (meta in complexity.json).
      --check also runs the two cross-checks (ESLint's complexity rule on every JS file, the mccabe package on every
      Python file, the latter needs `mccabe` importable) and writes DIR/complexity-check.json.
      --report N prints the area table, the N worst functions, the N heaviest modules and the distribution as Markdown.
      Every run fails (rc 1) when a file does not parse or a line count differs from files.tsv.

  DIFF      complexity.py --data AFTER --against BEFORE [--out FILE]
      Both directories must already hold complexity-modules.tsv and complexity.json (run MEASURE in each).
      --against is the BASELINE (before), --data is the state being judged (after). Prints the totals, then one row for
      every module whose numbers differ (lines, code lines, functions, total complexity, maximum complexity, decisions,
      before and after), then every function whose complexity or length changed, appeared or vanished.
      Writes the module rows to FILE (default AFTER/complexity-diff.tsv). A renamed file shows as removed + added.

  SELFTEST  complexity.py --selftest [--node NODE] [--modules NODE_MODULES]
      Builds two small data directories in a temporary folder, plants known changes and checks the diff, with an
      unchanged copy as the negative control.

Columns: cc_sum = sum of function complexities (rises by 1 for every function added, even an empty one);
decisions = cc_sum - functions + top_decisions = the number of decision points in the file, which does NOT change when
code is only moved into more functions. Quote `decisions` and `code` to show a real reduction.
The counted constructs are listed in the headers of complexity_py.py and complexity_js.mjs.
Node modules: --modules or the NODE_MODULES variable (the node_modules directory that holds espree and eslint).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import files  # noqa: E402

TEST_CLS = ("tpy", "tjs", "tbrowser")
MODULE_COLS = ["path", "cls", "area", "lines", "code", "comment", "doc", "functions", "cc_sum", "cc_mean", "cc_max",
               "over10", "over20", "over40", "top_decisions", "decisions", "depth_max", "main_owned", "hot", "churn30", "branch_changed"]
DIFF_KEYS = ["lines", "code", "functions", "cc_sum", "cc_max", "decisions"]
AREAS = ["static/js/panels", "static/js/utils", "static/js/ui", "static/js/agents", "static/js/admin", "static/js/app",
         "static/js (root)", "static/js/stage", "annzarro/desktop (js)",
         "annzarro/core", "annzarro/server", "annzarro/server/agent", "annzarro/agent", "annzarro/headless",
         "annzarro/desktop (py)", "annzarro/utils", "annzarro (cli, root)", "annzarro/data", "annzarro/ui", ".github/scripts"]


def area(path):
    parts = path.split("/")
    if path.startswith("static/js/"):
        return "static/js (root)" if len(parts) == 3 else "static/js/" + parts[2]
    if path.startswith("annzarro/server/agent/"):
        return "annzarro/server/agent"
    if path.startswith("annzarro/desktop/"):
        return "annzarro/desktop (py)" if path.endswith(".py") else "annzarro/desktop (js)"
    if path.startswith("annzarro/"):
        return "annzarro (cli, root)" if len(parts) == 2 else "annzarro/" + parts[1]
    return "/".join(parts[:-1]) or "(top)"


def run_analysers(data, cls, node, modules, check):
    """{path: record} for the given classes, plus the raw cross-check blocks."""
    py = subprocess.run([sys.executable, os.path.join(HERE, "complexity_py.py"), "--data", data, "--cls", cls] + (["--mccabe"] if check else []),
                        check=True, stdout=subprocess.PIPE)
    env = dict(os.environ)
    if modules:
        env["NODE_MODULES"] = modules
    js = subprocess.run([node, "--max-old-space-size=2048", os.path.join(HERE, "complexity_js.mjs"), "--data", data, "--cls", cls] + (["--eslint"] if check else []),
                        check=True, stdout=subprocess.PIPE, env=env)
    py, js = json.loads(py.stdout), json.loads(js.stdout)
    errors = py["errors"] + js["errors"]
    if errors:
        raise SystemExit("files that do not parse: %r" % errors)
    recs = dict(py["files"])
    recs.update(js["files"])
    return recs, py, js


def module_row(path, rec, meta):
    cc = [f["cc"] for f in rec["functions"]]
    n = len(cc)
    return {"path": path, "cls": rec["cls"], "area": area(path), "lines": rec["lines"], "code": rec["code"], "comment": rec["comment"],
            "doc": rec["doc"], "functions": n, "cc_sum": sum(cc), "cc_mean": "%.2f" % (sum(cc) / n if n else 0), "cc_max": max(cc, default=0),
            "over10": sum(c > 10 for c in cc), "over20": sum(c > 20 for c in cc), "over40": sum(c > 40 for c in cc),
            "top_decisions": rec["top_decisions"], "decisions": sum(cc) - n + rec["top_decisions"],
            "depth_max": max((f["depth"] for f in rec["functions"]), default=0),
            "main_owned": meta["main_owned"], "hot": meta["hot"], "churn30": meta["churn30"], "branch_changed": meta["branch_changed"]}


def constructs(recs, cls):
    out = {}
    for rec in recs.values():
        if rec["cls"] == cls:
            for k, v in rec["constructs"].items():
                out[k] = out.get(k, 0) + v
    return out


def totals(rows):
    t = {k: sum(r[k] for r in rows) for k in ("lines", "code", "comment", "doc", "functions", "cc_sum", "over10", "over20", "over40", "top_decisions", "decisions")}
    t["modules"] = len(rows)
    t["cc_max"] = max((r["cc_max"] for r in rows), default=0)
    t["cc_mean"] = "%.2f" % (t["cc_sum"] / t["functions"] if t["functions"] else 0)
    return t


def write_tsv(path, cols, rows):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\t".join(cols) + "\n")
        for r in rows:
            fh.write("\t".join(str(r[c]) for c in cols) + "\n")


def read_tsv(path):
    with open(path, encoding="utf-8") as fh:
        head = fh.readline().rstrip("\n").split("\t")
        rows = [dict(zip(head, line.rstrip("\n").split("\t"))) for line in fh]
    for r in rows:
        for k, v in r.items():
            if k not in ("path", "cls", "area", "cc_mean"):
                r[k] = int(v)
    return rows


def measure(a):
    meta = {r["path"]: r for r in files.load(a.data)}
    expected = sorted(p for p, r in meta.items() if r["cls"] in ("py", "js"))
    recs, py, js = run_analysers(a.data, "py,js", a.node, a.modules, a.check)
    if sorted(recs) != expected:
        raise SystemExit("measured files differ from files.tsv: %r" % sorted(set(recs) ^ set(expected))[:10])
    bad = [(p, recs[p]["lines"], meta[p]["lines"]) for p in expected if recs[p]["lines"] != meta[p]["lines"]]
    if bad:
        raise SystemExit("line counts differ from files.tsv: %r" % bad[:10])
    rows = [module_row(p, recs[p], meta[p]) for p in expected]
    functions = [dict(f, path=p, cls=recs[p]["cls"]) for p in expected for f in recs[p]["functions"]]
    trecs, _, _ = run_analysers(a.data, ",".join(TEST_CLS), a.node, a.modules, False)
    texpected = sorted(p for p, r in meta.items() if r["cls"] in TEST_CLS and p.endswith((".py", ".js", ".mjs", ".cjs")))
    if sorted(trecs) != texpected:
        raise SystemExit("measured test files differ from files.tsv")
    tests = totals([module_row(p, trecs[p], meta[p]) for p in texpected])
    doc = {"meta": {"data": os.path.basename(os.path.abspath(a.data)), "product": totals(rows),
                    "python": totals([r for r in rows if r["cls"] == "py"]), "javascript": totals([r for r in rows if r["cls"] == "js"]),
                    "constructs_python": constructs(recs, "py"), "constructs_javascript": constructs(recs, "js"),
                    "constructs": "see the headers of complexity_py.py and complexity_js.mjs"},
           "tests_total": tests, "functions": functions}
    with open(os.path.join(a.data, "complexity.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, sort_keys=True, separators=(",", ":"))
        fh.write("\n")
    write_tsv(os.path.join(a.data, "complexity-modules.tsv"), MODULE_COLS, rows)
    by_area = {}
    for r in rows:
        by_area.setdefault(r["area"], []).append(r)
    order = [x for x in AREAS if x in by_area] + sorted(set(by_area) - set(AREAS))
    area_rows = [dict(totals(by_area[x]), area=x) for x in order] + [dict(totals(rows), area="ALL PRODUCT"), dict(tests, area="TESTS (total only)")]
    area_cols = ["area", "modules", "lines", "code", "functions", "cc_sum", "cc_mean", "cc_max", "over10", "over20", "over40", "top_decisions", "decisions"]
    write_tsv(os.path.join(a.data, "complexity-areas.tsv"), area_cols, area_rows)
    print("product: %(modules)d modules, %(lines)d lines, %(code)d code lines, %(functions)d functions, cc_sum %(cc_sum)d, decisions %(decisions)d, max %(cc_max)d" % totals(rows))
    print("tests:   %(modules)d files, %(lines)d lines, %(code)d code lines, %(functions)d functions, cc_sum %(cc_sum)d, decisions %(decisions)d" % tests)
    for cls in ("py", "js"):
        c = constructs(recs, cls)
        if sum(c.values()) != totals([r for r in rows if r["cls"] == cls])["decisions"]:
            raise SystemExit("constructs of %s do not add up to its decisions" % cls)
        print("constructs %s: %s" % (cls, ", ".join("%s %d" % kv for kv in sorted(c.items(), key=lambda kv: -kv[1]))))
    rc = 0
    if a.check:
        es = js["eslint"]
        es_bad = sorted(p for p, v in es.items() if not v["agree"])
        mc = [(p, line, emu, real) for p, rec in py["files"].items() for line, _, emu, real in rec["mccabe"]]
        mc_none = sorted(x for x in mc if x[3] is None)     # mccabe keeps one of two methods with the same name
        mc_bad = sorted(x for x in mc if x[2] != x[3] and x[3] is not None)
        mc = [x for x in mc if x[3] is not None]
        check = {"eslint": {"files": len(es), "agree": len(es) - len(es_bad), "units": sum(v.get("units", 0) for v in es.values()),
                            "sum_mine": sum(v.get("sum_mine", 0) for v in es.values()), "sum_eslint": sum(v.get("sum_eslint", 0) for v in es.values()),
                            "disagree": {p: es[p] for p in es_bad}},
                 "mccabe": {"files": len(py["files"]), "functions": len(mc), "agree": len(mc) - len(mc_bad), "disagree": mc_bad, "no_mccabe_value": mc_none},
                 "lines_vs_files_tsv": {"files": len(expected), "agree": len(expected) - len(bad)}}
        with open(os.path.join(a.data, "complexity-check.json"), "w", encoding="utf-8") as fh:
            json.dump(check, fh, sort_keys=True, indent=1)
            fh.write("\n")
        print("eslint:  %d of %d files agree (%d units, sum %d vs %d)" % (check["eslint"]["agree"], len(es), check["eslint"]["units"], check["eslint"]["sum_mine"], check["eslint"]["sum_eslint"]))
        print("mccabe:  %d of %d top-level functions and methods agree (%d files; %d more have no mccabe value)" % (check["mccabe"]["agree"], len(mc), len(py["files"]), len(mc_none)))
        rc = 1 if es_bad or mc_bad else 0
    if a.report:
        report(rows, functions, area_cols, area_rows, a.report)
    return rc


def md(cols, rows):
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in rows]
    return "\n".join(out)


def report(rows, functions, area_cols, area_rows, n):
    meta = {r["path"]: r for r in rows}
    print("\n## Areas\n" + md(area_cols, area_rows))
    worst = sorted(functions, key=lambda f: (-f["cc"], f["path"], f["line"]))[:n]
    for f in worst:
        f["where"] = "%s:%d" % (f["path"], f["line"])
        f["main"], f["churn30"] = meta[f["path"]]["main_owned"], meta[f["path"]]["churn30"]
    print("\n## Worst functions\n" + md(["cc", "lines", "depth", "params", "name", "where", "main", "churn30"], worst))
    heavy = sorted(rows, key=lambda r: (-r["decisions"], r["path"]))[:n]
    print("\n## Heaviest modules (by decisions)\n" + md(["path", "lines", "code", "functions", "cc_sum", "cc_mean", "cc_max", "over10", "over20", "over40", "decisions", "main_owned", "churn30"], heavy))
    bands = [(1, 1), (2, 5), (6, 10), (11, 20), (21, 40), (41, 80), (81, 10 ** 9)]
    dist = []
    for lo, hi in bands:
        for cls in ("py", "js"):
            sel = [f for f in functions if f["cls"] == cls and lo <= f["cc"] <= hi]
            alln = [f for f in functions if f["cls"] == cls]
            dist.append({"band": "%d" % lo if lo == hi else ("%d+" % lo if hi > 10 ** 6 else "%d to %d" % (lo, hi)), "cls": cls, "functions": len(sel),
                         "share_of_functions": "%.1f%%" % (100 * len(sel) / len(alln)), "decisions": sum(f["cc"] - 1 for f in sel),
                         "share_of_decisions": "%.1f%%" % (100 * sum(f["cc"] - 1 for f in sel) / max(1, sum(f["cc"] - 1 for f in alln))),
                         "lines": sum(f["lines"] for f in sel)})
    print("\n## Distribution\n" + md(["band", "cls", "functions", "share_of_functions", "decisions", "share_of_decisions", "lines"], dist))
    all_dec = sum(f["cc"] - 1 for f in functions)
    ranked = sorted(functions, key=lambda f: -f["cc"])
    print("\n## Concentration (decisions inside functions: %d)" % all_dec)
    for label, sel in [("over 10", [f for f in functions if f["cc"] > 10]), ("over 20", [f for f in functions if f["cc"] > 20]),
                       ("over 40", [f for f in functions if f["cc"] > 40]), ("worst 25", ranked[:25]), ("worst 100", ranked[:100])]:
        print("%s: %d functions (%.1f%% of %d) hold %d decisions (%.1f%%) in %d lines" % (
            label, len(sel), 100 * len(sel) / len(functions), len(functions), sum(f["cc"] - 1 for f in sel),
            100 * sum(f["cc"] - 1 for f in sel) / all_dec, sum(f["lines"] for f in sel)))
    owned = [r for r in rows if r["main_owned"]]
    print("main-owned modules: %d of %d, holding %d of %d decisions; modules with churn30 > 0: %d, holding %d decisions" % (
        len(owned), len(rows), sum(r["decisions"] for r in owned), sum(r["decisions"] for r in rows),
        sum(r["churn30"] > 0 for r in rows), sum(r["decisions"] for r in rows if r["churn30"] > 0)))
    by_area = {}
    for r in rows:
        a = by_area.setdefault(r["area"], [0, 0, 0])
        a[0] += r["main_owned"]; a[1] += r["churn30"]; a[2] += 1
    print("area: main-owned modules / modules, sum of churn30")
    for k in [x for x in AREAS if x in by_area] + sorted(set(by_area) - set(AREAS)):
        print("  %s: %d / %d, %d" % (k, by_area[k][0], by_area[k][2], by_area[k][1]))
    for cls in ("py", "js"):
        for label, key in (("lines", "lines"), ("depth", "depth"), ("params", "params")):
            v = sorted(f[key] for f in functions if f["cls"] == cls)
            print("%s %s: median %d, p90 %d, p99 %d, max %d" % (cls, label, v[len(v) // 2], v[int(len(v) * 0.9)], v[int(len(v) * 0.99)], v[-1]))
        kinds = {}
        for f in functions:
            if f["cls"] == cls:
                kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1
        print(cls, "kinds:", sorted(kinds.items()))


def function_index(data):
    with open(os.path.join(data, "complexity.json"), encoding="utf-8") as fh:
        doc = json.load(fh)
    out, seen = {}, {}
    for f in sorted(doc["functions"], key=lambda f: (f["path"], f["line"], f["col"])):
        k = (f["path"], f["name"])
        seen[k] = seen.get(k, 0) + 1
        out[(f["path"], f["name"], seen[k])] = f
    return out


def diff(a):
    for d in (a.data, a.against):
        for name in ("complexity-modules.tsv", "complexity.json"):
            if not os.path.exists(os.path.join(d, name)):
                raise SystemExit("%s is missing in %s: run complexity.py --data %s first" % (name, d, d))
    after = {r["path"]: r for r in read_tsv(os.path.join(a.data, "complexity-modules.tsv"))}
    before = {r["path"]: r for r in read_tsv(os.path.join(a.against, "complexity-modules.tsv"))}
    cols = ["path", "status"] + [k + s for k in DIFF_KEYS for s in ("_before", "_after", "_delta")]
    zero = dict.fromkeys(DIFF_KEYS, 0)
    rows = []
    for p in sorted(set(before) | set(after)):
        b, c = before.get(p, zero), after.get(p, zero)
        if all(b[k] == c[k] for k in DIFF_KEYS) and p in before and p in after:
            continue
        r = {"path": p, "status": "added" if p not in before else "removed" if p not in after else "changed"}
        for k in DIFF_KEYS:
            r[k + "_before"], r[k + "_after"], r[k + "_delta"] = b[k], c[k], c[k] - b[k]
        rows.append(r)
    total = {"path": "TOTAL (%d modules before, %d after)" % (len(before), len(after)), "status": "%d changed" % len(rows)}
    for k in DIFF_KEYS:
        agg = max if k == "cc_max" else sum
        total[k + "_before"] = agg([r[k] for r in before.values()] or [0])
        total[k + "_after"] = agg([r[k] for r in after.values()] or [0])
        total[k + "_delta"] = total[k + "_after"] - total[k + "_before"]
    out = a.out or os.path.join(a.data, "complexity-diff.tsv")
    write_tsv(out, cols, [total] + rows)
    print("before = %s\nafter  = %s" % (a.against, a.data))
    print("\t".join(cols))
    for r in [total] + rows:
        print("\t".join(str(r[c]) for c in cols))
    fb, fa = function_index(a.against), function_index(a.data)
    print("\nfunctions: path\tname\tstatus\tcc_before\tcc_after\tlines_before\tlines_after")
    n = 0
    for k in sorted(set(fb) | set(fa)):
        b, c = fb.get(k), fa.get(k)
        if b and c and b["cc"] == c["cc"] and b["lines"] == c["lines"]:
            continue
        n += 1
        print("\t".join(map(str, (k[0], k[1] + ("" if k[2] == 1 else " [%d]" % k[2]), "added" if not b else "removed" if not c else "changed",
                                  b["cc"] if b else "", c["cc"] if c else "", b["lines"] if b else "", c["lines"] if c else ""))))
    print("%d modules and %d functions differ; module rows written to %s" % (len(rows), n, out))
    return rows, total, n


PY_BEFORE = '''def keep(a):
    if a:
        return 1
    return 2


def grow(a, b):
    for x in a:
        b += x
    return b
'''
JS_BEFORE = '''export function stay(a) {
  return a ? 1 : 2;
}
export function gone(a, b) {
  if (a && b) { return 1; }
  return 0;
}
'''
PY_AFTER = PY_BEFORE.replace("        b += x\n", "        if x and b:\n            b += x\n")       # grow: cc 2 -> 4, +1 line
JS_AFTER = JS_BEFORE[:JS_BEFORE.index("export function gone")]                                   # gone removed: -4 lines, cc_sum -3
JS_NEW = "export const added = (a) => a ?? 1;\n"                                                  # new module: 1 function, cc 2
PY_SPLIT = PY_BEFORE.replace("def grow(a, b):\n    for x in a:\n        b += x\n    return b\n",
                             "def grow(a, b):\n    return _loop(a, b)\n\n\ndef _loop(a, b):\n    for x in a:\n        b += x\n    return b\n")


def selftest(a):
    tmp = tempfile.mkdtemp(prefix="m5-complexity-selftest-")
    try:
        def make(name, tree):
            d = os.path.join(tmp, name)
            with_rows = ["path\tcls\tlines\tmain_owned\thot\tchurn30\tbranch_changed"]
            for p, text in sorted(tree.items()):
                os.makedirs(os.path.dirname(os.path.join(d, "src", p)), exist_ok=True)
                with open(os.path.join(d, "src", p), "w", encoding="utf-8") as fh:
                    fh.write(text)
                with_rows.append("%s\t%s\t%d\t1\t0\t0\t0" % (p, "py" if p.endswith(".py") else "js", text.count("\n")))
            with open(os.path.join(d, "files.tsv"), "w", encoding="utf-8") as fh:
                fh.write("\n".join(with_rows) + "\n")
            ns = argparse.Namespace(data=d, node=a.node, modules=a.modules, check=False, report=0)
            assert measure(ns) == 0
            return d
        base = make("before", {"annzarro/core/m.py": PY_BEFORE, "static/js/utils/u.js": JS_BEFORE})
        same = make("same", {"annzarro/core/m.py": PY_BEFORE, "static/js/utils/u.js": JS_BEFORE})
        planted = make("after", {"annzarro/core/m.py": PY_AFTER, "static/js/utils/u.js": JS_AFTER, "static/js/utils/new.js": JS_NEW})
        split = make("split", {"annzarro/core/m.py": PY_SPLIT, "static/js/utils/u.js": JS_BEFORE})

        def run(after):
            rows, total, n = diff(argparse.Namespace(data=after, against=base, out=os.path.join(tmp, "diff.tsv")))
            return {r["path"]: r for r in rows}, total, n
        rows, total, n = run(same)
        assert rows == {} and n == 0 and all(total[k + "_delta"] == 0 for k in DIFF_KEYS), "negative control: identical trees must not differ"
        rows, total, n = run(planted)
        pick = lambda r: tuple(r[k + "_delta"] for k in DIFF_KEYS)   # lines, code, functions, cc_sum, cc_max, decisions
        assert set(rows) == {"annzarro/core/m.py", "static/js/utils/u.js", "static/js/utils/new.js"}, rows
        assert rows["annzarro/core/m.py"]["status"] == "changed" and pick(rows["annzarro/core/m.py"]) == (1, 1, 0, 2, 2, 2), pick(rows["annzarro/core/m.py"])
        assert rows["static/js/utils/u.js"]["status"] == "changed" and pick(rows["static/js/utils/u.js"]) == (-4, -4, -1, -3, -1, -2), pick(rows["static/js/utils/u.js"])
        assert rows["static/js/utils/new.js"]["status"] == "added" and pick(rows["static/js/utils/new.js"]) == (1, 1, 1, 2, 2, 1), pick(rows["static/js/utils/new.js"])
        assert pick(total) == (-2, -2, 0, 1, 1, 1) and n == 3, (pick(total), n)
        rows, total, n = run(split)
        # moving the loop into a helper: one more function and cc_sum + 1, but the number of decisions is unchanged
        assert pick(rows["annzarro/core/m.py"]) == (4, 2, 1, 1, 0, 0), pick(rows["annzarro/core/m.py"])
        print("selftest ok: negative control, planted change (+2 py, removed js function, added module) and a pure split all read as expected")
    finally:
        shutil.rmtree(tmp)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--against")
    ap.add_argument("--out")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--report", type=int, default=0)
    ap.add_argument("--node", default="node")
    ap.add_argument("--modules", default=os.environ.get("NODE_MODULES"))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest(a)
    if not a.data:
        ap.error("--data is required")
    if a.against:
        diff(a)
        return 0
    return measure(a)


if __name__ == "__main__":
    sys.exit(main())
