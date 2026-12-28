"""A step of an agents' store may run more than once: it is given up where it meets a question of a disk not asked yet, and begun anew
(outside.py). Here each step that gathers something for its caller meets such a question after it has gathered, and the next run decides
otherwise."""
import os

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import grants, levels, limits, outside, proposals, store
from annzarro.tests.server.test_agent_level_images import Site
from annzarro.tests.server.test_agent_proposals import World


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


class Again:
    """A question of the disk, put where a test says, that gives the run up once; ``between`` happens before the next run."""

    def __init__(self, tmp_path, monkeypatch):
        self.mark, self.asked, self.between = str(tmp_path / "asked-again"), 0, lambda: None
        exists = os.path.exists

        def answer(path):
            if path == self.mark:
                self.asked += 1
                self.between()
            return exists(path)
        monkeypatch.setattr(os.path, "exists", answer)

    def here(self):
        outside.exists(self.mark)

    def after(self, monkeypatch, module, name):
        real = getattr(module, name)

        def then(*args):
            out = real(*args)
            self.here()
            return out
        monkeypatch.setattr(module, name, then)


def _proposed(w):
    made, refused = w.propose()
    assert not refused, made
    return made["proposal"]


def _ended(w):
    pid = _proposed(w)
    assert w.page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"}).status_code == 200
    return pid


def _there(w, pid):
    return pid in w.rows() and (proposals.root_dir(w.app.config) / f"{pid}.json").exists()


def test_a_new_proposal_removes_only_what_its_last_run_dropped(tmp_path, monkeypatch):
    w = World(tmp_path)
    first, second = _ended(w), _ended(w)
    monkeypatch.setattr(proposals, "MAX_PER_USER", 2)        # no room: the first run drops the oldest
    again = Again(tmp_path, monkeypatch)
    again.after(monkeypatch, proposals, "_make_room")
    again.between = lambda: proposals.forget_user(w.app.config, w.user, lambda row: row["id"] == second)      # room enough now
    _proposed(w)
    assert again.asked == 1 and _there(w, first)


def test_a_result_removes_only_what_its_last_run_dropped(tmp_path, monkeypatch):
    w = World(tmp_path)
    ended, waiting = _ended(w), _proposed(w)
    body = w.body(waiting, phase="preview", panels=None, subset=None)
    monkeypatch.setattr(proposals, "USER_BYTES", 0)          # the first run finds no room and trims the ended one
    again = Again(tmp_path, monkeypatch)
    again.after(monkeypatch, proposals, "_trim")
    again.between = lambda: monkeypatch.setattr(proposals, "USER_BYTES", 10 ** 9)
    assert w.page.post(f"proposals/{waiting}/result", body).status_code == 200
    assert again.asked == 1 and _there(w, ended)


def test_a_level_chosen_is_recorded_once_and_with_the_grant_as_it_is(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch, False)
    site.a.poll()
    config, write_json = site.app.config, atomic_store.write_json
    again = Again(tmp_path, monkeypatch)

    def written(path, data, *args, **kwargs):
        if str(path) == str(store.path(config)) and data["grants"][site.gid]["name"] != "Renamed" and not again.asked:
            again.here()          # after the level is in its own store and the step has said what changed
        return write_json(path, data, *args, **kwargs)
    again.between = lambda: store.update(config, lambda data: data["grants"][site.gid].update(name="Renamed"))
    monkeypatch.setattr(atomic_store, "write_json", written)
    assert site.let("change").status_code == 200
    said = [r["text"] for r in site.a.get("activity").get_json()["records"] if "change" in r["text"].lower()]
    assert again.asked == 1 and len(said) == 1 and "Renamed" in said[0], said


def test_a_lock_records_every_level_it_ended(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch, False)
    site.a.poll()
    assert site.let("change").status_code == 200
    config, write_json = site.app.config, atomic_store.write_json
    again = Again(tmp_path, monkeypatch)

    def written(path, data, *args, **kwargs):
        if str(path) == str(store.path(config)) and not again.asked:
            again.here()          # the level is gone from its own store, and the step has said so, when the run is given up
        return write_json(path, data, *args, **kwargs)
    monkeypatch.setattr(atomic_store, "write_json", written)
    levels.lock(config, grants.OWNER)
    said = [r["text"] for r in site.a.get("activity").get_json()["records"] if "again" in r["text"]]
    assert again.asked == 1 and len(said) == 1, said
