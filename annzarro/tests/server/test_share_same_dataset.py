"""A share link is to the dataset as it was when the link was made: another one in its place waits for the owner, and none leads out of it."""
import os
import shutil
import threading
import time
from urllib.parse import urlencode

import numpy as np
import pytest
import zarr

from annzarro.core import freshness, h5ad_gate, h5ad_reader
from annzarro.server import csrf, share_links, share_stamp
from annzarro.tests import zarr_compat
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_guest import site     # noqa: F401
from annzarro.tests.server.test_share_routes import API, made, share_links_of

OBS = "/api/v1/data/obs"


@pytest.fixture
def shared(site, monkeypatch):     # noqa: F811
    """A change is judged at the next request: that one is waited for until it stands still is asked in ``test_share_in_place.py``."""
    monkeypatch.setattr(share_stamp, "SETTLE_S", 0)
    app, data = site
    own, alice, jane = os.path.join(data, "a.zarr"), Browser(app, "alice"), Browser(app)
    link = made(alice, own)
    assert jane.post(f"{API}/open", {"token": link["token"]}).status_code == 200
    return app, own, alice, jane, link["id"]


def replace(own):
    """Another dataset of the same shape under the same name: one cell is another."""
    shutil.copytree(own, own + ".new")
    files = {"use_consolidated": False} if zarr_compat.ZARR_V3 else {}
    zarr.open_group(own + ".new", mode="a", **files)["obs"]["_index"][:1] = "another_cell"
    shutil.rmtree(own)
    os.rename(own + ".new", own)


def ask(jane, own):
    reply = jane.get(OBS, query_string={"dataset_path": own})
    return reply.status_code, (reply.get_json() or {}).get("reason")


def state(app, lid):
    return share_links_of(app)[lid]["state"]


def test_the_same_dataset_goes_on_and_so_does_a_copy_of_it_in_its_place(shared):
    app, own, _, jane, lid = shared
    assert ask(jane, own) == (200, None)
    shutil.copytree(own, own + ".new")
    shutil.rmtree(own)
    os.rename(own + ".new", own)
    assert ask(jane, own) == (200, None) and state(app, lid) == "open"


def test_another_dataset_in_its_place_waits_until_the_owner_says_go_on(shared):
    app, own, alice, jane, lid = shared
    replace(own)
    assert ask(jane, own) == (401, "share_waits") and state(app, lid) == share_links.WAITS
    assert alice.get(f"{API}/links").get_json()["links"][0]["state"] == share_links.WAITS
    assert Browser(app, "bob").post(f"{API}/links/{lid}/go-on", {}).status_code == 404
    assert alice.post(f"{API}/links/{lid}/go-on", {}).status_code == 200
    assert ask(jane, own) == (200, None)


def test_a_dataset_that_cannot_be_judged_waits_and_one_still_being_read_is_asked_again(shared, monkeypatch):
    app, own, _, jane, lid = shared
    os.utime(os.path.join(own, ".zmetadata"))
    monkeypatch.setattr(share_stamp, "full", lambda path: None)
    assert ask(jane, own) == (503, "busy") and state(app, lid) == "open"
    monkeypatch.setattr(share_stamp, "full", lambda path: {})
    assert ask(jane, own) == (401, "share_waits") and state(app, lid) == share_links.WAITS


def test_a_panel_set_saved_into_the_dataset_is_no_other_dataset(shared):
    from annzarro.core import dataset_panel_sets
    app, own, _, jane, lid = shared
    dataset_panel_sets.save_set(own, "mine", {"view": {"v": 1, "layout": []}, "name": "mine"}, state_dir=app.config.get("state_dir"))
    assert ask(jane, own) == (200, None) and state(app, lid) == "open"


@pytest.mark.parametrize("inside", ["obs/cell_type", "uns/run"])
def test_a_dataset_with_a_link_out_of_it_is_not_shared(site, inside):     # noqa: F811
    app, data = site
    own, other = os.path.join(data, "a.zarr"), os.path.join(data, "b.zarr")
    shutil.rmtree(os.path.join(own, inside))
    os.symlink(os.path.join(other, inside), os.path.join(own, inside))
    reply = Browser(app, "alice").post(f"{API}/links", {}, query_string={"dataset_path": own})
    assert (reply.status_code, reply.get_json()["reason"]) == (409, "leads_out") and share_links_of(app) == {}


def test_a_link_that_stays_inside_the_dataset_does_no_harm(site):     # noqa: F811
    app, data = site
    own = os.path.join(data, "a.zarr")
    os.symlink("cell_type", os.path.join(own, "obs", "again"))
    made(Browser(app, "alice"), own)


