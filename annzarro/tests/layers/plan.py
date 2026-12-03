"""The L2 planner (design section 3): which tests does this diff need, and is that enough?

``gate plan`` calls ``make_plan``; it is read-only apart from ``.gate/L2-plan.txt``, which ``gate L2`` runs.

How a changed file is placed, first match wins (design 2.5):
  1. a path rule in ``rules.json`` (docs, CSS, vendor, CI, packaging, the layer tooling);
  2. a test file: it runs (``*.test.mjs`` is covered by the Node stage, which L1 always runs);
  3. test infrastructure (``conftest.py``, helpers): the tests that import it, resolved with ``ast``; always WIDE;
  4. a source file the map knows: the tests whose segments intersect the hunks' OLD-side lines (the map's line numbers);
     a pure insertion uses the line before and after it, a deletion the deleted lines. Incomplete tests of the file widen;
  5. a new source file: its importers' hunks carry the tests; with no importer in the diff it is UNMAPPED;
  6. any other source file: UNMAPPED, WIDE (an unmapped server file adds the whole server suite).

Verdict WIDE (a full L3 before the feature joins a batch) for: a changed line executed by more than 25% of the browser or
of the Python tests, the plan cut at the budget, an unmapped file, a WIDE rule, test infrastructure, a stale map (which
also adds the server suite), more than 25 source files, or a reason the agent declares.

Plan size past the budget is cut by specificity over cost: score(t) = sum over changed lines u that t executes of
1 / (number of tests executing u), divided by cost(t); rule, test-file and infrastructure tests are never cut.
"""
import ast
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

from annzarro.tests.layers import testmap

FANOUT_LIMIT = 0.25
MAX_SOURCE_FILES = 25
DEFAULT_BUDGET = 900
DEFAULT_COST = {"browser": 4.0, "python": 0.3}
SERVER_SUITE = "annzarro/tests/server"
MAX_LISTED = 8

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_TOKEN = re.compile(r'"([A-Za-z_][\w.\-]{3,})"')


def _git(repo, *args):
    out = subprocess.run(["git", "-C", repo] + list(args), capture_output=True)
    return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None


def glob_match(pattern, path):
    """``**`` crosses directories, ``*`` and ``?`` do not."""
    rx, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            rx += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            rx += ".*"
            i += 2
        elif pattern[i] == "*":
            rx += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            rx += "[^/]"
            i += 1
        else:
            rx += re.escape(pattern[i])
            i += 1
    return re.match(rx + r"\Z", path) is not None


# ------------------------------------------------------------------ the diff

class Change(object):
    def __init__(self, path, old=None, status="M"):
        self.path, self.old, self.status = path, old or path, status
        self.hunks = []             # (old_from, old_to, removed lines, added lines); old_from/to are the map's line numbers
        self.binary = False


def parse_diff(patch):
    changes, cur = [], None
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(.*) b/(.*)$", line)
            cur = Change(m.group(2), m.group(1)) if m else None
            if cur:
                changes.append(cur)
        elif cur is None:
            continue
        elif line.startswith("new file mode"):
            cur.status = "A"
        elif line.startswith("deleted file mode"):
            cur.status = "D"
        elif line.startswith("rename from "):
            cur.old, cur.status = line[len("rename from "):], "R"
        elif line.startswith("Binary files"):
            cur.binary = True
        else:
            m = _HUNK.match(line)
            if m:
                a, b = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
                rng = (max(a, 1), a + 1) if b == 0 else (a, a + b - 1)
                cur.hunks.append([rng[0], rng[1], [], []])
            elif cur.hunks and line.startswith("-") and not line.startswith("---"):
                cur.hunks[-1][2].append(line[1:])
            elif cur.hunks and line.startswith("+") and not line.startswith("+++"):
                cur.hunks[-1][3].append(line[1:])
    return changes


def read_changes(repo, map_commit, base=None):
    """The agent's changes as map-commit hunks. With ``base``, only files that differ between ``base`` and the working
    tree are considered (the hunks still come from the map commit, whose line numbers the map uses)."""
    patch = _git(repo, "diff", "-M", "-U0", "--no-color", map_commit)
    if patch is None:
        raise RuntimeError("map commit %s is not in this repository: fetch it, or build a new map" % map_commit)
    changes = parse_diff(patch)
    if base and base != map_commit:
        mine = set((_git(repo, "diff", "-M", "--name-only", base) or "").split())
        changes = [c for c in changes if c.path in mine or c.old in mine]
    known = {c.path for c in changes}
    for rel in (_git(repo, "ls-files", "--others", "--exclude-standard") or "").split("\n"):
        if rel and rel not in known and not rel.startswith(".gate/"):
            changes.append(Change(rel, rel, "A"))
    return changes


