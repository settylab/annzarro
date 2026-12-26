"""An .h5ad file that leads to the server's own files through HDF5's ways of naming a file is refused (M2-CONTRACT 3l).

Each test first proves that HDF5 really reaches the own bytes (precondition), then that verify_h5 refuses.
"""
import contextlib
import errno
import json
import os
import sys

import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.tests.server.test_own_files import MARKER, World, _h5ad, _own_h5, _own_of


@pytest.fixture(autouse=True)
def _reset():
    yield
    store_confine.configure(True, None, follow_h5ad_external_files=True)


def _secret_json(state):
    state.mkdir(parents=True, exist_ok=True)
    path = state / "note.json"
    path.write_text(json.dumps({"secret": MARKER}))
    return path


def _storage(fh, name, target, size):
    fh.create_dataset(name, shape=(size,), dtype="u1", external=[(os.fsencode(str(target)), 0, size)])


def _vds(fh, name, source_name, size, dset="s"):
    import h5py
    layout = h5py.VirtualLayout(shape=(size,), dtype="u1")
    layout[:] = h5py.VirtualSource(source_name, dset, shape=(size,))
    fh.create_virtual_dataset(name, layout)


@contextlib.contextmanager
def _unchecked():
    """The own-files checks off for a block: a precondition read of an own file by HDF5 itself, in this process."""
    saved = store_confine.state()
    store_confine.configure(True, None, follow_h5ad_external_files=True)
    try:
        yield
    finally:
        store_confine.restore(saved)


def _verify(top):
    import h5py
    with h5py.File(top, "r") as fh:
        store_confine.verify_h5(fh, str(top))


# -- A. a hop file reached through a symlink: HDF5 resolves its relative names beside the LINK, the walk beside the target ---------

@pytest.mark.parametrize("kind", ["link", "virtual", "two-hop-storage"])
def test_hop_through_a_symlinked_file_resolves_beside_the_link(tmp_path, monkeypatch, kind):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    (data / "sub").mkdir(parents=True)
    state.mkdir()
    own_h5 = state / "kept.h5"
    _own_h5(own_h5)
    note = _secret_json(state)
    real_c = data / "sub" / "real_c.h5"                        # what data/c.h5 links to
    with h5py.File(real_c, "w") as fh:
        if kind == "link":
            fh["d"] = h5py.ExternalLink("../state/kept.h5", "/s")       # from data/: tmp/state/kept.h5; from data/sub/: nothing
        elif kind == "virtual":
            _vds(fh, "d", "../state/kept.h5", len(MARKER) * 8)
        else:
            fh["d"] = h5py.ExternalLink("hop2.h5", "/d")                # data/hop2.h5 for HDF5, data/sub/hop2.h5 for the walk
    if kind == "two-hop-storage":
        size = note.stat().st_size
        with h5py.File(data / "hop2.h5", "w") as fh:
            _storage(fh, "d", note, size)
        with h5py.File(data / "sub" / "hop2.h5", "w") as fh:     # the decoy the walk looks at
            fh["d"] = np.zeros(size, dtype="u1")
    os.symlink("sub/real_c.h5", data / "c.h5")
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["l"] = h5py.ExternalLink(str(data / "c.h5"), "/d")
    monkeypatch.chdir(tmp_path / "data" / "sub")                          # cwd: neither place, so cwd does not rescue the walk
    with h5py.File(top, "r") as fh:
        got = bytes(fh["l"][()])
    assert MARKER.encode() in got, ("precondition: HDF5 reaches the own bytes", got[:60])
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)


# -- B. a virtual-dataset source whose name is not UTF-8: h5py raises, the tolerant walk passes the dataset over ---------------

def _named_in_non_utf8(folder):
    """A path in ``folder`` whose name is not UTF-8; the test is skipped where the disk takes no such name (APFS), and for no other reason."""
    path = folder / os.fsdecode(b"hop\xff.h5")
    try:
        path.touch()
    except OSError as exc:
        if exc.errno != errno.EILSEQ:
            raise
        pytest.skip("this disk takes no file name that is not UTF-8")
    path.unlink()
    return path


