"""The listing and a store zarr cannot open though it is valid: consolidated metadata with non-contiguous children (issue 217).

The real incident form (issue 220): a zarr v2 store whose ``.zmetadata`` lists the children of one parent in two runs, with a
child of the first run holding children of its own. zarr 3.1.6 to 3.3 build the nested metadata with ``itertools.groupby`` after
a depth-only sort, lose the first run, and fail on the grandchildren (``KeyError``, then ``GroupNotFoundError`` from
``zarr.open_group``). zarr 3.4 opens the same store, so this test needs an installed zarr that does not: it is skipped where the
store opens (a newer zarr), and checks the fixture itself everywhere.

The listing (``/api/v1/datasets``) lists such a store with its counts since the fallback of issue 220 (before it, the store was left
out and logged once however often it was listed; LISTED_WHILE_UNOPENABLE says which), and lists it again after it is fixed: a ``.zmetadata`` written anew with every parent's children together, or a symlink retargeted at a good store. The one
decision that may change, whether the store is listed while it cannot be opened with its consolidated metadata (the fallback of
issue 220 lists it), sits in LISTED_WHILE_UNOPENABLE.

The store is built in tmp from the committed small fixture; no binary is committed.
"""
import json
import logging
import os
import shutil

import pytest
import zarr

from annzarro.server.core import create_app
from annzarro.server.routes import data_routes

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")

# Whether the listing shows the store while the installed zarr cannot open its consolidated metadata. True since the fallback
# that opens it without them (issue 220, annzarro/core/zarr_open.py); False was the state of issue 216, where the failed open
# left the store out and logged it once.
LISTED_WHILE_UNOPENABLE = True

_META_NAMES = (".zgroup", ".zarray", ".zattrs")


def _node(key):
    head, _, tail = key.rpartition("/")
    return head if tail in _META_NAMES else key


def _write_zmetadata(store, keys, source):
    """``.zmetadata`` of `store` with `source`'s entries in the order `keys`, written to a new file and moved in place."""
    tmp = os.path.join(store, ".zmetadata.new")
    with open(tmp, "w") as f:
        json.dump({"metadata": {k: source[k] for k in keys}, "zarr_consolidated_format": 1}, f)
    os.replace(tmp, os.path.join(store, ".zmetadata"))


def _entries(store):
    with open(os.path.join(store, ".zmetadata")) as f:
        return json.load(f)["metadata"]


def _make_noncontiguous(store):
    """obs holds cell_type (a group with children), then var's first child, then the rest of obs: obs in two runs."""
    meta = _entries(store)
    depth2 = [k for k in meta if _node(k).count("/") == 1 and not k.startswith(("obs/.", "var/."))]
    first = [k for k in depth2 if _node(k) in ("obs/_index", "obs/cell_type")] + [k for k in depth2 if _node(k) == "var/_index"]
    rest = [k for k in meta if k not in depth2]
    shallow = [k for k in rest if _node(k).count("/") < 1 or k.startswith(("obs/.", "var/."))]
    deep = [k for k in rest if k not in shallow]
    order = shallow + first + [k for k in depth2 if k not in first] + deep
    _write_zmetadata(store, order, meta)


def _make_contiguous(store):
    """The same entries with every parent's children together (a stable sort by depth, then by parent)."""
    meta = _entries(store)
    order = sorted(meta, key=lambda k: (_node(k).count("/"), _node(k).rpartition("/")[0]))
    _write_zmetadata(store, order, meta)


def _opens(store):
    try:
        zarr.open_group(store, mode="r")
        return True
    except Exception:
        return False


class _Capture:
    """The log records of one logger (create_app resets the root handlers, so caplog misses them)."""

    def __init__(self, name):
        self.records, self.log = [], logging.getLogger(name)
        self.handler = logging.Handler(level=logging.DEBUG)
        self.handler.emit = self.records.append

    def __enter__(self):
        self.log.addHandler(self.handler)
        return self

    def __exit__(self, *exc):
        self.log.removeHandler(self.handler)

    def warnings_about(self, name):
        return [r for r in self.records if r.levelno >= logging.WARNING and name in r.getMessage()]


