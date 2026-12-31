"""Two rules rewrite the texts of one record, and both must hold: a restricted user is shown no server path (``page_text.as_shown``), and an agent
without Values is told the cell names of a set the dataset stores only as placeholders (``told``). alice is restricted to ``a.zarr``; the set stored in
it holds a folder and a cell name in the same strings. Synthetic data only (cells ``cell_0000``..``cell_8999``)."""
import hashlib
import json
import shutil

import pytest

from annzarro.agent import check
from annzarro.server.agent import grants, limits, page_text, proposals, renders, told
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.server.test_agent_mcp import call
from annzarro.tests.server.test_agent_page_text import restrict, strict
from annzarro.tests.server.test_agent_proposals import World
from annzarro.tests.server.test_agent_renders import CLAIM, png, uri

REAL, SHORT = "cell_0042", "A1"
PLOT, TABLE = "cell-plot-a", "cell-table-near"
#: how a title is written in the set, what the page is shown of it, and what the agent is told: a name of four characters or more is found inside a
#: text, a shorter one only where it is the whole text, and where the names cannot be read every text goes as a whole
WAYS = {"long_name": ("{data}/b.zarr near cell_0042", "b.zarr near cell_0042", "b.zarr near <cell name>"),
        "short_name": ("{data}/A1", "A1", "<cell name>"),
        "free_text": ("{data}/b.zarr of patient 7", "b.zarr of patient 7", "<free text ")}


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


def set_of(title, **plot):
    """One plot filtered by a closed Cell Table that bears ``title``: the page quotes a table's title in its notices."""
    table = {"id": TABLE, "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": cm.rows_where("population", "group_a"), "title": title}
    configs = {PLOT: {"id": PLOT, **cm.umap(), "title": title, "tableFilter": TABLE, **plot}, TABLE: table}
    return {"name": "p", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT}], "controlState": {}, "panelConfigs": configs}}}


class Both(World):
    """The world of the proposals, with the plot-spec fixture store as ``a.zarr``."""

    def __init__(self, tmp_path, restricted=True):
        super().__init__(tmp_path, auth=True, agent={"connections": True, "values": True})          # with sign-in an agent is offered none by default
        self.path = tmp_path / "data" / "a.zarr"
        shutil.rmtree(self.path)
        store_module.make_store(self.path)
        self.data = str(self.app.config["data_dir"])
        if restricted:
            restrict(self)
        self.scope(images="on")

    def scope(self, **more):
        reply = self.page.post(f"grants/{self.gid}/scope", {"dataset": "a.zarr", **more})
        assert reply.status_code == 200, reply.get_json()

    def keep(self, document):
        """``document`` as a set the dataset stores; the name the agent asks for it by."""
        return store_module.store_set(self.path, document)[len("dataset:"):]

    def agent(self, tool, **args):
        return call(self.client, self.token, tool, args)

    def render(self, name, **more):
        payload, is_error = self.agent("render", dataset="a.zarr", set=name, reason="To look.", **more)
        assert not is_error, payload
        return payload

    def claim(self, rid):
        reply = self.page.post(f"renders/{rid}/claim", {"kind": "same"})
        assert reply.status_code == 200, reply.get_json()
        return strict(reply)

    def finish(self, rid, claimed, body):
        headers = {CLAIM: claimed["claim"]}
        assert self.page.put(f"renders/{rid}/panels/{PLOT}", body, headers=headers).status_code == 200
        assert self.page.post(f"renders/{rid}/done", {}, headers=headers).status_code == 200


@pytest.fixture
def world(tmp_path):
    return Both(tmp_path)


@pytest.fixture(params=list(WAYS))
def way(request, monkeypatch):
    """``(written, shown, told)`` of a title, with the cell names the check finds set to match."""
    real = check.DatasetFacts.names

    def names(self, entity):
        found = real(self, entity)
        if entity != "cells" or found is None:
            return found
        return None if request.param == "free_text" else set(found) | {SHORT}
    monkeypatch.setattr(check.DatasetFacts, "names", names)
    return WAYS[request.param]


def titles(document):
    return {i: c["title"] for i, c in document["view"]["layout"]["panelConfigs"].items()}


def closed(title):
    """What the page writes of a plot whose table is closed (table-resolver.js, plot-make.js): it quotes the title it was given."""
    text = f"'{title}' is closed, so its filter is not applied yet."
    return {"ok": False, "state": "nodata", "message": text, "reason": text, "notices": [{"kind": "table-unresolved", "level": "warning", "text": text, "origin": "tag"}]}


def holds_neither(world, shown, *answers):
    """No answer holds a folder of the server, nor the title as the user is shown it."""
    text = json.dumps(answers, ensure_ascii=False)
    assert world.data not in text, "a server path is told"
    assert shown not in text.replace(f'"{world.gid}"', "") if len(shown) > 3 else f"'{shown}'" not in text and f'"{shown}"' not in text, text


# ---- a proposal ---------------------------------------------------------------------------------------------------------------------

