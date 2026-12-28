"""What a card asks cannot change under its id: the user's yes to a drawing or a guide names the id alone, so what the id stands for is written once.
(The yes to a proposal names the digest of its set too, and Allow the version of the agent's row.)"""
import json

import pytest

from annzarro.server.agent import guides, renders
from annzarro.tests.server.agent_helpers import make_world
from annzarro.tests.server.test_agent_guides import ON, PAGE, World, _unmetered  # noqa: F401  (a fixture that every test here uses)
from annzarro.tests.server.test_agent_renders import CLAIM, Env, env, png, world  # noqa: F401  (fixtures)

#: what a drawing's row says of its way through the queue; every other field is what was asked
WAY_OF_A_DRAWING = {"status", "why", "why_withheld", "consent", "clicked", "claim", "current", "results", "bytes", "cancels_counted", "cancelled_mid_run", "requeued",
                    "waiting_ts", "ended_ts", "failed_ts", "seconds"}
WAY_OF_A_GUIDE = {"status", "page", "expires_ts", "why", "decided_ts"}


def _asked(row, way):
    return json.dumps({key: value for key, value in row.items() if key not in way}, sort_keys=True)


def test_nothing_that_happens_to_a_drawing_changes_what_was_asked(env):  # noqa: F811
    gid = env.agent()
    rid = env.make(gid)["id"]
    kept = lambda: (_asked(env.record(rid), WAY_OF_A_DRAWING), (renders.root_dir(env.app.config) / rid / "document.json").read_bytes())
    first = kept()
    assert '"panels"' in first[0] and '"sha256"' in first[0] and '"reason"' in first[0] and '"dataset"' in first[0]

    def after(what, reply=None, status=200):
        assert reply is None or reply.status_code == status, (what, reply.get_json())
        assert kept() == first, what
    with pytest.raises(renders.RenderError, match="drawing_waits"):
        env.make(gid, ids=("cell-plot-c",), reason="Another one.")
    after("the agent asks for another drawing")
    after("the user looks", env.page.get("state"))
    after("Images on", env.page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "on"}))
    after("Images on Ask again", env.page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "ask"}))
    after("Draw", env.page.post(f"renders/{rid}/consent"))
    reply, token = env.claim(rid)
    after("a page takes it", reply)
    env.now += 10_000
    after("the page is gone and its time is over", env.page.get("state"))
    if env.record(rid)["status"] == "queued":
        reply, token = env.claim(rid)
        after("a page takes it again", reply)
        after("a plot is drawn", env.put(rid, token, "cell-plot-a", env.ok(png())))
        after("the page is done", env.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token}))
    assert env.record(rid)["status"] in renders.FINAL, "it went all the way"
    env.make(gid, ids=("cell-plot-c",), reason="Another one.")
    after("the agent asks for another one now")
    after("Pause", env.page.post(f"grants/{gid}/pause"))


def test_nothing_that_happens_to_a_guide_changes_what_it_shows_until_it_is_over(tmp_path):
    w = World(tmp_path)
    gid = w.made()
    row = lambda: guides._load(w.app.config)["guides"][gid]
    first = _asked(row(), WAY_OF_A_GUIDE)
    assert '"title": "Colors"' in first and '"steps"' in first
    w.page.get("state")
    w.status(gid)
    assert _asked(row(), WAY_OF_A_GUIDE) == first, "looked at"
    assert w.start(gid).status_code == 200 and _asked(row(), WAY_OF_A_GUIDE) == first, "started"
    w.refused("guide_running", title="Other words")
    assert _asked(row(), WAY_OF_A_GUIDE) == first, "the agent offers another one"
    assert w.post(gid, "end", {"page": PAGE, "done": True}).status_code == 200
    assert row()["steps"] == [] and w.start(gid).status_code == 409, "it is emptied when it is over, and then nothing starts it"
