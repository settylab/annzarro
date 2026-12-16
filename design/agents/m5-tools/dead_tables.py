#!/usr/bin/env python3
"""Tables and cross-checks for section 3 (dead exports and unreachable code).

    dead_tables.py --data DIR [--root DIR/src]

Reads DIR/dead_js.json, DIR/dead_py.json, DIR/dead_web.json and DIR/files.tsv; prints Markdown tables and writes
DIR/dead_summary.json. Cross-checks, each an independent count of a total the detectors report:
  * exports of static/js counted with the regular expressions of the existing guard
    (annzarro/tests/static/test_new_modules.py, copied here, not imported), against the AST count;
  * the guard's own verdict with an empty base list and waivers ignored, against the AST classes;
  * top level `def` and `class` lines of the product Python counted by regular expression, against the AST count;
  * settings counted as `type:` lines below a `properties:` key of the schema.
"""
import argparse
import json
import os
import re

EXPORT_DECL = re.compile(r"^\s*export\s+(?:async\s+)?(?:function\*?|class|const|let|var)\s+([A-Za-z_$][\w$]*)", re.M)
EXPORT_LIST = re.compile(r"^\s*export\s*\{([^}]*)\}(?!\s*from)", re.M | re.S)
EXPORT_FROM = re.compile(r"^\s*export\s*\{([^}]*)\}\s*from\s*['\"]([^'\"]+)['\"]", re.M | re.S)
EXPORT_DEFAULT = re.compile(r"^\s*export\s+default\b", re.M)
IMPORT = re.compile(
    r"\b(?:import|export)\s*(\*(?:\s+as\s+[\w$]+)?|\{[^}]*\}|[\w$]+(?:\s*,\s*(?:\{[^}]*\}|\*\s+as\s+[\w$]+))?)\s*from\s*['\"]([^'\"]+)['\"]")
IMPORT_BARE_DYNAMIC = re.compile(r"import\(\s*['\"]([^'\"]+)['\"]\s*\)")


def names(block):
    out = []
    for part in block.split(","):
        part = part.strip()
        if part:
            out.append(re.split(r"\s+as\s+", part)[-1].strip() if " as " in part else part)
    return out


def exports_of(text):
    found = {}
    for m in EXPORT_DECL.finditer(text):
        found[m.group(1)] = text.count("\n", 0, m.start(1)) + 1
    for rx in (EXPORT_LIST, EXPORT_FROM):
        for m in rx.finditer(text):
            for n in names(m.group(1)):
                found[n] = text.count("\n", 0, m.start()) + 1
    for m in EXPORT_DEFAULT.finditer(text):
        found["default"] = text.count("\n", 0, m.start()) + 1
    return found


def imported_names(clause):
    clause = clause.strip()
    if clause.startswith("*") or "* as" in clause:
        return None
    got = set()
    if "{" in clause:
        for part in clause[clause.index("{") + 1:clause.index("}")].split(","):
            if part.strip():
                got.add(part.strip().split()[0])
        clause = clause[:clause.index("{")]
    if clause.strip().strip(",").strip():
        got.add("default")
    return got


