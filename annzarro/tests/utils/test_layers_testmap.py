"""S3: the line-level test map built from per-test coverage records, on synthetic coverage in a temporary git repo."""
import gzip
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from annzarro.tests.layers import cov_format, testmap

BUILT = "2026-12-01T00:00:00Z"
NOW = datetime(2026, 12, 2, tzinfo=timezone.utc)


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


def _repo(tmp_path, files=None):
    repo = tmp_path / "repo"
    repo.mkdir()
    files = files or {"static/js/a.js": "\n".join("line%d();" % i for i in range(1, 21)) + "\n",
                      "annzarro/s.py": "\n".join("x%d = %d" % (i, i) for i in range(1, 11)) + "\n",
                      "annzarro/tests/browser/test_b.py": "def test_x():\n    pass\n"}
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "m")
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, encoding="utf-8").stdout.strip()
    return repo, sha


def _rec(out, nodeid, kind="browser", js=None, py=None):
    cov_format.write_record(str(out), nodeid, kind, js=js, py=py)


def _sample(out):
    _rec(out, "annzarro/tests/browser/test_b.py::t1", js={"static/js/a.js": list(range(1, 11))}, py={"annzarro/s.py": [1, 2, 3]})
    _rec(out, "annzarro/tests/browser/test_b.py::t2", js={"static/js/a.js": list(range(5, 16))})
    _rec(out, "annzarro/tests/js/n.test.mjs", kind="node-suite", js={"static/js/a.js": [20]})
    _rec(out, "annzarro/tests/core/test_c.py::t3", kind="python", py={"annzarro/s.py": [3, 4]})


def _dump(db_path):
    db = sqlite3.connect(db_path)
    tests = db.execute("SELECT * FROM tests ORDER BY id").fetchall()
    srcs = db.execute("SELECT * FROM sources ORDER BY path").fetchall()
    segs = db.execute("SELECT o.path, g.line_from, g.line_to, s.tests FROM segments g JOIN sources o ON o.id = g.source_id "
                      "JOIN sets s ON s.id = g.set_id ORDER BY o.path, g.line_from").fetchall()
    sets = db.execute("SELECT n, tests FROM sets ORDER BY id").fetchall()
    meta = dict(db.execute("SELECT key, value FROM meta"))
    return tests, srcs, segs, sets, meta


def _build(tmp_path, shards, name="map.sqlite", repo=None, commit=None):
    repo, sha = (repo or _repo(tmp_path))[0:2] if isinstance(repo, tuple) or repo is None else (repo, commit)
    out = str(tmp_path / name)
    summary = testmap.build(shards, out, str(repo), commit=sha, built_at=BUILT)
    return out, repo, sha, summary


def test_synthetic_coverage_gives_the_expected_segments_and_deduplicated_sets(tmp_path):
    rec = tmp_path / "rec"
    _sample(rec)
    out, repo, sha, summary = _build(tmp_path, str(rec))
    with testmap.TestMap(out) as tm:
        names = [t[0] for t in tm.tests]
        assert names == sorted(names)
        t1, t2, node, t3 = (names.index(n) for n in ("annzarro/tests/browser/test_b.py::t1", "annzarro/tests/browser/test_b.py::t2",
                                                    "annzarro/tests/js/n.test.mjs", "annzarro/tests/core/test_c.py::t3"))
        segs = {}
        for path in ("static/js/a.js", "annzarro/s.py"):
            for a, b, blob in sqlite3.connect(out).execute(
                    "SELECT g.line_from, g.line_to, s.tests FROM segments g JOIN sources o ON o.id=g.source_id "
                    "JOIN sets s ON s.id=g.set_id WHERE o.path=? ORDER BY g.line_from", (path,)):
                segs.setdefault(path, []).append((a, b, sorted(testmap._unpack(blob))))
        assert segs["static/js/a.js"] == [(1, 4, [t1]), (5, 10, sorted([t1, t2])), (11, 15, [t2]), (20, 20, [node])]
        assert segs["annzarro/s.py"] == [(1, 2, [t1]), (3, 3, sorted([t1, t3])), (4, 4, [t3])]
        # lines no test executes (16 to 19) have no segment; the same test set is stored once
        db = sqlite3.connect(out)
        assert db.execute("SELECT COUNT(*) FROM sets").fetchone()[0] == len({tuple(s) for v in segs.values() for _, _, s in v})
        meta = tm.meta
    assert meta["map_commit"] == sha and meta["schema"] == "1" and meta["built_at"] == BUILT
    assert summary["tests"] == 4 and summary["sources"] == 2 and summary["segments"] == 7