def test_a_proposal_of_a_stored_set_holds_both_rules(world, way):
    """Cut first, then told: the hash is of what the page gets, and a sentence of the page that quotes it finds the pair made of the same string."""
    written, shown, said = way
    made = world.ok(set=world.keep(set_of(written.format(data=world.data))))
    page = strict(world.page.get(f"proposals/{made['proposal']}"))
    assert hashlib.sha256(page["document"].encode("utf-8")).hexdigest() == made["sha256"] == page["sha256"]
    assert titles(json.loads(page["document"])) == {PLOT: shown, TABLE: shown}, "the user is shown the name, and no folder"
    assert world.result(made["proposal"], "preview", {PLOT: closed(shown)}).get_json() == {"kept": True}
    for tool in ("get_proposal", "wait_for_decision"):
        if tool == "wait_for_decision":
            assert world.accept(made["proposal"]).status_code == 200          # so that the wait answers at once
        got, is_error = world.tool(tool, made["proposal"])
        assert not is_error
        [panel] = got["result"]["panels"].values()          # under its id as told: where the names cannot be read an id is free text too
        assert panel["message"].startswith(f"'{said}"), got["result"]
        holds_neither(world, shown, made, got)


def test_the_pairs_are_made_of_the_document_that_is_stored(world, way):
    """Every withheld string is one of the stored document, of a name in it, or of a panel: none is of the set as it was written."""
    written, shown, _ = way
    name = world.keep(set_of(written.format(data=world.data)))
    made = world.ok(set=name)
    held = json.loads((proposals.root_dir(world.app.config) / f"{made['proposal']}.json").read_text(encoding="utf-8"))
    drawn = renders.withheld_of(world.app.config, world.render(name)["id"])
    for pairs in (held["pairs"], drawn["pairs"]):
        assert shown in pairs and not [raw for raw in pairs if world.data in raw], sorted(pairs)
    assert world.data not in held["document"] and world.data not in json.dumps([held, drawn])


# ---- a drawing ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("values_first", [False, True], ids=["values_off", "values_go_off_after_the_claim"])
def test_a_drawing_of_a_stored_set_holds_both_rules(world, way, values_first):
    written, shown, said = way
    world.scope(values=values_first)
    name = world.keep(set_of(written.format(data=world.data)))
    made = world.render(name)
    claimed = world.claim(made["id"])
    drawn = titles(claimed["document"])[TABLE]
    assert drawn == shown if values_first else drawn.startswith(said), "the page draws the told title while Values are off"
    assert world.data not in json.dumps(claimed)
    world.finish(made["id"], claimed, closed(drawn))
    if values_first:
        assert shown in json.dumps(world.agent("get_render", id=made["id"])[0]), "control: raw with Values"
        world.scope(values=False)
    answers = [world.agent(tool, id=made["id"])[0] for tool in ("get_render", "wait_for_render", "cancel_render")]
    assert answers[0]["results"][0]["message"].startswith(f"'{said}") and answers[0]["status_why"].startswith(f"'{said}"), answers[0]
    holds_neither(world, shown, *answers, *([] if values_first else [made]))


def test_a_restricted_users_stored_set_is_still_one_the_dataset_stored(world, way):
    """The paths are cut from the document in hand, so the check no longer sees a set's name: whose text it is has to be said."""
    written, shown, said = way
    made = world.render(world.keep(set_of(written.format(data=world.data))))
    row = renders.read(world.app.config)["requests"][made["id"]]
    assert row["stored"] is True and row["withheld"]["panels"][0]["title"].startswith(said)
    assert made["panels"][0]["title"].startswith(said)


def test_a_set_the_agent_wrote_is_told_as_it_was_shown_to_the_user(world):
    """Its text is the agent's own: only the paths go, and the place of each is told."""
    made = world.render(set_of(f"{world.data}/b.zarr near {REAL}"))
    assert made["panels"][0]["title"] == f"b.zarr near {REAL}"
    assert sorted(f["path"] for f in made["findings"]) == [f"set.view.layout.panelConfigs.{p}.title" for p in (PLOT, TABLE)]


def test_a_drawing_and_the_proposal_of_the_same_stored_set_have_one_document(world, way):
    """The hash is taken of the cut document and never of a withheld form, so the two go together whether or not Values are on."""
    written, _, _ = way
    name = world.keep(set_of(written.format(data=world.data)))
    made = world.render(name)
    claimed = world.claim(made["id"])
    world.finish(made["id"], claimed, {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.0, "browser": "Chrome/1"})
    assert world.ok(set=name, render=made["id"])["status"] == "pending"


def test_the_recipe_goes_to_no_agent_and_the_document_to_one_with_values(world):
    from annzarro.headless.recipe import png_text
    from annzarro.server.agent import render_tools
    from annzarro.tests.agent.plotspec.test_review_probe_tool11_images import _recipe_png
    world.scope(values=True)
    made = world.render(world.keep(set_of(f"{world.data}/b.zarr near {REAL}")))
    claimed = world.claim(made["id"])
    world.finish(made["id"], claimed, {"ok": True, "state": "ready", "images": {"png": uri(_recipe_png(PLOT, claimed["document"]))}, "seconds": 1.0})

    def read():
        from annzarro.server.agent import store
        with world.app.app_context():
            grant = store.read(world.app.config)["grants"][world.gid]
            return render_tools.read_resource(world.app.config, world.user, grant, f"annzarro-render://{made['id']}/p0.png")[1]
    assert not png_text(read()) and REAL.encode() not in read()
    assert titles(world.agent("get_render", id=made["id"])[0]["results"][0]["panel_set"]["document"])[PLOT] == f"b.zarr near {REAL}"
    world.scope(values=False)
    assert not png_text(read()) and REAL.encode() not in read()
    assert "document" not in world.agent("get_render", id=made["id"])[0]["results"][0]["panel_set"]


