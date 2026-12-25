"""Paths are cut from a text before names are looked for in it and before it is shortened (``describe.without_paths``, set once for every tool call by
``tools.call``). A folder that holds a cell's name, a name that stands alone only once its folder is gone, and a path longer than a label are the
texts in which another order tells one of the two. Synthetic data only (cells ``cell_0000``..``cell_8999``)."""
import json
import os
import pathlib
import shutil
import sys
import tempfile

import pytest

from annzarro.agent import check, describe
from annzarro.agent.plotspec.redact import redactor
from annzarro.server import access
from annzarro.server.agent import datasets, limits, renders, told, tools
from annzarro.server.agent import guide_tools  # noqa: F401  (registers its tools)
from annzarro.tests.server.agent_helpers import Page
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_mcp import call, on_disk
from annzarro.tests.server.test_agent_page_text import restrict
from annzarro.tests.server.test_agent_paths_and_names import (  # noqa: F401
    PLOT, REAL, TABLE, Both, _unmetered, closed, set_of, titles, way)
from annzarro.tests.server.test_agent_proposals import World, doc

BASES = ["run_plain", "run_cell_0042"]
CHECKING = ["check_panel_set", "plot_spec", "render", "propose_view"]
WHO = pytest.mark.parametrize("restricted", [True, False], ids=["restricted", "unrestricted"])
MORE = {"render": {"reason": "x"}, "propose_view": {"mode": "replace", "description": "d", "reason": "r"}}


@pytest.fixture
def top():
    """A short folder: whether a path is longer than a label is the test's to say."""
    made = pathlib.Path(tempfile.mkdtemp(prefix="q", dir=pathlib.Path(tempfile.gettempdir()).anchor if os.name == "nt" else "/tmp"))
    yield made
    shutil.rmtree(made, ignore_errors=True)


def build(top, base, restricted=True):
    (top / base).mkdir()
    return Both(top / base, restricted=restricted)


def odd(text):
    """A set with a finding that quotes ``text``."""
    wanted = set_of("UMAP")
    wanted["view"]["layout"]["hierarchy"].append({"type": text})
    return wanted


def quoted(got):
    return [f.get("value") for f in got["findings"] if f["code"] == "unknown_node_type"]


# ---- a cell's name inside the name of a folder ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("base", BASES)
@WHO
@pytest.mark.parametrize("tool", CHECKING)
def test_a_finding_tells_no_folder_whatever_its_name_holds(top, base, restricted, tool):
    world = build(top, base, restricted)
    got, _ = world.agent(tool, dataset="a.zarr", set=world.keep(odd(f"{world.data}/b.zarr of it")), **MORE.get(tool, {}))
    assert quoted(got) == ["b.zarr of it"], got


@pytest.mark.parametrize("base", BASES)
@WHO
def test_the_title_of_a_drawing_tells_no_folder_whatever_its_name_holds(top, base, restricted):
    world = build(top, base, restricted)
    made = world.render(world.keep(set_of(f"{world.data}/b.zarr of it")))
    assert [p["title"] for p in made["panels"]] == ["b.zarr of it"] and top.name not in json.dumps(made)


@pytest.mark.parametrize("base", BASES)
def test_a_drawing_stored_before_the_restriction_tells_no_folder(top, base):
    world = build(top, base, False)
    made = world.render(world.keep(set_of(f"{world.data}/b.zarr of it")))
    restrict(world)
    claimed = world.claim(made["id"])
    world.finish(made["id"], claimed, closed(titles(claimed["document"])[TABLE]))
    got = world.agent("get_render", id=made["id"])[0]
    assert got["results"] and top.name not in json.dumps(got), got


# ---- a name that stands alone once its folder is gone --------------------------------------------------------------------------------------

@WHO
@pytest.mark.parametrize("tool", CHECKING)
def test_a_short_name_behind_a_folder_is_withheld_by_every_tool_alike(tmp_path, monkeypatch, restricted, tool):
    real = check.DatasetFacts.names
    monkeypatch.setattr(check.DatasetFacts, "names", lambda self, e: (set(real(self, e)) | {"A1"}) if e == "cells" else real(self, e))
    world = Both(tmp_path, restricted=restricted)
    got, _ = world.agent(tool, dataset="a.zarr", set=world.keep(odd(f"{world.data}/A1")), **MORE.get(tool, {}))
    assert quoted(got) == ["<cell name>"], got