@pytest.mark.parametrize("reader", ["guest", "owner"])
def test_a_link_out_that_came_later_makes_the_share_link_wait_whoever_reads(shared, reader):
    app, own, alice, jane, lid = shared
    other = os.path.join(os.path.dirname(own), "b.zarr")
    shutil.rmtree(os.path.join(own, "obs", "leiden"))
    os.symlink(os.path.join(other, "obs", "leiden"), os.path.join(own, "obs", "leiden"))
    who = {"guest": jane, "owner": alice}[reader]
    first = who.get(OBS, query_string={"dataset_path": own})
    assert first.status_code == (401 if reader == "guest" else 200)
    assert state(app, lid) == share_links.WAITS and ask(jane, own) == (401, "share_waits")
    assert alice.post(f"{API}/links/{lid}/go-on", {}).get_json()["reason"] == "leads_out"         # still so


@pytest.mark.parametrize("reader", ["guest", "owner"])
def test_a_link_out_where_the_share_links_cannot_be_written_stops_the_guest_and_nobody_else(shared, monkeypatch, reader):
    app, own, alice, jane, lid = shared
    other = os.path.join(os.path.dirname(own), "b.zarr")
    shutil.rmtree(os.path.join(own, "obs", "leiden"))
    os.symlink(os.path.join(other, "obs", "leiden"), os.path.join(own, "obs", "leiden"))

    def full(*_, **__):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(share_links, "_update", full)
    reply = {"guest": jane, "owner": alice}[reader].get(OBS, query_string={"dataset_path": own, "columns": "leiden"})
    assert reply.status_code == (401 if reader == "guest" else 200) and state(app, lid) == "open"
    assert ("error" in reply.get_json()) == (reader == "guest")


def test_what_the_owner_read_from_outside_is_not_kept_for_the_guest_while_the_hold_cannot_be_written(shared, monkeypatch):
    app, own, alice, jane, lid = shared
    other = os.path.join(os.path.dirname(own), "b.zarr")
    shutil.rmtree(os.path.join(own, "obs", "leiden"))
    os.symlink(os.path.join(other, "obs", "leiden"), os.path.join(own, "obs", "leiden"))
    write, asked = share_links._update, {"dataset_path": own, "columns": "leiden"}

    def full(*_, **__):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(share_links, "_update", full)
    assert alice.get(OBS, query_string=asked).status_code == 200
    for _ in range(2):
        assert (jane.get(OBS, query_string=asked).status_code, ask(jane, own), state(app, lid)) == (401, (401, "share_waits"), "open")
    monkeypatch.setattr(share_links, "_update", write)               # there is room again: the hold is written at the next request
    assert ask(jane, own) == (401, "share_waits") and state(app, lid) == share_links.WAITS
    os.unlink(os.path.join(own, "obs", "leiden"))
    shutil.copytree(os.path.join(other, "obs", "leiden"), os.path.join(own, "obs", "leiden"))
    assert alice.post(f"{API}/links/{lid}/go-on", {}).status_code == 200 and ask(jane, own)[0] == 200


def test_an_end_while_the_answer_is_made_takes_the_answer_back(shared, monkeypatch):
    app, own, _, jane, lid = shared
    from annzarro.server.routes import data_routes
    real = data_routes.get_reader

    def ends(path, *a, **k):
        share_links.end(app.config, lid)
        return real(path, *a, **k)
    monkeypatch.setattr(data_routes, "get_reader", ends)
    assert jane.get("/api/v1/data/fingerprint", query_string={"dataset_path": own}).get_json()["reason"] == "share_ended"


def h5(path, out=None):
    import h5py
    with h5py.File(path, "w") as f:
        f["x"] = [1, 2]
        f["again"] = h5py.SoftLink("/x")
        if out == "link":
            f["far"] = h5py.ExternalLink("other.h5ad", "/x")
        elif out == "storage":
            f.create_dataset("far", (2,), "i8", external=[(str(path) + ".raw", 0, 16)])
        elif out == "virtual":
            layout = h5py.VirtualLayout((2,), "i8")
            layout[:] = h5py.VirtualSource("other.h5ad", "x", (2,))
            f.create_virtual_dataset("far", layout)
    return str(path)


@pytest.mark.parametrize("out", [None, "link", "storage", "virtual"])
def test_an_h5ad_file_that_names_another_file_leads_out(tmp_path, out):
    assert share_stamp.leads_out(h5(tmp_path / "a.h5ad", out)) is (out is not None)


@pytest.mark.parametrize("out", [None, "link", "storage", "virtual"])
def test_it_is_told_the_same_while_the_file_is_being_read(tmp_path, out):
    path = h5(tmp_path / "a.h5ad", out)
    with h5ad_reader._open(path):
        assert share_stamp.leads_out(path) is (out is not None)


def test_a_file_that_is_being_written_is_judged_after_the_write(tmp_path):
    path, begun = h5(tmp_path / "a.h5ad"), threading.Event()
    with open(path, "rb") as handle:
        whole = handle.read()

    def write():
        with h5ad_gate.exclusive(path), open(path, "r+b") as handle:
            handle.truncate(64)             # HDF5 knows it by its first bytes and cannot open it
            begun.set()
            time.sleep(0.3)
            handle.seek(0)
            handle.write(whole)
    writer = threading.Thread(target=write)
    writer.start()
    assert begun.wait(10)
    said = share_stamp.leads_out(path)
    writer.join()
    assert said is False


