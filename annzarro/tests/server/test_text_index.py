"""The text index (annzarro/server/text_index.py): the crawl, its lock, the file, and the matcher.

A crawl reads the attribution and the start of the README of every local store the server lists,
reads again only what changed, gives up on a store that does not answer, and writes one gzipped
file atomically that every worker loads when its stamp moves.
"""
import gzip
import json
import multiprocessing
import os
import shutil
import sys
import threading
import time

import pytest

from annzarro.core import dataset_annotate
from annzarro.server import atomic_store, text_index
from annzarro.server.core import create_app
from annzarro.server.routes import data_routes

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
FIXTURE = os.path.join(DATA, "fixture_small.zarr")

LIVER = {"title": "Liver atlas", "description": "Cells of the adult liver.", "authors": ["Jane Doe", "Zoë Müller"],
         "license": "CC-BY-4.0", "funding": ["NIH R01 grant"], "contact": "jane@example.org"}
LIVER_README = "# Liver atlas\n\nSee [the paper](https://example.org/secret-target) and **hepatocytes**.\n"


def config_for(tmp_path, **extra):
    config = {"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "t.log"),
              "user_file": str(tmp_path / "users.json"), "secret_key": "test-only-secret"}
    config.update(extra)
    return config


def annotate(store, fields, readme=None):
    dataset_annotate.annotate_store(str(store), fields, readme)


def make_world(tmp_path):
    """data/{plain.zarr (no text), liver.zarr, out.zarr, sub/heart.zarr, broken.zarr (a README that is no zarr array)}."""
    data = tmp_path / "data"
    (data / "sub").mkdir(parents=True)
    for rel in ("plain.zarr", "liver.zarr", "out.zarr", "sub/heart.zarr"):
        shutil.copytree(FIXTURE, data / rel)
    (data / "broken.zarr" / "uns" / "README").mkdir(parents=True)
    annotate(data / "liver.zarr", LIVER, LIVER_README)
    annotate(data / "out.zarr", {"title": "Secret kidney"}, "kidneysecret lives here")
    annotate(data / "sub" / "heart.zarr", {"title": "Heart", "description": "Cardiomyocytes of the heart."},
             "# Heart\n\nA cardiomyocyte atlas.\n")
    return data


@pytest.fixture(autouse=True)
def fresh_caches():
    data_routes._LISTING_PROBE_CACHE.clear()
    text_index._loaded.clear()
    yield
    data_routes._LISTING_PROBE_CACHE.clear()
    text_index._loaded.clear()


@pytest.fixture
def world(tmp_path):
    make_world(tmp_path)
    app = create_app(config_for(tmp_path))
    app.data = str(tmp_path / "data")
    return app


class StoreClock:
    """The crawl's monotonic clock, moved only by the test, so that a read is late when the test says so.

    A real timeout is wall-clock luck: on a loaded machine a quick read outlasts it. Here the clock stands
    still until the test moves it. Only the reads of the ``doomed`` stores can ever be late: any other read
    gets a start time far in the future, so no jump of the clock can catch it. The test calls ``hold()``
    from inside the doomed read, ``advance_when_held`` then moves the clock once, and ``advanced`` is set.
    """

    def __init__(self, monkeypatch, doomed=None):
        self.now = time.monotonic()                # other modules the crawl calls still read the real clock
        self.doomed = doomed
        self.lock = threading.Lock()
        self.held = threading.Event()
        self.advanced = threading.Event()
        owner = self

        class Time:
            def __getattr__(self, name):
                return getattr(time, name)

            def monotonic(self):
                frame = sys._getframe(1)
                store = frame.f_locals.get("store") if frame.f_code.co_name == "job" else None
                with owner.lock:
                    if store is not None and owner.doomed and not store["real"].endswith(owner.doomed):
                        return owner.now + 1e6     # the start time of a read that can never be late
                    return owner.now
        monkeypatch.setattr(text_index, "time", Time())

    def hold(self):
        self.held.set()

    def tick(self, by):
        with self.lock:
            self.now += by

    def advance_when_held(self, by):
        def run():
            if self.held.wait(30):
                self.tick(by)
                self.advanced.set()
        threading.Thread(target=run, daemon=True).start()


def crawl(app):
    with app.test_request_context("/"):
        return text_index.crawl(app.config)


def entries(app):
    return {e["name"]: e for e in text_index.load(app.config).entries}