@WHO
@pytest.mark.parametrize("tool", CHECKING)
def test_two_keys_that_are_one_without_their_path_hide_no_name(tmp_path, restricted, tool):
    """The names of a set are looked for in what is left of it: where two keys become one, what each of them holds is still looked at."""
    world = Both(tmp_path, restricted=restricted)
    wanted = odd(f"near {REAL}")
    wanted["view"]["layout"]["hierarchy"][-1]["type"] = {f"{world.data}/k": f"near {REAL}", "k": "v"}
    wanted["view"]["layout"]["panelConfigs"][PLOT]["colour"] = {f"{world.data}/k": f"near {REAL}", "k": "v"}
    got, _ = world.agent(tool, dataset="a.zarr", set=world.keep(wanted), **MORE.get(tool, {}))
    assert REAL not in json.dumps(got) and tmp_path.name not in json.dumps(got), got


# ---- a drawing around which the user's restriction changes -----------------------------------------------------------------------------------

@pytest.mark.parametrize("folder", ["", "/private_study/pub"], ids=["data", "a_granted_folder"])
def test_a_drawing_whose_user_is_restricted_at_the_claim_alone_tells_no_name(tmp_path, way, folder):      # noqa: F811
    """The page quotes the document it was given at the claim, so the upload is told by the form that belongs to that document."""
    world = Both(tmp_path, restricted=False)
    if folder:
        os.makedirs(world.data + folder)
    world.scope(values=True)
    written, shown, _ = way
    made = world.render(world.keep(set_of(written.format(data=world.data + folder))))
    restrict(world)
    if folder:
        access.add_grant(world.app.config, "alice", "dir", world.data + folder, actor="root")
    claimed = world.claim(made["id"])
    drawn = titles(claimed["document"])[TABLE]
    assert drawn == ("pub/" if folder else "") + shown, "control: the page is given the text without its path"
    access.set_restricted(world.app.config, "alice", False)
    world.finish(made["id"], claimed, closed(drawn))
    world.scope(values=False)
    message = world.agent("get_render", id=made["id"])[0]["results"][0]["message"]
    assert f"'{drawn}'" not in message and REAL not in message and "patient" not in message, message


def test_titles_are_chosen_before_paths_are_cut_where_a_page_takes_a_drawing(tmp_path):
    """A title that is a path again once its inner path is cut: told as left out, so the page can draw."""
    world = Both(tmp_path, restricted=False)
    root = sys.prefix
    first = root.index(os.sep, 1)
    made = world.render(world.keep(set_of(f"{root[:first]}/{root}/{root[first + 1:]}/b.zarr {REAL}")))
    restrict(world)
    claimed = world.claim(made["id"])
    assert titles(claimed["document"])[TABLE] == told.NO_TITLE
    assert renders.read(world.app.config)["requests"][made["id"]]["status"] == "claimed"


# ---- a path longer than a label, and the folders above a grant ------------------------------------------------------------------------------

@pytest.mark.parametrize("granted", ["before", "after"])
@pytest.mark.parametrize("folder", ["private_study", "private_study/" + "x" * 90], ids=["short", "long"])
@pytest.mark.parametrize("tool", ["whoami", "check_panel_set", "plot_spec"])
def test_the_folders_above_a_granted_dataset_are_not_told(top, folder, granted, tool):
    """alice is granted the dataset alone: what is above it is not hers to learn."""
    name = folder + "/a.zarr"
    (top / "data" / folder).mkdir(parents=True)
    make_rich_store(top / "data" / name, zarr2=True)
    world = World(top, auth=True, datasets=(name,))
    access.set_restricted(world.app.config, "alice", True)
    access.add_grant(world.app.config, "alice", "store", on_disk(world.app, name), actor="root")
    token = world.token
    if granted == "after":
        page = Page(world.app, "alice")
        token, gid = page.pair()
        reply = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False})
        assert reply.status_code == 200, reply.get_json()
    got, is_error = call(world.client, token, tool, {} if tool == "whoami" else {"dataset": "a.zarr", "set": doc()})
    assert not is_error, got
    assert "private_study" not in json.dumps(got), (got.get("dataset"), got.get("datasets"))