@pytest.mark.parametrize("follow", [True, False], ids=["links-followed", "links-confined"])
def test_a_virtual_source_named_in_non_utf8_hides_its_hop(tmp_path, follow):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    note = _secret_json(state)
    size = note.stat().st_size
    hop = _named_in_non_utf8(data)
    with h5py.File(hop, "w") as fh:
        _storage(fh, "s", note, size)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        _vds(fh, "v", str(hop), size)
    with h5py.File(top, "r") as fh:
        got = bytes(fh["v"][()])
    assert MARKER.encode() in got, ("precondition: HDF5 reaches the own bytes", got[:60])
    store_confine.configure(follow, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(Exception) as caught:                     # any refusal; a pass would read the own file
        _verify(top)
    assert not isinstance(caught.value, AssertionError)


def test_route_non_utf8_virtual_source(tmp_path, monkeypatch):
    import h5py
    world = World(tmp_path, monkeypatch, False, False)
    note = world.target("state")
    size = note.stat().st_size
    hop = _named_in_non_utf8(world.data)
    with h5py.File(hop, "w") as fh:
        _storage(fh, "s", note, size)
    path = world.data / "v.h5ad"
    _h5ad(path)
    with h5py.File(path, "a") as fh:
        _vds(fh.require_group("uns"), "z_evil", str(hop), size)
    with h5py.File(path, "r") as fh:
        with _unchecked():
            assert MARKER.encode() in bytes(fh["uns/z_evil"][()])
    response = world.client.get("/api/v1/data/info", query_string={"dataset_path": str(path)})
    assert response.status_code >= 400, (response.status_code, response.get_data(as_text=True)[:200])


# -- C. the link list is keyed by a stat taken BEFORE the open: a swap in between files a clean list under the evil identity ----

def test_a_swap_between_stat_and_open_poisons_the_cache_for_good(tmp_path, monkeypatch):
    import h5py
    monkeypatch.setattr(store_confine, "RACY_NS", 0)
    data, state, out = tmp_path / "data", tmp_path / "state", tmp_path / "outside"
    data.mkdir()
    note = _secret_json(state)
    size = note.stat().st_size
    (out / "evil").mkdir(parents=True)
    (out / "clean").mkdir()
    with h5py.File(out / "evil" / "x.h5", "w") as fh:
        _storage(fh, "d", note, size)
    with h5py.File(out / "clean" / "x.h5", "w") as fh:
        fh["d"] = np.zeros(size, dtype="u1")
    os.rename(out / "evil", out / "d")                           # out/d/x.h5 is the evil file
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["l"] = h5py.ExternalLink(str(out / "d" / "x.h5"), "/d")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)

    real_file = h5py.File
    swapped = []

    def racing(name, *a, **k):                                   # the writer of outside/ wins the race once
        if not swapped and os.path.realpath(os.fspath(name)) == os.path.realpath(out / "d" / "x.h5"):
            swapped.append(1)
            os.rename(out / "d", out / "evil")
            os.rename(out / "clean", out / "d")
            try:
                return real_file(name, *a, **k)
            finally:
                os.rename(out / "d", out / "clean")
                os.rename(out / "evil", out / "d")
        return real_file(name, *a, **k)

    monkeypatch.setattr(h5py, "File", racing)
    _verify(top)                                                 # the race: may pass, as the stated limit allows
    monkeypatch.setattr(h5py, "File", real_file)
    assert swapped
    with h5py.File(top, "r") as fh:
        with _unchecked():
            assert MARKER.encode() in bytes(fh["l"][()])         # no race any more: the evil file is in place
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)                                             # a later open, with nothing racing, must refuse


# -- D. a printf (%b) virtual source in a folder whose name holds "%%": the walk rewrites the folder's "%%" too, and looks elsewhere --

def test_percent_percent_in_the_folder_hides_a_printf_source(tmp_path):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    folder = data / "a%%x"
    folder.mkdir(parents=True)
    note = _secret_json(state)
    size = note.stat().st_size
    with h5py.File(folder / "hop0.h5", "w") as fh:
        fh.create_dataset("s", shape=(1, size), dtype="u1", external=[(os.fsencode(str(note)), 0, size)])
    dcpl = h5py.h5p.create(h5py.h5p.DATASET_CREATE)
    vspace = h5py.h5s.create_simple((1, size), (h5py.h5s.UNLIMITED, size))
    vspace.select_hyperslab((0, 0), (h5py.h5s.UNLIMITED, 1), stride=(1, 1), block=(1, size))
    sspace = h5py.h5s.create_simple((1, size), (h5py.h5s.UNLIMITED, size))
    sspace.select_hyperslab((0, 0), (1, 1), block=(1, size))
    dcpl.set_virtual(vspace, b"hop%b.h5", b"s", sspace)
    top = folder / "t.h5ad"
    with h5py.File(top, "w") as fh:
        h5py.h5d.create(fh.id, b"v", h5py.h5t.NATIVE_UINT8, vspace, dcpl=dcpl)
    with h5py.File(top, "r") as fh:
        got = bytes(fh["v"][0])
    assert MARKER.encode() in got, ("precondition: HDF5 reaches the own bytes", got[:60])
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)


