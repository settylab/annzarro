"""The line-level file-to-tests map (design 2.3): ``testmap.sqlite``.

Built from the per-test records the collectors write (``cov_format``), one or several shard folders at a time::

    python -m annzarro.tests.layers.testmap build OUT.sqlite SHARD_DIR [SHARD_DIR ...] [--commit SHA] [--repo .]
    python -m annzarro.tests.layers.testmap info MAP.sqlite [--no-collect]
    python -m annzarro.tests.layers.testmap pull SRC [--dest DIR]        # SRC: a .sqlite/.sqlite.gz file or a gh run id
    python -m annzarro.tests.layers.testmap lookup MAP.sqlite PATH LINE_FROM [LINE_TO]

Schema (paths repo-relative; JS and Python sources share the ``sources`` table, their paths never collide)::

    meta(key, value)                                  map_commit, built_at, platform, tool_version, schema
    tests(id, nodeid, kind, file, file_blob, incomplete)
                                                      kind: browser | python | node-suite; file_blob = git blob of the test file at map_commit;
                                                      incomplete = NULL, or the reasons ("navigation", "popup") its coverage may miss lines;
                                                      outcome = passed | failed | skipped in the collection run (NULL: not recorded)
    incomplete_files(test_id, source_id)              every source an incomplete test touched: the planner treats the whole file as covered by it
    sources(id, path, blob, n_lines)                  blob = git blob at map_commit; n_lines = line count there
    sets(id, n, tests)                                tests = zlib(uint32 little-endian test ids, sorted); deduplicated
    segments(source_id, line_from, line_to, set_id)   maximal runs of lines that share one test set (lines no test executes are absent)

Line numbers are those of ``map_commit``. The planner asks git for the diff from that commit and looks up old-side lines.
Merging shards is a union per test, so several shards give the map one run would.
"""
import argparse
import gzip
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import zlib
from datetime import datetime, timezone

from annzarro.tests.layers import cov_format
from annzarro.tests.layers.cov_v8 import unruns

SCHEMA = 1
TOOL_VERSION = "1"
DEFAULT_STALENESS = {"unmapped_tests_pct": 5.0, "changed_lines_pct": 10.0, "max_age_days": 14}
DEFAULT_MASTER_DIR = os.path.expanduser("~/.annzarro-bench-master/testmap")

