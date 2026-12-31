#!/usr/bin/env python3
"""M5 section 4: every ceiling and ratchet with its live count, and the files near their line ceilings.

    python ceilings.py --data DIR [--node NODE --node-modules DIR_WITH_node_modules] [--eslint] [--stock-python PY] [--selftest]

Reads DIR/src (a git archive) and DIR/files.tsv. The counts come from the tests' own functions: each module under
src/annzarro/tests/static is imported from its file (standard library + pytest), never rewritten. No product code is
imported or run. --node/--node-modules add the JS half of the type-literal check (the test's own tokeniser,
js_string_literals.mjs, with its package root pointed at --node-modules); --eslint adds the live warning count (ESLint
with the archive's eslint.config.mjs copied beside a node_modules link in a temporary folder).

Writes DIR/ceilings.json (everything), DIR/ceilings_ratchets.tsv (one row per ratchet), DIR/ceilings_files.tsv (one row
per static/js file with its limit) and DIR/ceilings_python.tsv (Python files over 600 lines). Deterministic.
--stock-python PY: a second Python (one linked against stock zlib) that measures the bundle's gzip size as CI does.
Also writes DIR/ceilings_top20.tsv (the 20 near-ceiling files with the least slack, then the highest churn30) and, when
DIR/tests_collect.txt exists, checks the test ids the layer manifests name against it.
--selftest: a planted positive and a negative control for the near-ceiling and stale-slack detectors.
"""
import argparse
import gzip
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import files as filelist  # noqa: E402

NEAR = 0.85