def test_sources_and_tests_carry_the_blobs_and_line_counts_at_the_map_commit(tmp_path):
    rec = tmp_path / "rec"
    _sample(rec)
    out, repo, sha, _ = _build(tmp_path, str(rec))
    blob = subprocess.run(["git", "-C", str(repo), "rev-parse", sha + ":static/js/a.js"], capture_output=True, text=True, encoding="utf-8").stdout.strip()
    with testmap.TestMap(out) as tm:
        assert tm.sources()["static/js/a.js"] == (blob, 20)
        assert tm.sources()["annzarro/s.py"][1] == 10
    row = sqlite3.connect(out).execute("SELECT file, file_blob, kind FROM tests WHERE nodeid LIKE '%::t1'").fetchone()
    assert row[0] == "annzarro/tests/browser/test_b.py" and row[1] and row[2] == "browser"


def test_lookup_by_line_range_and_inverse(tmp_path):
    rec = tmp_path / "rec"
    _sample(rec)
    out, *_ = _build(tmp_path, str(rec))
    with testmap.TestMap(out) as tm:
        B = "annzarro/tests/browser/test_b.py::"
        assert tm.tests_for("static/js/a.js", 3) == [B + "t1"]
        assert tm.tests_for("static/js/a.js", 7) == [B + "t1", B + "t2"]
        assert tm.tests_for("static/js/a.js", 4, 5) == [B + "t1", B + "t2"]
        assert tm.tests_for("static/js/a.js", 16, 19) == []
        assert tm.tests_for("static/js/a.js", 19, 21) == ["annzarro/tests/js/n.test.mjs"]
        assert tm.tests_for("static/js/nope.js", 1) == []
        assert tm.lines_of_test(B + "t2") == {"static/js/a.js": set(range(5, 16))}
        assert tm.lines_of_test("missing") == {}


def test_an_incomplete_test_is_flagged_and_stands_for_every_file_it_touched(tmp_path):
    rec = tmp_path / "rec"
    _rec(rec, "t.py::whole", js={"static/js/a.js": [1, 2]})
    cov_format.write_record(str(rec), "t.py::short", "browser", js={"static/js/a.js": [10], "static/js/b.js": [1]},
                            incomplete=["navigation"])
    cov_format.write_record(str(rec), "t.py::short", "browser", incomplete=["popup"])        # reasons merge
    out, *_ = _build(tmp_path, str(rec))
    with testmap.TestMap(out) as tm:
        assert tm.incomplete_tests() == {"t.py::short": ["navigation", "popup"]}
        assert tm.tests_for("static/js/a.js", 1) == ["t.py::short", "t.py::whole"]      # line 1: widened to the whole file
        assert tm.tests_for("static/js/a.js", 1, widen=False) == ["t.py::whole"]
        assert tm.tests_for("static/js/b.js", 99) == ["t.py::short"]                    # any line of a touched file
        assert tm.tests_for("static/js/c.js", 1) == []