@pytest.mark.parametrize("values", [False, True], ids=["values_off", "values_on"])
@WHO
@pytest.mark.parametrize("tool", CHECKING)
def test_a_path_longer_than_a_label_is_cut_before_the_text_is_shortened(top, restricted, values, tool):
    world = build(top, "r" * 110, restricted)
    world.scope(values=values)
    got, _ = world.agent(tool, dataset="a.zarr", set=world.keep(odd(f"{world.data}/b.zarr of it")), **MORE.get(tool, {}))
    assert quoted(got) == ["b.zarr of it"], got


@pytest.mark.parametrize("values", [False, True], ids=["values_off", "values_on"])
@pytest.mark.parametrize("tool", CHECKING)
def test_a_text_that_names_a_file_of_the_user_tells_no_folder_above_the_grant(tmp_path, values, tool):
    """The user's grants, and not only the datasets of the agent: the page shows such a path from the granted folder down."""
    world = Both(tmp_path)
    os.makedirs(world.data + "/private_study/pub")
    access.add_grant(world.app.config, "alice", "dir", world.data + "/private_study/pub", actor="root")
    world.scope(values=values)
    got, _ = world.agent(tool, dataset="a.zarr", set=world.keep(odd(f"{world.data}/private_study/pub/b.zarr of it")), **MORE.get(tool, {}))
    assert quoted(got) == ["pub/b.zarr of it"], got


@pytest.mark.parametrize("tool", CHECKING)
def test_a_restricted_users_agent_is_told_no_folder_of_the_server_itself(tmp_path, tool):
    world = Both(tmp_path)
    got, _ = world.agent(tool, dataset="a.zarr", set=world.keep(odd(f"{sys.prefix}/b.zarr of it")), **MORE.get(tool, {}))
    assert quoted(got) == ["b.zarr of it"], got


# ---- what the user's page reports -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("values", [False, True], ids=["values_off", "values_on"])
@WHO
def test_what_a_page_reports_of_a_plot_tells_no_folder(top, restricted, values):
    """A sentence of the page can name a path the set does not hold; the folder holds a name the set does hold, and is longer than the sentence."""
    world = build(top, "run_cell_0042_" + "r" * 200, restricted)
    world.scope(values=values)
    name = world.keep(set_of(f"near {REAL}"))
    text = "x" * 250 + f" {world.data}/b.zarr could not be opened."
    body = {"ok": False, "state": "nodata", "message": text, "reason": text, "notices": [{"kind": "k", "level": "warning", "text": text}]}
    made = world.render(name)
    world.finish(made["id"], world.claim(made["id"]), body)
    got = [world.agent("get_render", id=made["id"])[0]]
    proposed = world.ok(set=name)["proposal"]
    assert world.result(proposed, "preview", {PLOT: body}).get_json() == {"kept": True}
    got.append(world.get(proposed))
    assert "b.zarr" in got[0]["results"][0]["message"] and "b.zarr" in json.dumps(got[1]["result"]), got
    assert top.name not in json.dumps(got) and "run_" not in json.dumps(got), got
    assert os.name == "nt" or "/tmp" not in json.dumps(got), got


def test_the_lines_that_make_a_figure_again_hold_no_path(tmp_path):
    """The set's name becomes a file name: spelled with dashes a path is no longer known for one."""
    world = Both(tmp_path, restricted=False)
    world.scope(values=True)
    made = world.render({**set_of("UMAP"), "name": f"{world.data}/fig"})
    world.finish(made["id"], world.claim(made["id"]), closed("UMAP"))
    [result] = world.agent("get_render", id=made["id"])[0]["results"]
    assert '"fig.json"' in result["python"], result["python"]