_DDL = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE tests(id INTEGER PRIMARY KEY, nodeid TEXT UNIQUE NOT NULL, kind TEXT NOT NULL, file TEXT NOT NULL, file_blob TEXT, incomplete TEXT, outcome TEXT);
CREATE TABLE sources(id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, blob TEXT, n_lines INTEGER NOT NULL);
CREATE TABLE sets(id INTEGER PRIMARY KEY, n INTEGER NOT NULL, tests BLOB NOT NULL);
CREATE TABLE segments(source_id INTEGER NOT NULL, line_from INTEGER NOT NULL, line_to INTEGER NOT NULL, set_id INTEGER NOT NULL);
CREATE TABLE incomplete_files(test_id INTEGER NOT NULL, source_id INTEGER NOT NULL);
CREATE INDEX incomplete_by_source ON incomplete_files(source_id);
CREATE INDEX segments_by_source ON segments(source_id, line_from);
"""


# ------------------------------------------------------------------ git helpers

def _git(repo, *args, check=False):
    proc = subprocess.run(["git", "-C", repo] + list(args), capture_output=True)
    if check and proc.returncode:
        raise RuntimeError("git %s: %s" % (" ".join(args), proc.stderr.decode("utf-8", "replace").strip()))
    return proc.stdout if proc.returncode == 0 else None


def head_commit(repo):
    out = _git(repo, "rev-parse", "HEAD")
    return out.decode().strip() if out else None


class _Tree:
    """The blobs of ``commit`` (one ``ls-tree``) and their line counts (one ``cat-file --batch``): no git process per file."""

    def __init__(self, repo, commit):
        self.repo = repo
        self.blobs = {}
        if commit:
            out = _git(repo, "ls-tree", "-r", "-z", commit)
            for entry in (out or b"").decode("utf-8", "replace").split("\0"):
                if entry:
                    meta, path = entry.split("\t", 1)
                    self.blobs[path] = meta.split()[2]
        self._lines = {}

    def blob(self, path):
        return self.blobs.get(path)

    def prefetch(self, paths):
        """Line counts of the blobs of ``paths`` through one ``git cat-file --batch`` process."""
        want = sorted({self.blobs[p] for p in paths if p in self.blobs} - set(self._lines))
        if not want:
            return
        proc = subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE)
        out, _ = proc.communicate(("\n".join(want) + "\n").encode())
        pos = 0
        for blob in want:
            nl = out.index(b"\n", pos)
            header = out[pos:nl].split()
            if len(header) < 3:                           # "<hash> missing"
                pos = nl + 1
                continue
            size = int(header[2])
            self._lines[blob] = _count_lines(out[nl + 1:nl + 1 + size])
            pos = nl + 1 + size + 1

    def n_lines(self, path):
        """Line count at the commit, or from the working file when the commit does not have it (or there is no git)."""
        blob = self.blobs.get(path)
        if blob in self._lines:
            return self._lines[blob]
        full = os.path.join(self.repo, path)
        if os.path.isfile(full):
            with open(full, "rb") as fh:
                return _count_lines(fh.read())
        return 0


def _count_lines(data):
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def _pack(ids):
    return zlib.compress(struct.pack("<%dI" % len(ids), *ids), 6)


def _unpack(blob):
    raw = zlib.decompress(blob)
    return list(struct.unpack("<%dI" % (len(raw) // 4), raw))


# ------------------------------------------------------------------ build

def merge_records(shards):
    """``{nodeid: [kind, {path: set(lines)}, set(incomplete reasons), outcome or None]}`` over every record of every shard folder (union per test)."""
    merged = {}
    for rec in cov_format.load_records(shards):
        kind, lines, inc, outcome = merged.setdefault(rec["test"], [rec["kind"], {}, set(), None])
        inc.update(rec.get("incomplete", []))
        if rec.get("outcome") and outcome != "failed":          # a failure in any shard stands
            merged[rec["test"]][3] = rec["outcome"]
        for which in ("js", "py"):
            for path, runs in rec.get(which, {}).items():
                lines.setdefault(path, set()).update(unruns(runs))
    return merged


def build(shards, out_db, repo, commit=None, built_at=None):
    """Write the map. ``shards``: one folder or a list of folders of records. Returns a summary dict."""
    import numpy as np
    repo = os.path.realpath(repo)
    commit = commit or head_commit(repo)
    merged = merge_records([shards] if isinstance(shards, str) else list(shards))
    nodeids = sorted(merged)
    index = {n: i for i, n in enumerate(nodeids)}
    per_source = {}                                   # path -> {test index: set(lines)}
    for nodeid, (kind, files, _inc, _out) in merged.items():
        for path, lines in files.items():
            per_source.setdefault(path, {})[index[nodeid]] = lines
    tmp = out_db + ".tmp%d" % os.getpid()
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript(_DDL)
    tree = _Tree(repo, commit)
    tree.prefetch(per_source)
    for i, nodeid in enumerate(nodeids):
        f = nodeid.split("::", 1)[0]
        inc = ",".join(sorted(merged[nodeid][2])) or None
        db.execute("INSERT INTO tests VALUES(?,?,?,?,?,?,?)",
                   (i, nodeid, merged[nodeid][0], f, tree.blob(f), inc, merged[nodeid][3]))
    set_ids = {}
    n_segments = 0
    n_tests = len(nodeids)
    for sid, path in enumerate(sorted(per_source)):
        blob, n_lines = tree.blob(path), tree.n_lines(path)
        tests = per_source[path]
        n_lines = max([n_lines] + [max(l) for l in tests.values() if l])
        db.execute("INSERT INTO sources VALUES(?,?,?,?)", (sid, path, blob, n_lines))
        db.executemany("INSERT INTO incomplete_files VALUES(?,?)",
                       [(t, sid) for t in sorted(tests) if merged[nodeids[t]][2]])
        m = np.zeros((n_lines + 2, n_tests), dtype=bool)          # row = line, column = test; row 0 and the last are guards
        for t, lines in tests.items():
            m[np.fromiter(lines, dtype=np.int64, count=len(lines)), t] = True
        packed = np.packbits(m, axis=1)
        change = np.any(packed[1:] != packed[:-1], axis=1)         # change[i]: row i+1 differs from row i
        bounds = np.concatenate(([0], np.flatnonzero(change) + 1, [m.shape[0]]))
        for a, b in zip(bounds[:-1], bounds[1:]):
            if a < 1 or not m[a].any():
                continue
            key = packed[a].tobytes()
            if key not in set_ids:
                ids = np.flatnonzero(m[a]).tolist()
                set_ids[key] = len(set_ids)
                db.execute("INSERT INTO sets VALUES(?,?,?)", (set_ids[key], len(ids), _pack(ids)))
            db.execute("INSERT INTO segments VALUES(?,?,?,?)", (sid, int(a), int(b) - 1, set_ids[key]))
            n_segments += 1
    meta = {"map_commit": commit or "", "built_at": built_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "platform": sys.platform, "tool_version": TOOL_VERSION, "schema": str(SCHEMA)}
    db.executemany("INSERT INTO meta VALUES(?,?)", sorted(meta.items()))
    db.commit()
    db.close()
    os.replace(tmp, out_db)
    return {"tests": n_tests, "sources": len(per_source), "sets": len(set_ids), "segments": n_segments,
            "bytes": os.path.getsize(out_db), "map_commit": commit}


# ------------------------------------------------------------------ reading

class TestMap:
    __test__ = False                                  # not a pytest class

    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        self.meta = dict(self.db.execute("SELECT key, value FROM meta"))
        self._tests = None

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    @property
    def tests(self):
        """``[(nodeid, kind, file)]`` indexed by test id."""
        if self._tests is None:
            self._tests = [tuple(r) for r in self.db.execute("SELECT nodeid, kind, file FROM tests ORDER BY id")]
        return self._tests

    def sources(self):
        return {r[0]: (r[1], r[2]) for r in self.db.execute("SELECT path, blob, n_lines FROM sources")}

    def outcomes(self):
        """``{nodeid: outcome}`` of the collection run, for the tests that have one."""
        return dict(self.db.execute("SELECT nodeid, outcome FROM tests WHERE outcome IS NOT NULL"))

    def incomplete_tests(self):
        """``{nodeid: reasons}`` of the tests whose coverage may miss lines (page-initiated navigation, popup)."""
        return {r[0]: r[1].split(",") for r in self.db.execute("SELECT nodeid, incomplete FROM tests WHERE incomplete IS NOT NULL")}

    def test_ids_for(self, path, line_from, line_to=None, widen=True):
        """Ids of the tests that executed any line of ``path`` in ``[line_from, line_to]`` (map-commit line numbers).

        ``widen``: also every incomplete test that touched ``path`` at all, because its coverage of the file may be short."""
        line_to = line_from if line_to is None else line_to
        got = set()
        rows = self.db.execute(
            "SELECT s.tests FROM segments g JOIN sources o ON o.id = g.source_id JOIN sets s ON s.id = g.set_id "
            "WHERE o.path = ? AND g.line_from <= ? AND g.line_to >= ?", (path, line_to, line_from)).fetchall()
        for (blob,) in rows:
            got.update(_unpack(blob))
        if widen:
            got.update(r[0] for r in self.db.execute(
                "SELECT f.test_id FROM incomplete_files f JOIN sources o ON o.id = f.source_id WHERE o.path = ?", (path,)))
        return got

    def segments_for(self, path, line_from, line_to):
        """``[(from, to, [test ids])]``: the segments of ``path`` that intersect the range (clipped to it)."""
        rows = self.db.execute(
            "SELECT g.line_from, g.line_to, s.tests FROM segments g JOIN sources o ON o.id = g.source_id "
            "JOIN sets s ON s.id = g.set_id WHERE o.path = ? AND g.line_from <= ? AND g.line_to >= ? ORDER BY g.line_from",
            (path, line_to, line_from)).fetchall()
        return [(max(a, line_from), min(b, line_to), _unpack(blob)) for a, b, blob in rows]

    def tests_for(self, path, line_from, line_to=None, widen=True):
        return sorted(self.tests[i][0] for i in self.test_ids_for(path, line_from, line_to, widen))

    def lines_of_test(self, nodeid):
        """``{path: set(lines)}`` one test executed: the inverse lookup (used to rebuild a record, and by the picker)."""
        row = self.db.execute("SELECT id FROM tests WHERE nodeid = ?", (nodeid,)).fetchone()
        if row is None:
            return {}
        out = {}
        for path, a, b, blob in self.db.execute(
                "SELECT o.path, g.line_from, g.line_to, s.tests FROM segments g JOIN sources o ON o.id = g.source_id "
                "JOIN sets s ON s.id = g.set_id"):
            if row[0] in _unpack(blob):
                out.setdefault(path, set()).update(range(a, b + 1))
        return out


# ------------------------------------------------------------------ staleness

def renames_since(repo, commit):
    """``({old: new}, {deleted paths})`` between ``commit`` and the working tree, renames followed (``git diff -M``)."""
    out = _git(repo, "diff", "-M", "--name-status", "-z", commit)
    renamed, deleted = {}, set()
    if not out:
        return renamed, deleted
    parts = out.decode("utf-8", "replace").split("\0")
    i = 0
    while i < len(parts) and parts[i]:
        status = parts[i]
        if status.startswith("R"):
            renamed[parts[i + 1]] = parts[i + 2]
            i += 3
        else:
            if status.startswith("D"):
                deleted.add(parts[i + 1])
            i += 2
    return renamed, deleted


def changed_lines(repo, commit):
    """``{old path: lines added + lines deleted}`` between ``commit`` and the working tree (renames followed)."""
    out = _git(repo, "diff", "-M", "--numstat", "-z", commit)
    res = {}
    if not out:
        return res
    parts = out.decode("utf-8", "replace").split("\0")
    i = 0
    while i < len(parts) and parts[i]:
        add, dele, path = parts[i].split("\t", 2)
        if path == "":                                # a rename: the next two fields are the old and the new path
            path = parts[i + 1]
            i += 3
        else:
            i += 1
        if add != "-":                                # binary files show "-"
            res[path] = int(add) + int(dele)
    return res


JS_WRAPPER = "annzarro/tests/js/test_js_suites.py::"


def collect_current_tests(repo):
    """Node ids of every test now: pytest's collection plus the Node suite files (one record per suite)."""
    proc = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                           "annzarro/tests"], cwd=repo, capture_output=True, text=True, encoding="utf-8")
    ids = {l.strip() for l in proc.stdout.splitlines() if "::" in l and not l.startswith(" ")}
    # test_js_suites.py runs each Node suite once more under pytest ("test_js_suite[x.test.mjs]"); the map knows the suite
    # by its file, so the wrappers are the same tests and would all show as unmapped
    ids = {i for i in ids if not i.startswith(JS_WRAPPER)}
    js = subprocess.run(["git", "-C", repo, "ls-files", "annzarro/tests/js/*.test.mjs"], capture_output=True, text=True, encoding="utf-8")
    return ids | {l.strip() for l in js.stdout.splitlines() if l.strip()}


