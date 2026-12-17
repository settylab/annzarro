#!/usr/bin/env python3
"""Unused CSS classes, templates and configuration settings (M5 inventory, section 3).

    dead_web.py --data DIR [--root DIR/src] [--vendor DIR] [--selftest]

Reads DIR/files.tsv and DIR/allfiles.txt and the sources under --root; writes DIR/dead_web.json.
--vendor DIR: static/vendor of a checkout (untracked; its css/ and js/ are read): a class a vendored library sets is
not reported. --selftest: planted positives and negative controls, exit 1 when one is missed.

CSS      every class name in a selector of static/css/*.css. Used = the name occurs, bounded by characters that
         cannot be part of a class name, in product JS, HTML or Python (tests and docs are counted apart). A name
         may be built from parts: when a prefix of the name that ends in "-" or "_" occurs directly before `${`,
         a quote plus `+`, or a Jinja `{{`, the class is "built" and not reported. Lines: a rule is removable when
         every selector of its list holds an unused class (its whole line span); otherwise only a selector goes.
Templates  templates/*.html named in no product Python file and no other template.
Settings   every leaf of annzarro/config/schema.yaml (indentation parser: a key below `properties:` without its
         own `properties:`). Read = the key occurs as a word in product Python or JS outside annzarro/config.
"""
import argparse
import json
import os
import re
import sys

CLASS = re.compile(r"\.(-?[A-Za-z_][\w-]*)")
NESTING = ("@media", "@supports", "@layer", "@container")


def rules_of(text):
    """Style rules of a stylesheet: (selector text, first line, last line)."""
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    out, i, n = [], 0, len(text)
    start = 0

    def line(pos):
        return text.count("\n", 0, pos) + 1

    stack = []          # closing positions are found by walking
    while i < n:
        c = text[i]
        if c == "{":
            prelude = text[start:i].strip()
            if prelude.startswith(NESTING):
                stack.append("nest")
                start = i + 1
            elif prelude.startswith("@"):
                depth, j = 1, i + 1
                while j < n and depth:
                    depth += text[j] == "{"
                    depth -= text[j] == "}"
                    j += 1
                i = j - 1
                start = j
            else:
                j = text.find("}", i)
                j = n - 1 if j < 0 else j
                first = start + (len(text[start:i]) - len(text[start:i].lstrip()))
                out.append((prelude, line(first), line(j)))
                i = j
                start = j + 1
        elif c == "}":
            if stack:
                stack.pop()
            start = i + 1
        elif c == ";" and not stack and text[start:i].strip().startswith("@"):
            start = i + 1
        i += 1
    return out


def split_selectors(prelude):
    parts, depth, cur = [], 0, ""
    for ch in prelude:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def selector_classes(sel):
    sel = re.sub(r"\[[^\]]*\]", " ", sel)        # attribute values are not classes
    sel = re.sub(r"(?<=\d)\.\d+", "", sel)
    return CLASS.findall(sel)


_TOKENS = {}


def occurs(name, text):
    """name occurs in text, bounded by characters that cannot be part of a class name (a token set per text, built once)."""
    key = id(text)
    if key not in _TOKENS:
        _TOKENS[key] = (text, set(re.findall(r"[\w.-]*[\w-]", text)) | set(re.findall(r"[\w-]+", text)))
    return name in _TOKENS[key][1]


def built_prefix(name, text):
    """A prefix of name (ending in - or _) that the text glues a computed part to."""
    cuts = [m.end() for m in re.finditer(r"[-_]", name)]
    for cut in sorted(cuts, reverse=True):
        p = name[:cut]
        if len(p) < 3:
            continue
        if re.search(r"(?<![\w-])" + re.escape(p) + r"(?:\$\{|['\"`]\s*\+|\{\{|\{[a-z_]|%s|' *%)", text):
            return p
    return None


def settings_of(text):
    """Leaves of the schema: dotted path -> line."""
    stack, leaves, has_props = [], {}, set()
    for no, raw in enumerate(text.split("\n"), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = re.match(r"^( *)([A-Za-z_][\w-]*):", raw)
        if not m:
            continue
        indent, key = len(m.group(1)), m.group(2)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1] if stack else None
        if key == "properties" and parent:
            has_props.add(parent[2])
        is_setting = (parent is None and not key.startswith("__")) or (parent is not None and parent[1] == "properties")
        path = None
        if is_setting:
            chain = [s[1] for s in stack if s[1] != "properties" and s[3]] + [key]
            path = ".".join(chain)
            leaves[path] = no
        stack.append((indent, key, path, is_setting))
    return {p: no for p, no in leaves.items() if p not in has_props}


