"""Values off and a set with a condition: an answer says what was drawn and why something is missing, and leaves the page's numbers out."""
import copy
import json
from pathlib import Path

import pytest

import annzarro
from annzarro.server.agent import datasets, grants, proposal_tools, render_tools, renders, told
from annzarro.tests.server.agent_helpers import make_world, Page, upload
from annzarro.tests.server.test_agent_mcp import call, on_disk
from annzarro.tests.server.test_agent_proposals import doc, PAGE, TILE, World
from annzarro.tests.server.test_agent_renders import CLAIM, document, Env, png

WHERE = {"where": [{"col": "a_column", "op": ">", "value": 7}]}
CONDITIONS = {
    "subset": {"view": {"subset": WHERE}},
    "table filter": {"config": {"searchBuilderConfig": {"logic": "AND", "criteria": [{"data": "a", "condition": ">", "value": ["7"]}]}}},
    "table search": {"config": {"searchText": "abc"}},
    "colour limits": {"config": {"hideOutliers": True, "colorMax": 7}},
    "levels": {"config": {"x": {"source": {}, "levels": ["a"]}}},
    "ticked levels": {"config": {"x": {"source": {}, "ticked": ["a"], "fixed": True}}},
    "unticked levels": {"config": {"x": {"source": {}, "unticked": ["a"]}}},
    "groups shown": {"config": {"visible": {"only": ["k"]}}},
    "a group turned off in an older link": {"config": {"groupOverrides": [{"name": "k", "off": True}]}},
    "legend entries hidden": {"config": {"color": {"hiddenLevels": ["B"]}}},
    "sets": {"config": {"sets": [{"source": {}, "member": {"op": ">", "value": 7}}]}},
    "bins": {"config": {"x": {"source": {}, "binning": {"range": [0, 7]}}}},
}


def with_condition(made, name):
    made, extra = copy.deepcopy(made), CONDITIONS[name]
    made["view"].update(extra.get("view", {}))
    if "config" in extra:
        configs = made["view"]["layout"].setdefault("panelConfigs", {})
        first = next(iter(configs), TILE)
        configs[first] = {**configs.get(first, {}), **extra["config"]}
    return made


def record(n):
    """What a page reports of a plot that shows ``n`` of 200 cells."""
    if n == 200:
        return {"state": "ready", "message": "", "notices": [], "coverage": {"shown": 200, "total": 200, "unit": "cells", "role": "restricts", "complete": True,
                                                                             "headline": "200 of 200 cells", "lines": [], "gaps": []}}
    return {"state": "ready", "message": f"{n} cells pass the filter.",
            "coverage": {"shown": n, "total": 200, "unit": "cells", "role": "restricts", "complete": False, "headline": f"{n} of 200 cells",
                         "lines": [f"{200 - n:,} filtered out", "Gene CD8A is drawn"],
                         "gaps": [{"reason": "filtered", "kind": "levels", "detail": f"{200 - n} cells", "source": "levels", "count": 200 - n}]},
            "notices": [{"kind": "filtered", "level": "notice", "origin": "gap", "reason": "filtered", "text": f"{200 - n} cells are hidden"}]}


def sample(n):
    """The same of a plot that shows every one of the ``n`` cells loaded, a sample of 200."""
    made = record(n)
    return {**made, "coverage": {**made["coverage"], "gaps": [{"reason": "outside", "kind": "subset", "detail": "not in the cell subset", "source": "", "count": 200 - n}]}}


def subset(n, spec=WHERE):
    return {"requested": spec, "applied": spec, "n": n, "n_total": 200}


@pytest.fixture
def env(tmp_path, monkeypatch):
    app = make_world(tmp_path)
    e = Env(app, Page(app))
    monkeypatch.setattr(renders, "clock", lambda: e.now)
    monkeypatch.setattr(grants, "clock", lambda: e.now)
    with app.app_context():
        yield e


def drawn(env, document_, n, values=False, spec=WHERE, page=None):
    gid = env.agent(images="on", values=values)
    rid = env.make(gid, document=document_)["id"]
    token = env.claim(rid)[1]
    env.put(rid, token, "cell-plot-a", env.ok(png(), **(page or record)(n), subset=subset(n, spec)))
    env.put(rid, token, "cell-plot-b", {**env.ok(png()), "ok": False, "images": {}, "state": "error", "reason": f"{n} cells are too many"})
    env.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token})
    return gid, rid


def answer(env, gid, rid):
    return render_tools.get_render(env.app.config, env.user, env.grant(gid), rid)


def plain(answer, *ids):
    text = json.dumps(answer, sort_keys=True, default=str)
    for one in ids:
        text = text.replace(one, "ID")
    return text