# ---- what is said of the paths --------------------------------------------------------------------------------------------------------

def both_tools(world, name):
    proposed, is_error = world.propose(set=name)
    drawn = world.render(name)
    return (proposed, proposed["findings"]), (drawn, drawn.get("findings", []))


def test_the_place_of_a_cut_path_holds_no_key_of_a_stored_set(world):
    """A place is spelled with the set's keys, and a key can be a cell name: without Values the places in the set are told as one."""
    name = world.keep(set_of("UMAP", colorMap={f"near {REAL}": f"{world.data}/b.zarr"}))
    for answer, findings in both_tools(world, name):
        [found] = [f for f in findings if f["code"] == "path_left_out"]
        assert found["path"] == "set" and "1 of the set's texts" in found["message"], found
        holds_neither(world, REAL, answer)
    world.agent("cancel_render", id=drawing_of(world))
    world.scope(values=True)
    for answer, findings in both_tools(world, name):
        assert [f["path"] for f in findings if f["code"] == "path_left_out"] == [f"set.view.layout.panelConfigs.{PLOT}.colorMap.near {REAL}"], "control"


def drawing_of(world):
    return next(iter(renders.read(world.app.config)["requests"]))


def test_the_place_of_a_path_that_cannot_be_left_out_holds_no_key_of_a_stored_set(world):
    """The set is refused before it is checked, so no redaction of it was made."""
    name = world.keep(set_of("UMAP", colorMap={f"near {REAL}": {f"{world.data}/b.zarr": "#112233"}}))
    for answer, findings in both_tools(world, name):
        assert [(f["code"], f["path"]) for f in findings] == [("path_left", "set")]
        holds_neither(world, REAL, answer)
    world.scope(values=True)
    for answer, findings in both_tools(world, name):
        assert [f["path"] for f in findings] == [f"set.view.layout.panelConfigs.{PLOT}.colorMap.near {REAL}"], "control"


def test_the_agents_own_words_keep_their_place_beside_a_stored_set(world):
    made = world.ok(set=world.keep(set_of(f"{world.data}/b.zarr")), reason=f"As in {world.data}/notes.")
    assert [f["path"] for f in made["findings"] if f["code"] == "path_left_out"] == ["reason", "set"]


def test_an_error_of_the_check_holds_both_rules(world):
    """The check reads the cut document, and what it quotes of a stored set is told."""
    wanted = set_of("UMAP")
    wanted["view"]["layout"]["hierarchy"].append({"type": f"{world.data}/b.zarr near {REAL}"})
    for answer, findings in both_tools(world, world.keep(wanted)):
        assert [f["value"] for f in findings if f["code"] == "unknown_node_type"] == ["b.zarr near <cell name>"], answer
        holds_neither(world, REAL, answer)


# ---- a user restricted after the drawing was asked for ---------------------------------------------------------------------------------

@pytest.mark.parametrize("values_at_claim", [False, True], ids=["values_off", "values_go_off_after_the_claim"])
def test_a_drawing_asked_for_before_its_user_was_restricted_holds_both_rules(tmp_path, way, values_at_claim):
    """The withheld form was made of strings with their paths, and the page now gets them without: a text that lost a path is told as left out."""
    world = Both(tmp_path, restricted=False)
    world.scope(values=True)
    written, shown, _ = way
    title = written.format(data=world.data)
    made = world.render(world.keep(set_of(title)))
    assert titles(renders.document_of(world.app.config, made["id"]))[TABLE] == title, "control: stored with its path"
    restrict(world)
    world.scope(values=values_at_claim)
    claimed = world.claim(made["id"])
    drawn = titles(claimed["document"])[TABLE]
    assert drawn == (shown if values_at_claim else told.NO_TITLE) and world.data not in json.dumps(claimed)
    world.finish(made["id"], claimed, closed(drawn))
    world.scope(values=False)
    got = world.agent("get_render", id=made["id"])[0]
    assert got["results"][0]["message"] == f"'{told.NO_TITLE}' is closed, so its filter is not applied yet.", got
    holds_neither(world, shown, got["results"][0]["message"], got["results"][0]["notices"], got["status_why"])


def test_the_withheld_form_is_left_as_it_is_where_no_path_is_cut(world):
    held = {"pairs": {REAL: "<cell name>"}, "titles": {}}
    with world.app.app_context():
        assert page_text.withheld_as_shown("alice", set_of(f"near {REAL}"), held) is held
        assert page_text.withheld_as_shown(None, set_of(f"{world.data}/b.zarr"), held) is held
    assert grants.user_key("alice") == world.user