def run(files, read, vendor_text=""):
    roles = {}
    for p, c in files:
        if p.startswith(("annzarro/tests/", "tests/")) or c in ("tpy", "tjs", "tbrowser"):
            roles[p] = "test"
        elif p.startswith(("docs/", "design/", "scripts/", ".github/")) or p.endswith((".md", ".rst")) or c == "tool":
            roles[p] = "doc"
        else:
            roles[p] = "product"
    texts = {"product": {}, "test": {}, "doc": {}}
    for p, c in files:
        if not p.endswith((".js", ".mjs", ".html", ".py", ".md", ".rst", ".yaml", ".yml", ".json", ".svg")) or p.endswith(("package-lock.json", ".min.js")):
            continue
        t = read(p)
        if t is not None and len(t) < 3_000_000:
            texts[roles[p]][p] = t
    code = {r: "\n".join(v for p, v in sorted(texts[r].items()) if p.endswith((".js", ".mjs", ".html", ".py", ".svg"))) for r in texts}

    # ---- CSS
    css_files = sorted(p for p, c in files if p.startswith("static/css/") and p.endswith(".css"))
    classes, rules_all = {}, []
    for p in css_files:
        t = read(p)
        if t is None:
            continue
        for prelude, a, b in rules_of(t):
            sels = split_selectors(prelude)
            rule = {"path": p, "start": a, "end": b, "selectors": [(s, selector_classes(s)) for s in sels]}
            rules_all.append(rule)
            for s, names in rule["selectors"]:
                for nme in names:
                    classes.setdefault(nme, []).append((p, a))
    status = {}
    for name in sorted(classes):
        if occurs(name, code["product"]):
            status[name] = "used"
        elif vendor_text and occurs(name, vendor_text):
            status[name] = "vendor"
        else:
            p = built_prefix(name, code["product"])
            if not p and "--" in name:
                # BEM modifier glued to a block held in a constant: `${BLOCK}--${state}`
                base = name.split("--")[0]
                if any(("--${" in t or "'--'" in t or '"--"' in t) and occurs(base, t) for q, t in sorted(texts["product"].items()) if q.endswith((".js", ".py", ".html"))):
                    p = base + "--"
            if p:
                status[name] = "built:" + p
            elif occurs(name, code["test"]):
                status[name] = "tests"
            else:
                status[name] = "unused"
    css_items = []
    doc_text = "\n".join(texts["doc"].values())
    for name, st in status.items():
        if st not in ("unused", "tests"):
            continue
        whole, partial, lines = 0, 0, 0
        where = []
        for r in rules_all:
            hit = [s for s, names in r["selectors"] if name in names]
            if not hit:
                continue
            dead_all = all(any(status.get(nm) in ("unused", "tests") for nm in names) for s, names in r["selectors"])
            first_dead = next(nm for s, names in r["selectors"] for nm in names if status.get(nm) in ("unused", "tests"))
            if dead_all:
                whole += 1
                if first_dead == name:          # a rule is counted once, under its first unused class
                    lines += r["end"] - r["start"] + 1
            else:
                partial += 1
            if len(where) < 3:
                where.append("%s:%d" % (r["path"], r["start"]))
        css_items.append({"class": name, "status": st, "rules_whole": whole, "rules_partial": partial, "lines": lines, "where": where,
                          "in_docs": occurs(name, doc_text)})
    css_items.sort(key=lambda x: (-x["lines"], x["class"]))
    css_lines_total = sum((read(p) or "").count("\n") for p in css_files)

    # ---- templates
    tmpl = sorted(p for p, c in files if p.startswith("templates/") and p.endswith(".html"))
    templates = []
    for p in tmpl:
        base = os.path.basename(p)
        users = [q for q, t in texts["product"].items() if q != p and q.endswith((".py", ".html")) and base in t]
        if not users:
            templates.append({"path": p, "lines": (read(p) or "").count("\n"),
                              "tests": [q for q, t in texts["test"].items() if base in t][:5]})

    # ---- settings
    schema = read("annzarro/config/schema.yaml")
    settings = []
    n_settings = 0
    if schema:
        leaves = settings_of(schema)
        n_settings = len(leaves)
        prod = "\n".join(t for p, t in sorted(texts["product"].items()) if p.endswith((".py", ".js", ".html")) and not p.startswith("annzarro/config/"))
        test = code["test"]
        docs = "\n".join(texts["doc"].values())
        for path, no in sorted(leaves.items(), key=lambda kv: kv[1]):
            key = path.rsplit(".", 1)[-1]
            word = re.compile(r"(?<![\w])" + re.escape(key) + r"(?![\w])")
            if word.search(prod):
                continue
            settings.append({"setting": path, "line": no, "in_tests": bool(word.search(test)), "in_docs": bool(word.search(docs)),
                             "in_base_yaml": bool(word.search(read("annzarro/config/base.yaml") or ""))})
    by = {}
    for it in css_items:
        d = by.setdefault(it["status"], {"n": 0, "lines": 0})
        d["n"] += 1
        d["lines"] += it["lines"]
    counts = {}
    for st in status.values():
        k = st.split(":")[0]
        counts[k] = counts.get(k, 0) + 1
    return {"totals": {"css_files": len(css_files), "css_lines": css_lines_total, "css_rules": len(rules_all), "css_classes": len(classes),
                       "css_class_status": counts, "css_reported": by, "templates": len(tmpl), "templates_unreferenced": len(templates),
                       "settings": n_settings, "settings_unread": len(settings)},
            "css": css_items, "built": sorted((n, s[6:]) for n, s in status.items() if s.startswith("built:")),
            "templates": templates, "settings": settings}


