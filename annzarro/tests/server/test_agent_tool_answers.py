"""What ``tools/list`` and the refusals of ``tools/call`` answer, held byte for byte in ``tests/data``. A change of either is meant to be
read in the diff: rewrite the files with ``ANNZARRO_WRITE_PINS=1 pytest annzarro/tests/server/test_agent_tool_answers.py``."""
import json
import os
from pathlib import Path

import pytest

from annzarro.server.agent import guide_tools, limits, proposal_tools, tools  # noqa: F401  (guide_tools and proposal_tools register their tools)
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call
from annzarro.tests.server.test_agent_proposals import doc

DATA = Path(__file__).resolve().parents[1] / "data"
LISTING, ANSWERS = DATA / "agent_tools_list.json", DATA / "agent_tool_answers.json"
WRITE = os.environ.get("ANNZARRO_WRITE_PINS") == "1"

LONG = "x" * 201
RENDER = {"dataset": "a.zarr", "set": doc(), "reason": "To see."}
PROPOSE = {"dataset": "a.zarr", "set": doc(), "mode": "replace", "description": "Two.", "reason": "To see."}
CASES = [
    ("nope", {}), ("whoami", {"x": 1}), ("pair", {"name": ""}),
    ("describe_dataset", {}), ("describe_dataset", {"dataset": ""}), ("describe_dataset", {"dataset": 5}),
    ("describe_dataset", {"dataset": "b.zarr"}), ("describe_dataset", {"dataset": "a.zarr", "stats": "yes"}),
    ("describe_dataset", {"dataset": "a.zarr", "nope": 1}),
    ("panel_schema", {"panel_type": 5}), ("panel_schema", {"panel_type": "no-such"}),
    *[("check_panel_set", {"dataset": "a.zarr", "set": s}) for s in (LONG, "  " + "x" * 200 + "  ", "", 5, "https://example.org/x.json",
                                                                    "/etc/x", "no-such-set")],
    *[("plot_spec", {"dataset": "a.zarr", "set": doc(), **more}) for more in (
        {"panel": ""}, {"panel": "x" * 65}, {"panel": 5}, {"numbers": "yes"}, {"nope": 1}, {"panel": "nothing"}, {"set": "no-such-set"},
        {"set": "https://example.org/x.json"}, {"set": LONG}, {"dataset": ""}, {"dataset": "b.zarr"})],
    ("plot_spec", {}), ("plot_spec", {"dataset": 5}),
    ("render", {**RENDER, "dataset": ""}), ("render", {**RENDER, "set": LONG}), ("render", {**RENDER, "set": ""}),
    *[("render", {**RENDER, **more}) for more in (
        {"purpose": "x"}, {"purpose": None}, {"formats": []}, {"formats": ["gif"]}, {"formats": ["png"] * 5}, {"formats": "png"},
        {"formats": ["svg"]}, {"panels": [1]}, {"panels": "x"}, {"panels": ["nothing"]}, {"width": 0}, {"width": -1}, {"width": 8193},
        {"width": 1.5}, {"height": 0}, {"height": 8193}, {"scale": 0}, {"scale": 9}, {"width": 5000, "scale": 2})],
    *[(tool, {"id": i}) for tool in ("get_render", "wait_for_render", "cancel_render") for i in ("", "x" * 65, 5, "0" * 16)],
    ("get_render", {}),
    *[("propose_view", {**PROPOSE, **more}) for more in (
        {"mode": "merge"}, {"mode": None}, {"set": ""}, {"set": 5}, {"set": LONG}, {"set": None}, {"render": "zz"}, {"render": "A" * 16},
        {"description": ""}, {"description": None}, {"description": "\x07 \n "}, {"description": "x" * 2001},
        {"description": "x" * 8001}, {"description": "a\n" * 21 + "a"}, {"reason": ""}, {"reason": "x" * 501}, {"dataset": ""})],
    *[(tool, {"proposal": p}) for tool in ("get_proposal", "wait_for_decision", "withdraw_proposal")
      for p in ("", "x" * 65, 5, "nothing")],
    *[("propose_guide", {"dataset": "a.zarr", "title": "T", "controls": ["plot.options"], "texts": ["Open it."], **more}) for more in (
        {}, {"controls": ["agents.allow"]}, {"controls": []}, {"controls": ["plot.3d"] * 6}, {"texts": []}, {"texts": ["x" * 301]}, {"panels": ['"]']},
        {"title": ""}, {"dataset": "b.zarr"})],
    *[("get_guide", {"guide": g}) for g in ("", "x" * 65, "nothing")],
]


