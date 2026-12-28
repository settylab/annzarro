"""A granted dataset lies on a mount that hangs, and its owner changes what an agent may have of it: everybody's stops are still kept."""
import os
import threading
import time

import pytest

from annzarro.agent import wire
from annzarro.server import access, atomic_store
from annzarro.server.agent import datasets, limits, outside, renders, store, tools
from annzarro.tests.server.agent_helpers import Page, kept, make_world
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_every_dataset import decide
from annzarro.tests.server.test_agent_level_images import Site
from annzarro.tests.server.test_agent_may_draw import World
from annzarro.tests.server.test_agent_mcp import call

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


def test_a_right_changed_while_the_disk_was_asked_is_asked_anew(tmp_path):
    app = make_world(tmp_path, auth=True)
    looked, changed = [], []

    @outside.looks
    def look(config, text):
        looked.append(text)
        return len(looked)

    def step():
        with atomic_store.locked(store.path(app.config)):
            first = look(app.config, "x")
            if not changed:              # who may read what changes, as it could while another look hangs
                changed.append(atomic_store.write_json(access._watcher(app.config).path, {"principals": {}}))
            return first, look(app.config, "y")

    with app.app_context():
        first, _ = outside.asked_outside(step)
    assert looked == ["x", "y", "x"] and first == 3, "what was told before the change does not count"


def test_a_step_under_a_second_lock_lets_both_go_to_ask(tmp_path):
    app = make_world(tmp_path, auth=False)
    held_while_asked = []

    @outside.looks
    def look(config, text):
        held_while_asked.append(sorted(getattr(atomic_store._held, "paths", ())))
        return text

    def inner():
        with atomic_store.locked(renders._path(app.config)):
            return look(app.config, "x")

    def outer():
        with atomic_store.locked(store.path(app.config)):
            return outside.asked_outside(inner)

    with app.app_context():
        assert outside.asked_outside(outer) == "x"
    assert held_while_asked == [[]]



def test_a_pause_ends_the_drawing_of_a_dataset_that_hangs_while_it_hangs(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch, True)
    site.a.poll()
    site.drawing()
    config = site.app.config
    bob = Page(site.app, "bob")
    _, bobs = bob.pair()
    assert bob.post(f"grants/{bobs}/allow", {"datasets": ["b.zarr"], "see_view": False}).status_code == 200
    back, stat, lstat = threading.Event(), os.stat, os.lstat

    def held(path):
        if not isinstance(path, int) and "a.zarr" in os.fsdecode(path):
            back.wait(LONG_S)
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: (held(p), stat(p, *a, **k))[1])
    monkeypatch.setattr(os, "lstat", lambda p, *a, **k: (held(p), lstat(p, *a, **k))[1])

    def now():
        return (store.read(config)["grants"][site.gid]["paused"], sorted(r["status"] for r in renders.read(config)["requests"].values()))
    assert now() == (False, ["queued"])
    thread = threading.Thread(target=lambda: site.a.post(f"grants/{site.gid}/pause", {}), daemon=True)
    try:
        thread.start()
        began = time.monotonic()
        while now() != (True, ["declined"]) and time.monotonic() - began < SOON_S:
            time.sleep(0.05)
        assert now() == (True, ["declined"]) and time.monotonic() - began < SOON_S, now()
        status, took = _timed(lambda: bob.post(f"grants/{bobs}/pause", {}))
        assert status == 200 and took < SOON_S, (status, took)
    finally:
        back.set()
        thread.join(30)


@pytest.mark.parametrize("press", ["take out", "revoke"])
def test_what_is_taken_while_a_step_asks_the_disk_is_taken_for_that_step(tmp_path, monkeypatch, press):
    """The step lets its lock go to ask. What the grant says is read again when it runs again: an old yes stands for no new rule."""
    site = Site(tmp_path, monkeypatch, False, every=True)
    config, b = site.app.config, kept(site.app, "b.zarr")
    realpath, pressed = os.path.realpath, []

    def asked(path, *args, **kwargs):
        if str(path) == b and not pressed and not getattr(atomic_store._held, "paths", None):
            pressed.append(True)
            reply = (decide(site.a, site.gid, "scope", datasets=["b.zarr"], keep_out=True) if press == "take out"
                     else site.a.post(f"grants/{site.gid}/revoke", {}))
            assert reply.status_code == 200, reply.get_json()
        return realpath(path, *args, **kwargs)

    def step():
        with atomic_store.locked(store.path(config)):
            grant = store.read(config)["grants"][site.gid]
            return grant["status"] == "allowed" and datasets.named_in_grant(config, None, grant, b, kept=True)

    with site.app.test_request_context("/"):
        assert outside.asked_outside(step), "the rule gives it before the press"
        monkeypatch.setattr(os.path, "realpath", asked)
        assert not outside.asked_outside(step) and pressed