def test_outcomes_are_kept_and_a_failure_in_any_shard_stands(tmp_path):
    s1, s2 = tmp_path / "s1", tmp_path / "s2"
    cov_format.write_record(str(s1), "t.py::a", "python", py={"annzarro/s.py": [1]}, outcome="passed")
    cov_format.write_record(str(s2), "t.py::a", "python", outcome="failed")
    cov_format.write_record(str(s1), "t.py::b", "python", outcome="skipped")
    cov_format.write_record(str(s1), "t.py::c", "python")
    cov_format.write_record(str(s1), "t.py::d", "python", outcome="failed")
    cov_format.write_record(str(s1), "t.py::d", "python", outcome="passed")          # a later pass does not hide a failure
    out, *_ = _build(tmp_path, [str(s1), str(s2)])
    with testmap.TestMap(out) as tm:
        assert tm.outcomes() == {"t.py::a": "failed", "t.py::b": "skipped", "t.py::d": "failed"}


def test_merging_two_shards_equals_one_run(tmp_path):
    repo = _repo(tmp_path)
    whole = tmp_path / "whole"
    _sample(whole)
    s1, s2 = tmp_path / "s1", tmp_path / "s2"
    _rec(s1, "annzarro/tests/browser/test_b.py::t1", js={"static/js/a.js": list(range(1, 6))})
    _rec(s2, "annzarro/tests/browser/test_b.py::t1", js={"static/js/a.js": list(range(6, 11))}, py={"annzarro/s.py": [1, 2, 3]})
    _rec(s2, "annzarro/tests/browser/test_b.py::t2", js={"static/js/a.js": list(range(5, 16))})
    _rec(s1, "annzarro/tests/js/n.test.mjs", kind="node-suite", js={"static/js/a.js": [20]})
    _rec(s1, "annzarro/tests/core/test_c.py::t3", kind="python", py={"annzarro/s.py": [3, 4]})
    a, *_ = _build(tmp_path, str(whole), "a.sqlite", repo[0], repo[1])
    b, *_ = _build(tmp_path, [str(s1), str(s2)], "b.sqlite", repo[0], repo[1])
    assert _dump(a) == _dump(b)


def test_the_map_is_deterministic(tmp_path):
    repo = _repo(tmp_path)
    rec = tmp_path / "rec"
    _sample(rec)
    a, *_ = _build(tmp_path, str(rec), "a.sqlite", repo[0], repo[1])
    b, *_ = _build(tmp_path, str(rec), "b.sqlite", repo[0], repo[1])
    assert _dump(a) == _dump(b)


def test_a_source_the_commit_does_not_have_is_still_mapped_by_the_lines_seen(tmp_path):
    repo, sha = _repo(tmp_path)
    rec = tmp_path / "rec"
    _rec(rec, "t.py::a", py={"annzarro/gone.py": [3, 40]})
    out, *_ = _build(tmp_path, str(rec), repo=repo, commit=sha)
    with testmap.TestMap(out) as tm:
        assert tm.sources()["annzarro/gone.py"] == (None, 40)
        assert tm.tests_for("annzarro/gone.py", 40) == ["t.py::a"]


def test_an_empty_record_set_builds_an_empty_map(tmp_path):
    repo, sha = _repo(tmp_path)
    (tmp_path / "rec").mkdir()
    out, *_ = _build(tmp_path, str(tmp_path / "rec"), repo=repo, commit=sha)
    with testmap.TestMap(out) as tm:
        assert tm.tests == [] and tm.sources() == {}


# ---------------------------------------------------------------- staleness

def _fresh_map(tmp_path):
    repo, sha = _repo(tmp_path)
    rec = tmp_path / "rec"
    _sample(rec)
    out, *_ = _build(tmp_path, str(rec), repo=repo, commit=sha)
    return out, repo, sha


CURRENT = {"annzarro/tests/browser/test_b.py::t1", "annzarro/tests/browser/test_b.py::t2", "annzarro/tests/js/n.test.mjs",
           "annzarro/tests/core/test_c.py::t3"}