def test_the_user_is_shown_their_own_set_as_it_is(tmp_path):
    """The order is for what an agent is told: the card of a user who is shown paths keeps them."""
    world = Both(tmp_path, restricted=False)
    title = f"{world.data}/b.zarr of it"
    shown = title if len(title) <= 100 else title[:99] + "…"
    made = world.render(world.keep(set_of(title)))
    world.ok(set=world.keep(set_of(title)))
    state = world.page.get("state").get_json()
    assert [p["title"] for r in state["renders"] if r["id"] == made["id"] for p in r["panels"]] == [shown]
    assert {p["title"] for p in state["proposals"][0]["panels"]} == {shown}


# ---- every tool, and one that is added later ---------------------------------------------------------------------------------------------------

def _drawn(world, name):
    made = world.render(name)
    claimed = world.claim(made["id"])
    world.finish(made["id"], claimed, closed(titles(claimed["document"])[TABLE]))
    return made["id"]


def _previewed(world, name):
    made = world.ok(set=name)
    page = json.loads(world.page.get(f"proposals/{made['proposal']}").get_json()["document"])
    assert world.result(made["proposal"], "preview", {PLOT: closed(titles(page)[PLOT])}).get_json() == {"kept": True}
    return made["proposal"]


def _guide(world):
    world.app.config["agent"]["guides"] = True
    return {"dataset": "a.zarr", "title": "Colors", "controls": ["plot.options"], "texts": ["Open it."]}


def _seen(world, name):
    assert world.page.post(f"grants/{world.gid}/scope", {"see_view": True}).status_code == 200
    view = set_of(TITLE.format(data=world.data))["view"]
    reply = world.page.put("view", {"page": "0123456789abcdef", "dataset": on_disk(world.app, "a.zarr"), "view": view,
                                    "panels": {PLOT: closed(TITLE.format(data=world.data))}})
    assert reply.get_json() == {"kept": True}
    return {}


TITLE = "{data}/b.zarr near cell_0042"
#: For each tool, the arguments of a call that makes it tell of a set the dataset stores (or of the open view). A tool that is added has to be added
#: here, with a call that tells as much of the set as the tool can.
CALLS = {
    "pair": lambda world, name: {"code": "0000-0000-0000-0000", "name": "x"},
    "whoami": lambda world, name: {},
    "describe_dataset": lambda world, name: {"dataset": "a.zarr"},
    "panel_schema": lambda world, name: {"panel_type": name},
    "list_panel_sets": lambda world, name: {"dataset": "a.zarr"},
    "check_panel_set": lambda world, name: {"dataset": "a.zarr", "set": name},
    "plot_spec": lambda world, name: {"dataset": "a.zarr", "set": name},
    "get_view": _seen,
    "render": lambda world, name: {"dataset": "a.zarr", "set": name},
    "get_render": lambda world, name: {"id": _drawn(world, name)},
    "wait_for_render": lambda world, name: {"id": _drawn(world, name)},
    "cancel_render": lambda world, name: {"id": _drawn(world, name)},
    "propose_view": lambda world, name: {"dataset": "a.zarr", "set": name, **MORE["propose_view"]},
    "get_proposal": lambda world, name: {"proposal": _previewed(world, name)},
    "wait_for_decision": lambda world, name: {"proposal": _previewed(world, name)},
    "withdraw_proposal": lambda world, name: {"proposal": _previewed(world, name)},
    # neither takes a set: the most they tell is the dataset's name
    "propose_guide": lambda world, name: _guide(world),
    "get_guide": lambda world, name: {"guide": world.agent("propose_guide", **_guide(world))[0]["guide"]},
}
#: what the user's own view tells with their leave: its titles, which are told as they are
TELLS_NAMES = {"get_view"}


def holds_both_rules(world, tool, got):
    text = json.dumps(got, ensure_ascii=False)
    assert "run_" not in text and "/tmp" not in text, f"{tool} tells a folder of the server: {text[:3000]}"
    assert REAL not in text or tool in TELLS_NAMES, f"{tool} tells a cell's name: {text[:3000]}"


def test_every_tool_is_tried_below():
    assert set(CALLS) == set(tools.TOOLS), "a tool is new, or gone: say in CALLS how it is made to tell of a stored set"