def held(path, value):
    text = json.dumps(value, indent=1, ensure_ascii=False, sort_keys=False) + "\n"
    if WRITE:
        path.write_text(text, encoding="utf-8")
    assert path.read_text(encoding="utf-8") == text, f"{path.name} changed; read the diff, then rewrite it (see this file's top)"


def test_the_listing_is_as_pinned():
    """``tools/list`` byte for byte, the published bounds included; the order of registration is not the contract (tests re-register)."""
    held(LISTING, sorted(tools.listing(), key=lambda tool: tool["name"]))


def test_the_refusals_are_as_pinned(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    app = make_world(tmp_path, auth=False)
    page, client = Page(app, "alice"), app.test_client()
    token, _ = allowed(page, datasets=("a.zarr",), see_view=True)
    got = []
    for name, args in CASES:
        payload, is_error = call(client, token, name, args)
        got.append([name, {k: (v if len(str(v)) < 60 else f"{str(v)[:20]}... ({len(str(v))})") for k, v in args.items() if k != "set" or v != doc()},
                    payload if is_error else "answered"])
    held(ANSWERS, got)


def test_the_plot_count_of_a_request_is_of_distinct_panels(tmp_path, monkeypatch):
    """``render`` counts the distinct plots it is asked for: thirteen times one id is one plot, and a name that is no plot of the set is
    told before the count (so these answer as they did before the shape gate held bounds)."""
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    app = make_world(tmp_path, auth=False)
    page, client = Page(app, "alice"), app.test_client()
    token, _ = allowed(page, datasets=("a.zarr",))
    tile = "cell-plot-a"
    drawn, is_error = call(client, token, "render", {**RENDER, "panels": [tile] * 13})
    assert not is_error and drawn["total"] == 1, drawn
    refused, is_error = call(client, token, "render", {**RENDER, "panels": [tile, "nothing"] + [tile] * 11})
    assert is_error and refused["error"] == "unknown_panel", refused
    refused, is_error = call(client, token, "render", {**RENDER, "panels": [f"nothing-{i}" for i in range(13)]})
    assert is_error and refused["error"] == "unknown_panel", refused


#: Calls the shape gate refuses, sent by a grant the user has not allowed (pending) and one the user paused. The gate answers first, so
#: the agent hears what is wrong with the call; a well-formed call (the last two) hears the grant's state.
NOT_ALLOWED = DATA / "agent_tool_answers_not_allowed.json"
STATE_CASES = [
    ("render", {**RENDER, "width": 0}), ("render", {**RENDER, "purpose": "x"}), ("propose_view", {**PROPOSE, "mode": "x"}),
    ("propose_view", {**PROPOSE, "description": "x" * 2001}), ("describe_dataset", {"dataset": ""}), ("get_proposal", {"proposal": ""}),
    ("render", {"dataset": "b.zarr", "set": doc(), "width": 0}),
    ("describe_dataset", {"dataset": "a.zarr"}), ("get_proposal", {"proposal": "nothing"}), ("withdraw_proposal", {"proposal": "nothing"}),
]


def test_a_call_of_a_grant_that_is_not_allowed_is_refused_as_pinned(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    app = make_world(tmp_path, auth=False)
    page, client = Page(app, "alice"), app.test_client()
    pending, _ = page.pair(name="Pending")
    paused, gid = allowed(page, datasets=("a.zarr",), name="Paused")
    assert page.post(f"grants/{gid}/pause").status_code == 200
    got = []
    for who, token in (("pending", pending), ("paused", paused)):
        for name, args in STATE_CASES:
            payload, is_error = call(client, token, name, args)
            got.append([who, name, {k: v for k, v in args.items() if k in ("width", "purpose", "mode", "dataset", "proposal")}, payload if is_error else "answered"])
    held(NOT_ALLOWED, got)
