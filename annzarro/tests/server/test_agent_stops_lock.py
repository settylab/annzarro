"""A granted dataset lies on a mount that hangs, and its owner changes what an agent may have of it: everybody's stops are still kept."""
import os
import threading
import time

import pytest

from annzarro.server.agent import limits
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.rich_store import make_rich_store

PAGE = "a" * 16
STATE = f"state?page={PAGE}&load={PAGE}"
#: an answer in this time waited for no disk: the mount here does not answer for LONG
SOON_S, LONG_S = 3.0, 8.0


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


@pytest.fixture
def mount(monkeypatch):
    """``mount.die()``: from then on each question about a path under ``slow.zarr`` waits, until the test is over."""
    class Mount:
        dead = False
        back = threading.Event()

        def die(self):
            self.dead = True
    it = Mount()
    stat, lstat = os.stat, os.lstat

    def held(path):
        if it.dead and not isinstance(path, int) and "slow.zarr" in os.fsdecode(path):
            it.back.wait(LONG_S)
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: (held(p), stat(p, *a, **k))[1])
    monkeypatch.setattr(os, "lstat", lambda p, *a, **k: (held(p), lstat(p, *a, **k))[1])
    yield it
    it.back.set()


def _timed(call):
    began = time.monotonic()
    reply = call()
    return reply.status_code, round(time.monotonic() - began, 2)


@pytest.mark.parametrize("press", ["nothing", "Take away", "Add"])
def test_a_change_on_a_dead_mount_holds_no_other_stop(tmp_path, mount, press):
    app = make_world(tmp_path, auth=True)
    make_rich_store(tmp_path / "data" / "slow.zarr", zarr2=True)
    alice, bob = Page(app, "alice"), Page(app, "bob")
    _, gid = alice.pair()
    assert alice.post(f"grants/{gid}/allow", {"datasets": ["a.zarr", "slow.zarr"], "see_view": True}).status_code == 200
    _, bobs = bob.pair()
    assert bob.post(f"grants/{bobs}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200
    [row] = alice.get(STATE).get_json()["grants"]
    body = {"Take away": lambda: {"mark": next(its for name, its in row["marks"].items() if "slow" in name), "remove": True, "version": row["version"]},
            "Add": lambda: {"dataset": "b.zarr", "add": True, "version": row["version"]}, "nothing": lambda: None}[press]()
    mount.die()
    said = []
    if body:
        thread = threading.Thread(target=lambda: said.append(_timed(lambda: alice.post(f"grants/{gid}/scope", body))), daemon=True)
        thread.start()
        time.sleep(0.7)
    # bob, who has nothing on that mount
    found = {name: _timed(lambda: bob.post(f"grants/{bobs}/{name}", {})) for name in ("pause", "revoke")}
    mount.back.set()
    if body:
        thread.join(30)
    assert all(status == 200 and took < SOON_S for status, took in found.values()), found
