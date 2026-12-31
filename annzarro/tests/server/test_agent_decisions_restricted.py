"""The replies to a decision name a restricted user's datasets as their page does: what the page shows after a choice is the reply to it."""
import pytest

from annzarro.tests.server.test_agent_page_text import _unmetered, world  # noqa: F401


def names(grant):
    return grant["datasets"], list(grant["scopes"])


@pytest.mark.parametrize("path, body, pick", [
    ("grants/{gid}/pause", {}, lambda reply: reply),
    ("grants/{gid}/scope", {"see_view": False}, lambda reply: reply),
    ("grants/{gid}/scope", {"dataset": "a.zarr", "images": "off"}, lambda reply: reply),
    ("grants/{gid}/level", {"level": "ask", "page": "0123456789abcdef"}, lambda reply: reply),
    ("grants/{gid}/scope", {"see_view": True, "version": "an old one"}, lambda reply: reply["grant"]),
    ("pause-all", {"paused": True}, lambda reply: reply["grants"][0]),
    ("pause-all", {"paused": False, "version": "an old one"}, lambda reply: reply["grants"][0]),
], ids=["pause", "see_view", "images", "level", "refused_as_moved", "pause_all", "pause_all_refused"])
def test_a_reply_to_a_decision_names_the_dataset_as_the_page_does(world, path, body, pick):      # noqa: F811
    if body == {"paused": False, "version": "an old one"}:
        assert world.page.post("pause-all", {"paused": True}).status_code == 200
    reply = world.page.post(path.format(gid=world.gid), body)
    assert reply.status_code == (409 if "version" in body else 200), reply.get_json()
    assert names(pick(reply.get_json())) == (["a.zarr"], ["a.zarr"]), reply.get_json()