def test_a_dataset_too_large_to_be_looked_through_counts_as_leading_out(tmp_path, monkeypatch):
    make_rich_store(tmp_path / "a.zarr", zarr2=True)
    assert share_stamp.leads_out(str(tmp_path / "a.zarr")) is False
    monkeypatch.setattr(share_stamp, "LOOK_S", 0)
    with pytest.raises(share_stamp.TooLarge):
        share_stamp.leads_out(str(tmp_path / "a.zarr"))


def test_a_dataset_whose_names_take_long_is_asked_again_and_read_anew_once(shared, monkeypatch):
    from annzarro.core import freshness
    app, own, _, jane, lid = shared
    replace(own)
    bumps, real = [], share_stamp.full
    bump = freshness.bump
    monkeypatch.setattr(freshness, "bump", lambda path: (bumps.append(path), bump(path)))
    monkeypatch.setattr(share_stamp, "full", lambda path: None)
    assert [ask(jane, own) for _ in range(3)] == [(503, "busy")] * 3 and len(bumps) == 1
    monkeypatch.setattr(share_stamp, "full", real)
    assert ask(jane, own) == (401, "share_waits")


def test_the_last_use_is_noted_once_a_minute(shared, monkeypatch):
    app, own, alice, jane, lid = shared
    now = share_links.clock()
    last = lambda: next(iter(share_links_of(app)[lid]["browsers"].values()))["last"]     # noqa: E731
    monkeypatch.setattr(share_links, "clock", lambda: now + 30)
    ask(jane, own)
    before = last()
    monkeypatch.setattr(share_links, "clock", lambda: now + 3600)
    ask(jane, own)
    assert before < now + 30 and last() == now + 3600


def _column_away(own, tmp_path, *parts):
    """The folder ``parts`` of the dataset as a link to a copy of it outside, with every cell in the first group."""
    inside, away = os.path.join(own, *parts), str(tmp_path / "away")
    shutil.copytree(inside, away)
    shutil.rmtree(inside)
    codes = zarr.open_array(away if parts[-1] == "codes" else os.path.join(away, "codes"), mode="r+")
    codes[:] = np.zeros(codes.shape, codes.dtype)
    os.symlink(away, inside)
    return inside, away


def _back(inside, away):
    os.unlink(inside)
    shutil.copytree(away, inside)
    codes = zarr.open_array(inside, mode="r+")
    codes[:] = np.ones(codes.shape, codes.dtype)


def test_a_calculation_that_read_outside_sends_the_guest_nothing_of_it(shared, tmp_path):
    app, own, _alice, jane, lid = shared
    name = share_links.cookie_name(app.config)
    with app.test_request_context(headers={"Cookie": f"{name}={jane.client.get_cookie(name).value}"}):
        token = share_links.csrf_token()
    _column_away(own, tmp_path, "obs", "leiden")
    reply = jane.post("/api/v1/data/cell_groups?" + urlencode({"dataset_path": own}),
                      {"shape": "grouping", "partitionings": [{"source": {"type": "obs", "key": "leiden"}}]},
                      headers={csrf.CSRF_HEADER: token})
    # whether the column is there: zarr 3 answers from the listing, so the link is met while reading and the answer had begun; zarr 2 asks
    # the files and meets it before the answer begins
    assert reply.status_code == (200 if zarr_compat.ZARR_V3 else 401)
    assert b'"result"' not in reply.get_data()
    assert state(app, lid) == share_links.WAITS


@pytest.mark.parametrize("then", ["resumed", "another link"])
def test_a_link_opens_to_nothing_that_was_read_before_it(shared, tmp_path, then):
    app, own, alice, jane, lid = shared
    asked = {"dataset_path": own, "columns": "cell_type"}
    read = lambda who: who.get(OBS, query_string=asked).get_json()["data"]["cell_type"]     # noqa: E731
    read(alice)
    if then == "another link":
        with app.app_context():
            share_links.end(app.config, lid)
    places = _column_away(own, tmp_path, "obs", "cell_type", "codes")
    with app.app_context():
        freshness.bump(own)
    outside = read(alice)
    assert len(set(outside)) == 1
    _back(*places)                                          # the times of obs and of the dataset are as before
    if then == "resumed":
        assert alice.post(f"{API}/links/{lid}/go-on", {}).status_code == 200
    else:
        jane = Browser(app)
        assert jane.post(f"{API}/open", {"token": made(alice, own)["token"]}).status_code == 200
    got = read(jane)
    assert len(set(got)) == 1 and got[0] != outside[0]


def test_a_note_in_this_process_ends_with_what_was_kept(shared, monkeypatch):
    app, own, alice, jane, lid = shared
    with app.app_context():
        share_links._led_out[os.path.realpath(own)] = freshness.generation(own)         # this worker could not write the hold, another did
        share_links.hold(app.config, lid, "leads_out")
    assert alice.post(f"{API}/links/{lid}/go-on", {}).status_code == 200
    assert ask(jane, own)[0] == 200 and state(app, lid) == "open"