@pytest.mark.parametrize("length", [0, 110], ids=["short_root", "long_root"])
@WHO
@pytest.mark.parametrize("tool", sorted(CALLS))
def test_every_tool_cuts_paths_then_withholds_names_then_shortens(top, monkeypatch, tool, restricted, length):
    from annzarro.server.agent import proposal_tools
    monkeypatch.setattr(proposal_tools, "WAIT_MAX_S", 0)
    world = build(top, "run_cell_0042_" + "r" * length, restricted)
    wanted = set_of(TITLE.format(data=world.data))
    wanted["view"]["layout"]["panelConfigs"][PLOT]["no_such_key"] = TITLE.format(data=world.data)
    args = CALLS[tool](world, world.keep(wanted))
    got, _ = world.agent(tool, **args)
    holds_both_rules(world, tool, got)


@pytest.mark.parametrize("values", [False, True], ids=["values_off", "values_on"])
@WHO
def test_a_tool_that_knows_nothing_of_the_order_keeps_it(top, monkeypatch, restricted, values):
    """A tool written later: it shortens a text, or withholds the names of one, with the functions every other tool uses, and says nothing of paths."""
    world = build(top, "run_cell_0042_" + "r" * 110, restricted)

    def later(ctx, args):
        text = TITLE.format(data=world.data)
        return {"shortened": describe.label(text), "escaped": describe.escaped(text), "cleaned": check.clean({"a": [text]}),
                "withheld": redactor([REAL])({text: [text]}), "alone": redactor(["b.zarr near cell_0042"])(text)}
    monkeypatch.setattr(tools, "TOOLS", dict(tools.TOOLS))
    monkeypatch.setattr(limits, "BUDGETS", dict(limits.BUDGETS))
    tools.register("later", later, "Later.", {}, budget="read", returns={})
    got, is_error = world.agent("later")
    assert not is_error, got
    said, hidden = "b.zarr near cell_0042", "b.zarr near <cell name>"
    assert got == {"shortened": said, "escaped": said, "cleaned": f'{{"a":["{said}"]}}', "withheld": {hidden: [hidden]}, "alone": "<cell name>"}


# ---- the one place ----------------------------------------------------------------------------------------------------------------------------------

def test_outside_a_call_no_text_is_changed():
    text = "/srv/data/b.zarr " + "x" * 200
    assert describe.cut_paths({"a": [text]}) == {"a": [text]} and describe.label(text) == describe.plain_label(text) == text[:99] + "…"


def test_the_cut_ends_with_the_call_and_one_in_another_holds_alone():
    with describe.without_paths(lambda text: text.replace("/srv/data/", "")):
        assert describe.label("/srv/data/a") == "a" and describe.cut_paths({"/srv/data/k": ("/srv/data/v", 1, None)}) == {"k": ["v", 1, None]}
        with describe.without_paths(lambda text: text.replace("/srv/", "")):
            assert describe.label("/srv/data/a") == "data/a"
        assert describe.label("/srv/data/a") == "a" and describe.plain_label("/srv/data/a") == "/srv/data/a"
    assert describe.label("/srv/data/a") == "/srv/data/a"


def test_two_keys_that_are_cut_to_one_stay_two():
    with describe.without_paths(lambda text: text.replace("/srv/data/", "")):
        assert describe.cut_paths({"/srv/data/k": 1, "k": 2, "/srv/data//srv/data/k": 3}) == {"k": 1, "k#2": 2, "k#3": 3}


def test_the_cut_of_a_call_is_made_once_and_only_for_a_text_that_can_hold_a_path(monkeypatch):
    made = []
    real = datasets._rewrites
    monkeypatch.setattr(datasets, "_rewrites", lambda *a: made.append(1) or real(*a))
    cut = datasets.path_cut({"data_dir": "/srv/data"}, None, {"datasets": ["/srv/data/a.zarr"]})
    assert cut("no path here") == "no path here" and not made
    assert [cut(t) for t in ("/srv/data/a.zarr", "/srv/data/b.zarr", "1/2")] == ["a.zarr", "b.zarr", "1/2"] and len(made) == 1