def test_an_unchanged_tree_and_a_young_map_is_fresh(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    info = testmap.staleness(out, str(repo), CURRENT, now=NOW)
    assert not info["stale"] and info["reasons"] == []
    assert info["unmapped_tests"] == 0 and info["changed_lines"] == 0 and info["age_days"] == 1.0
    assert "map is fresh" in testmap.format_info(info)


def test_tests_that_are_not_in_the_map_make_it_stale_past_the_threshold(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    info = testmap.staleness(out, str(repo), CURRENT | {"annzarro/tests/new/test_n.py::t0"}, now=NOW)   # 1 of 5
    assert info["stale"] and info["unmapped_tests"] == 1 and info["unmapped_tests_pct"] == 20.0
    assert info["unmapped_examples"] == ["annzarro/tests/new/test_n.py::t0"]
    loose = dict(testmap.DEFAULT_STALENESS, unmapped_tests_pct=25)
    assert not testmap.staleness(out, str(repo), CURRENT | {"n::a"}, now=NOW, thresholds=loose)["stale"]      # 20 % <= 25 %
    assert testmap.staleness(out, str(repo), CURRENT | {"n::a", "n::b"}, now=NOW, thresholds=loose)["stale"]  # 33 % > 25 %


def test_changed_source_lines_past_ten_percent_make_it_stale(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    (repo / "annzarro/s.py").write_text("y = 0\n" + "\n".join("x%d = %d" % (i, i) for i in range(2, 11)) + "\n")   # 1 line changed: 2 of 30
    info = testmap.staleness(out, str(repo), CURRENT, now=NOW)
    assert info["changed_lines"] == 2 and info["source_lines"] == 30 and not info["stale"]
    (repo / "static/js/a.js").write_text("\n".join("changed%d();" % i for i in range(1, 21)) + "\n")      # 40 more
    info = testmap.staleness(out, str(repo), CURRENT, now=NOW)
    assert info["changed_lines"] == 42 and info["changed_lines_pct"] == 140.0 and info["stale"]
    assert "source lines changed" in info["reasons"][0]
    assert "STALE MAP" in testmap.format_info(info)


def test_an_old_map_is_stale(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    info = testmap.staleness(out, str(repo), CURRENT, now=NOW + timedelta(days=20))
    assert info["stale"] and "older than 14 days" in info["reasons"][0]
    assert not testmap.staleness(out, str(repo), CURRENT, now=NOW + timedelta(days=13))["stale"]


def test_thresholds_can_be_overridden_by_the_config_file(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    cfg = repo / "annzarro/tests/layers/config.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text('{"map_staleness": {"max_age_days": 0.5}}')
    assert testmap.staleness_thresholds(str(repo)) == {"unmapped_tests_pct": 5.0, "changed_lines_pct": 10.0, "max_age_days": 0.5}
    assert testmap.staleness(out, str(repo), CURRENT, now=NOW)["stale"]


def test_a_map_commit_that_is_not_in_the_repository_is_stale(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q")
    info = testmap.staleness(out, str(other), None, now=NOW)
    assert info["stale"] and "not in this repository" in info["reasons"][0]


def test_a_renamed_source_is_followed_and_its_changed_lines_count_against_the_old_path(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    _git(repo, "mv", "annzarro/s.py", "annzarro/s2.py")
    with open(repo / "annzarro/s2.py", "a") as fh:
        fh.write("added = 1\n")
    _git(repo, "add", "-A")
    renamed, deleted = testmap.renames_since(str(repo), sha)
    assert renamed == {"annzarro/s.py": "annzarro/s2.py"} and deleted == set()
    info = testmap.staleness(out, str(repo), CURRENT, now=NOW)
    assert info["renamed_sources"] == ["annzarro/s.py"] and info["deleted_sources"] == []
    assert info["changed_lines"] == 1                    # the rename is free, the one added line counts


def test_a_deleted_source_is_reported(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    (repo / "annzarro/s.py").unlink()
    info = testmap.staleness(out, str(repo), CURRENT, now=NOW)
    assert info["deleted_sources"] == ["annzarro/s.py"] and info["changed_lines"] == 10


# ---------------------------------------------------------------- pull

def test_pull_installs_a_gzipped_map_under_its_commit_and_repoints_current(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    gz = tmp_path / "testmap.sqlite.gz"
    with open(out, "rb") as fi, gzip.open(gz, "wb") as fo:
        shutil.copyfileobj(fi, fo)
    dest = tmp_path / "master"
    got = testmap.pull(str(gz), str(dest))
    assert got == str(dest / (sha + ".sqlite")) and os.path.islink(dest / "current.sqlite")
    with testmap.TestMap(str(dest / "current.sqlite")) as tm:
        assert len(tm.tests) == 4
    testmap.pull(out, str(dest))                          # a plain file again: same name, current still valid
    assert os.path.realpath(dest / "current.sqlite") == os.path.realpath(dest / (sha + ".sqlite"))


def test_pull_by_run_id_downloads_the_artifact_through_gh(tmp_path):
    out, repo, sha = _fresh_map(tmp_path)
    calls = []

    def fake_gh(args):
        calls.append(args)
        d = args[args.index("-D") + 1]
        with open(out, "rb") as fi, gzip.open(os.path.join(d, "testmap.sqlite.gz"), "wb") as fo:
            shutil.copyfileobj(fi, fo)

    got = testmap.pull("123456", str(tmp_path / "m"), gh=fake_gh)
    assert calls[0][:3] == ["run", "download", "123456"] and "testmap" in calls[0]
    assert os.path.basename(got) == sha + ".sqlite"


def test_pull_refuses_a_file_that_is_not_a_map(tmp_path):
    bad = tmp_path / "bad.sqlite"
    db = sqlite3.connect(bad)
    db.execute("CREATE TABLE meta(key TEXT, value TEXT)")
    db.execute("INSERT INTO meta VALUES('schema', '99')")
    db.commit()
    db.close()
    with pytest.raises(RuntimeError, match="schema 99"):
        testmap.pull(str(bad), str(tmp_path / "m"))
    assert not os.path.exists(tmp_path / "m" / "current.sqlite")


def test_the_command_line_builds_and_looks_up(tmp_path, capsys):
    repo, sha = _repo(tmp_path)
    rec = tmp_path / "rec"
    _sample(rec)
    out = str(tmp_path / "cli.sqlite")
    assert testmap.main(["build", out, str(rec), "--repo", str(repo), "--commit", sha]) == 0
    assert '"tests": 4' in capsys.readouterr().out
    assert testmap.main(["lookup", out, "annzarro/s.py", "4"]) == 0
    assert capsys.readouterr().out.strip() == "annzarro/tests/core/test_c.py::t3"


def test_the_pytest_wrappers_of_the_node_suites_are_not_counted_as_unmapped_tests(monkeypatch):
    """test_js_suites.py reruns each Node suite under pytest; the map knows the suite by its file name, so the
    wrapper ids ("test_js_suite[x.test.mjs]") must not be part of the current-test set (361 false unmapped, 2026-12-02)."""
    import subprocess as sp
    from annzarro.tests.layers import testmap

    def fake_run(cmd, **kw):
        if "pytest" in cmd:
            out = ("annzarro/tests/core/test_a.py::test_one\n"
                   "annzarro/tests/js/test_js_suites.py::test_js_suite[x.test.mjs]\n"
                   "annzarro/tests/js/test_js_suites.py::test_suites_discovered\n\n3 tests collected\n")
        else:
            out = "annzarro/tests/js/x.test.mjs\n"
        return sp.CompletedProcess(cmd, 0, stdout=out, stderr="")

    monkeypatch.setattr(testmap.subprocess, "run", fake_run)
    assert testmap.collect_current_tests(".") == {"annzarro/tests/core/test_a.py::test_one", "annzarro/tests/js/x.test.mjs"}