def wait_idle(app, seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if text_index.describe(app.config)["state"] != "running":
            return
        time.sleep(0.05)
    raise AssertionError("the crawl did not finish")


# --- what a crawl reads --------------------------------------------------------------------------------

def test_the_crawl_reads_attribution_and_readme_of_every_local_store(world):
    status = crawl(world)
    assert status["state"] == "done" and status["total"] == 5 and status["errors"] == 1
    found = entries(world)
    assert sorted(found) == ["broken.zarr", "heart.zarr", "liver.zarr", "out.zarr", "plain.zarr"]
    liver = found["liver.zarr"]
    assert liver["about"]["title"] == "Liver atlas" and liver["about"]["authors"] == "Jane Doe; Zoë Müller"
    assert liver["about"]["funding"] == "NIH R01 grant" and liver["about"]["contacts"] == "jane@example.org"
    assert "license" in liver["about"] and "doi_url" not in liver["about"]
    assert found["heart.zarr"]["rel_path"] == os.path.join("sub", "heart.zarr")
    assert found["plain.zarr"]["about"] == {} and text_index.readme_of(found["plain.zarr"]) == "" and found["plain.zarr"]["error"] is None


def test_the_readme_is_stored_as_prose_without_link_targets_or_markup(world):
    crawl(world)
    readme = text_index.readme_of(entries(world)["liver.zarr"])
    assert readme == "Liver atlas See the paper and hepatocytes."
    assert "secret-target" not in readme and readme_cut(world, "liver.zarr") is False


def readme_cut(app, name):
    return entries(app)[name]["readme_cut"]


def test_the_readme_is_cut_at_the_configured_size(tmp_path):
    data = make_world(tmp_path)
    annotate(data / "plain.zarr", {"title": "Long"}, "word " * 2000 + "tail")
    app = create_app(config_for(tmp_path, text_index_readme_kb=1))
    crawl(app)
    found = entries(app)["plain.zarr"]
    readme = text_index.readme_of(found)
    assert len(readme.encode()) <= 1024 and found["readme_cut"] is True
    assert "tail" not in readme


def test_a_store_that_cannot_be_read_is_listed_by_name_with_an_error(world):
    crawl(world)
    broken = entries(world)["broken.zarr"]
    assert broken["error"] == "unreadable" and broken["about"] == {} and text_index.readme_of(broken) == ""


def test_remote_stores_are_not_enumerated(world, monkeypatch):
    seen = []
    monkeypatch.setattr(text_index, "read_text", lambda path, n: seen.append(path) or ({}, "", False))
    crawl(world)
    assert seen and not any("://" in path for path in seen)


def test_a_store_below_a_link_into_a_denied_place_is_not_followed_out(tmp_path):
    data = make_world(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    shutil.copytree(FIXTURE, outside / "far.zarr")
    os.symlink(outside, data / "linkdir")
    app = create_app(config_for(tmp_path, host="0.0.0.0"))      # a shared server refuses links leading out
    crawl(app)
    assert "far.zarr" not in entries(app)


# --- incremental ------------------------------------------------------------------------------------------

def test_an_unchanged_store_is_not_read_again_and_a_changed_one_is(world, monkeypatch):
    crawl(world)
    reads = []
    real = text_index.read_text
    monkeypatch.setattr(text_index, "read_text", lambda path, n: reads.append(os.path.basename(path)) or real(path, n))
    status = crawl(world)
    assert reads == [] and status["reused"] == 5 and status["read"] == 0
    time.sleep(0.01)
    annotate(f"{world.data}/liver.zarr", {**LIVER, "title": "Liver atlas v2"}, "new readme")
    status = crawl(world)
    assert reads == ["liver.zarr"] and status["read"] == 1
    assert entries(world)["liver.zarr"]["about"]["title"] == "Liver atlas v2"
    assert text_index.readme_of(entries(world)["liver.zarr"]) == "new readme"


def test_the_crawl_reads_uns_from_disk_and_never_checks_the_whole_listing(world, monkeypatch):
    zarr_reader = sys.modules["annzarro.core.zarr_reader"]
    checked = []
    real = zarr_reader.consolidated_staleness
    monkeypatch.setattr(zarr_reader, "consolidated_staleness", lambda path: checked.append(path) or real(path))
    status = crawl(world)
    assert status["state"] == "done" and status["read"] == 4          # plain.zarr has no text to read
    assert checked == []                     # the check that visits every metadata file of a store is not run
    assert entries(world)["liver.zarr"]["about"]["title"] == "Liver atlas"


def test_reading_from_disk_gives_what_the_listing_gives(world):
    from annzarro.core import dataset_info
    for name in ("plain.zarr", "liver.zarr", "out.zarr", os.path.join("sub", "heart.zarr")):
        path = os.path.join(world.data, name)
        assert dataset_info.read_info(path, ["about", "readme"], on_disk=True) == dataset_info.read_info(path, ["about", "readme"])
    with pytest.raises(dataset_info.InfoError):
        dataset_info.read_info(os.path.join(world.data, "broken.zarr"), ["about", "readme"], on_disk=True)


def test_read_from_disk_a_groups_members_come_in_name_order_whatever_the_directory_order(world, monkeypatch):
    from annzarro.core import dataset_info
    liver = os.path.join(world.data, "liver.zarr")
    annotate(liver, {**LIVER, "provenance": {"source": "GEO", "processing": "scanpy", "project": "atlas", "code": "repo@1"}})
    listed = dataset_info.read_info(liver, ["about"])
    real = dataset_info._names
    seen = []
    for order in (lambda names: names, lambda names: list(reversed(names))):    # two directories listing alike members differently
        monkeypatch.setattr(dataset_info, "_names", lambda group, o=order: o(real(group)))
        got = dataset_info.read_info(liver, ["about"], on_disk=True)
        assert list(got["about"]["provenance"]) == ["code", "processing", "project", "source"]
        seen.append(json.dumps(got))                         # a dict compares equal in any order: compare the text
    assert seen[0] == seen[1]
    monkeypatch.setattr(dataset_info, "_names", real)
    assert dataset_info.read_info(liver, ["about"]) == listed and list(listed["about"]["provenance"]) == list(
        dataset_info.read_info(liver, ["about"])["about"]["provenance"])                # the listing read keeps its order


def test_an_uns_edit_the_consolidated_listing_does_not_have_is_indexed(world, monkeypatch):
    from annzarro.core import dataset_annotate as da
    liver = f"{world.data}/liver.zarr"
    assert os.path.exists(f"{liver}/.zmetadata")
    crawl(world)
    time.sleep(0.01)
    with monkeypatch.context() as m:                       # written without consolidating: the listing still says "Liver atlas"
        m.setattr(da, "_is_consolidated", lambda path, fmt: False)
        # a field the store did not have: a node the listing does not know, so only a read from disk sees it
        annotate(liver, {**LIVER, "title": "Liver atlas, edited", "citation": "Doe et al., an edited citation"}, "an edited readme")
    with open(f"{liver}/.zmetadata") as fh:
        assert "uns/annzarro/citation" not in fh.read()
    status = crawl(world)
    assert status["read"] == 1 and status["reused"] == 4    # only uns moved, and that is enough to read it again
    assert entries(world)["liver.zarr"]["about"]["title"] == "Liver atlas, edited"
    assert entries(world)["liver.zarr"]["about"]["citation"] == "Doe et al., an edited citation"
    assert text_index.readme_of(entries(world)["liver.zarr"]) == "an edited readme"
    found, _, _ = text_index.search(text_index.load(world.config), ["edited citation"], lambda e: True)
    assert [h["entry"]["name"] for h in found] == ["liver.zarr"]


def test_a_crawl_logs_one_line_when_it_starts_and_one_when_it_ends(world, caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="annzarro.server.text_index"):
        crawl(world)
    lines = [r.getMessage() for r in caplog.records if r.name == "annzarro.server.text_index" and r.levelno == logging.INFO]
    assert len(lines) == 2
    assert lines[0].startswith("Text index crawl started: 5 datasets found") and "4 to read, 0 unchanged, 1 without text" in lines[0]
    assert lines[1].startswith("Text index crawl done in ") and "4 of 5 datasets searchable, 4 read, 0 unchanged, 1 not readable" in lines[1]


def test_a_vanished_store_is_dropped(world):
    crawl(world)
    shutil.rmtree(f"{world.data}/out.zarr")
    crawl(world)
    assert "out.zarr" not in entries(world)


def test_a_store_that_sleeps_past_the_timeout_is_marked_and_the_crawl_finishes(world, monkeypatch):
    world.config["text_index_store_timeout_s"] = 0.3
    clock = StoreClock(monkeypatch, doomed="heart.zarr")
    release = threading.Event()
    real = text_index.read_text

    def slow(path, n):
        if path.endswith("heart.zarr"):
            clock.hold()
            release.wait(10)
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", slow)
    clock.advance_when_held(by=1.0)              # the clock passes the timeout once heart.zarr is being read
    try:
        started = time.monotonic()
        status = crawl(world)
        assert time.monotonic() - started < 5
    finally:
        release.set()
    assert status["state"] == "done" and entries(world)["heart.zarr"]["error"] == "timeout"
    assert entries(world)["liver.zarr"]["about"]["title"] == "Liver atlas"


def test_the_crawl_stops_as_partial_when_every_thread_is_stuck(world, monkeypatch):
    world.config.update(text_index_store_timeout_s=0.2, text_index_workers=1)
    release = threading.Event()
    real = text_index.read_text

    def stuck(path, n):
        if path.endswith("liver.zarr"):
            release.wait(10)
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", stuck)
    try:
        status = crawl(world)
    finally:
        release.set()
    assert status["state"] == "partial"
    assert entries(world)["liver.zarr"]["error"] == "timeout"


def test_a_late_store_that_answers_before_the_crawl_ends_is_indexed(world, monkeypatch):
    world.config.update(text_index_store_timeout_s=2.0, text_index_workers=2)
    monkeypatch.setattr(text_index, "_late_reads", set())
    clock = StoreClock(monkeypatch, doomed="liver.zarr")
    real = text_index.read_text
    answered = threading.Event()

    def read(path, n):
        if path.endswith("liver.zarr"):
            clock.hold()
            result = real(path, n)
            # it answers only once the crawl has called it late: past the timeout, but it does answer
            assert wait_for(lambda: len(text_index._late_reads) > 0)
            answered.set()
            return result
        assert answered.wait(10)             # the others keep the crawl going until the late store has answered
        assert wait_for(lambda: all(f.done() for f in text_index._late_reads))
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", read)
    clock.advance_when_held(by=3.0)
    status = crawl(world)
    assert answered.is_set() and status["state"] == "done"
    assert entries(world)["liver.zarr"]["error"] is None and entries(world)["liver.zarr"]["about"]["title"] == "Liver atlas"
    assert status["errors"] == 1                                   # only the broken store


def test_a_late_store_does_not_take_a_reading_thread_away(world, monkeypatch):
    world.config.update(text_index_store_timeout_s=1.0, text_index_workers=2)
    clock = StoreClock(monkeypatch, doomed="liver.zarr")
    release = threading.Event()
    two = threading.Event()
    real = text_index.read_text
    lock, active, most = threading.Lock(), [0], [0]

    def read(path, n):
        if path.endswith("liver.zarr"):
            clock.hold()
            release.wait(10)
            return real(path, n)
        with lock:
            active[0] += 1
            most[0] = max(most[0], active[0])
            if active[0] == 2:
                two.set()
        two.wait(10)                             # each stays until a second one is in with it
        with lock:
            active[0] -= 1
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", read)
    clock.advance_when_held(by=2.0)
    try:
        status = crawl(world)
    finally:
        release.set()
    assert status["state"] == "done" and entries(world)["liver.zarr"]["error"] == "timeout"
    assert most[0] == 2                      # two stores were read at once while liver.zarr held its thread


def test_late_reads_left_by_earlier_crawls_count_against_the_spare_threads(world, monkeypatch):
    """A late read keeps its thread across crawls; without a bound per process every crawl left more."""
    world.config.update(text_index_store_timeout_s=0.2, text_index_workers=2)
    monkeypatch.setattr(text_index, "RETRY_TIMEOUT_AFTER_S", 0)          # read the late stores again at once
    monkeypatch.setattr(text_index, "_late_reads", set())
    release = threading.Event()
    real = text_index.read_text

    held = []                                              # the threads held in THIS test's world by the reads below

    def read(path, n):
        if os.path.realpath(path).startswith(os.path.realpath(world.data)) and path.endswith(("liver.zarr", "heart.zarr")):
            held.append(threading.current_thread())
            release.wait(30)                 # never answers while the test runs
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", read)
    # The threads this test holds, not every "text-index" thread alive: one that an earlier test's keeper or crawl starts after a
    # snapshot of the thread list is no reader of this world (and thread idents are reused, so a snapshot of them cannot tell).
    hanging = lambda: sum(1 for t in held if t.is_alive())
    try:
        states = []
        for _ in range(4):
            time.sleep(0.01)
            states.append(crawl(world)["state"])
            assert len(text_index._late_reads) <= 2 and hanging() <= 2      # never more than workers, crawl after crawl
        assert states[0] == "partial" and states[1:] == ["partial"] * 3     # the later crawls read nothing
        assert entries(world)["plain.zarr"]["error"] is None                # what the first one read is kept
    finally:
        release.set()
    assert wait_for(lambda: all(f.done() for f in text_index._late_reads))
    assert crawl(world)["state"] == "done"                                   # once they answer, crawls read again


def test_reads_cut_off_by_the_crawl_deadline_count_against_the_spare_threads_too(world, monkeypatch):
    """A read still under way at the crawl's deadline is not late yet (store timeout > crawl timeout), but it
    holds its thread all the same: crawl after crawl must not start more of them."""
    world.config.update(text_index_store_timeout_s=3600, text_index_workers=2)
    monkeypatch.setattr(text_index, "CRAWL_SECONDS", 0.5)
    monkeypatch.setattr(text_index, "_late_reads", set())
    release = threading.Event()
    real = text_index.read_text

    held = []                                              # the threads held in THIS test's world by the reads below

    def read(path, n):
        if os.path.realpath(path).startswith(os.path.realpath(world.data)) and path.endswith(("liver.zarr", "heart.zarr")):
            held.append(threading.current_thread())
            release.wait(30)
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", read)
    # The threads this test holds, not every "text-index" thread alive: one that an earlier test's keeper or crawl starts after a
    # snapshot of the thread list is no reader of this world (and thread idents are reused, so a snapshot of them cannot tell).
    hanging = lambda: sum(1 for t in held if t.is_alive())
    try:
        for _ in range(4):
            assert crawl(world)["state"] == "partial"
            assert hanging() <= 2 and len(text_index._late_reads) <= 2
    finally:
        release.set()
    assert wait_for(lambda: all(f.done() for f in text_index._late_reads))


def test_a_crawl_past_its_time_is_partial_and_keeps_what_it_has(world, monkeypatch):
    crawl(world)
    monkeypatch.setattr(text_index, "CRAWL_SECONDS", 0.0001)
    shutil.rmtree(f"{world.data}/out.zarr")                    # a change the cut-off crawl cannot have processed
    os.utime(f"{world.data}/liver.zarr/uns/annzarro", None)
    status = crawl(world)
    assert status["state"] == "partial"
    assert "liver.zarr" in entries(world)


def test_more_stores_than_the_limit_are_capped_and_the_index_is_kept_and_served(world):
    world.config["text_index_max_stores"] = 2
    status = crawl(world)
    assert status["state"] == "done" and status["capped"] is True and len(entries(world)) == 2
    loaded = text_index.load(world.config)
    assert loaded.stores_capped is True and loaded.partial is False and loaded.capped is False
    assert text_index.describe(world.config)["stale"] is False        # a cap is not a reason to crawl again
    assert find(loaded, "zarr")[0], "the capped index answers"
    crawl(world)                                                    # again: still two, no growth past the cap
    assert len(entries(world)) == 2


def test_the_size_cap_is_a_flag_never_an_error(world):
    world.config["text_index_max_mb"] = 0.0001
    status = crawl(world)
    assert status["state"] == "done" and status["capped"] is True and status["errors"] == 1      # only the broken store
    loaded = text_index.load(world.config)
    assert loaded.capped is True and loaded.stores_capped is False and len(loaded) == 5
    assert all(text_index.readme_of(e) == "" for e in loaded.entries)
    assert find(loaded, "liver")[0] == ["liver.zarr"]               # attribution is still searched


def test_a_crawl_cut_by_its_time_is_kept_and_the_next_one_continues_from_it(world, monkeypatch):
    reads = []
    real = text_index.read_text
    state = {"slow": True}
    others = set(threading.enumerate())
    clock = StoreClock(monkeypatch)
    monkeypatch.setattr(text_index, "_late_reads", set())

    def read(path, n):
        reads.append(os.path.basename(path))
        if state["slow"]:
            clock.tick(40)                   # every read takes 40 s of the crawl's time, however busy the machine is
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", read)
    world.config.update(text_index_workers=1, text_index_store_timeout_s=1000)
    monkeypatch.setattr(text_index, "CRAWL_SECONDS", 100)   # the walk over the folders reads the real clock: it has 100 s of it
    first = crawl(world)
    assert first["state"] == "partial"
    done = len(entries(world))
    assert 0 < done < 5
    loaded = text_index.load(world.config)
    assert loaded.partial is True and text_index.describe(world.config)["stale"] is True      # a search continues it
    state["slow"] = False
    # the cut crawl's last read has ended: its threads are gone (one that has taken a read and not begun it is still there)
    assert wait_for(lambda: not [t for t in threading.enumerate() if t not in others and t.name.startswith("text-index")])
    reads.clear()
    second = crawl(world)
    assert second["state"] == "done" and second["reused"] == done and len(reads) == 5 - done
    assert len(entries(world)) == 5 and text_index.load(world.config).partial is False


def test_the_index_size_cap_drops_the_largest_readmes(tmp_path):
    data = make_world(tmp_path)
    annotate(data / "plain.zarr", {"title": "Big"}, "lorem " * 30000)
    app = create_app(config_for(tmp_path, text_index_readme_kb=64))
    app.config["text_index_max_mb"] = 0.01          # below the validated minimum, to make the cap bite on a small store
    status = crawl(app)
    assert status["capped"] is True
    found = entries(app)
    assert text_index.readme_of(found["plain.zarr"]) == "" and found["plain.zarr"]["readme_cut"] is True
    assert found["plain.zarr"]["about"]["title"] == "Big"
    assert text_index.load(app.config).capped is True


# --- the lock, the status, the file ----------------------------------------------------------------------

def test_a_second_crawler_does_not_start_while_the_first_holds_the_lock(world, monkeypatch):
    monkeypatch.setattr(text_index, "LOCK_RETRY_S", 0.1)
    release = text_index._try_lock(world.config)
    assert release is not None
    assert text_index._try_lock(world.config) is None
    assert text_index.start_crawl(world, force=True) is False
    release()
    again = text_index._try_lock(world.config)
    assert again is not None
    again()


def test_a_rebuild_waits_for_a_finishing_crawl_to_release_the_lock(world):
    release = text_index._try_lock(world.config)          # status says not running: the holder is finishing
    assert release is not None
    timer = threading.Timer(0.1, release)
    timer.start()
    try:
        assert text_index.start_crawl(world, force=True) is True
    finally:
        timer.join()
        wait_idle(world)
    assert text_index.describe(world.config)["state"] == "done"


def test_a_rebuild_gives_up_when_the_lock_stays_held_past_the_bound(world, monkeypatch):
    monkeypatch.setattr(text_index, "LOCK_RETRY_S", 0.15)
    release = text_index._try_lock(world.config)
    try:
        started = time.monotonic()
        assert text_index.start_crawl(world, force=True) is False
        assert time.monotonic() - started >= 0.15
    finally:
        release()


def _child_tries_lock(settings, queue):
    app = create_app(settings)
    queue.put(text_index._try_lock(app.config) is not None)


@pytest.mark.skipif(text_index.fcntl is None, reason="the cross-process lock needs flock")
def test_a_crawler_in_another_process_does_not_start_either(tmp_path):
    make_world(tmp_path)
    settings = config_for(tmp_path)
    app = create_app(settings)
    release = text_index._try_lock(app.config)
    try:
        context = multiprocessing.get_context("spawn")
        queue = context.Queue()
        child = context.Process(target=_child_tries_lock, args=(settings, queue))
        child.start()
        got = queue.get(timeout=60)
        child.join(10)
        assert got is False
    finally:
        release()


def test_start_crawl_runs_in_the_background_and_finishes(world):
    assert text_index.start_crawl(world) is True
    wait_idle(world)
    view = text_index.describe(world.config)
    assert view["state"] == "done" and view["stale"] is False and view["built_at"] and len(view["index"]) == 5
    assert text_index.start_crawl(world) is False        # fresh: nothing to do
    assert text_index._try_lock(world.config) is not None


def test_a_crawl_whose_crawler_died_is_failed_and_may_be_started_again(world, monkeypatch):
    text_index._write_status(world.config, {"state": "running", "started": time.time() - 100, "heartbeat": time.time() - 100,
                                            "done": 1, "total": 5})
    assert text_index.read_status(world.config)["state"] == "failed"
    assert text_index.start_crawl(world) is True
    wait_idle(world)
    assert text_index.describe(world.config)["state"] == "done"


def test_a_running_crawl_with_a_fresh_heartbeat_is_left_alone(world):
    text_index._write_status(world.config, {"state": "running", "started": time.time(), "heartbeat": time.time(),
                                            "done": 1, "total": 5})
    assert text_index.start_crawl(world, force=True) is False


def test_a_rebuild_starts_at_once_even_right_after_a_crawl_but_the_keeper_waits_for_it_to_be_due(world):
    assert text_index.start_crawl(world, force=True) is True
    wait_idle(world)
    assert text_index.start_crawl(world) is False                    # fresh: the keeper has nothing to do
    assert text_index.start_crawl(world, force=True) is True         # an administrator's rebuild is not rate limited
    wait_idle(world)


def test_the_index_file_is_gzipped_json_and_leaves_no_temporary_file(world):
    crawl(world)
    directory = text_index.index_dir(world.config)
    with gzip.open(directory / "index.json.gz", "rt", encoding="utf-8") as fh:
        lines = [json.loads(line) for line in fh]
    header, records = lines[0], lines[1:]
    assert header["version"] == text_index.INDEX_VERSION == 4 and header["complete"] is True and header["count"] == len(records) == 5
    assert any(r["readme"] for r in records) and all(r.get("real", r["path"]) == r["path"] for r in records)
    assert sorted(p.name for p in directory.iterdir() if p.name.endswith(".tmp")) == []
    from annzarro.utils import paths
    assert str(directory).startswith(str(paths.cache_dir()))


def test_a_loaded_entry_shares_its_path_and_folds_only_text_that_is_not_ascii(world):
    annotate(f"{world.data}/plain.zarr", {"title": "Caf\u00e9 \u00dfeta"}, "Ordinary ASCII text")
    crawl(world)
    loaded = text_index.load(world.config)
    by_name = {e["name"]: (e, extra) for e, extra in zip(loaded.entries, loaded.folded)}
    heart, extra = by_name["heart.zarr"]
    assert heart["real"] is heart["path"] and extra == text_index._NOTHING
    assert text_index.readme_of(by_name["liver.zarr"][0]) == "Liver atlas See the paper and hepatocytes."
    assert by_name["liver.zarr"][1] == {"authors": "jane doe; zoe muller"}
    plain, extra = by_name["plain.zarr"]
    assert list(extra) == ["title"] and extra["title"].startswith("cafe ")
    assert text_index.fold("Caf\u00e9") == "cafe"


def test_a_file_cut_short_is_no_index(world):
    crawl(world)
    path = text_index.index_dir(world.config) / "index.json.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        lines = fh.readlines()
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.writelines(lines[:-2])
    text_index._loaded.clear()
    assert text_index.load(world.config) is None


def test_a_worker_loads_the_new_file_when_its_stamp_moves(world):
    crawl(world)
    first = text_index.load(world.config)
    assert text_index.load(world.config) is first              # same stamp: no re-read
    shutil.rmtree(f"{world.data}/out.zarr")
    crawl(world)
    second = text_index.load(world.config)
    assert second is not first and len(second) == 4


def test_a_reader_never_sees_a_half_written_index(world):
    crawl(world)
    config = world.config
    body = entries(world)
    stop = threading.Event()
    problems = []

    def writer():
        while not stop.is_set():
            text_index.write_index(config, list(text_index.load(config).entries), time.time(), True)

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        for _ in range(200):
            loaded = text_index.load(config)
            if loaded is None or len(loaded) != len(body):
                problems.append(loaded)
    finally:
        stop.set()
        thread.join()
    assert problems == []


def test_a_corrupt_index_file_is_no_index_and_is_rebuilt(world):
    crawl(world)
    path = text_index.index_dir(world.config) / "index.json.gz"
    path.write_bytes(b"not gzip")
    text_index._loaded.clear()
    assert text_index.load(world.config) is None
    assert text_index.start_crawl(world, force=True) is True
    wait_idle(world)
    assert len(text_index.load(world.config)) == 5


def test_another_data_directory_never_meets_this_ones_index(tmp_path):
    make_world(tmp_path)
    first = create_app(config_for(tmp_path))
    crawl(first)
    other = tmp_path / "other"
    other.mkdir()
    second = create_app(config_for(tmp_path, data_dir=str(other)))
    assert text_index.index_dir(first.config) != text_index.index_dir(second.config)
    assert text_index.load(second.config) is None


def test_clear_cache_marks_the_index_stale_without_deleting_it(world):
    crawl(world)
    assert text_index.describe(world.config)["stale"] is False
    time.sleep(0.02)
    with world.app_context():
        from annzarro.server import cache_reset
        cache_reset.reset_all()
    view = text_index.describe(world.config)
    assert view["stale"] is True and len(view["index"]) == 5


def test_an_old_index_is_stale_and_the_keeper_refreshes_it(world, monkeypatch):
    crawl(world)
    real = time.time
    monkeypatch.setattr(text_index, "_now", lambda: real() + 2000)       # past text_index_ttl_s (1800)
    assert text_index.describe(world.config)["stale"] is True
    assert text_index.start_crawl(world) is True
    wait_idle(world)


# --- the matcher -----------------------------------------------------------------------------------------

@pytest.fixture
def loaded(world):
    crawl(world)
    return text_index.load(world.config)


def find(loaded, query, readable=lambda e: True, **kw):
    hits, more, partial = text_index.search(loaded, text_index.parse_query(query), readable, **kw)
    return [h["entry"]["name"] for h in hits], hits, partial


def test_every_term_must_match_in_some_field(loaded):
    assert find(loaded, "liver jane")[0] == ["liver.zarr"]
    assert find(loaded, "liver kidney")[0] == []
    assert find(loaded, "atlas")[0] == ["liver.zarr", "heart.zarr"] or set(find(loaded, "atlas")[0]) == {"liver.zarr", "heart.zarr"}


def test_a_quoted_phrase_keeps_its_words_together(loaded):
    assert find(loaded, '"adult liver"')[0] == ["liver.zarr"]
    assert find(loaded, '"liver adult"')[0] == []


def test_case_and_accents_do_not_matter(loaded):
    assert find(loaded, "ZOE muller")[0] == ["liver.zarr"]
    assert find(loaded, "Zoë MÜLLER")[0] == ["liver.zarr"]


def test_a_title_outweighs_a_readme_and_a_word_start_outweighs_the_middle(loaded):
    names, hits, _ = find(loaded, "heart")
    assert names[0] == "heart.zarr"                     # name, title, description and README
    names, hits, _ = find(loaded, "cardio")
    assert names == ["heart.zarr"] and hits[0]["matched"] == ["description", "readme"]
    start = text_index._score({"about": {"title": "heart rate"}}, {}, ["heart"])[0]
    middle = text_index._score({"about": {"title": "the apheartic"}}, {}, ["heart"])[0]
    assert start == 12 and middle == 8


def test_the_snippet_comes_from_the_best_text_field_with_highlight_offsets(loaded):
    _, hits, _ = find(loaded, "hepatocytes")
    snippet = hits[0]["snippet"]
    assert snippet["field"] == "readme" and snippet["text"] == "Liver atlas See the paper and hepatocytes."
    start, end = snippet["highlights"][0]
    assert snippet["text"][start:end] == "hepatocytes"


def test_offsets_count_utf16_units_so_javascript_can_slice_with_them():
    text = "\U0001f9ec genomes of Zoë Müller ß-cells"
    snippet = text_index._snippet(text, text_index.fold(text), ["muller"], "authors")
    (start, end), = snippet["highlights"]
    utf16 = snippet["text"].encode("utf-16-le")
    assert utf16[start * 2:end * 2].decode("utf-16-le") == "Müller"
    snippet = text_index._snippet(text, text_index.fold(text), ["cells"], "authors")
    (start, end), = snippet["highlights"]
    assert snippet["text"].encode("utf-16-le")[start * 2:end * 2].decode("utf-16-le") == "cells"


def test_a_long_text_is_cut_to_a_window_around_the_hit_with_ellipses():
    text = ("filler " * 300) + "needle" + (" more" * 300)
    snippet = text_index._snippet(text, text_index.fold(text), ["needle"], "readme")
    assert len(snippet["text"]) <= text_index.SNIPPET_CHARS + 2
    assert snippet["text"].startswith("…") and snippet["text"].endswith("…")
    (start, end), = snippet["highlights"]
    assert snippet["text"][start:end] == "needle"


def test_a_hit_where_folding_changes_the_length_is_still_found():
    text = ("Straße " * 400) + "needle here"
    snippet = text_index._snippet(text, text_index.fold(text), ["needle"], "readme")
    (start, end), = snippet["highlights"]
    assert snippet["text"][start:end] == "needle"


def test_the_query_has_caps_and_no_regex():
    with pytest.raises(text_index.SearchRefused) as caught:
        text_index.parse_query("x" * 201)
    assert caught.value.reason == "query_too_long"
    with pytest.raises(text_index.SearchRefused) as caught:
        text_index.parse_query("a b c d e f g h i")
    assert caught.value.reason == "too_many_terms"
    assert text_index.parse_query('  "Two  Words"  Café ') == ["two words", "cafe"]
    assert text_index.parse_query('""  ') == []


def test_a_search_past_its_time_is_partial(loaded):
    names, _, partial = find(loaded, "liver", seconds=-1)
    assert partial is True and names == []


def test_the_limit_and_the_readable_filter_apply_after_the_lookup(loaded):
    assert find(loaded, "zarr", limit=2)[0] == find(loaded, "zarr")[0][:2]
    names, _, _ = find(loaded, "atlas", readable=lambda e: e["name"] != "liver.zarr")
    assert "liver.zarr" not in names and "heart.zarr" in names


def test_the_folder_limits_the_search_to_the_stores_below_it(loaded, world):
    names, _, _ = find(loaded, "heart", folder=os.path.realpath(f"{world.data}/sub"))
    assert names == ["heart.zarr"]
    assert find(loaded, "heart", folder=os.path.realpath(f"{world.data}/nodir"))[0] == []


# --- the keeper: built and kept fresh without a search -------------------------------------------------

def wait_for(predicate, seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def keeper(world):
    started = []

    def start(app=world, **timings):
        thread = text_index.start_keeper(app, first=timings.get("first", 0), every=timings.get("every", 0.1), force=True)
        started.append(thread)
        return thread
    yield start
    for thread in started:
        if thread is not None:
            thread.stop()
            thread.join(10)
    wait_idle(world)


def test_the_keeper_builds_the_index_after_the_start_without_a_search(world, keeper):
    assert text_index.load(world.config) is None
    keeper(first=0.2)
    assert wait_for(lambda: text_index.describe(world.config)["state"] == "done")
    assert len(text_index.load(world.config)) == 5 and not text_index.describe(world.config)["stale"]


def test_the_keeper_continues_a_partial_crawl_until_it_is_done(world, keeper, monkeypatch):
    real = text_index.read_text
    slow = {"on": True}

    def read(path, n):
        if slow["on"]:
            time.sleep(0.4)
        return real(path, n)
    monkeypatch.setattr(text_index, "read_text", read)
    world.config.update(text_index_workers=1)
    monkeypatch.setattr(text_index, "CRAWL_SECONDS", 1.0)
    assert crawl(world)["state"] == "partial"
    left = 5 - len(entries(world))
    slow["on"] = False
    keeper()
    assert wait_for(lambda: text_index.describe(world.config)["state"] == "done")
    status = text_index.read_status(world.config)
    assert status["read"] == left and status["reused"] == 5 - left       # it went on from where the first one stopped
    assert text_index.load(world.config).partial is False


def test_the_keeper_refreshes_an_index_older_than_the_ttl(world, keeper, monkeypatch):
    crawl(world)
    built = text_index.load(world.config).built_at
    assert text_index.keep_once(world) is False                           # fresh: nothing to do
    real = text_index._now
    monkeypatch.setattr(text_index, "_now", lambda: real() + 2000)       # past text_index_ttl_s (1800)
    assert text_index.keep_once(world) is True
    wait_idle(world)
    assert text_index.load(world.config).built_at > built


def test_the_keeper_does_nothing_while_the_search_is_off_for_the_server(world):
    from annzarro.server.admin import overlay
    overlay.update(world.config, lambda o: o.setdefault("policy", {}).update({text_index.KEY: False}))
    assert text_index.keep_once(world) is False
    assert text_index.load(world.config) is None and text_index.read_status(world.config)["state"] == "idle"


def test_the_keeper_is_off_by_configuration_and_in_tests_unless_asked(tmp_path):
    make_world(tmp_path)
    disabled = create_app(config_for(tmp_path, text_index_enabled=False))
    assert text_index.start_keeper(disabled, force=True) is None
    testing = create_app(config_for(tmp_path))
    assert text_index.start_keeper(testing) is None                       # TESTING: only a keeper test starts one


def test_a_server_starts_one_keeper_per_index_and_it_waits_for_the_start(tmp_path):
    make_world(tmp_path)
    config = {k: v for k, v in config_for(tmp_path).items() if k != "TESTING"}
    app = create_app(config)
    thread = text_index._keepers.get(str(text_index.index_dir(app.config)))
    assert thread is not None and thread.is_alive()                       # create_app started it
    assert text_index.start_keeper(app) is thread                         # one per index in a process
    time.sleep(0.3)
    assert text_index.read_status(app.config)["state"] == "idle"          # its first round waits (conftest: a day)
    thread.stop()
    thread.join(10)


# --- the cost of a crawl, counted in filesystem calls --------------------------------------------------

class FsCalls:
    """Counts the filesystem calls made on paths below given directories: stat, listing and opening a file."""

    def __init__(self, monkeypatch, roots):
        import builtins
        import io
        self.roots = {os.path.realpath(r): {"stat": 0, "list": 0, "open": 0} for r in roots}
        self.busy = threading.local()             # realpath itself stats: do not count (or recurse into) that
        counts = self

        def counted(kind, real):
            def wrapper(path, *args, **kwargs):
                counts.add(kind, path)
                return real(path, *args, **kwargs)
            return wrapper
        for owner, name, kind in ((os, "stat", "stat"), (os, "lstat", "stat"), (os, "scandir", "list"), (os, "listdir", "list"),
                                  (os, "open", "open"), (builtins, "open", "open"), (io, "open", "open")):
            monkeypatch.setattr(owner, name, counted(kind, getattr(owner, name)))

    def add(self, kind, path):
        if isinstance(path, int) or getattr(self.busy, "on", False):     # a file descriptor was counted when it was opened
            return
        self.busy.on = True
        try:
            path = os.path.realpath(os.fspath(path))
        except (TypeError, ValueError):
            return
        finally:
            self.busy.on = False
        for root, tally in self.roots.items():
            if path == root or path.startswith(root + os.sep):
                tally[kind] += 1

    def of(self, root):
        tally = self.roots[os.path.realpath(root)]
        return {**tally, "total": sum(tally.values())}


def test_a_store_with_nothing_to_index_costs_only_its_signature_and_so_does_a_recheck(world, monkeypatch):
    """The crawl's cost per store in filesystem calls: no text means no reads at all, an unchanged store is
    re-checked by its signature stats alone, and only a store with a README or an attribution is opened."""
    # the crawl's own cost: the checks of core/store_confine (a lstat for each component of each file read) are taken off for
    # this count; tests/server/test_own_files.py holds what they do and bounds their cost
    from annzarro.core import store_confine
    store_confine.configure(True, None, follow_h5ad_external_files=True)
    stores = {name: f"{world.data}/{name}" for name in ("plain.zarr", "liver.zarr")}
    calls = FsCalls(monkeypatch, stores.values())
    crawl(world)
    first = {name: calls.of(path) for name, path in stores.items()}
    for tally in calls.roots.values():
        tally.update(stat=0, list=0, open=0)
    status = crawl(world)                                           # nothing changed
    second = {name: calls.of(path) for name, path in stores.items()}
    assert status["read"] == 0 and status["reused"] == 5
    print(f"filesystem calls per store, first crawl: {first}; re-check of unchanged stores: {second}")
    # a store with no README and no attribution: its text is not read, but since 0.8.0 (SCH-5) its field names
    # are: that costs exactly 8 stats and 4 opens of metadata files, and lists nothing (measured); the re-check
    # below still costs the signature's 23 stats and opens nothing (22 before the listing signature took .zmetadata in: one stat more)
    # (zarr 2 reads the names through its own hierarchy, which lists and opens more: measured 127 stats, 7 listings
    # and 23 opens, so each major has its own pin. 127 is 124 + 3: zarr_reader.zarr_format_problem stats the store three times
    # (is_dir, and exists for zarr.json and .zgroup) on every Python, but Python 3.10's pathlib bound os.stat at import and so
    # hid them from this counter; 3.11's pathlib calls os.stat through the module, which the counter sees)
    from annzarro.tests.zarr_compat import ZARR_V3
    # (zarr 3.0 to 3.3 stat one file less than 3.4: measured 7 stats on 3.1.6, with the same 4 opens, so the pin has a cell
    # for them; the release zarr runs it in CI, "pytest (Python 3.11, release zarr)")
    import zarr
    old_v3 = ZARR_V3 and tuple(int(p) for p in zarr.__version__.split(".")[:2]) < (3, 4)
    names_cost = ({"stat": 7, "list": 0, "open": 4} if old_v3 else {"stat": 8, "list": 0, "open": 4}) if ZARR_V3 \
        else {"stat": 127, "list": 7, "open": 23}
    assert first["plain.zarr"]["list"] == names_cost["list"] and first["plain.zarr"]["open"] == names_cost["open"]
    # re-checking an unchanged store costs the same signature stats whether it has text or not, and opens nothing
    assert second["plain.zarr"] == second["liver.zarr"]
    assert second["liver.zarr"]["list"] == 0 and second["liver.zarr"]["open"] == 0
    # reading a store with a README does cost more: it is opened
    assert first["liver.zarr"]["total"] > first["plain.zarr"]["total"] and first["liver.zarr"]["open"] > 0
    # the re-check costs what it cost before names (23 signature stats, the same on every platform), the first crawl that plus the names read
    SIGNATURE_STATS = 23
    assert second["plain.zarr"]["total"] == SIGNATURE_STATS
    assert first["plain.zarr"]["total"] == SIGNATURE_STATS + sum(names_cost.values())
    assert first["plain.zarr"]["stat"] == SIGNATURE_STATS + names_cost["stat"]