def selftest():
    tree = {
        "static/css/a.css": (
            "/* .commented { } */\n.used { color: red; }\n.dead-one,\n.dead-two { color: blue;\n}\n.used .dead-three { x: y }\n"
            ".used, .dead-four { x: y }\n@media (max-width: 5px) {\n  .dead-media { a: b }\n  .used-media { a: b }\n}\n"
            ".tone-warn { a: b }\n.vendor-set { a: b }\n.only-test { a: b }\n@keyframes spin { from { a: b } to { a: c } }\n"
            ".pyused { a: b }\na[href$='.dead-attr'] { a: b }\n.blk--warn { a: b }\n.other--warn { a: b }\n"),
        "static/js/y.js": "const B = 'blk'; el.className = `${B}--${state}`;\n",
        "static/js/x.js": "el.className = 'used used-media'; el.classList.add(`tone-${kind}`);\n",
        "annzarro/x.py": "HTML = '<div class=\"pyused\">'\nrender_template('page.html')\nconfig.get('read_key')\n",
        "annzarro/tests/t.py": "assert page.locator('.only-test')\n",
        "templates/page.html": "{% include '_part.html' %}",
        "templates/_part.html": "x",
        "templates/orphan.html": "x",
        "annzarro/config/schema.yaml": ("__schema_version: 1\nserver:\n  type: object\n  properties:\n    read_key:\n      type: string\n"
                                        "    dead_key:\n      type: string\n    nested:\n      type: object\n      properties:\n        deep_dead:\n          type: integer\n"),
    }
    files = [(p, "tpy" if "/tests/" in p else "web" if p.endswith((".css", ".html")) else "py" if p.endswith(".py") else "js" if p.endswith(".js") else "other") for p in tree]
    out = run(files, lambda p: tree.get(p), vendor_text="x.addClass('vendor-set')")
    css = {i["class"]: i for i in out["css"]}
    checks = [
        ("dead-one reported, whole rule of 3 lines", css.get("dead-one", {}).get("lines") == 3),
        ("dead-two reported, lines counted once", css.get("dead-two", {}).get("lines") == 0 and css["dead-two"]["rules_whole"] == 1),
        ("dead-three: descendant selector, whole rule", css.get("dead-three", {}).get("lines") == 1),
        ("dead-four: partial rule, no lines", css.get("dead-four", {}).get("lines") == 0 and css["dead-four"]["rules_partial"] == 1),
        ("dead-media inside @media", "dead-media" in css), ("only-test is tests", css.get("only-test", {}).get("status") == "tests"),
        ("used not reported", "used" not in css), ("used-media not reported", "used-media" not in css),
        ("tone-warn is built from a prefix", "tone-warn" not in css and ("tone-warn", "tone-") in [tuple(x) for x in out["built"]]),
        ("vendor-set not reported", "vendor-set" not in css), ("pyused not reported", "pyused" not in css),
        ("commented selector ignored", "commented" not in css), ("attribute value ignored", "dead-attr" not in css),
        ("keyframes ignored", "spin" not in css),
        ("modifier glued to a constant block is built", "blk--warn" not in css and "other--warn" in css),
        ("orphan template", [t["path"] for t in out["templates"]] == ["templates/orphan.html"]),
        ("settings unread", [s["setting"] for s in out["settings"]] == ["server.dead_key", "server.nested.deep_dead"]),
        ("settings counted", out["totals"]["settings"] == 3),
    ]
    bad = 0
    for what, ok in checks:
        bad += not ok
        print(("ok   " if ok else "FAIL ") + what)
    print("selftest: %d/%d passed" % (len(checks) - bad, len(checks)))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--root")
    ap.add_argument("--vendor")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if not a.data:
        ap.error("--data is required")
    root = a.root or os.path.join(a.data, "src")
    files, known = [], set()
    with open(os.path.join(a.data, "files.tsv"), encoding="utf-8") as fh:
        fh.readline()
        for line in fh:
            c = line.rstrip("\n").split("\t")
            files.append((c[0], c[1]))
            known.add(c[0])
    allp = os.path.join(a.data, "allfiles.txt")
    if os.path.exists(allp):
        with open(allp, encoding="utf-8") as fh:
            files += [(p, "other") for p in fh.read().split("\n") if p and p not in known]

    def read(p):
        full = os.path.join(root, p)
        if os.path.islink(full) or not os.path.isfile(full):
            return None
        try:
            with open(full, encoding="utf-8") as fh:
                return fh.read()
        except (UnicodeDecodeError, OSError):
            return None
    vendor = ""
    if a.vendor:
        for sub in ("js", "css"):
            d = os.path.join(a.vendor, sub)
            if os.path.isdir(d):
                for name in sorted(os.listdir(d)):
                    if name.endswith((".js", ".css")):
                        with open(os.path.join(d, name), encoding="utf-8", errors="replace") as fh:
                            vendor += fh.read() + "\n"
    out = run(files, read, vendor)
    with open(os.path.join(a.data, "dead_web.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps(out["totals"], indent=1))


if __name__ == "__main__":
    main()