def _printf_vds(fh, name, pattern, size):
    import h5py
    dcpl = h5py.h5p.create(h5py.h5p.DATASET_CREATE)
    vspace = h5py.h5s.create_simple((1, size), (h5py.h5s.UNLIMITED, size))
    vspace.select_hyperslab((0, 0), (h5py.h5s.UNLIMITED, 1), stride=(1, 1), block=(1, size))
    sspace = h5py.h5s.create_simple((1, size), (h5py.h5s.UNLIMITED, size))
    sspace.select_hyperslab((0, 0), (1, 1), block=(1, size))
    dcpl.set_virtual(vspace, pattern.encode(), b"s", sspace)
    h5py.h5d.create(fh.id, name.encode(), h5py.h5t.NATIVE_UINT8, vspace, dcpl=dcpl)


def test_a_linked_file_that_another_reader_has_open_is_still_walked(tmp_path):
    """HDF5 refuses to open a file twice with different locking settings; a reader that holds the linked file open (as it does
    through the link) must not hide its links from the walk."""
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    note = _secret_json(state)
    hop = data / "hop.h5"
    with h5py.File(hop, "w") as fh:
        _storage(fh, "d", note, note.stat().st_size)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["l"] = h5py.ExternalLink(str(hop), "/d")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with h5py.File(top, "r") as reader:
        with _unchecked():
            held = reader["l"]                                  # the linked file is open here, with the default locking
            assert MARKER.encode() in bytes(held[()])
        with pytest.raises(store_confine.StoreEscapeError):
            store_confine.verify_h5(reader, str(top))


# -- a link to a file that is gone, a list of many links ------------------------------------------------------------------------

def test_a_link_to_a_file_that_is_gone_or_broken_does_not_fail_the_open(tmp_path):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    os.symlink(tmp_path / "nowhere.h5", data / "broken.h5")
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["x"] = np.zeros(2)
        fh["l"] = h5py.ExternalLink(str(data / "broken.h5"), "/s")
        for i in range(2):
            _printf_vds(fh, f"v{i}", "gone%b.h5", 4)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    _verify(top)                                              # nothing it leads to is an own file: opens


def test_a_list_of_repeated_links_is_kept_once_and_a_huge_list_is_not_kept(tmp_path, monkeypatch):
    import h5py
    monkeypatch.setattr(store_confine, "RACY_NS", 0)
    monkeypatch.setattr(store_confine, "_H5_LIST_MAX", 20, raising=False)
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        for i in range(60):
            _vds(fh, f"v{i}", "same.h5", 4)                    # sixty mappings of one source
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    _verify(top)
    assert list(store_confine._H5_LISTS.values()) == [(("virtual", "same.h5"),)]
    many = data / "many.h5ad"
    with h5py.File(many, "w") as fh:
        for i in range(30):
            _vds(fh, f"v{i}", f"s{i}.h5", 4)
    _verify(many)
    assert all(len(v) <= 20 for v in store_confine._H5_LISTS.values()), "a list above the bound is read each time, not kept"


# -- how HDF5 resolves each name, and where the walk looks: the places HDF5 honours, one test for each --------------------------

def _read_in_a_fresh_process(path, member, cwd, env):
    """Whether HDF5 reads the marker through ``member`` of the file at ``path``, from ``cwd`` with ``env`` set before it starts
    (the prefix variables are read when HDF5 starts, so a read in this process would not see them)."""
    import subprocess
    code = ("import sys, h5py\nwith h5py.File(sys.argv[1], 'r') as fh:\n"
            "    try:\n        got = bytes(fh[sys.argv[2]][()])\n    except Exception:\n        got = b''\n"
            "print('READ' if sys.argv[3].encode() in got else 'no')\n")
    run = subprocess.run([sys.executable, "-c", code, str(path), member, MARKER], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                         env={**os.environ, **env}, timeout=120)
    return run.stdout.strip() == "READ"


