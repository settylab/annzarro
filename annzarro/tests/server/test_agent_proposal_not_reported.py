"""What an agent is told of an accepted proposal before the page has reported it as drawn: not that the user sees it."""

import pytest

from annzarro.tests.server.test_agent_filtered_numbers import STATES, record, with_condition
from annzarro.tests.server.test_agent_mcp import on_disk
from annzarro.tests.server.test_agent_proposals import TILE, World, _unmetered, doc, opening, PAGE, world  # noqa: F401  (fixtures)

NOT_YET = ("Applied in the user's page, which has not reported it as drawn: it may still load, may have failed, or may have been undone. "
           "Do not say that the user sees it. Call get_proposal in 10 seconds, at most three times; if it still says "
           "this, tell the user that it was applied and that the page has not reported it.")
SHOWN = "The user's page has shown it; it may have changed since."
NOT_ALL = "Applied, but the user's page reported that not every plot was drawn: see `result`. Do not say that the user sees it."
HELD_BACK = "Applied, and the user's page reported no error. Whether each plot is drawn is not told to you: do not say that the user sees it."
DRAWN = {TILE: {"panel": TILE, "state": "ready"}}


def _next(world, pid):  # noqa: F811
    """The same from both tools."""
    told = {world.tool(tool, pid)[0]["next"] for tool in ("get_proposal", "wait_for_decision")}
    assert len(told) == 1, told
    return told.pop()


@pytest.mark.parametrize("previewed", [False, True], ids=["", "previewed before"])
def test_accepted_by_the_user_is_not_yet_shown(world, previewed):  # noqa: F811
    pid = world.ok()["proposal"]
    if previewed:
        world.result(pid, "preview", panels=DRAWN)
    assert world.accept(pid).status_code == 200
    assert _next(world, pid) == NOT_YET
    world.result(pid, "accepted", panels=DRAWN)
    assert _next(world, pid) == SHOWN


def _plots(*states):
    return {f"cell-plot-{n}": {"panel": f"cell-plot-{n}", **({"state": state} if state else {})} for n, state in enumerate(states, 1)}


@pytest.mark.parametrize("panels, sentence", [
    (_plots("ready", "ready"), SHOWN), (_plots("ready", "error"), NOT_ALL), (_plots("error", "error"), NOT_ALL), (_plots("ready", "question"), NOT_ALL),
    (_plots("ready", "nodata"), SHOWN), (_plots("missing"), NOT_ALL), (None, NOT_YET), ({}, NOT_YET)],
    ids=["all drawn", "one failed", "all failed", "one asks first", "one says it has no cells", "not open", "said nothing of them", "none"])
def test_shown_is_said_only_where_the_page_reported_every_plot_as_drawn(world, panels, sentence):  # noqa: F811
    pid = world.ok(set=doc(*(panels or [TILE])))["proposal"]
    world.accept(pid)
    world.result(pid, "accepted", panels=panels)
    assert _next(world, pid) == sentence


def test_applied_unasked_is_not_yet_shown_and_without_values_the_agent_is_not_told_whether_it_is_drawn(opening):  # noqa: F811
    world, pid = opening  # noqa: F811
    world.result(pid, "accepted")
    assert _next(world, pid) == NOT_YET
    world.result(pid, "accepted", panels={TILE: record(200)})
    assert _next(world, pid) == HELD_BACK
    world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "values": True})
    assert _next(world, pid) == SHOWN


def test_what_a_condition_leaves_is_not_given_away_by_the_sentence(tmp_path):
    """Applied without a press and without Values the agent hears "shown" or "failed": the whole answer is the same whatever else the page wrote."""
    world = World(tmp_path)  # noqa: F811
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    assert world.page.post(f"grants/{world.gid}/level", {"level": "change", "page": PAGE}).status_code == 200
    pid = world.ok(set=with_condition(doc(), "table filter"))["proposal"]
    assert world.accept(pid, auto=True, filters={}).status_code == 200

    def told(state):
        assert world.result(pid, "accepted", panels={TILE: {**record(37), "state": state}}).status_code == 200
        answers = [world.tool(tool, pid)[0] for tool in ("get_proposal", "wait_for_decision")]
        return [{**answer, "result": {**answer["result"], "at": None}} for answer in answers]
    first = told("ready")
    assert [answer["next"] for answer in first] == [HELD_BACK, HELD_BACK]
    for state in STATES:
        assert told(state) == first, state
    assert [answer["next"] for answer in told("error")] == [NOT_ALL, NOT_ALL]