@pytest.mark.parametrize("name", list(CONDITIONS))
def test_a_drawing_with_a_condition_answers_the_same_for_37_and_38_cells(env, name):
    made = with_condition(document(), name)
    told_ = []
    for n in (37, 38):
        gid, rid = drawn(env, made, n)
        out = answer(env, gid, rid)
        told_.append(plain(out, gid, rid, out["agent"]))
    assert told_[0] == told_[1]


def test_a_drawing_with_a_condition_still_says_what_is_missing_and_whether_the_filter_was_applied(env):
    made = with_condition(document(), "subset")
    first, second = answer(env, *drawn(env, made, 37))["results"]
    assert first["subset"] == {"applied": True} and "findings" not in first
    assert first["coverage"] == {"unit": "cells", "role": "restricts", "complete": False, "headline": "", "lines": ["", "Gene CD8A is drawn"],
                                 "gaps": [{"reason": "filtered", "kind": "levels", "detail": "", "source": "levels"}]}
    assert first["notices"] == [{"kind": "filtered", "level": "notice", "origin": "gap", "reason": "filtered", "text": ""}]
    assert second["state"] == "error" and second["reason"] == ""
    gid, rid = drawn(env, made, 37, spec=None)
    env_answer = answer(env, gid, rid)["results"][0]
    assert env_answer["subset"] == {"applied": True}, "the page named no filter it was asked for"


def test_a_drawing_that_did_not_apply_its_filter_says_so_without_a_number(env):
    gid = env.agent(images="on")
    rid = env.make(gid, document=with_condition(document(), "subset"))["id"]
    token = env.claim(rid)[1]
    env.put(rid, token, "cell-plot-a", env.ok(png(), **record(37), subset={**subset(37), "applied": {"n": 37}}))
    first = answer(env, gid, rid)["results"][0]
    assert first["subset"] == {"applied": False} and [f["code"] for f in first["findings"]] == ["subset_not_applied"]


@pytest.mark.parametrize("made,values", [(document(), False), (with_condition(document(), "subset"), True)])
def test_a_set_without_a_condition_and_an_agent_with_values_get_every_number(env, made, values):
    page = record if values else sample
    gid, rid = drawn(env, made, 37, values=values, page=page)
    out = answer(env, gid, rid)
    first, sent = out["results"][0], page(37)
    assert first["coverage"] == sent["coverage"] and first["notices"] == sent["notices"] and first["message"] == sent["message"]
    assert first["subset"]["n"] == 37 and first["subset"]["n_total"] == 200
    assert out["status_why"] == ("37 cells are too many" if values else ""), "the plot that failed does not say how many cells it shows"


def test_values_are_asked_at_each_answer(env):
    gid, rid = drawn(env, with_condition(document(), "subset"), 37)
    scope = lambda on: env.page.post(f"grants/{gid}/scope", {"dataset": on_disk(env.app, "a.zarr"), "values": on})   # noqa: E731
    seen = lambda: answer(env, gid, rid)["results"][0]["coverage"].get("shown")   # noqa: E731
    assert seen() is None
    assert scope(True).status_code == 200 and seen() == 37
    assert scope(False).status_code == 200 and seen() is None


def only_the_first_time(monkeypatch):
    """Values are on when they are asked for first, and off from then on; the list grows with each question."""
    asked = []
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: asked.append(1) or len(asked) == 1)
    return asked


def test_one_answer_about_a_drawing_of_the_agents_own_set_asks_for_values_once(env, monkeypatch):
    gid, rid = drawn(env, with_condition(document(), "subset"), 37, values=True)
    asked = only_the_first_time(monkeypatch)
    seen = lambda: answer(env, gid, rid)["results"][0]["coverage"].get("shown")   # noqa: E731
    assert (seen(), len(asked)) == (37, 1)
    assert (seen(), len(asked)) == (None, 2), "the next answer asks again"


@pytest.mark.parametrize("stored", [False, True], ids=["the agent's own set", "a set the dataset stores"])
def test_one_answer_about_a_proposal_asks_for_values_once(tmp_path, monkeypatch, stored):
    world, own = World(tmp_path), proposal_tools._own
    monkeypatch.setattr(proposal_tools, "_own", lambda *a: {**own(*a), "stored": stored, "withheld": {"panels": {TILE: TILE}, "pairs": {}}})
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    pid = world.ok(set=doc(subset=WHERE))["proposal"]
    assert world.result(pid, "preview", panels={TILE: record(37)}, subset=subset(37)).status_code == 200
    asked = only_the_first_time(monkeypatch)
    seen = lambda: [p.get("coverage", {}).get("shown") for p in world.get(pid)["result"]["panels"].values()]   # noqa: E731   (withheld, it has another name)
    assert (seen(), len(asked)) == ([37], 1)
    assert (seen(), len(asked)) == ([None], 2)