def load_test(src, name):
    path = os.path.join(src, "annzarro", "tests", "static", name + ".py")
    spec = importlib.util.spec_from_file_location("m5_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def per_file(found, ceiling, default=0):
    """Totals of a {file: n} count against a {file: ceiling} map."""
    over = {f: n for f, n in found.items() if n > ceiling.get(f, default)}
    stale = {f: [found.get(f, 0), c] for f, c in sorted(ceiling.items()) if found.get(f, 0) < c}
    return {"live": sum(found.values()), "ceiling": sum(ceiling.values()), "live_files": len(found),
            "ceiling_files": len(ceiling), "slack": sum(c - n for n, c in stale.values()), "over": over, "stale": stale}


def classify_lines(lines, ceilings, floor, near=NEAR):
    """One row per file: limit (its own ceiling or the floor), slack, near (lines >= near * limit), kind."""
    rows = []
    for rel, n in sorted(lines.items()):
        limit = ceilings.get(rel, floor)
        rows.append({"rel": rel, "lines": n, "limit": limit, "slack": limit - n, "near": n >= near * limit,
                     "kind": "frozen" if limit > floor else "general", "listed": rel in ceilings})
    return rows


def selftest():
    rows = {r["rel"]: r for r in classify_lines({"a.js": 700, "b.js": 510, "c.js": 509, "d.js": 590, "e.js": 100},
                                                {"a.js": 705, "d.js": 650}, 600)}
    assert rows["a.js"]["near"] and rows["a.js"]["kind"] == "frozen" and rows["a.js"]["slack"] == 5       # planted positive
    assert rows["b.js"]["near"] and rows["b.js"]["kind"] == "general" and rows["b.js"]["slack"] == 90     # exactly 0.85 * 600
    assert not rows["c.js"]["near"] and not rows["e.js"]["near"]                                          # negative controls
    assert rows["d.js"]["near"] and rows["d.js"]["slack"] == 60
    t = per_file({"x": 3, "y": 1}, {"x": 5, "z": 2})
    assert t["stale"] == {"x": [3, 5], "z": [0, 2]} and t["slack"] == 4 and t["over"] == {"y": 1}
    print("selftest ok")


def wc_lines(path):
    with open(path, "rb") as fh:
        return fh.read().count(b"\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--node")
    ap.add_argument("--node-modules", help="the folder that holds node_modules")
    ap.add_argument("--eslint", action="store_true")
    ap.add_argument("--stock-python")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    data = os.path.abspath(a.data)
    src = os.path.join(data, "src")
    tsv = {r["path"]: r for r in filelist.load(data)}
    out, rat = {}, []

    def row(name, counts, where, lowered, live, ceiling, slack, note=""):
        rat.append([name, counts, where, lowered, live, ceiling, slack, note])

    # ---------------------------------------------------------------- frontend_ratchets.json
    fr = load_test(src, "test_frontend_ratchets")
    js_files = fr.tree()
    live = fr.compute(js_files)
    ceil = json.loads(fr.CEILINGS.read_text(encoding="utf-8"))
    assert set(live) == set(ceil), (set(live) ^ set(ceil))
    out["frontend"] = {}
    for check in sorted(fr.COUNT_CHECKS) + ["body_swallow_try", "closure_lets"]:
        t = per_file(live[check], ceil[check])
        out["frontend"][check] = t
        row("frontend:" + check, "regex matches per static/js file" if check != "closure_lets" else "closure-level let in 4 files",
            "frontend_ratchets.json", "--write", t["live"], t["ceiling"], t["slack"],
            "%d files over; %d stale entries" % (len(t["over"]), len(t["stale"])))
    for check in ("expando_names", "event_names", "upward_imports"):
        new = sorted(set(live[check]) - set(ceil[check]))
        gone = sorted(set(ceil[check]) - set(live[check]))
        out["frontend"][check] = {"live": len(live[check]), "ceiling": len(ceil[check]), "new": new, "stale": gone}
        row("frontend:" + check, "distinct names in static/js", "frontend_ratchets.json", "--write", len(live[check]),
            len(ceil[check]), len(gone), "%d new; stale: %s" % (len(new), ", ".join(gone) or "none"))
    cyc_live, cyc_ok = live["import_cycles"], ceil["import_cycles"]
    out["frontend"]["import_cycles"] = {"live": [len(c) for c in cyc_live], "ceiling": [len(c) for c in cyc_ok],
                                        "new": fr.new_cycles(cyc_live, cyc_ok),
                                        "live_modules": sum(map(len, cyc_live)), "ceiling_modules": sum(map(len, cyc_ok))}
    row("frontend:import_cycles", "modules in import cycles (components)", "frontend_ratchets.json", "--write",
        "%d (%d)" % (sum(map(len, cyc_live)), len(cyc_live)), "%d (%d)" % (sum(map(len, cyc_ok)), len(cyc_ok)),
        sum(map(len, cyc_ok)) - sum(map(len, cyc_live)), "%d new cycles" % len(out["frontend"]["import_cycles"]["new"]))

    # ---------------------------------------------------------------- file lines
    lines = {rel: len(text.splitlines()) for rel, text in js_files.items()}
    frows = classify_lines(lines, ceil["file_lines"], fr.LINE_FLOOR)
    for r in frows:
        t = tsv.get("static/js/" + r["rel"], {})
        r.update(main_owned=t.get("main_owned", -1), churn30=t.get("churn30", -1), hot=t.get("hot", -1), tsv_lines=t.get("lines", -1))
    over = [r for r in frows if r["lines"] > fr.LINE_FLOOR]
    stale_fl = [r for r in frows if r["listed"] and r["slack"] > 0]
    listed_gone = sorted(set(ceil["file_lines"]) - set(lines))
    fl = per_file(live["file_lines"], ceil["file_lines"], fr.LINE_FLOOR)
    out["file_lines"] = {
        "js_files": len(lines), "js_lines": sum(lines.values()), "listed": len(ceil["file_lines"]),
        "over_floor": len(over), "lines_over_floor": sum(r["lines"] - fr.LINE_FLOOR for r in over),
        "lines_in_files_over_floor": sum(r["lines"] for r in over),
        "violations": fr.over_ceiling(live["file_lines"], ceil["file_lines"], default=fr.LINE_FLOOR),
        "near": sum(r["near"] for r in frows), "near_frozen": sum(r["near"] and r["kind"] == "frozen" for r in frows),
        "near_general": sum(r["near"] and r["kind"] == "general" for r in frows),
        "at_ceiling": sum(r["slack"] == 0 for r in frows if r["listed"]),
        "stale_entries": len(stale_fl), "stale_slack": sum(r["slack"] for r in stale_fl),
        "listed_now_at_or_under_floor": sorted(r["rel"] for r in frows if r["listed"] and r["lines"] <= fr.LINE_FLOOR),
        "listed_gone": listed_gone, "floor": fr.LINE_FLOOR,
        "tsv_mismatch": sorted(r["rel"] for r in frows if r["tsv_lines"] != r["lines"]),
    }
    row("frontend:file_lines", "lines of each static/js file over 600", "frontend_ratchets.json", "--write",
        "%d files, %d lines" % (len(over), out["file_lines"]["lines_in_files_over_floor"]),
        "%d entries, %d lines" % (len(ceil["file_lines"]), sum(ceil["file_lines"].values())), out["file_lines"]["stale_slack"],
        "%d violations; %d entries above live; %d listed files gone" % (len(out["file_lines"]["violations"]), len(stale_fl), len(listed_gone)))
    assert fl["live"] == out["file_lines"]["lines_in_files_over_floor"]

    # ---------------------------------------------------------------- new modules
    nm = load_test(src, "test_new_modules")
    new_mods = sorted(set(lines) - nm.BASE)
    bad = nm.unused_exports(nm.JS_ROOT, nm.BASE)
    marks = sum(text.count(nm.OK_MARK) for rel, text in js_files.items() if rel in new_mods)
    all_bad = nm.unused_exports(nm.JS_ROOT, set())
    base_bad = [b for b in all_bad if b not in bad]
    out["new_modules"] = {"base": len(nm.BASE), "base_missing": sorted(m for m in nm.BASE if m not in lines),
                          "live_modules": len(lines), "new": len(new_mods), "unused_exports_new": bad, "ok_marks_in_new": marks,
                          "unused_exports_base": len(base_bad), "unused_exports_base_files": len({b.split(":")[0] for b in base_bad}),
                          "base_lines": sum(lines[m] for m in nm.BASE if m in lines), "new_lines": sum(lines[m] for m in new_mods)}
    row("new modules: unused exports", "exports of a module outside base_js_modules.json that no static/js module imports",
        "test_new_modules.py, base_js_modules.json", "by hand (remove the export)", len(bad), 0, 0,
        "%d new modules of %d; %d export-unused-ok marks; base modules exempt hold %d such exports"
        % (len(new_mods), len(lines), marks, len(base_bad)))

    # ---------------------------------------------------------------- test names
    tr = load_test(src, "test_test_ratchet")
    listed = json.loads(tr.MANIFEST.read_text(encoding="utf-8"))
    now = tr.current()
    gone, new = tr.missing(listed, now), tr.unlisted(listed, now)
    kinds = {"py": [f for f in now if f.endswith(".py")], "mjs": [f for f in now if f.endswith(".mjs")]}
    out["test_names"] = {"files_listed": len(listed), "names_listed": sum(map(len, listed.values())), "files_now": len(now),
                         "names_now": sum(map(len, now.values())), "gone": gone, "unlisted": new,
                         "py_files": len(kinds["py"]), "py_names": sum(len(now[f]) for f in kinds["py"]),
                         "mjs_files": len(kinds["mjs"]), "mjs_names": sum(len(now[f]) for f in kinds["mjs"])}
    row("test names", "test functions and Node test names per test file (source names, not parametrised cases)",
        "test_test_ratchet.py, test_names.json", "--lower <file>", "%d in %d files" % (out["test_names"]["names_now"], len(now)),
        "%d in %d files" % (out["test_names"]["names_listed"], len(listed)), 0,
        "exact both ways: %d gone, %d unlisted" % (len(gone), len(new)))

    # ---------------------------------------------------------------- source-type literal ratchet
    lr = load_test(src, "test_literal_ratchet")
    t = per_file(lr.counts(lr.JS_ROOT), lr.CEILING)
    out["literal"] = t
    row("source-type literals", "'gene-score', 'cell-group', 'group-stat' per static/js file outside providers",
        "test_literal_ratchet.py CEILING", "by hand; tightness is tested", t["live"], t["ceiling"], t["slack"], "base was 53 in 18 files")

    # ---------------------------------------------------------------- fixed waits, figure reads
    fw = load_test(src, "test_no_fixed_waits")
    found = {}
    for d in fw.DIRS:
        for path in sorted((fw.TESTS / d).glob("**/*.py")):
            rel = path.relative_to(fw.TESTS).as_posix()
            if rel != fw.HELPER:
                n = len(fw.FIXED.findall(path.read_text()))
                if n:
                    found[rel] = n
    t = per_file(found, fw.LEGACY)
    assert bool(t["over"]) == bool(fw.violations(fw.TESTS, fw.LEGACY))
    out["fixed_waits"] = t
    row("fixed waits", "clock waits per browser or e2e test file", "test_no_fixed_waits.py, fixed_waits_legacy.json", "by hand",
        "%d in %d files" % (t["live"], t["live_files"]), "%d in %d files" % (t["ceiling"], t["ceiling_files"]), t["slack"],
        "%d stale entries (%d now hold none)" % (len(t["stale"]), sum(1 for n, _ in t["stale"].values() if n == 0)))
    fg = load_test(src, "test_figure_reads")
    found = {}
    for path in sorted((fg.TESTS / "browser").glob("**/*.py")):
        n = len(fg.raw_reads(path.read_text()))
        if n:
            found[path.relative_to(fg.TESTS).as_posix()] = n
    t = per_file(found, fg.LEGACY)
    out["figure_reads"] = t
    row("raw figure reads in waits", "wait_for_function strings reading .data/.layout raw, per browser test file",
        "test_figure_reads.py, figure_reads_legacy.json", "by hand; tightness is tested", t["live"], t["ceiling"], t["slack"], "empty list: a ban")

    # ---------------------------------------------------------------- bundle size
    bs = load_test(src, "test_bundle_size")
    import glob
    paths = glob.glob(os.path.join(src, "scripts", "plotly", "plotly-*-annzarro.min.js"))
    with open(paths[0], "rb") as fh:
        blob = fh.read()
    raw, packed = bs.sizes(blob)
    import zlib
    out["bundle"] = {"bytes": raw, "gzip": packed, "max_bytes": bs.MAX_BYTES, "max_gzip": bs.MAX_GZIP, "zlib": zlib.ZLIB_RUNTIME_VERSION,
                     "check": len(gzip.compress(blob, 9))}
    row("Plotly bundle bytes", "size of scripts/plotly/plotly-*-annzarro.min.js", "test_bundle_size.py MAX_BYTES", "by hand", raw, bs.MAX_BYTES,
        bs.MAX_BYTES - raw, "a build artefact, not source")
    row("Plotly bundle gzip", "gzip -9 size (zlib %s here)" % zlib.ZLIB_RUNTIME_VERSION, "test_bundle_size.py MAX_GZIP", "by hand", packed,
        bs.MAX_GZIP, bs.MAX_GZIP - packed, "CI measures under stock zlib (full-suite.yml LQ1)")
    if a.stock_python:
        code = "import gzip,sys,zlib;b=open(sys.argv[1],'rb').read();print(zlib.ZLIB_RUNTIME_VERSION, len(b), len(gzip.compress(b, 9)))"
        got = subprocess.run([a.stock_python, "-c", code, paths[0]], stdout=subprocess.PIPE, check=True).stdout.decode().split()
        assert int(got[1]) == raw and "zlib-ng" not in got[0], got
        out["bundle"].update(stock_zlib=got[0], stock_gzip=int(got[2]))
        row("Plotly bundle gzip, stock zlib", "gzip -9 size (zlib %s, a second Python)" % got[0], "test_bundle_size.py MAX_GZIP", "by hand",
            int(got[2]), bs.MAX_GZIP, bs.MAX_GZIP - int(got[2]), "the number CI's stock-zlib job sees, if its zlib compresses alike")

    # ---------------------------------------------------------------- type literals in the agent layer
    tl = load_test(src, "test_no_type_literals")
    allow = tl.allowed()
    py_hits = tl.hits("*.py")
    out["type_literals"] = {"allow_lines": len(allow), "py_hits": len(py_hits),
                            "py_pairs": len({(r, v) for r, _, v in py_hits}), "py_allow": sum(1 for k in allow if k[0].endswith(".py")),
                            "js_allow": sum(1 for k in allow if k[0].endswith(".js")),
                            "py_unlisted": sorted({(r, v) for r, _, v in py_hits} - set(allow))}
    if a.node and a.node_modules:
        mjs = (tl.Path(tl.__file__).with_name("js_string_literals.mjs")).read_text(encoding="utf-8")
        needle = "new URL('../../../package.json', import.meta.url)"
        assert needle in mjs
        code = mjs.replace(needle, json.dumps(os.path.join(os.path.abspath(a.node_modules), "package.json")))
        names = tl.panel_types() | tl.provider_types()
        js_hits = []
        for folder, pattern in tl.SCANNED:
            if pattern != "*.js":
                continue
            texts = {p.relative_to(tl.ROOT).as_posix(): p.read_text(encoding="utf-8") for p in sorted((tl.ROOT / folder).rglob(pattern))}
            done = subprocess.run([a.node, "--max-old-space-size=2048", "--input-type=module", "-e", code], input=json.dumps(texts),
                                  capture_output=True, text=True, timeout=110)
            assert done.returncode == 0, done.stderr[-2000:]
            for rel, lits in json.loads(done.stdout).items():
                js_hits.extend((rel, line, value) for line, value in lits if tl.names_a_type(value, names))
            out["type_literals"]["js_files_scanned"] = len(texts)
        out["type_literals"].update(js_hits=len(js_hits), js_pairs=len({(r, v) for r, _, v in js_hits}),
                                    js_unlisted=sorted({(r, v) for r, _, v in js_hits} - set(allow)))
    tlo = out["type_literals"]
    row("agent-layer type literals", "(file, literal) pairs naming a panel or provider type in annzarro/agent, annzarro/server/agent, static/js/agents",
        "test_no_type_literals.py, type_literals_allowlist.txt", "delete the line; a line matching nothing fails",
        "%d py + %s js pairs" % (tlo["py_pairs"], tlo.get("js_pairs", "not measured")), "%d lines (%d py, %d js)" % (len(allow), tlo["py_allow"], tlo["js_allow"]),
        0, "exact both ways; one-source lanes C and D remove them")

    # ---------------------------------------------------------------- lint warnings
    with open(os.path.join(src, "annzarro", "tests", "layers", "config.json"), encoding="utf-8") as fh:
        cap = json.load(fh)["lint_warning_cap"]
    out["lint"] = {"cap": cap}
    if a.eslint and a.node and a.node_modules:
        tmp = tempfile.mkdtemp(prefix="m5-eslint-")
        try:
            shutil.copy(os.path.join(src, "eslint.config.mjs"), os.path.join(tmp, "eslint.config.mjs"))
            os.symlink(os.path.join(os.path.abspath(a.node_modules), "node_modules"), os.path.join(tmp, "node_modules"))
            done = subprocess.run([a.node, "--max-old-space-size=2048", os.path.join(os.path.abspath(a.node_modules), "node_modules", "eslint", "bin", "eslint.js"),
                                   "--no-cache", "-c", os.path.join(tmp, "eslint.config.mjs"), "--format", "json", "static/js", "annzarro/tests/js"],
                                  cwd=src, capture_output=True, text=True, timeout=540)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        res = json.loads(done.stdout)
        rules, per = {}, {}
        for f in res:
            for m in f["messages"]:
                if m["severity"] == 1:
                    rules[m["ruleId"]] = rules.get(m["ruleId"], 0) + 1
                    rel = os.path.relpath(f["filePath"], src)
                    per[rel] = per.get(rel, 0) + 1
        out["lint"].update(rc=done.returncode, files=len(res), errors=sum(f["errorCount"] for f in res), warnings=sum(f["warningCount"] for f in res),
                           by_rule=dict(sorted(rules.items(), key=lambda kv: (-kv[1], str(kv[0])))),
                           top_files=sorted(per.items(), key=lambda kv: (-kv[1], kv[0]))[:15])
        assert out["lint"]["warnings"] == sum(rules.values())
    lw = out["lint"].get("warnings")
    row("ESLint warnings", "warnings of `eslint static/js annzarro/tests/js` (errors always fail)", "layers/config.json lint_warning_cap, scripts/gate.py lint_check",
        "edit config.json and the pin in test_layers_plumbing.py", lw if lw is not None else "not measured", cap,
        cap - lw if lw is not None else "", "rules: " + ", ".join("%s %d" % kv for kv in out["lint"].get("by_rule", {}).items()))

    # ---------------------------------------------------------------- ESLint spread exemption, silent-gap, other allow-lists (entries only)
    cfg = open(os.path.join(src, "eslint.config.mjs"), encoding="utf-8").read()
    legacy = re.findall(r'"([^"]+)"', re.search(r"SPREAD_LEGACY = \[(.*?)\];", cfg, re.S).group(1))
    spread = re.compile(r"Math\.(?:max|min)\([^;\n]*\.\.\.")
    held = {f: len(spread.findall(open(os.path.join(src, f), encoding="utf-8").read())) for f in legacy}
    out["spread_legacy"] = held
    row("ESLint SPREAD_LEGACY", "files exempt from the Math.max(...x) rule", "eslint.config.mjs", "delete the entry", "%d files, %d spreads (regex, one line)"
        % (len(legacy), sum(held.values())), "%d files" % len(legacy), sum(1 for n in held.values() if n == 0),
        "; ".join("%s %d" % kv for kv in sorted(held.items())))
    out["eslint_config"] = {k: bool(re.search(k, cfg)) for k in ("max-lines", "complexity", "max-depth", "max-params", "max-statements")}
    others = {}
    for rel in ("annzarro/tests/utils/host_words_allow.json", "annzarro/tests/js/host-words.allow.json", "annzarro/tests/browser/desktop-words.allow.json"):
        with open(os.path.join(src, rel), encoding="utf-8") as fh:
            d = json.load(fh)
        others[rel] = {"top_level_keys": len(d) if hasattr(d, "__len__") else None, "type": type(d).__name__}
    sinks = open(os.path.join(src, "annzarro/tests/js/html-sinks.test.mjs"), encoding="utf-8").read()
    block = sinks[sinks.index("const ALLOW = {"):]
    block = block[:block.index("\n};")]
    others["annzarro/tests/js/html-sinks.test.mjs ALLOW"] = {"entries": len(re.findall(r'(?m)^\s*"[^"\n]+ :: ', block))}
    out["other_allow_lists"] = others
    hw_py = json.load(open(os.path.join(src, "annzarro/tests/utils/host_words_allow.json"), encoding="utf-8"))
    hw_js = json.load(open(os.path.join(src, "annzarro/tests/js/host-words.allow.json"), encoding="utf-8"))
    dw = json.load(open(os.path.join(src, "annzarro/tests/browser/desktop-words.allow.json"), encoding="utf-8"))
    others["counts"] = {"host_words_py_files": len(hw_py), "host_words_py_texts": sum(len(v["texts"]) for v in hw_py.values()),
                        "host_words_js_strings": len(hw_js["strings"]), "host_words_js_paths": len(hw_js["paths"]), "desktop_words_texts": len(dw["texts"])}
    oc = others["counts"]
    row("HTML sinks ALLOW", "reviewed 'file :: piece' markup pieces in static/js", "annzarro/tests/js/html-sinks.test.mjs", "delete the entry; an unused entry fails",
        "not run (Node test)", "%d entries" % others["annzarro/tests/js/html-sinks.test.mjs ALLOW"]["entries"], "", "exact: the test fails on a stale entry")
    row("host words, Python", "literals saying server/host/upload/remote in scanned Python files", "annzarro/tests/utils/host_words_allow.json, test_host_words.py",
        "delete the text; an entry matching no literal fails", "not run (imports the product)", "%d texts in %d files" % (oc["host_words_py_texts"], oc["host_words_py_files"]), "", "exact")
    row("host words, JS", "strings of static/js saying the four words", "annzarro/tests/js/host-words.allow.json, host-words-scan.test.mjs",
        "delete the entry; a string no longer there fails", "not run (Node test)", "%d strings, %d path prefix" % (oc["host_words_js_strings"], oc["host_words_js_paths"]), "", "the list only shrinks")
    row("desktop words", "texts the desktop walk may meet", "annzarro/tests/browser/desktop-words.allow.json", "n/a", "not run (browser)", "%d texts" % oc["desktop_words_texts"], "", "empty: a ban")
    with open(os.path.join(src, "annzarro", "tests", "layers", "l1.json"), encoding="utf-8") as fh:
        l1 = json.load(fh)
    with open(os.path.join(src, "annzarro", "tests", "layers", "canary-linux.json"), encoding="utf-8") as fh:
        canary = json.load(fh)
    with open(os.path.join(src, "annzarro", "tests", "layers", "config.json"), encoding="utf-8") as fh:
        config = json.load(fh)
    out["manifests"] = {"l1": {k: len(v["tests"]) for k, v in l1["lanes"].items()}, "canary": len(canary["tests"]),
                        "pins": len(config["l1_pick"]["pins"]), "provisional_browser_files": len(config["provisional_browser_files"]),
                        "l1_budget_seconds": config["l1_budget_seconds"], "canary_budget_seconds": canary["budget_seconds"],
                        "l1_lane_seconds": {k: [v["seconds"], v["budget"]] for k, v in l1["lanes"].items()}}
    # the test ids these manifests name: a removed test that is named here breaks the gate's manifest stage, not only test_names.json
    l1_ids = [e["id"] for v in l1["lanes"].values() for e in v["tests"]]
    named = {"l1": l1_ids, "canary": [t["id"] for t in canary["tests"]], "pins": sorted(config["l1_pick"]["pins"])}

    def source_name(tid):                                   # file::[Class::]function, the parameters cut off: a name of test_names.json
        return tid.split("[")[0]
    listed_names = {f + "::" + n for f, ns in now.items() for n in ns}
    man = out["manifests"]
    man["l1_source_names"] = len({source_name(t) for t in l1_ids})
    man["l1_files"] = len({t.split("::")[0] for t in l1_ids})
    man["names_not_in_test_names"] = {k: sorted({source_name(t) for t in v} - listed_names)[:20] for k, v in named.items()}
    man["provisional_files_missing"] = sorted(f for f in config["provisional_browser_files"] if not os.path.isfile(os.path.join(src, f)))
    collected = os.path.join(data, "tests_collect.txt")
    if os.path.isfile(collected):
        with open(collected, encoding="utf-8") as fh:
            ids = {line.rstrip("\n") for line in fh if "::" in line and line.startswith("annzarro/")}
        man["collected_ids"] = len(ids)
        man["not_collected"] = {k: sorted(set(v) - ids)[:20] for k, v in named.items()}
        man["not_collected_n"] = {k: len(set(v) - ids) for k, v in named.items()}
    row("L1 manifest", "test ids picked for L1 (python + browser lanes)", "annzarro/tests/layers/l1.json, scripts/gate.py manifest stage",
        "gate.py l1 pick (a re-pick)", "%d ids, %d source names, %d files" % (len(l1_ids), man["l1_source_names"], man["l1_files"]),
        "planned s per lane: " + ", ".join("%s %.0f of %.0f" % (k, v[0], v[1]) for k, v in sorted(man["l1_lane_seconds"].items())), "",
        "an id not collected fails the manifest stage; not collected here: %s" % man.get("not_collected_n", "not checked"))
    row("L1 wall time", "measured L1 wall over the last 20 runs", "scripts/gate.py BUDGET_MEDIAN_S, BUDGET_P90_S; config.json l1_budget_seconds",
        "n/a", "not measured (a ledger on the operator's machine)", "median %d s, p90 %d s" % (config["l1_budget_seconds"]["planned"], config["l1_budget_seconds"]["hard"]), "", "gate.py budget")
    row("Linux canary set", "tests that failed only on CI", "annzarro/tests/layers/canary-linux.json, .github/workflows/tests.yml", "the lead's approval",
        "%d tests" % len(canary["tests"]), "%d s (a warning, not a failure)" % canary["budget_seconds"], "", "ids must exist (test_layers_ci.py)")
    row("L1 pins", "tests the pick always takes", "annzarro/tests/layers/config.json l1_pick.pins", "by hand", "%d ids" % len(named["pins"]), "", "",
        "a pin that is not a test stops the pick")

    # ---------------------------------------------------------------- Python sizes (no ceiling exists)
    py = []
    for path, r in sorted(tsv.items()):
        if path.endswith(".py") and r["cls"] in ("py", "tpy", "tbrowser", "tool"):
            n = wc_lines(os.path.join(src, path))
            assert n == r["lines"], path
            py.append({"path": path, "cls": r["cls"], "lines": n, "main_owned": r["main_owned"], "churn30": r["churn30"], "hot": r["hot"]})
    prod = [r for r in py if r["cls"] == "py"]
    tests = [r for r in py if r["cls"] in ("tpy", "tbrowser")]
    out["python"] = {"product_files": len(prod), "product_lines": sum(r["lines"] for r in prod),
                     "over": {str(k): sum(r["lines"] > k for r in prod) for k in (600, 1000, 1500)},
                     "lines_over_600": sum(r["lines"] - 600 for r in prod if r["lines"] > 600),
                     "test_files": len(tests), "test_lines": sum(r["lines"] for r in tests),
                     "tests_over": {str(k): sum(r["lines"] > k for r in tests) for k in (600, 1000, 1500)},
                     "tool_over_600": [r["path"] for r in py if r["cls"] == "tool" and r["lines"] > 600]}
    desktop = sorted((r["lines"], p) for p, r in tsv.items() if r["cls"] == "js" and not p.startswith("static/js/"))
    out["js_outside_static"] = {"files": len(desktop), "lines": sum(n for n, _ in desktop), "over_600": [[p, n] for n, p in desktop if n > 600]}

    # ---------------------------------------------------------------- write
    with open(os.path.join(data, "ceilings.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True, default=list)
        fh.write("\n")
    with open(os.path.join(data, "ceilings_ratchets.tsv"), "w", encoding="utf-8") as fh:
        fh.write("ratchet\tcounts\tfile\tlowered_by\tlive\tceiling\tslack\tnote\n")
        for r in rat:
            fh.write("\t".join(str(x) for x in r) + "\n")
    with open(os.path.join(data, "ceilings_files.tsv"), "w", encoding="utf-8") as fh:
        cols = ["rel", "lines", "limit", "slack", "near", "kind", "listed", "main_owned", "churn30", "hot"]
        fh.write("\t".join(cols) + "\n")
        for r in sorted(frows, key=lambda r: (-r["lines"], r["rel"])):
            fh.write("\t".join(str(int(r[c]) if isinstance(r[c], bool) else r[c]) for c in cols) + "\n")
    with open(os.path.join(data, "ceilings_python.tsv"), "w", encoding="utf-8") as fh:
        cols = ["path", "cls", "lines", "main_owned", "churn30", "hot"]
        fh.write("\t".join(cols) + "\n")
        for r in sorted(py, key=lambda r: (-r["lines"], r["path"])):
            if r["lines"] > 600:
                fh.write("\t".join(str(r[c]) for c in cols) + "\n")
    near = sorted((r for r in frows if r["near"]), key=lambda r: (r["slack"], -r["churn30"], -r["lines"], r["rel"]))
    out["top20"] = [r["rel"] for r in near[:20]]
    with open(os.path.join(data, "ceilings_top20.tsv"), "w", encoding="utf-8") as fh:
        cols = ["rel", "lines", "limit", "slack", "kind", "main_owned", "churn30", "hot"]
        fh.write("\t".join(cols) + "\n")
        for r in near[:20]:
            fh.write("\t".join(str(r[c]) for c in cols) + "\n")
    summary = {k: out[k] for k in ("file_lines", "new_modules", "test_names", "python", "lint", "bundle", "type_literals", "manifests", "js_outside_static")}
    for k in ("unused_exports_new",):
        summary["new_modules"] = dict(summary["new_modules"], **{k: len(out["new_modules"][k])})
    print(json.dumps(summary, indent=1, sort_keys=True, default=list))


if __name__ == "__main__":
    main()