@pytest.mark.parametrize("call", ["may_draw", "get_render"])
@pytest.mark.parametrize("press", ["pause", "revoke", "never"])
def test_what_is_pressed_while_the_disk_is_asked_counts_for_that_answer(tmp_path, monkeypatch, press, call):
    """The dataset's disk can take long to answer, and the user presses meanwhile: the answer goes by the grant as it is after it."""
    site = Site(tmp_path, monkeypatch, False)
    site.a.poll()
    made = site.drawing()
    config, a = site.app.config, kept(site.app, "a.zarr")
    realpath, pressed = os.path.realpath, []
    presses = {"pause": lambda: site.a.post(f"grants/{site.gid}/pause", {}), "revoke": lambda: site.a.post(f"grants/{site.gid}/revoke", {}),
               "never": lambda: site.images("off")}

    def asked(path, *args, **kwargs):
        if str(path) == a and not pressed and not getattr(atomic_store._held, "paths", None):
            pressed.append(True)
            reply = presses[press]()
            assert reply.status_code == 200, reply.get_json()
        return realpath(path, *args, **kwargs)

    def yes():
        if call == "may_draw":
            with site.app.test_request_context("/"):
                return renders.may_draw(config, store.read(config)["grants"][site.gid], a).answer != "no"
        limits.reset()
        reply = site.agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_render", "arguments": {"id": made}}})
        return reply.status_code == 200 and not reply.get_json()["result"].get("isError")
    assert yes(), "it is given before the press"
    monkeypatch.setattr(os.path, "realpath", asked)
    assert not yes() and pressed


@pytest.mark.parametrize("press", ["pause", "revoke", "never"])
def test_a_picture_is_not_read_after_what_was_pressed_while_the_disk_was_asked(tmp_path, monkeypatch, press):
    """The agent's own door, resources/read, of a picture that is drawn. This holds what was right already: the last look before an answer
    goes refuses it, whatever may_draw() said."""
    world = World(tmp_path, monkeypatch)
    token, gid = world.agent()
    drawn = world.render(token)["id"]
    world.draw(drawn)
    a, realpath = kept(world.app, "a.zarr"), os.path.realpath
    assert world.read(token, drawn) == "served"
    pressed = []

    def asked(path, *args, **kwargs):
        if str(path) == a and not pressed and not getattr(atomic_store._held, "paths", None):
            pressed.append(True)
            if press == "never":
                world.scope(gid, "off")
            else:
                assert world.page.post(f"grants/{gid}/{press}", {}).status_code == 200
        return realpath(path, *args, **kwargs)
    monkeypatch.setattr(os.path, "realpath", asked)
    assert world.read(token, drawn) != "served" and pressed
    monkeypatch.setattr(os.path, "realpath", realpath)


@pytest.mark.parametrize("door", ["resources/read", "get_render"])
def test_a_pause_while_the_last_look_asks_the_disk_lets_nothing_go(tmp_path, monkeypatch, door):
    """The last look, before an answer goes, asks the dataset's disk too: what is pressed meanwhile counts for that answer."""
    world = World(tmp_path, monkeypatch)
    token, gid = world.agent()
    drawn = world.render(token)["id"]
    world.draw(drawn)
    a, realpath, last_look = kept(world.app, "a.zarr"), os.path.realpath, tools.last_look
    looking, pressed = [], []

    def given():
        limits.reset()
        if door == "resources/read":
            return world.read(token, drawn) == "served"
        answered = call(world.client, token, "get_render", {"id": drawn})
        return isinstance(answered, tuple) and not answered[1]

    def asked(path, *args, **kwargs):
        if looking and threading.current_thread() is threading.main_thread() and str(path) == a and not pressed and not getattr(atomic_store._held, "paths", None):
            pressed.append(True)
            assert world.page.post(f"grants/{gid}/pause", {}).status_code == 200
        return realpath(path, *args, **kwargs)

    def watched(ctx):
        looking.append(True)
        try:
            return last_look(ctx)
        finally:
            looking.clear()
    assert given()
    monkeypatch.setattr(os.path, "realpath", asked)
    monkeypatch.setattr(tools, "last_look", watched)
    assert not given() and pressed
    monkeypatch.setattr(os.path, "realpath", realpath)