def _named(fh, kind, name, own):
    import h5py
    size = os.path.getsize(own) if kind == "storage" else len(MARKER) * 8
    if kind == "link":
        fh["l"] = h5py.ExternalLink(name, "/s")
    elif kind == "storage":
        fh.create_dataset("d", shape=(size,), dtype="u1", external=[(name, 0, size)])
    else:
        _vds(fh, "d", name, size)


@pytest.mark.parametrize("place", ["absolute", "beside", "beside-the-link", "cwd", "env", "env-origin", "env-origin-same",
                                   "absolute-by-basename"])
@pytest.mark.parametrize("kind", ["link", "storage", "virtual"])
@pytest.mark.parametrize("depth", ["top", "hop"])
def test_every_place_hdf5_resolves_a_name_is_looked_at(tmp_path, monkeypatch, kind, place, depth):
    """For each kind of name and each place a name may be found, an own file put there (by a link) is reached by HDF5 or the
    place is not one HDF5 honours (the test then skips, and says so); where it is reached the walk refuses the file."""
    import h5py
    data, state, other = tmp_path / "data", tmp_path / "state", tmp_path / "other"
    for folder in (data, state, other, data / "sub", data / "real"):
        folder.mkdir(parents=True, exist_ok=True)
    own = state / ("kept.h5" if kind != "storage" else "note.json")
    if kind == "storage":
        own.write_text(json.dumps({"secret": MARKER}))
    else:
        _own_h5(own)
    holder_dir = data
    name = "x.h5"
    env = {}
    cwd = other
    if place == "absolute":
        name, planted = str(own), None
    elif place == "beside":
        planted = data / "x.h5"
    elif place == "beside-the-link":
        planted = data / "x.h5"                                  # beside the name the holder is opened by (a link), not its target
        holder_dir = data
    elif place == "cwd":
        planted = other / "x.h5"
    elif place == "env":
        planted = other / "pre" / "x.h5"
        env = {"kind": str(other / "pre")}
    elif place == "env-origin":
        planted = data / "sub" / "x.h5"
        env = {"kind": "${ORIGIN}/sub"}
    elif place == "env-origin-same":
        planted = data / "x.h5"
        env = {"kind": "${ORIGIN}"}
    else:
        name, planted = "/nowhere/at/all/x.h5", data / "x.h5"
    if planted is not None:
        planted.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(own, planted)
    prefix = {"link": "HDF5_EXT_PREFIX", "virtual": "HDF5_VDS_PREFIX", "storage": "HDF5_EXTFILE_PREFIX"}[kind]
    for var in ("HDF5_EXT_PREFIX", "HDF5_VDS_PREFIX", "HDF5_EXTFILE_PREFIX"):
        monkeypatch.delenv(var, raising=False)
    if env:
        monkeypatch.setenv(prefix, env["kind"])
    top = data / "t.h5ad"
    if depth == "top":
        with h5py.File(top, "w") as fh:
            _named(fh, kind, name, own)
        reach = top
    else:
        hop = data / "real" / "hop.h5"
        with h5py.File(hop, "w") as fh:
            _named(fh, kind, name, own)
        if place in ("beside", "beside-the-link", "absolute-by-basename") and planted is not None:
            planted.unlink()
            planted = (data / "x.h5") if place != "beside-the-link" else (data / "x.h5")
            os.symlink(own, planted)
        if place == "beside-the-link":
            os.symlink("real/hop.h5", data / "hop.h5")             # the hop is reached by a link: its names resolve beside the link
            hop_name = data / "hop.h5"
        else:
            hop_name = hop
            if place in ("beside", "absolute-by-basename"):
                planted.unlink()
                planted = hop.parent / "x.h5"
                os.symlink(own, planted)
        with h5py.File(top, "w") as fh:
            fh["l"] = h5py.ExternalLink(str(hop_name), "/d" if kind != "link" else "/l")
        reach = top
    monkeypatch.chdir(cwd)
    got = _read_in_a_fresh_process(reach, "l" if depth == "hop" or kind == "link" else "d", cwd,
                                   {prefix: env["kind"]} if env else {})
    if not got:
        pytest.skip(f"HDF5 does not look for a {kind} name in this place ({place}, {depth})")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)