@pytest.fixture
def listed(tmp_path, monkeypatch):
    """(client, data_dir, store): a good store `good.zarr` and `bad.zarr`, the incident form."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    shutil.copytree(FIXTURE, data_dir / "good.zarr")
    shutil.copytree(FIXTURE, data_dir / "bad.zarr")
    _make_noncontiguous(str(data_dir / "bad.zarr"))
    monkeypatch.setattr(data_routes, "_LISTING_RETRY_DELAY_S", 0)
    data_routes._LISTING_PROBE_CACHE.clear()
    data_routes._LISTING_PROBE_FAILURES.clear()
    app = create_app({"TESTING": True, "DEBUG": False, "data_dir": str(data_dir)})
    yield app.test_client(), data_dir
    data_routes._LISTING_PROBE_CACHE.clear()
    data_routes._LISTING_PROBE_FAILURES.clear()


def _names(client):
    resp = client.get("/api/v1/datasets")
    assert resp.status_code == 200
    return sorted(d["name"] for d in resp.get_json())


def _needs_failing_zarr(store):
    if _opens(store):
        pytest.skip("this zarr opens a store with non-contiguous consolidated metadata (zarr >= 3.4, or zarr 2); "
                    "the incident needs 3.1 to 3.3")


def test_the_fixture_is_a_valid_store_that_only_the_consolidated_open_of_old_zarr_cannot_read(listed):
    """Valid by every other route: read without the consolidated metadata, and once rewritten contiguously."""
    _, data_dir = listed
    bad = str(data_dir / "bad.zarr")
    meta = _entries(bad)
    keys = list(meta)
    seen = [_node(k).rpartition("/")[0] for k in keys if _node(k).count("/") == 1]
    runs = [p for i, p in enumerate(seen) if i == 0 or seen[i - 1] != p]
    assert runs.count("obs") == 2, f"obs must be listed in two runs: {runs}"
    if int(zarr.__version__.split(".")[0]) >= 3:
        root = zarr.open_group(bad, mode="r", use_consolidated=False)
        assert root["obs"]["total_counts"].shape == (200,)
    _make_contiguous(bad)
    assert _opens(bad)


def test_a_store_zarr_cannot_open_with_its_consolidated_metadata_is_listed_as_the_constant_says(listed):
    client, data_dir = listed
    _needs_failing_zarr(str(data_dir / "bad.zarr"))
    with _Capture(data_routes.logger.name) as log:
        seen = [_names(client) for _ in range(3)]
    expected = ["bad.zarr", "good.zarr"] if LISTED_WHILE_UNOPENABLE else ["good.zarr"]
    assert seen == [expected] * 3
    if LISTED_WHILE_UNOPENABLE:
        assert not log.warnings_about("bad.zarr"), [r.getMessage() for r in log.records]
        cells = {d["name"]: d["cells"] for d in client.get("/api/v1/datasets").get_json()}
        assert cells["bad.zarr"] == cells["good.zarr"] == 200, cells
    else:
        assert len(log.warnings_about("bad.zarr")) == 1, [r.getMessage() for r in log.records]


def test_a_store_written_anew_contiguously_is_listed(listed):
    client, data_dir = listed
    bad = str(data_dir / "bad.zarr")
    _needs_failing_zarr(bad)
    assert "bad.zarr" not in _names(client) or LISTED_WHILE_UNOPENABLE
    _make_contiguous(bad)           # a new file moved over .zmetadata: the directory's mtime moves
    assert _names(client) == ["bad.zarr", "good.zarr"]


def test_a_link_retargeted_at_a_good_store_is_listed(listed):
    client, data_dir = listed
    _needs_failing_zarr(str(data_dir / "bad.zarr"))
    shutil.rmtree(data_dir / "bad.zarr")
    shutil.copytree(FIXTURE, data_dir / "targets_good.zarr")
    broken = data_dir.parent / "elsewhere"
    broken.mkdir()
    shutil.copytree(FIXTURE, broken / "t.zarr")
    _make_noncontiguous(str(broken / "t.zarr"))
    link = data_dir / "link.zarr"
    link.symlink_to(broken / "t.zarr")
    names = _names(client)
    assert ("link.zarr" in names) == LISTED_WHILE_UNOPENABLE, names
    swap = data_dir / "link.new"
    swap.symlink_to(data_dir / "targets_good.zarr")
    os.replace(str(swap), str(link))        # the link now points at a good store
    assert "link.zarr" in _names(client)


def _rewrite_in_place(store):
    """A fix written into the existing .zmetadata file: same inode, the directory's own mtime unchanged."""
    path = os.path.join(store, ".zmetadata")
    ino, dir_mtime = os.stat(path).st_ino, os.stat(store).st_mtime_ns
    meta = _entries(store)
    order = sorted(meta, key=lambda k: (_node(k).count("/"), _node(k).rpartition("/")[0]))
    with open(path, "r+") as f:
        f.seek(0)
        f.write(json.dumps({"metadata": {k: meta[k] for k in order}, "zarr_consolidated_format": 1}))
        f.truncate()
    # two writes within one tick of the file clock bear one time, and the length may be the same: give this one a later time
    os.utime(path, ns=(os.stat(path).st_atime_ns, os.stat(path).st_mtime_ns + 1_000_000_000))
    st = os.stat(path)
    assert st.st_ino == ino and os.stat(store).st_mtime_ns == dir_mtime, "the rewrite must leave the inode and the directory alone"


def test_an_in_place_rewrite_of_zmetadata_changes_the_listing_signature(tmp_path):
    """Whatever zarr is installed: the consolidated metadata is part of what makes a store the one that was probed."""
    store = str(tmp_path / "s.zarr")
    shutil.copytree(FIXTURE, store)
    _make_noncontiguous(store)
    before = data_routes._listing_signature(store)
    _rewrite_in_place(store)
    assert data_routes._listing_signature(store) != before


def test_a_listed_store_whose_consolidated_metadata_is_edited_in_place_is_read_again(listed):
    """A store that was listed keeps its cached counts until its signature moves: an in-place edit of .zmetadata (the file the
    consolidated open reads the arrays' shapes from) must move it, with no rename and no other file touched."""
    client, data_dir = listed
    good = str(data_dir / "good.zarr")
    path = os.path.join(good, ".zmetadata")
    before = {d["name"]: d["cells"] for d in client.get("/api/v1/datasets").get_json()}
    assert before["good.zarr"] == 200
    with open(path) as f:
        text = f.read()
    assert text.count('"shape": [200]') >= 1
    with open(path, "r+") as f:
        f.write(text.replace('"shape": [200]', '"shape": [150]'))      # the same length: only the mtime moves
        f.truncate()
    after = {d["name"]: d["cells"] for d in client.get("/api/v1/datasets").get_json()}
    if int(zarr.__version__.split(".")[0]) >= 3:
        assert after["good.zarr"] == 150, after