@pytest.mark.parametrize("call", ["may_draw", "verdict", "get_render"])
@pytest.mark.parametrize("change", ["pause", "right"])
def test_a_stop_at_any_question_of_the_disk_counts_for_that_answer(tmp_path, monkeypatch, call, change):
    """Not at the first question alone: whichever question of the answer the user presses Pause at, or their right to the dataset goes at,
    what is answered knows of it."""
    world = World(tmp_path, monkeypatch, auth=change == "right")
    if change == "right":
        def give():
            access.add_grant(world.app.config, "bob", "dir", str(world.data), actor="root")
        give()
        access.set_restricted(world.app.config, "bob", True)
    token, gid = world.agent()
    drawn = world.render(token)["id"]
    world.draw(drawn)
    config, a, realpath = world.app.config, kept(world.app, "a.zarr"), os.path.realpath
    seen, late, pressed = [], [0], []

    def asked(path, *args, **kwargs):
        if str(path) == a and not getattr(atomic_store._held, "paths", None):
            seen.append(True)
            if len(seen) == late[0] and not pressed:
                pressed.append(True)
                if change == "pause":
                    assert world.page.post(f"grants/{gid}/pause", {}).status_code == 200
                else:
                    with world.app.app_context():       # by another request's hand
                        assert access.remove_grant(config, "bob", str(world.data))
        return realpath(path, *args, **kwargs)

    def yes():
        limits.reset()
        seen.clear()
        if call == "may_draw":
            with world.app.test_request_context("/"):
                return renders.may_draw(config, store.read(config)["grants"][gid], a).answer != "no"
        if call == "verdict":
            with world.app.test_request_context("/"):
                return renders._verdict(config, renders.read(config)["requests"][drawn]).answer != "no"
        answered = globals()["call"](world.client, token, "get_render", {"id": drawn})
        return isinstance(answered, tuple) and not answered[1]
    assert yes()
    monkeypatch.setattr(os.path, "realpath", asked)
    assert yes()
    questions = len(seen)
    assert questions
    for late[0] in range(1, questions + 1):
        pressed.clear()
        assert not yes() and pressed, f"changed at question {late[0]} of {questions}"
        if change == "right":
            with world.app.app_context():
                give()
            continue
        assert world.page.post(f"grants/{gid}/resume", {"version": world.page.get("state").get_json()["grants"][0]["version"]}).status_code == 200


def test_a_look_that_fails_is_asked_once_and_the_answer_settles(monkeypatch):
    asked = []

    @outside.looks(config=False)
    def failing(path):
        asked.append(path)
        raise OSError("no")

    def reckon():
        try:
            failing("a")
        except OSError:
            return "met"
    assert outside.settled(reckon, lambda value: False) == (True, "met") and asked == ["a"]


def test_a_refusal_in_one_pass_of_the_last_look_stands(tmp_path, monkeypatch):
    """An agent that is out when the answer is ready gets nothing, also where it is let in again before the look is over."""
    from annzarro.server.agent import guard
    world = World(tmp_path, monkeypatch)
    token, gid = world.agent()
    drawn = world.render(token)["id"]
    world.draw(drawn)
    real, asked = guard.agent_now, []

    def out_once():
        asked.append(True)
        return (None, guard.refuse("unauthorized", 401)) if len(asked) == 1 else real()
    monkeypatch.setattr(guard, "agent_now", out_once)
    limits.reset()
    reply = call(world.client, token, "get_render", {"id": drawn})
    assert not isinstance(reply, tuple) and reply.status_code == 401 and asked