def guard(texts):
    """The existing guard's rule over {path below static/js: text}: exports no other static/js module imports."""
    used = {}
    for rel, text in texts.items():
        here = os.path.dirname(rel)
        for m in IMPORT.finditer(text):
            if not m.group(2).startswith("."):
                continue
            target = os.path.normpath(os.path.join(here, m.group(2)))
            got = imported_names(m.group(1))
            if got is None or used.get(target, set()) is None:
                used[target] = None
            else:
                used.setdefault(target, set()).update(got)
        for m in IMPORT_BARE_DYNAMIC.finditer(text):
            if m.group(1).startswith("."):
                used[os.path.normpath(os.path.join(here, m.group(1)))] = None
    bad, whole = [], 0
    for rel, text in texts.items():
        got = used.get(rel, set())
        if got is None:
            whole += 1
            continue
        lines = text.split("\n")
        for name, line in exports_of(text).items():
            if name not in got:
                nearby = lines[line - 1] + (lines[line - 2] if line >= 2 else "")
                bad.append((rel, name, "export-unused-ok:" in nearby))
    return bad, whole


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--root")
    a = ap.parse_args()
    root = a.root or os.path.join(a.data, "src")
    files = {}
    with open(os.path.join(a.data, "files.tsv"), encoding="utf-8") as fh:
        head = fh.readline().rstrip("\n").split("\t")
        for line in fh:
            r = dict(zip(head, line.rstrip("\n").split("\t")))
            files[r["path"]] = r
    js = json.load(open(os.path.join(a.data, "dead_js.json"), encoding="utf-8"))
    py = json.load(open(os.path.join(a.data, "dead_py.json"), encoding="utf-8"))
    web = json.load(open(os.path.join(a.data, "dead_web.json"), encoding="utf-8"))

    def own(path):
        f = files.get(path, {})
        return "%s / %s" % ("yes" if f.get("main_owned") == "1" else "no", f.get("churn30", "?"))

    def read(p):
        with open(os.path.join(root, p), encoding="utf-8") as fh:
            return fh.read()

    summary = {}
    # ---- cross-checks
    texts = {p[len("static/js/"):]: read(p) for p in sorted(files) if p.startswith("static/js/") and p.endswith(".js")}
    regex_exports = sum(len(exports_of(t)) for t in texts.values())
    ast_exports_static = sum(m["exports"] for m in js["modules"] if m["path"].startswith("static/js/"))
    base = set(json.load(open(os.path.join(root, "annzarro/tests/static/base_js_modules.json"), encoding="utf-8"))["modules"])
    bad, whole = guard(texts)
    marks = sum(t.count("export-unused-ok:") for t in texts.values())
    ast_not_used = {(e["path"][len("static/js/"):], e["name"]) for e in js["exports"] if e["path"].startswith("static/js/")}
    guard_set = {(r, n) for r, n, _ in bad}
    summary["crosscheck"] = {
        "static_js_modules": len(texts), "exports_regex": regex_exports, "exports_ast": ast_exports_static,
        "guard_base_modules": len(base), "guard_new_modules": len([t for t in texts if t not in base]),
        "guard_waivers_in_source": marks,
        "guard_rule_all_modules": len(bad), "guard_rule_in_base_modules": sum(1 for r, n, w in bad if r in base),
        "guard_rule_in_new_modules_waived": sum(1 for r, n, w in bad if r not in base and w),
        "guard_rule_in_new_modules_not_waived": sum(1 for r, n, w in bad if r not in base and not w),
        "modules_taken_whole_by_namespace_or_dynamic_import": whole,
        "ast_exports_without_live_product_importer": len(ast_not_used),
        "in_both": len(ast_not_used & guard_set), "ast_only": len(ast_not_used - guard_set), "guard_only": len(guard_set - ast_not_used),
        "ast_only_in_namespace_modules": sum(1 for r, n in ast_not_used - guard_set if True),
    }
    dead_exp = [e for e in js["exports"] if e["cls"] in ("dead-nothing", "dead-tests") and e["path"].startswith("static/js/")]
    summary["dead_exports_vs_guard"] = {
        "dead_nothing_or_tests": len(dead_exp),
        "in_base_modules": sum(1 for e in dead_exp if e["path"][10:] in base),
        "in_new_modules_waived": sum(1 for e in dead_exp if e["path"][10:] not in base and e["mark"]),
        "in_new_modules_not_waived": sum(1 for e in dead_exp if e["path"][10:] not in base and not e["mark"]),
    }
    n_def = 0
    for p, f in sorted(files.items()):
        if f["cls"] == "py" and p.endswith(".py"):
            n_def += len(re.findall(r"^(?:async\s+def|def|class)\s+\w+", read(p), flags=re.M))
    schema = read("annzarro/config/schema.yaml")
    n_set = 0
    lines = schema.split("\n")
    for i, raw in enumerate(lines):
        m = re.match(r"^( +)type:", raw)
        if not m:
            continue
        # a leaf: no `properties:` at the same indent before the next shallower line
        ind = len(m.group(1))
        leaf = True
        for nxt in lines[i + 1:]:
            if not nxt.strip() or nxt.lstrip().startswith("#"):
                continue
            k = len(nxt) - len(nxt.lstrip())
            if k < ind:
                break
            if k == ind and nxt.strip().startswith("properties:"):
                leaf = False
                break
        j = i - 1
        while j >= 0 and (len(lines[j]) - len(lines[j].lstrip()) >= ind or not lines[j].strip()):
            if len(lines[j]) - len(lines[j].lstrip()) == ind and lines[j].strip().startswith("properties:"):
                leaf = False
            j -= 1
        n_set += leaf
    summary["crosscheck"].update({"py_top_level_def_class_regex": n_def, "py_function_plus_class_ast": py["totals"]["by_kind"]["function"] + py["totals"]["by_kind"]["class"],
                                  "settings_regex": n_set, "settings_parser": web["totals"]["settings"]})

    # ---- JS tables
    def tot(rows):
        return {"n": len(rows), "lines": sum(r.get("lines", 0) for r in rows)}
    jb = js["bindings"]
    loaded = [b for b in jb if b["moduleLoaded"] == "product"]
    summary["js"] = {
        "totals": js["totals"],
        "nothing": tot([b for b in loaded if b["cls"] == "nothing"]),
        "nothing_marked": tot([b for b in loaded if b["cls"] == "nothing" and b["mark"]]),
        "nothing_unmarked": tot([b for b in loaded if b["cls"] == "nothing" and not b["mark"]]),
        "tests": tot([b for b in loaded if b["cls"] == "tests"]),
        "tests_marked": tot([b for b in loaded if b["cls"] == "tests" and b["mark"]]),
        "tests_20plus": tot([b for b in loaded if b["cls"] == "tests" and b["lines"] >= 20]),
        "unloaded_modules": js["unreachableModules"],
        "exports_by_class_marked": {c: sum(1 for e in js["exports"] if e["cls"] == c and e["mark"]) for c in sorted({e["cls"] for e in js["exports"]})},
        "exports_by_class_main_owned": {c: sum(1 for e in js["exports"] if e["cls"] == c and files.get(e["path"], {}).get("main_owned") == "1") for c in sorted({e["cls"] for e in js["exports"]})},
    }
    print("## JS: top level bindings no live code reaches (class nothing)\n")
    print("| File | Name | Line | Lines | Waiver | Main / churn30 |\n|---|---|---|---|---|---|")
    for b in sorted([b for b in loaded if b["cls"] == "nothing"], key=lambda b: (b["path"], b["line"])):
        print("| %s | `%s` | %d | %d | %s | %s |" % (b["path"], b["name"], b["line"], b["lines"], "yes" if b["mark"] else "", own(b["path"])))
    print("\n## JS: per file\n")
    per = {}
    for b in loaded:
        d = per.setdefault(b["path"], {"nothing": [0, 0], "tests": [0, 0]})
        d[b["cls"]][0] += 1
        d[b["cls"]][1] += b["lines"]
    print("| File | nothing n | nothing lines | tests n | tests lines | Main / churn30 |\n|---|---|---|---|---|---|")
    for p, d in sorted(per.items(), key=lambda kv: -(kv[1]["nothing"][1] + kv[1]["tests"][1])):
        print("| %s | %d | %d | %d | %d | %s |" % (p, d["nothing"][0], d["nothing"][1], d["tests"][0], d["tests"][1], own(p)))
    print("\n## JS: tests only, 10 lines or more\n")
    print("| File | Name | Line | Lines | Waiver | Main / churn30 |\n|---|---|---|---|---|---|")
    for b in sorted([b for b in loaded if b["cls"] == "tests" and b["lines"] >= 10], key=lambda b: -b["lines"]):
        print("| %s | `%s` | %d | %d | %s | %s |" % (b["path"], b["name"], b["line"], b["lines"], "yes" if b["mark"] else "", own(b["path"])))
    print("\n## JS: export classes per directory\n")
    dirs = {}
    for e in js["exports"]:
        k = "/".join(e["path"].split("/")[:3]) if e["path"].startswith("static/js/") and e["path"].count("/") > 2 else os.path.dirname(e["path"])
        dirs.setdefault(k, {}).setdefault(e["cls"], 0)
        dirs[k][e["cls"]] += 1
    cls_order = ["dead-nothing", "dead-tests", "export-surplus", "export-tests-only", "reexport-unused", "reexport-tests-only"]
    print("| Directory | " + " | ".join(cls_order) + " |\n|---|" + "---|" * len(cls_order))
    for k, d in sorted(dirs.items()):
        print("| %s | " % k + " | ".join(str(d.get(c, 0)) for c in cls_order) + " |")
    print("\n## JS: function valued properties and methods never named\n")
    print("| File | Owner | Name | Kind | Line | Lines | Class |\n|---|---|---|---|---|---|---|")
    for m in js["methods"]:
        print("| %s | %s | `%s` | %s | %d | %d | %s |" % (m["path"], m["klass"], m["name"], m["kind"], m["line"], m["lines"], m["cls"]))

    # ---- Python tables
    print("\n## Python items\n")
    print("| Class | Confidence | File | Name | Kind | Line | Lines | Flags | Main / churn30 |\n|---|---|---|---|---|---|---|---|---|")
    for i in py["items"]:
        print("| %s | %s | %s | `%s` | %s | %d | %d | %s | %s |" % (i["cls"], i["confidence"], i["path"], i["name"], i["kind"], i["line"], i["lines"], "; ".join(i["flags"]), own(i["path"])))
    summary["py"] = py["totals"]
    print("\n## Python modules without a product importer\n")
    for m in py["modules"]:
        print("| %s | %d | %s | %s | %s |" % (m["path"], m["lines"], m["n_test_importers"], "script" if m["main_guard"] else "", json.dumps(m["n_mentions"])))
    # ---- web
    print("\n## CSS\n")
    print("| Class | Status | Whole rules | Lines | Selectors only | First rule |\n|---|---|---|---|---|---|")
    for c in web["css"]:
        print("| `%s` | %s | %d | %d | %d | %s |" % (c["class"], c["status"], c["rules_whole"], c["lines"], c["rules_partial"], c["where"][0]))
    summary["web"] = web["totals"]
    with open(os.path.join(a.data, "dead_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print("\n## summary\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "py"}, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