@pytest.mark.parametrize("args", [{"set": doc(subset=WHERE)}, {"set": doc(), "mode": "add"}, {"set": doc()}],
                         ids=["filter", "added to the open view", "cells of the open view"])
def test_the_result_of_a_proposal_is_the_same_for_37_and_38_cells(tmp_path, args):
    world = World(tmp_path)
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    pid = world.ok(**args)["proposal"]
    told_ = []
    for n in (37, 38):
        assert world.result(pid, "preview", panels={TILE: record(n)}, subset=subset(n)).status_code == 200
        got = world.get(pid)["result"]
        told_.append({**got, "at": None})
    assert told_[0] == told_[1] and told_[0]["panels"][TILE]["coverage"]["complete"] is False
    assert told_[0]["subset"] == ({"applied": True} if "subset" in args["set"]["view"] else None)
    world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "values": True})
    assert world.get(pid)["result"]["panels"][TILE]["coverage"]["shown"] == 38


def test_the_result_of_a_proposal_that_names_its_cells_without_a_condition_keeps_its_numbers(tmp_path):
    world = World(tmp_path)
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    spec = {"n": 100, "seed": 0}
    pid = world.ok(set=doc(subset=spec))["proposal"]
    world.result(pid, "preview", panels={TILE: sample(100)}, subset=subset(100, spec))
    got = world.get(pid)["result"]
    assert got["subset"]["n"] == 100 and got["panels"][TILE]["coverage"]["shown"] == 100


@pytest.mark.parametrize("name", [None, *CONDITIONS])
def test_the_view_of_the_user_tells_its_numbers_only_without_a_condition(tmp_path, name):
    world = World(tmp_path)
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    view = doc()["view"] if name is None else with_condition(doc(), name)["view"]
    told_ = []
    page = sample if name is None else record
    for n in (37, 38):
        assert world.page.put("view", upload(view=view, panels={TILE: page(n)})).status_code == 200
        out, is_error = call(world.client, world.token, "get_view")
        assert not is_error and "filtered" not in out
        told_.append({**out, "age_s": 0})
    assert (told_[0] == told_[1]) is (name is not None)
    assert told_[0]["panels"][TILE] == ({**sample(37)} if name is None else {"state": "shown"})
    world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "values": True})
    assert call(world.client, world.token, "get_view")[0]["panels"][TILE]["coverage"]["shown"] == 38


STATES = ("ready", "nodata", "refused", "question", "cancelled")


@pytest.mark.parametrize("level,mode", [("change", "replace"), ("add", "add")])
def test_a_set_applied_without_a_press_says_shown_or_failed_and_nothing_finer(tmp_path, level, mode):
    world = World(tmp_path)
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    assert world.page.post(f"grants/{world.gid}/level", {"level": level, "page": PAGE}).status_code == 200
    pid = world.ok(set=with_condition(doc(), "table filter"), mode=mode)["proposal"]
    assert world.accept(pid, auto=True, filters={}).status_code == 200
    seen = {}
    for state in (*STATES, "error"):
        assert world.result(pid, "accepted", panels={TILE: {**record(37), "state": state}}).status_code == 200
        for tool in ("get_proposal", "wait_for_decision"):
            seen.setdefault(state, []).append(world.tool(tool, pid)[0]["result"]["panels"])
    assert all(seen[state] == [{TILE: {"state": "shown"}}] * 2 for state in STATES), seen
    assert seen["error"] == [{TILE: {"state": "failed"}}] * 2
    world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "values": True})
    assert world.get(pid)["result"]["panels"][TILE]["state"] == "error"


def test_after_a_press_the_state_and_the_reasons_stay(tmp_path):
    world = World(tmp_path)
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    pid = world.ok(set=with_condition(doc(), "table filter"))["proposal"]
    assert world.accept(pid).status_code == 200
    world.result(pid, "accepted", panels={TILE: {**record(37), "state": "nodata"}})
    got = world.get(pid)["result"]["panels"][TILE]
    assert got["state"] == "nodata" and got["coverage"]["gaps"][0]["reason"] == "filtered"


def test_a_view_with_a_condition_says_shown_or_failed_whoever_put_the_condition_there(tmp_path):
    world = World(tmp_path)
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    view, seen = with_condition(doc(), "table filter")["view"], {}
    for state in (*STATES, "error"):
        world.page.put("view", upload(view=view, panels={TILE: {**record(37), "state": state}}))
        seen[state] = call(world.client, world.token, "get_view")[0]["panels"]
    assert all(seen[state] == {TILE: {"state": "shown"}} for state in STATES), seen
    assert seen["error"] == {TILE: {"state": "failed"}}