def staleness_thresholds(repo):
    cfg = os.path.join(repo, "annzarro", "tests", "layers", "config.json")
    out = dict(DEFAULT_STALENESS)
    try:
        with open(cfg) as fh:
            out.update(json.load(fh).get("map_staleness", {}))
    except (OSError, ValueError):
        pass
    return out


def staleness(map_path, repo, current_tests=None, now=None, thresholds=None):
    """The figures of design 2.4 and the verdict. ``current_tests``: node ids that exist now (``None``: not computed)."""
    repo = os.path.realpath(repo)
    thresholds = thresholds or staleness_thresholds(repo)
    with TestMap(map_path) as tm:
        commit = tm.meta.get("map_commit") or None
        built = datetime.strptime(tm.meta["built_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        mapped = {t[0] for t in tm.tests}
        sources = tm.sources()
    now = now or datetime.now(timezone.utc)
    age = (now - built).total_seconds() / 86400.0
    res = {"map_commit": commit, "age_days": round(age, 1), "mapped_tests": len(mapped), "sources": len(sources)}
    reasons = []
    if age > thresholds["max_age_days"]:
        reasons.append("older than %d days (%.1f)" % (thresholds["max_age_days"], age))
    if current_tests is not None:
        unmapped = sorted(set(current_tests) - mapped)
        pct = 100.0 * len(unmapped) / max(1, len(current_tests))
        res.update(unmapped_tests=len(unmapped), unmapped_tests_pct=round(pct, 1), unmapped_examples=unmapped[:5])
        if pct > thresholds["unmapped_tests_pct"]:
            reasons.append("%.1f%% of test ids are not in the map (limit %g%%)" % (pct, thresholds["unmapped_tests_pct"]))
    if commit and _git(repo, "cat-file", "-e", commit + "^{commit}") is not None:
        changed = changed_lines(repo, commit)
        total = sum(n for _, n in sources.values()) or 1
        n = sum(v for p, v in changed.items() if p in sources)
        pct = 100.0 * n / total
        renamed, deleted = renames_since(repo, commit)
        res.update(changed_lines=n, source_lines=total, changed_lines_pct=round(pct, 1),
                   renamed_sources=sorted(p for p in renamed if p in sources),
                   deleted_sources=sorted(p for p in deleted if p in sources))
        if pct > thresholds["changed_lines_pct"]:
            reasons.append("%.1f%% of mapped source lines changed since the map (limit %g%%)" % (pct, thresholds["changed_lines_pct"]))
    else:
        reasons.append("map commit %s is not in this repository" % (commit or "(none)"))
    res["stale"] = bool(reasons)
    res["reasons"] = reasons
    return res


def format_info(info):
    lines = ["map commit %s, %.1f days old, %d tests, %d sources" % (
        (info["map_commit"] or "?")[:10], info["age_days"], info["mapped_tests"], info["sources"])]
    if "unmapped_tests" in info:
        lines.append("tests not in the map: %d (%.1f%%)%s" % (info["unmapped_tests"], info["unmapped_tests_pct"],
                     "  e.g. " + ", ".join(info["unmapped_examples"][:3]) if info["unmapped_examples"] else ""))
    if "changed_lines_pct" in info:
        lines.append("source lines changed since the map: %d of %d (%.1f%%); renamed %d, deleted %d" % (
            info["changed_lines"], info["source_lines"], info["changed_lines_pct"], len(info["renamed_sources"]),
            len(info["deleted_sources"])))
    lines.append("STALE MAP: " + "; ".join(info["reasons"]) if info["stale"] else "map is fresh")
    return "\n".join(lines)


# ------------------------------------------------------------------ pull

def _default_gh(args):
    subprocess.run(["gh"] + args, check=True)


def pull(src, dest_dir=DEFAULT_MASTER_DIR, gh=_default_gh, artifact="testmap", repo_slug=None):
    """Install a map into ``dest_dir`` as ``<map_commit>.sqlite`` and point ``current.sqlite`` at it.

    ``src`` is a ``.sqlite`` or ``.sqlite.gz`` file, or a GitHub Actions run id (the artifact ``artifact`` of the
    ``testmap.yml`` run, which holds ``testmap.sqlite.gz``). Returns the installed path."""
    os.makedirs(dest_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix="testmap-pull-")
    try:
        if not os.path.exists(src):
            args = ["run", "download", str(src), "-n", artifact, "-D", work] + (["-R", repo_slug] if repo_slug else [])
            gh(args)
            found = [os.path.join(work, f) for f in sorted(os.listdir(work)) if f.endswith((".sqlite", ".sqlite.gz"))]
            if not found:
                raise RuntimeError("run %s has no testmap.sqlite(.gz) in artifact %r" % (src, artifact))
            src = found[0]
        raw = os.path.join(work, "map.sqlite")
        if src.endswith(".gz"):
            with gzip.open(src, "rb") as fi, open(raw, "wb") as fo:
                shutil.copyfileobj(fi, fo)
        else:
            shutil.copyfile(src, raw)
        with TestMap(raw) as tm:                      # refuses anything that is not a map of this schema
            if tm.meta.get("schema") != str(SCHEMA):
                raise RuntimeError("map schema %s, this tool reads %s" % (tm.meta.get("schema"), SCHEMA))
            commit = tm.meta.get("map_commit") or "unknown"
        final = os.path.join(dest_dir, commit + ".sqlite")
        shutil.move(raw, final)
        link = os.path.join(dest_dir, "current.sqlite")
        tmp_link = link + ".tmp%d" % os.getpid()
        if os.path.lexists(tmp_link):
            os.remove(tmp_link)
        os.symlink(os.path.basename(final), tmp_link)
        os.replace(tmp_link, link)
        return final
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------ command line

def main(argv=None):
    ap = argparse.ArgumentParser(prog="testmap", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("out")
    b.add_argument("shards", nargs="+")
    b.add_argument("--commit")
    b.add_argument("--repo", default=".")
    i = sub.add_parser("info")
    i.add_argument("map", nargs="?", default=os.path.join(DEFAULT_MASTER_DIR, "current.sqlite"))
    i.add_argument("--repo", default=".")
    i.add_argument("--no-collect", action="store_true", help="skip the pytest collection (tests-not-in-map is not computed)")
    p = sub.add_parser("pull")
    p.add_argument("src")
    p.add_argument("--dest", default=DEFAULT_MASTER_DIR)
    p.add_argument("--artifact", default="testmap")
    l = sub.add_parser("lookup")
    l.add_argument("map")
    l.add_argument("path")
    l.add_argument("line_from", type=int)
    l.add_argument("line_to", type=int, nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        print(json.dumps(build(a.shards, a.out, a.repo, a.commit)))
    elif a.cmd == "info":
        repo = os.path.realpath(a.repo)
        sys.path.insert(0, repo)
        info = staleness(a.map, repo, None if a.no_collect else collect_current_tests(repo))
        print(format_info(info))
    elif a.cmd == "pull":
        print(pull(a.src, a.dest, artifact=a.artifact))
    else:
        with TestMap(a.map) as tm:
            print("\n".join(tm.tests_for(a.path, a.line_from, a.line_to)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