# ------------------------------------------------------------------ helpers over files

def is_test_file(path):
    base = os.path.basename(path)
    return path.startswith("annzarro/tests/") and ((base.startswith("test_") and base.endswith(".py")) or base.endswith(".test.mjs"))


def is_test_infra(path):
    return path.startswith("annzarro/tests/") and path.endswith(".py") and not is_test_file(path)


def kind_of_file(path):
    return "browser" if "/browser/" in "/" + path or "/e2e/" in "/" + path else "python"


def _imports(repo, rel):
    """Dotted names a Python file imports (module and module.name), relative imports resolved."""
    try:
        with open(os.path.join(repo, rel), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (OSError, SyntaxError, ValueError):
        return set()
    pkg = rel[:-3].split("/")[:-1]
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                keep = pkg[:len(pkg) - node.level + 1] if node.level > 1 else pkg
                base = ".".join(keep + ([node.module] if node.module else []))
            out.add(base)
            out.update(base + "." + a.name for a in node.names)
    return out


def module_name(rel):
    name = rel[:-3].replace("/", ".")
    return name[:-len(".__init__")] if name.endswith(".__init__") else name


def importers_of(repo, helper_paths, candidates):
    """Files among ``candidates`` that import any helper, following helpers that import helpers."""
    wanted = {module_name(p) for p in helper_paths}
    infra = sorted(p for p in glob.glob(os.path.join(repo, "annzarro", "tests", "**", "*.py"), recursive=True))
    infra = [os.path.relpath(p, repo).replace(os.sep, "/") for p in infra]
    infra = [p for p in infra if is_test_infra(p)]
    imports = {}
    for _ in range(3):                                  # helper chains are short
        grew = False
        for p in infra:
            if module_name(p) in wanted:
                continue
            imports.setdefault(p, _imports(repo, p))
            if imports[p] & wanted:
                wanted.add(module_name(p))
                grew = True
        if not grew:
            break
    hit = []
    for rel in candidates:
        imports.setdefault(rel, _imports(repo, rel))
        if imports[rel] & wanted:
            hit.append(rel)
    return hit


def source_importers(repo, new_path, map_sources):
    """Mapped source files that import the new source file (JS ``import`` of its basename, Python import of its module)."""
    out = []
    base = os.path.basename(new_path)
    mod = module_name(new_path) if new_path.endswith(".py") else None
    for src in sorted(map_sources):
        try:
            with open(os.path.join(repo, src), encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        if new_path.endswith(".js") and re.search(r"""from\s+['"][^'"]*/%s['"]|import\s*\(\s*['"][^'"]*/%s['"]""" % (re.escape(base), re.escape(base)), text):
            out.append(src)
        elif mod and (re.search(r"^\s*(?:from|import)\s+%s\b" % re.escape(mod), text, re.M)
                      or re.search(r"^\s*from\s+%s\s+import\s+.*\b%s\b" % (re.escape(mod.rsplit(".", 1)[0]), re.escape(mod.rsplit(".", 1)[1])), text, re.M)):
            out.append(src)
    return out


def test_exists(repo, nodeid):
    """The file exists and holds the test function's name (an id the map knows but the tree lost would be a hard error in the runner)."""
    rel = nodeid.split("::")[0]
    full = os.path.join(repo, rel)
    if not os.path.isfile(full):
        return False
    name = nodeid.split("::")[-1].split("[")[0]
    if "::" not in nodeid:
        return True
    try:
        with open(full, encoding="utf-8") as fh:
            return re.search(r"\b(?:def|class)\s+%s\b" % re.escape(name), fh.read()) is not None
    except OSError:
        return False


# ------------------------------------------------------------------ costs

class Costs(object):
    """Seconds per test: the L1 manifest's own figure, else the file's recorded duration shared by its tests, else a default."""

    def __init__(self, per_test=None, per_file=None, tests_per_file=None):
        self.per_test, self.per_file, self.tests_per_file = per_test or {}, per_file or {}, tests_per_file or {}

    def __call__(self, nodeid):
        if nodeid in self.per_test:
            return self.per_test[nodeid]
        f = nodeid.split("::")[0]
        if f in self.per_file:
            return self.per_file[f] / max(1, self.tests_per_file.get(f, 1))
        return DEFAULT_COST[kind_of_file(f)]

    def file_cost(self, f):
        return self.per_file.get(f, DEFAULT_COST[kind_of_file(f)] * max(1, self.tests_per_file.get(f, 1)))


def load_costs(repo, tm):
    per_test, per_file = {}, {}
    try:
        with open(os.path.join(repo, "annzarro", "tests", "layers", "l1.json"), encoding="utf-8") as fh:
            for entries in json.load(fh).get("lanes", {}).values():
                if isinstance(entries, dict):           # the picker's shape: {"budget": .., "tests": [..]}
                    entries = entries.get("tests", [])
                for e in entries:
                    if isinstance(e, dict) and "seconds" in e:
                        per_test[e["id"]] = float(e["seconds"])
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(repo, "annzarro", "tests", "browser", "durations.json"), encoding="utf-8") as fh:
            per_file = json.load(fh)
    except (OSError, ValueError):
        pass
    counts = {}
    for nodeid, kind, f in tm.tests:
        counts[f] = counts.get(f, 0) + 1
    return Costs(per_test, per_file, counts)


# ------------------------------------------------------------------ the plan

class Plan(object):
    def __init__(self):
        self.placed = []            # (path, mechanism, detail)
        self.files = {}             # entry (file or directory) -> reason; never cut
        self.tests = {}             # node id -> {"score", "reasons"}
        self.warnings = []
        self.wide = []
        self.untested = []
        self.dropped = 0
        self.skipped_green = 0
        self.node_note = []
        self.stale = None
        self.planned_s = {"browser": 0.0, "python": 0.0}
        self.age_note = ""

    @property
    def verdict(self):
        return "WIDE: " + "; ".join(self.wide) if self.wide else "L2 SUFFICIENT"

    def entries(self):
        """``[(entry, reason)]`` in run order: files first, then ranked ids."""
        out = sorted(self.files.items())
        out += [(t, "; ".join(v["reasons"][:2])) for t, v in sorted(self.tests.items())]
        return out

    def render(self):
        lines = []
        lines.append("changed files (%d):" % len(self.placed))
        for path, how, detail in self.placed:
            lines.append("  %-52s %s%s" % (path, how, ("  " + detail) if detail else ""))
        for w in self.warnings:
            lines.append(w)
        if self.untested:
            lines.append("UNTESTED LINES (no test in the map executes them, information for you and the reviewer):")
            lines += ["  " + u for u in self.untested[:MAX_LISTED]]
            if len(self.untested) > MAX_LISTED:
                lines.append("  ... and %d more" % (len(self.untested) - MAX_LISTED))
        by_file = {}
        for t, v in self.tests.items():
            by_file.setdefault(t.split("::")[0], []).append((t, v))
        lines.append("")
        lines.append("selected: %d files or directories always run, %d tests from the map in %d files%s" % (
            len(self.files), len(self.tests), len(by_file),
            ("; %d already green in L1 on this tree" % self.skipped_green) if self.skipped_green else ""))
        for f, why in sorted(self.files.items()):
            lines.append("  %s  <- %s" % (f, why))
        for f in sorted(by_file):
            reasons = sorted({r for _, v in by_file[f] for r in v["reasons"][:1]})
            lines.append("  %s: %d tests  <- %s" % (f, len(by_file[f]), "; ".join(reasons[:2])))
        if self.dropped:
            lines.append("DROPPED %d lower-ranked tests to stay in the budget" % self.dropped)
        lines.append("planned wall: browser %.0f s at -n 2, python %.0f s at -n 4" % (
            self.planned_s["browser"] / 2.0, self.planned_s["python"] / 4.0))
        lines.append("")
        lines.append(self.verdict)
        return "\n".join(lines)

    def file_text(self, header):
        out = ["# L2 plan (gate plan). " + header, "# verdict: " + self.verdict]
        out += ["%s  # %s" % (e, r) if r else e for e, r in self.entries()]
        return "\n".join(out) + "\n"


def _json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def load_rules(repo):
    data = _json(os.path.join(repo, "annzarro", "tests", "layers", "rules.json")) or {}
    return data.get("rules", [])


def _expand(repo, patterns):
    out = []
    for pat in patterns:
        for p in sorted(glob.glob(os.path.join(repo, pat), recursive=True)):
            rel = os.path.relpath(p, repo).replace(os.sep, "/")
            if os.path.isfile(p) and rel not in out:
                out.append(rel)
    return out


def _grep_tests(repo, tokens):
    found = []
    for tok in sorted(tokens)[:40]:
        out = _git(repo, "grep", "-l", "-F", "--", '"%s"' % tok, "--", "annzarro/tests")
        for rel in (out or "").split("\n"):
            if rel and is_test_file(rel) and rel.endswith(".py") and rel not in found:
                found.append(rel)
    return found


def make_plan(repo, map_path, base=None, budget=DEFAULT_BUDGET, skip=(), declared=(), now=None):
    repo = os.path.realpath(repo)
    plan = Plan()
    skip = set(skip)
    rules = load_rules(repo)
    with testmap.TestMap(map_path) as tm:
        commit = tm.meta.get("map_commit") or ""
        sources = tm.sources()
        totals = {"browser": 0, "python": 0}
        for _, kind, _f in tm.tests:
            if kind in totals:
                totals[kind] += 1
        costs = load_costs(repo, tm)
        test_files = sorted({f for _, _, f in tm.tests})
        changes = read_changes(repo, commit, base)
        plan.stale = testmap.staleness(map_path, repo, None, now=now)
        if plan.stale["stale"]:
            plan.wide.append("STALE MAP (%s)" % "; ".join(plan.stale["reasons"]))
            plan.files[SERVER_SUITE] = "stale map: the whole server suite"
        n_source = 0
        scores = {}
        cover_start = {}
        for ch in sorted(changes, key=lambda c: c.path):
            path = ch.path
            rule = next((r for r in rules if glob_match(r["glob"], path) or glob_match(r["glob"], ch.old)), None)
            if rule:
                _apply_rule(plan, repo, ch, rule)
                continue
            if is_test_file(path):
                if path.endswith(".test.mjs"):
                    plan.placed.append((path, "test file", "Node suite: the Node stage of L1 runs it"))
                    plan.node_note.append(path)
                elif ch.status == "D":
                    plan.placed.append((path, "test file", "deleted"))
                else:
                    plan.placed.append((path, "test file", "runs whole"))
                    plan.files[path] = "changed test file"
                continue
            if is_test_infra(path):
                _apply_infra(plan, repo, ch, test_files, totals, tm)
                continue
            is_source = (path.startswith("static/js/") and path.endswith(".js")) or (
                path.startswith("annzarro/") and path.endswith(".py"))
            if not is_source:
                plan.placed.append((path, "NO RULE", "not source and no path rule: no tests chosen"))
                continue
            n_source += 1
            if ch.old in sources and ch.status != "A":
                _apply_map(plan, ch, tm, sources, totals, scores, cover_start)
            elif ch.status == "A" or ch.old not in sources:
                _apply_new(plan, repo, ch, sources)
        if n_source > MAX_SOURCE_FILES:
            plan.wide.append("%d source files changed (limit %d)" % (n_source, MAX_SOURCE_FILES))
        for d in declared:
            plan.wide.append("declared: " + d)
        _choose(plan, repo, tm, scores, cover_start, costs, budget, skip)
    return plan


def _apply_rule(plan, repo, ch, rule):
    action = rule.get("action", "note")
    note = rule.get("note", "")
    extra = _expand(repo, rule.get("tests", []))
    if action == "grep":
        tokens = {t for h in ch.hunks for line in h[2] + h[3] for t in _TOKEN.findall(line)}
        extra += [t for t in _grep_tests(repo, tokens) if t not in extra]
    for t in extra:
        if not t.endswith(".test.mjs"):
            plan.files[t] = "rule %s" % rule["glob"]
    plan.placed.append((ch.path, "rule " + rule["glob"], "%s%s" % (note, ", %d test files" % len(extra) if extra else "")))
    if action == "wide":
        plan.wide.append("%s (%s)" % (note or "path rule", ch.path))


def _apply_infra(plan, repo, ch, test_files, totals, tm):
    path = ch.path
    if os.path.basename(path) == "conftest.py":
        scope = os.path.dirname(path) + "/"
        hit = [f for f in test_files if f.startswith(scope)]
    else:
        py_tests = [f for f in test_files if f.endswith(".py")]
        hit = importers_of(repo, [path], py_tests)
    for f in hit:
        if os.path.isfile(os.path.join(repo, f)):
            plan.files[f] = "imports or sits under %s" % path
    share = 100.0 * len(hit) / max(1, len(test_files))
    plan.placed.append((path, "test infrastructure", "%d test files (%.0f%% of the suite)" % (len(hit), share)))
    plan.wide.append("test infrastructure changed (%s)" % path)


def _apply_map(plan, ch, tm, sources, totals, scores, cover_start):
    old = ch.old
    n_lines = sources[old][1]
    hunks = [(1, max(n_lines, 1))] if ch.status == "D" else [(h[0], h[1]) for h in ch.hunks]
    if not hunks and ch.status in ("M", "R"):
        plan.placed.append((ch.path, "map", "no line changes (mode or rename only)"))
        return
    seen = set()
    for a, b in hunks:
        covered = set()
        for s, e, ids in tm.segments_for(old, a, b):
            covered.update(range(s, e + 1))
            n = len(ids)
            counts = {"browser": 0, "python": 0}
            for i in ids:
                k = tm.tests[i][1]
                if k in counts:
                    counts[k] += 1
                nodeid = tm.tests[i][0]
                if k == "node-suite":
                    continue
                scores[nodeid] = scores.get(nodeid, 0.0) + (e - s + 1) / float(n)
                cover_start.setdefault(nodeid, "%s:%d-%d" % (old, s, e))
                seen.add(nodeid)
            for k, c in counts.items():
                if totals[k] and c > FANOUT_LIMIT * totals[k]:
                    plan.wide.append("%s:%d-%d is executed by %.0f%% of the %s tests" % (old, s, e, 100.0 * c / totals[k], k))
        missing = [x for x in range(a, b + 1) if x not in covered]
        if missing and ch.status != "D":
            plan.untested.append("%s:%s" % (old, _ranges(missing)))
        for i in tm.test_ids_for(old, a, b, widen=True):
            nodeid = tm.tests[i][0]
            if nodeid not in seen and tm.tests[i][1] != "node-suite":
                scores.setdefault(nodeid, 1e-6)
                cover_start.setdefault(nodeid, "%s (incomplete test, whole file)" % old)
    plan.placed.append((ch.path, "map", "%d hunks%s" % (len(hunks), "" if old == ch.path else " (was %s)" % old)))


def _apply_new(plan, repo, ch, sources):
    importers = source_importers(repo, ch.path, sources)
    if importers:
        plan.placed.append((ch.path, "new source", "imported by %s: their hunks carry the tests" % ", ".join(importers[:3])))
        return
    plan.placed.append((ch.path, "UNMAPPED", "no test in the map executes it"))
    plan.warnings.append("UNMAPPED: %s (no test executes it; name tests by hand or write one, and say so in the report)" % ch.path)
    plan.wide.append("unmapped source file %s" % ch.path)
    if ch.path.startswith("annzarro/") and "/server/" in ch.path:
        plan.files[SERVER_SUITE] = "unmapped server file %s" % ch.path


def _ranges(lines):
    out, start, prev = [], None, None
    for x in sorted(lines):
        if start is None:
            start = prev = x
        elif x == prev + 1:
            prev = x
        else:
            out.append((start, prev))
            start = prev = x
    if start is not None:
        out.append((start, prev))
    return ",".join("%d" % a if a == b else "%d-%d" % (a, b) for a, b in out)


def _choose(plan, repo, tm, scores, cover_start, costs, budget, skip):
    covered_by_file = {f for f in plan.files if f.endswith(".py")}
    dirs = [f for f in plan.files if not f.endswith(".py")]
    ranked, gone = [], 0
    for nodeid, score in sorted(scores.items()):
        f = nodeid.split("::")[0]
        if f in covered_by_file or any(f.startswith(d.rstrip("/") + "/") for d in dirs):
            continue
        if not test_exists(repo, nodeid):
            gone += 1
            if gone <= MAX_LISTED:
                plan.warnings.append("GONE: %s is in the map but not in the tree (renamed or removed since the map)" % nodeid)
            continue
        if nodeid in skip:
            plan.skipped_green += 1
            continue
        ranked.append((-(score / max(costs(nodeid), 0.05)), nodeid))
    if gone > MAX_LISTED:
        plan.warnings.append("GONE: ... and %d more" % (gone - MAX_LISTED))
    ranked.sort()
    spent = sum(costs.file_cost(f) for f in plan.files if f.endswith(".py"))
    for _, nodeid in ranked:
        c = costs(nodeid)
        if spent + c > budget and plan.tests:
            plan.dropped += 1
            continue
        spent += c
        plan.tests[nodeid] = {"score": scores[nodeid], "reasons": [cover_start.get(nodeid, "")]}
    if plan.dropped:
        plan.wide.append("plan cut at the %d s budget (%d tests dropped)" % (budget, plan.dropped))
    for f in plan.files:
        if f.endswith(".py"):
            plan.planned_s[kind_of_file(f)] += costs.file_cost(f)
    for nodeid in plan.tests:
        plan.planned_s[kind_of_file(nodeid)] += costs(nodeid)


def write_plan(plan, root, header=""):
    os.makedirs(os.path.join(root, ".gate"), exist_ok=True)
    path = os.path.join(root, ".gate", "L2-plan.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(plan.file_text(header))
    return path