@pytest.mark.parametrize("condition", [None, "table filter"])
def test_a_view_with_a_condition_leaves_out_the_size_the_page_worked_out_and_keeps_one_the_user_set(tmp_path, condition):
    """An automatic size and opacity follow the number of points."""
    world = World(tmp_path)
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    made = with_condition(doc(), condition) if condition else doc()
    config = made["view"]["layout"]["panelConfigs"][TILE]
    config.update(pointSize=7.5, autoPointSize=True, pointOpacity=0.4, autoPointOpacity=False)
    world.page.put("view", upload(view=made["view"], panels={TILE: record(200)}))
    got = call(world.client, world.token, "get_view")[0]["view"]["layout"]["panelConfigs"][TILE]
    assert (got.get("pointSize"), got["autoPointSize"], got["pointOpacity"]) == (None if condition else 7.5, True, 0.4)


UNKNOWN = {"config": {"aKeyOfTomorrow": {"above": 7}}}


@pytest.mark.parametrize("page,known", [(sample, True), (lambda n: record(200), True), (record, False), (lambda n: {**record(n), "coverage": None}, False)],
                         ids=["a sample", "every cell", "some left out", "the page does not say"])
def test_numbers_are_held_back_where_the_page_leaves_cells_out_whatever_key_did_it(env, tmp_path, monkeypatch, page, known):
    monkeypatch.setitem(CONDITIONS, "unknown", UNKNOWN)
    made = with_condition(document(), "unknown")
    assert not told.has_condition(made)
    said = lambda report: {k: report[k] for k in ("message", "coverage", "notices")}   # noqa: E731
    numbers = lambda report: said(report) == said(page(37))   # noqa: E731
    gid, rid = drawn(env, made, 37, page=page)
    assert numbers(answer(env, gid, rid)["results"][0]) is known
    world = World(tmp_path / "w")
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    pid = world.ok(set={**with_condition(doc(), "unknown"), "view": {**with_condition(doc(), "unknown")["view"], "subset": {"n": 200, "seed": 0}}})["proposal"]
    world.result(pid, "preview", panels={TILE: page(37)}, subset=None)
    assert numbers(world.get(pid)["result"]["panels"][TILE]) is known
    assert world.page.put("view", upload(view=made["view"], panels={TILE: page(37)})).status_code == 200
    assert numbers(call(world.client, world.token, "get_view")[0]["panels"][TILE]) is known


#: Every other key that changes what a plot draws (the schema's ``plots: "data"``), and why it is no condition.
NO_CONDITION = {
    "parts of a condition": "ticked's: fixed rest; searchText's: searchCaseInsensitive searchRegex searchSmart; member's: op value; binning's: bins edges_from "
                            "edges_within outside range thresholds zero_bin; minSize's: top; a table's own condition: searchBuilderConfig removeNonTableEntries",
    "which data a plot reads or computes, for every cell shown": "color columns genes gene group input kind layer rows sections sets size by cells stat measure "
                                                                 "methods mode boxes order controls down down_weight clip seed scoreOptions",
    "what is drawn differently, and leaves no cell out": "adjust arrangement center centeringActive cluster colorMax colorMin colorRangeUnits dotMax dotMin height "
                                                         "heightLimits hoverInfo limits max min of partitionings reverse scale separator setOrder sort sortByColor "
                                                         "sortGroups sortReverse vennArea",
    "a threshold whose shares are drawn and not told": "above detect_above",
    "how many values are missing describe_dataset tells": "hideNaN",
    "a set of cells: its `where` is the condition": "subset"}


def test_every_key_that_changes_what_is_drawn_is_a_condition_or_says_why_not():
    schema, found = json.loads((Path(annzarro.__file__).parent.parent / "static/js/panels/panel-schema.json").read_text(encoding="utf-8")), set()

    def walk(value, key=None):
        if isinstance(value, dict):
            if value.get("plots") == "data" and "doc" in value:
                found.add(key)
            for name, inner in value.items():
                walk(inner, name)
        elif isinstance(value, list):
            for inner in value:
                walk(inner, key)
    walk(schema)
    named = set(" ".join(NO_CONDITION.values()).replace(":", " ").replace(";", " ").split())
    assert len(found) > 50 and sorted(found - told.CONDITIONS - {"visible"} - named) == []


def test_what_is_a_condition():
    assert not told.has_condition({"view": {"panels": [{"type": "gene-set", "config": {"sections": [{"id": "links", "visible": True}]}}]}}), "a section shown"
    assert not told.has_condition({"view": {"subset": {"n": 5, "where": []}, "layout": {"panelConfigs": {"a": {"searchText": "", "hideOutliers": False}}}}})
    assert told.has_condition({"view": {"panels": [{"type": "cell-count", "config": {"y": {"binning": {"bins": 5}}}}]}})
