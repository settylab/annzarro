"""One text means one dataset: what an agent is given under a text is the file the page opens under it (``datasets.resolve``)."""
import json
import os

import pytest
from flask import request

from annzarro.server import access, confinement
from annzarro.server.agent import datasets
from annzarro.tests.server import agent_keys


def make(path):
    path.mkdir(parents=True)
    (path / ".zgroup").write_text('{"zarr_format": 2}', encoding="utf-8")          # every zarr opens it; one of format 3 only zarr 3
    return path


def page_opens(app, text):
    """The real path the page's routes read for ``text``."""
    confinement.resolve_relative_dataset_paths()
    path = request.args["dataset_path"]
    return os.path.realpath(path)


@pytest.fixture(scope="module")
def linked(tmp_path_factory):
    """The data folder has ``x.zarr`` and a link ``way`` to ``far/deep``; ``far`` has an ``x.zarr`` too."""
    from annzarro.tests.server.agent_helpers import make_world
    tmp = tmp_path_factory.mktemp("linked")
    app, data = make_world(tmp, agent={"connections": True}), tmp / "data"
    make(data / "x.zarr"), make(data / "far" / "x.zarr"), (data / "far" / "deep").mkdir()
    (data / "way").symlink_to(data / "far" / "deep", target_is_directory=True)
    return app, data


@pytest.mark.parametrize("text", ["x.zarr", "far/x.zarr", "way/../x.zarr", "./x.zarr", "far/../x.zarr", "far//x.zarr", "/x.zarr", "/way/../x.zarr"])
def test_a_text_gives_an_agent_what_the_page_opens(linked, text):
    app, data = linked
    text = f"{data}{text}" if text[0] == "/" else text
    with app.test_request_context("/api/v1/data/fingerprint", query_string={"dataset_path": text}):
        page = page_opens(app, text)
        assert os.path.exists(page) and datasets.resolve(app.config, None, text) == page
        grant, name = {"datasets": [text]}, os.path.relpath(page, data).replace(os.sep, "/")
        assert datasets.names(app.config, None, grant) == {text: name}, "and it is told by that one's name"
        assert datasets.in_grant(app.config, None, grant, name) == page


def test_a_name_a_restricted_user_was_shown_for_another_dataset_means_none(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    here = make(tmp_path / "data" / "lab" / "x.zarr")
    there = [make(tmp_path / "data" / side / "lab" / "x.zarr") for side in ("one", "two")]
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "store", str(here), actor="root")
    access.add_grant(app.config, "bob", "dir", str(there[0].parent), actor="root")
    with app.app_context():
        assert datasets.resolve(app.config, "bob", "lab/x.zarr") == str(there[0])
        access.add_grant(app.config, "bob", "dir", str(there[1].parent), actor="root")          # now the two are told apart by a longer name
        assert datasets.resolve(app.config, "bob", "one/lab/x.zarr") == str(there[0])
        assert datasets.resolve(app.config, "bob", "lab/x.zarr") is None, "the page says that it is not there"
        assert datasets.resolve(app.config, "bob", str(here)) == str(here), "AnnZarro's own record of it is a path"


def test_a_data_folder_written_with_a_way_back_behind_a_link_is_the_one_the_page_reads(tmp_path):
    from annzarro.tests.server.agent_helpers import make_world
    app = make_world(tmp_path, agent={"connections": True})
    near, far = (make(folder / "data" / "x.zarr") for folder in (tmp_path, tmp_path / "far"))
    (tmp_path / "far" / "deep").mkdir()
    (tmp_path / "way").symlink_to(tmp_path / "far" / "deep", target_is_directory=True)
    app.config["data_dir"] = f"{tmp_path}/way/../data"
    with app.test_request_context("/api/v1/data/fingerprint", query_string={"dataset_path": "x.zarr"}):
        there = far if os.sep == "/" else near          # Windows takes a ".." back in the text, before it looks at a link
        assert page_opens(app, "x.zarr") == str(there) == datasets.resolve(app.config, None, "x.zarr")


def told(app, user, grant):
    return {name: datasets.named_in_grant(app.config, user, grant, name) for name in datasets.names(app.config, user, grant).values()}


def test_a_name_an_agent_was_told_never_passes_to_another_dataset_when_a_folder_is_added(tmp_path, monkeypatch):
    from annzarro.tests.server.agent_helpers import make_world
    app = make_world(tmp_path, agent={"connections": True})
    one, two = (make(tmp_path / side / "lab" / "x.zarr") for side in ("one", "two"))
    roots = [str(tmp_path / "data"), str(tmp_path / "two" / "lab"), str(tmp_path / "one")]
    monkeypatch.setattr(confinement, "allowed_roots", lambda config: list(roots))
    with app.app_context():
        grant = {"datasets": [str(one), str(two)]}
        grant["called"] = datasets.names(app.config, None, grant)
        before = told(app, None, grant)
        assert before == {"one/lab/x.zarr": str(one), "lab/x.zarr": str(two)}
        roots.insert(0, str(tmp_path / "one" / "lab"))
        assert told(app, None, grant) == before
        three = make(tmp_path / "one" / "lab" / "more" / "x.zarr")
        added = {**grant, "datasets": [*grant["datasets"], str(three)]}
        assert told(app, None, added) == {**before, "lab/more/x.zarr": str(three)}


def test_a_name_an_agent_was_told_never_passes_to_another_dataset_when_a_folder_is_taken_back(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    one, two = (make(tmp_path / "data" / side / "lab" / "x.zarr") for side in ("one", "two"))
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "dir", str(one.parent), actor="root")
    with app.app_context():
        grant = {"datasets": [str(one)]}
        grant["called"] = datasets.names(app.config, "bob", grant)
        assert told(app, "bob", grant) == {"lab/x.zarr": str(one)}
        access.add_grant(app.config, "bob", "dir", str(two.parent), actor="root")
        grant["datasets"].append(str(two))
        grant["called"] = {**grant["called"], str(two): datasets.names(app.config, "bob", grant)[str(two)]}
        assert access.remove_grant(app.config, "bob", str(one.parent))
        assert datasets.named_in_grant(app.config, "bob", grant, "lab/x.zarr") is None, "it was the first one's name"
        assert datasets.named_in_grant(app.config, "bob", grant, grant["called"][str(two)]) == str(two)


@pytest.mark.parametrize("now", ["another file", "the same file, written anew"])
def test_what_waits_ends_when_the_datasets_link_is_pointed_at_another_file(tmp_path, monkeypatch, now):
    import shutil
    from annzarro.server.agent import proposals, renders
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.rich_store import make_rich_store
    from annzarro.tests.server.test_agent_proposals import doc
    from annzarro.tests.server.test_agent_told_names import ask
    tmp_path = tmp_path / ("d" * max(1, 90 - len(str(tmp_path / "data")) - 1))          # so long that a sentence holds only the beginning of the link's path
    tmp_path.mkdir()
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent={"connections": True})
    data = tmp_path / "data"
    old, new = (make_rich_store(data / f"{name}.zarr", zarr2=True) and data / f"{name}.zarr" for name in ("old", "new"))
    link = data / "current.zarr"
    link.symlink_to(old, target_is_directory=True)
    tab = Tab(app, "a")
    agent, _, _ = connected(app, tab, datasets=["current.zarr"])
    propose = {"dataset": "current.zarr", "set": doc(), "mode": "replace", "description": "Two.", "reason": "To see."}
    pid, rid = ask(agent, "propose_view", **propose)["proposal"], ask(agent, "render", dataset="current.zarr", set=doc(), reason="To see.")["id"]
    ends = now == "another file"
    if ends:
        link.unlink()
        link.symlink_to(new, target_is_directory=True)
    else:
        shutil.rmtree(old)
        make_rich_store(old, zarr2=True)
    assert tab.get("state").status_code == 200
    rows = proposals.read(app.config)["proposals"][pid], renders.read(app.config)["requests"][rid]
    why = "Another file lies at the dataset's place now."
    assert [(r["status"], r["why"]) for r in rows] == ([("withdrawn", why), ("declined", why)] if ends else [("pending", None), ("queued", "")])
    state = tab.poll()

    def written(text):
        return json.dumps(text, ensure_ascii=False)[1:-1]
    said = json.dumps(state, ensure_ascii=False)
    for text in (str(link), *(row["dataset_text"] for row in state["activity_tail"] if row.get("dataset_text"))):
        said = said.replace(written(text), "")          # the second as far as a sentence holds it: the page puts the name in its place
    assert not [text for text in (str(data), "old.zarr", "new.zarr") if written(text) in said], "the page is not told where the file is"
    ask(agent, "describe_dataset", dataset="current.zarr")
    assert ask(agent, "propose_view", **propose)["status"] == "pending", "the agent goes on with what lies there now"


def test_an_old_grant_with_one_name_for_two_datasets_tells_them_apart(tmp_path):
    from annzarro.tests.server.agent_helpers import make_world
    app = make_world(tmp_path, agent={"connections": True})
    one, two = (str(make(tmp_path / "data" / side / "x.zarr")) for side in ("one", "two"))
    grant = {"datasets": [one, two], "called": {one: "x.zarr", two: "x.zarr"}}
    with app.app_context():
        assert told(app, None, grant) == {"x.zarr": one, "two/x.zarr": two}


@pytest.mark.parametrize("way", ["given now", "given by an earlier version"])
def test_a_dataset_given_by_a_short_name_never_becomes_another_one_when_the_user_is_restricted(tmp_path, monkeypatch, way):
    from annzarro.agent import wire
    from annzarro.server.agent import proposals, renders, store, views
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.rich_store import make_rich_store
    from annzarro.tests.server.test_agent_proposals import doc
    from annzarro.tests.server.test_agent_told_names import ask
    from annzarro.tests.server.agent_helpers import upload
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    first, other = (tmp_path / "data" / side / "x.zarr" for side in ("lab", "one/lab"))
    for path in (first, other):
        make_rich_store(path, zarr2=True)
    tab, name = Tab(app, "a", "bob"), "lab/x.zarr"
    agent, gid, _ = connected(app, tab, datasets=[name])
    if way == "given now":
        assert store.read(app.config)["grants"][gid]["datasets"] == [str(first)]
        assert tab.row(gid)["datasets"] == [str(first)] and strict_names(tab)[str(first)] == name, "the page shows the name as before"
        assert tab.post(f"grants/{gid}/scope", {"dataset": name, "images": "on", "version": tab.row(gid)["version"]}).status_code == 200
        assert tab.post(f"grants/{gid}/scope", {"see_view": True, "version": tab.row(gid)["version"]}).status_code == 200
        reply = tab.put("view", upload(name, page=tab.load))
        assert reply.status_code == 200, reply.get_data()
        assert ask(agent, "get_view")["dataset"] == name
        assert [v["dataset"] for v in views._read(app.config, "user:bob").values()] == [str(first)]
    else:
        def shorten(data):
            grant = data["grants"][gid]
            grant.update(datasets=[name], called={name: name}, scopes={name: next(iter(grant["scopes"].values()))})
        store.update(app.config, shorten)
        ask(agent, "describe_dataset", dataset=name)          # for everybody who is not restricted it goes on
    pid = ask(agent, "propose_view", dataset=name, set=doc(), mode="replace", description="Two.", reason="To see.")["proposal"]
    rid = ask(agent, "render", dataset=name, set=doc(), reason="To see.")["id"]
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "dir", str(other.parent), actor="root")
    said = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "describe_dataset", "arguments": {"dataset": name}}}).get_json()["result"]
    assert said["isError"] and said["structuredContent"]["message"] == datasets.UNREADABLE.sentence
    state = tab.get("state")
    assert state.status_code == 200 and str(tmp_path) not in state.get_data(as_text=True), "a restricted user is told no whole path"
    assert proposals.read(app.config)["proposals"][pid]["status"] == "withdrawn"
    assert renders.read(app.config)["requests"][rid]["status"] == "declined"
    if way == "given now":
        assert ask(agent, "get_view")["dataset"] is None


def strict_names(tab):
    return tab.get("state").get_json()["dataset_names"]


def test_a_name_that_is_told_of_one_dataset_and_shown_of_another_stays_the_first_ones(tmp_path, monkeypatch):
    """The administrator puts ``more`` in the place of ``more/lab``: the page calls the first one ``more/lab/x.zarr`` now, and the data folder's
    ``lab/x.zarr``, which was the first one's name."""
    from annzarro.tests.server.agent_helpers import make_world
    app = make_world(tmp_path, agent={"connections": True})
    first, other = make(tmp_path / "more" / "lab" / "x.zarr"), make(tmp_path / "data" / "lab" / "x.zarr")
    roots = [str(tmp_path / "data"), str(tmp_path / "more" / "lab")]
    monkeypatch.setattr(confinement, "allowed_roots", lambda config: list(roots))
    with app.app_context():
        grant = {"datasets": [str(first), str(other)]}
        grant["called"] = datasets.names(app.config, None, grant)
        assert told(app, None, grant) == {"lab/x.zarr": str(first), "lab/x.zarr (2)": str(other)}
        roots[1] = str(tmp_path / "more")
        assert datasets.shown(app.config, None, grant["datasets"])[str(other)] == "lab/x.zarr", "control: the page's name of the other one"
        assert told(app, None, grant) == {"lab/x.zarr": str(first), "lab/x.zarr (2)": str(other)}
        assert datasets.named_in_grant(app.config, None, grant, "more/lab/x.zarr") == str(first), "the page's name of it, never told of another"
        first.rename(first.with_name("gone"))
        assert datasets.named_in_grant(app.config, None, grant, "lab/x.zarr") is None, "nor when the first one cannot be opened any more"


def test_a_name_told_only_while_the_user_was_restricted_is_never_another_datasets_later(tmp_path, monkeypatch):
    from annzarro.server.agent import store
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.rich_store import make_rich_store
    from annzarro.tests.server.test_agent_told_names import ask
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    first = tmp_path / "data" / "study" / "a.zarr"
    make_rich_store(first, zarr2=True)
    tab = Tab(app, "a", "bob")
    agent, gid, _ = connected(app, tab, datasets=["study/a.zarr"])
    assert ask(agent, "whoami")["datasets"] == ["study/a.zarr"]
    assert "once_called" not in store.read(app.config)["grants"][gid], "the name of Allow is not noted once more"
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "store", str(first), actor="root")
    said = ask(agent, "whoami")
    assert said["datasets"] == list(said["scopes"]) == ["a.zarr"], "the folder above is not told any more"
    assert ask(agent, "describe_dataset", dataset="a.zarr")["dataset"] == "a.zarr"
    assert ask(agent, "describe_dataset", dataset="study/a.zarr")["dataset"] == "a.zarr", "the agent may still say the name of before"
    assert store.read(app.config)["grants"][gid]["once_called"] == {"a.zarr": str(first)}
    access.set_restricted(app.config, "bob", False)
    assert ask(agent, "whoami")["datasets"] == ["study/a.zarr"]
    assert tab.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "add": True, "version": tab.row(gid)["version"]}).status_code == 200
    assert ask(agent, "whoami")["datasets"] == ["a.zarr (2)", "study/a.zarr"]
    grant = store.read(app.config)["grants"][gid]
    with app.app_context():
        assert datasets.named_in_grant(app.config, "bob", grant, "a.zarr (2)") == str(tmp_path / "data" / "a.zarr")
        assert datasets.named_in_grant(app.config, "bob", grant, "a.zarr") == str(first), "it was the first one's name for a while"


def test_a_grant_of_an_earlier_version_with_a_short_name_goes_on_working(tmp_path, monkeypatch):
    """Rights, a drawing, a proposal and the view, for a user who is not restricted."""
    from annzarro.server.agent import store
    from annzarro.tests.server.agent_helpers import upload
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.test_agent_proposals import doc
    from annzarro.tests.server.test_agent_told_names import ask
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent={"connections": True, "values": True})
    tab = Tab(app, "a")
    agent, gid, _ = connected(app, tab, datasets=["a.zarr"])

    def shorten(data):
        grant = data["grants"][gid]
        grant.update(datasets=["a.zarr"], called={"a.zarr": "a.zarr"}, scopes={"a.zarr": next(iter(grant["scopes"].values()))})
    store.update(app.config, shorten)
    whole = str(tmp_path / "data" / "a.zarr")
    for sent in ("a.zarr", whole):
        assert tab.post(f"grants/{gid}/scope", {"dataset": sent, "values": True, "version": tab.row(gid)["version"]}).status_code == 200
    drawn = ask(agent, "render", dataset="a.zarr", set=doc(), reason="To see.", formats=["png", "svg"])
    assert drawn["status"] == "waiting_for_user"
    assert tab.post(f"renders/{drawn['id']}/consent").status_code == 200
    assert tab.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "on", "version": tab.row(gid)["version"]}).status_code == 200
    assert ask(agent, "whoami")["scopes"] == {"a.zarr": {"images": "on", "values": True}}
    assert ask(agent, "propose_view", dataset="a.zarr", set=doc(), mode="replace", description="Two.", reason="To see.")["status"] == "pending"
    for sent in ("a.zarr", whole):
        assert tab.put("view", upload(sent, page=tab.load)).status_code == 200
        assert ask(agent, "get_view")["dataset"] == "a.zarr"


def test_a_data_folder_given_as_a_dot_leaves_no_mark_in_what_a_grant_keeps(tmp_path, monkeypatch):
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.test_agent_told_names import ask
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent={"connections": True})
    monkeypatch.chdir(tmp_path / "data")
    app.config["data_dir"] = "."
    whole, tab = str(tmp_path / "data" / "a.zarr"), Tab(app, "a")
    agent, gid, _ = connected(app, tab, datasets=["./a.zarr", whole, "a.zarr", f"{tmp_path}//data/./a.zarr"])
    assert tab.row(gid)["datasets"] == [whole] and strict_names(tab)[whole] == "a.zarr"
    for sent in ("./a.zarr", whole):
        reply = tab.post(f"grants/{gid}/scope", {"dataset": sent, "images": "on" if sent == whole else "off", "version": tab.row(gid)["version"]})
        assert reply.status_code == 200, reply.get_data()
    assert tab.row(gid)["scopes"] == {whole: {"images": "on", "values": False, "apart": True}}
    assert ask(agent, "whoami")["datasets"] == ["a.zarr"]


def test_no_two_datasets_are_shown_by_one_name_whatever_the_order(tmp_path, monkeypatch):
    """``data/lab/x.zarr`` is the first one's name from the start, and what the second would be lengthened to."""
    import itertools
    from annzarro.tests.server.agent_helpers import make_world
    app = make_world(tmp_path, agent={"connections": True})
    three = [str(make(tmp_path / path)) for path in ("data/data/lab/x.zarr", "data/lab/x.zarr", "m2/lab/x.zarr")]
    monkeypatch.setattr(confinement, "allowed_roots", lambda config: [str(tmp_path / "data"), str(tmp_path / "m2" / "lab")])
    with app.app_context():
        said = [datasets.shown(app.config, None, list(order)) for order in itertools.permutations(three)]
        assert len(set(said[0].values())) == 3 and all(one == said[0] for one in said), said[0]
        grant = {"datasets": three}
        grant["called"] = datasets.names(app.config, None, grant)
        assert sorted(told(app, None, grant).values()) == sorted(three)
        for stored, name in said[0].items():
            assert datasets.named_in_grant(app.config, None, grant, name) == stored, "each name on the page, too"


@pytest.mark.parametrize("cwd,data_dir", [("data", "."), ("", "data"), ("", "./data"), ("", "../HERE/data")])
def test_a_dataset_is_given_as_the_page_lists_it_where_the_data_folder_is_a_relative_path(tmp_path, monkeypatch, cwd, data_dir):
    """``annzarro start --data-dir data``: the page's list spells a dataset ``data/lab/x.zarr``, from the server's working directory."""
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.rich_store import make_rich_store
    from annzarro.tests.server.test_agent_told_names import ask
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent={"connections": True})
    real = tmp_path / "data" / "lab" / "x.zarr"
    make_rich_store(real, zarr2=True)
    monkeypatch.chdir(tmp_path / cwd)
    data_dir = data_dir.replace("HERE", tmp_path.name)          # the folder it is started in, named from the one above
    app.config["data_dir"] = data_dir
    tab = Tab(app, "a")
    listed = [d["path"] for d in tab.client.get("/api/v1/datasets/search?q=lab").get_json()["results"]]
    assert listed == [os.path.join(data_dir, "lab", "x.zarr")]
    agent, gid, _ = connected(app, tab, datasets=listed)
    [kept] = tab.row(gid)["datasets"]
    assert os.path.isabs(kept) and os.path.realpath(kept) == str(real)
    assert ask(agent, "describe_dataset", dataset="lab/x.zarr")["dataset"] == "lab/x.zarr"


def test_a_short_name_an_earlier_version_kept_is_never_looked_for_outside_the_data_folder(tmp_path, monkeypatch):
    from annzarro.tests.server.agent_helpers import make_world
    app = make_world(tmp_path, agent={"connections": True})
    make(tmp_path / "data" / "sub" / "x.zarr")
    monkeypatch.chdir(tmp_path / "data" / "sub")
    with app.app_context():
        assert datasets.resolve(app.config, None, "x.zarr") == str(tmp_path / "data" / "sub" / "x.zarr"), "as the page opens it"
        assert datasets.named_in_grant(app.config, None, {"datasets": ["x.zarr"]}, "x.zarr") is None


@pytest.mark.parametrize("who", ["anyone", "a confined server", "a restricted user"])
def test_a_path_from_the_working_directory_counts_only_where_the_page_reads_it_and_the_data_folder_comes_first(tmp_path, monkeypatch, who):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=who == "a restricted user", agent={"connections": True})
    here = make(tmp_path / "data" / "lab" / "x.zarr")
    monkeypatch.chdir(tmp_path)
    app.config["data_dir"] = "data"
    user = "bob" if who == "a restricted user" else None
    if user:
        access.set_restricted(app.config, user, True)
        access.add_grant(app.config, user, "dir", str(here.parent), actor="root")
    monkeypatch.setattr(confinement, "is_confined", lambda config: who == "a confined server")
    with app.app_context():
        assert datasets.resolve(app.config, user, "data/lab/x.zarr") == (str(here) if who == "anyone" else None)
        both = make(tmp_path / "data" / "data" / "lab" / "x.zarr")          # now the text names one below the data folder too
        if user:
            return
        with app.test_request_context("/api/v1/data/fingerprint", query_string={"dataset_path": "data/lab/x.zarr"}):
            assert page_opens(app, "data/lab/x.zarr") == str(both) == datasets.resolve(app.config, None, "data/lab/x.zarr")


def test_an_agents_row_says_what_the_agent_calls_a_dataset_where_the_page_says_it_otherwise(tmp_path, monkeypatch):
    """The administrator puts ``more`` in the place of ``more/lab``: the page says ``more/lab/x.zarr`` from then on, the agent keeps its name."""
    from annzarro.server.agent import store
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.rich_store import make_rich_store
    from annzarro.tests.server.test_agent_told_names import ask
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent={"connections": True})
    first, other = str(tmp_path / "more" / "lab" / "x.zarr"), str(tmp_path / "data" / "lab" / "x.zarr")
    for path in (first, other):
        make_rich_store(path, zarr2=True)
    roots = [str(tmp_path / "data"), str(tmp_path / "more" / "lab")]
    monkeypatch.setattr(confinement, "allowed_roots", lambda config: list(roots))
    tab = Tab(app, "a")
    agent, gid, _ = connected(app, tab, datasets=[first])
    assert tab.row(gid)["agent_calls"] == {}, "one name for both"
    roots[1] = str(tmp_path / "more")
    reply = tab.post(f"grants/{gid}/scope", {"dataset": other, "add": True, "version": tab.row(gid)["version"]})
    assert reply.status_code == 200, reply.get_data()
    row, names = tab.row(gid), strict_names(tab)
    assert (names[first], names[other]) == ("more/lab/x.zarr", "lab/x.zarr")
    assert row["agent_calls"] == {first: "lab/x.zarr", other: "lab/x.zarr (2)"}
    paused = tab.post("pause-all", {"paused": True}).get_json()["grants"]
    assert [reply.get_json()["agent_calls"], *(g["agent_calls"] for g in paused)] == [row["agent_calls"]] * 2, "every answer with a row says it"
    assert tab.post("pause-all", {"paused": False, "version": tab.get("state").get_json()["version"]}).status_code == 200
    assert sorted(ask(agent, "whoami")["datasets"]) == sorted(row["agent_calls"].values())
    with app.app_context():
        grant = store.read(app.config)["grants"][gid]
        assert {name: datasets.named_in_grant(app.config, None, grant, name) for name in row["agent_calls"].values()} \
            == {name: path for path, name in row["agent_calls"].items()}


def test_a_restricted_users_row_says_no_more_of_the_agents_names_than_the_page_shows(tmp_path, monkeypatch):
    """Two granted folders of one name are told apart by the folder above, on the page. The agent keeps the short name it was told before."""
    from annzarro.tests.server.agent_keys import Tab, connected
    from annzarro.tests.server.rich_store import make_rich_store
    from annzarro.tests.server.test_agent_told_names import ask
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    one, two = (tmp_path / "data" / "SECRETPARENT" / side / "lab" for side in ("one", "two"))
    for folder in (one, two):
        make_rich_store(folder / "x.zarr", zarr2=True)
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "dir", str(two), actor="root")
    tab = Tab(app, "a", "bob")
    agent, gid, _ = connected(app, tab, datasets=["lab/x.zarr"])
    assert tab.row(gid)["agent_calls"] == {}
    access.add_grant(app.config, "bob", "dir", str(one), actor="root")
    reply = tab.post(f"grants/{gid}/scope", {"dataset": "one/lab/x.zarr", "add": True, "version": tab.row(gid)["version"]})
    assert reply.status_code == 200, reply.get_data()
    row = tab.row(gid)
    assert row["datasets"] == ["two/lab/x.zarr", "one/lab/x.zarr"] and row["agent_calls"] == {"two/lab/x.zarr": "lab/x.zarr"}
    assert "SECRET" not in tab.get("state").get_data(as_text=True) + reply.get_data(as_text=True)
    assert sorted(ask(agent, "whoami")["datasets"]) == ["lab/x.zarr", "one/lab/x.zarr"]


@pytest.mark.parametrize("restricted", [False, True], ids=["an ordinary user", "a restricted user"])
def test_the_state_is_told_anew_when_the_folders_change_that_name_a_dataset(tmp_path, monkeypatch, restricted):
    from annzarro.tests.server.agent_keys import Tab, connected
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=restricted, agent={"connections": True})
    path = make(tmp_path / ("data" if restricted else "more") / "lab" / "x.zarr")
    roots = [str(tmp_path / "data"), str(path.parent)]
    if restricted:
        access.set_restricted(app.config, "bob", True)
        access.add_grant(app.config, "bob", "store", str(path), actor="root")
    else:
        monkeypatch.setattr(confinement, "allowed_roots", lambda config: list(roots))
    tab = Tab(app, "a", "bob" if restricted else None)
    _, gid, _ = connected(app, tab, datasets=["x.zarr" if restricted else str(path)])
    first = tab.get("state")
    same = tab.get("state", headers={"If-None-Match": first.headers["ETag"]})
    assert same.status_code == 304
    if restricted:
        access.add_grant(app.config, "bob", "dir", str(path.parent.parent), actor="root")
    else:
        roots[1] = str(tmp_path / "more")
    then = tab.get("state", headers={"If-None-Match": first.headers["ETag"]})
    assert then.status_code == 200
    if not restricted:
        assert [list(reply.get_json()["dataset_names"].values()) for reply in (first, then)] == [["lab/x.zarr"], ["more/lab/x.zarr"]]


@pytest.mark.parametrize("restricted", [False, True], ids=["an ordinary user", "restricted since"])
def test_activity_names_a_dataset_by_its_whole_path_however_long_that_is(tmp_path, monkeypatch, restricted):
    """Two paths of some 400 characters that differ near their end. The sentence holds one shortened; what the page calls it is worked out from
    the whole one."""
    from annzarro.server.agent import activity
    from annzarro.tests.server.agent_keys import Tab
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    above = tmp_path.joinpath("data", *["SECRETPARENT" + "p" * 48] * 6)
    both = [str(make(above / side / "lab" / "x.zarr")) for side in ("one", "two")]
    assert all(380 < len(path) < 900 for path in both) and both[0][:300] == both[1][:300]
    with app.app_context():
        for path in both:
            activity.record(app.config, user="user:bob", action="agent.tool", agent="A", via="agent",
                            **activity.about(app.config, "user:bob", '"{agent}" looked at {dataset}.', path, agent="A"))
    if restricted:
        access.set_restricted(app.config, "bob", True)
        for path in both:
            access.add_grant(app.config, "bob", "dir", os.path.dirname(path), actor="root")
    tab = Tab(app, "a", "bob")
    state = tab.get("state").get_json()
    names = [state["dataset_names"][row["dataset"]] for row in state["activity_tail"] if "looked at" in row["text"]]
    assert len(set(names)) == 2 and all(name.endswith("lab/x.zarr") for name in names), names
    if restricted:
        assert set(names) == {"one/lab/x.zarr", "two/lab/x.zarr"}, "no folder above what they were granted"


@pytest.mark.parametrize("deep", [0, 6], ids=["a short path", "a path that is shortened"])
@pytest.mark.parametrize("granted", [True, False], ids=["still theirs", "no longer theirs"])
def test_old_lines_of_activity_are_told_to_a_user_restricted_since_as_they_may_see_the_dataset_now(tmp_path, monkeypatch, granted, deep):
    from annzarro.server.agent import activity
    from annzarro.tests.server.agent_keys import Tab
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    path = str(make(tmp_path.joinpath("data", "SECRETPARENT", *["SECRETPARENT" + "p" * 48] * deep, "one", "SECRETSIDE" if not granted else "lab", "x.zarr")))
    kept = [path, os.path.relpath(path, tmp_path / "data")]            # the second as an earlier version kept it
    with app.app_context():
        for text in kept:
            activity.record(app.config, user="user:bob", action="agent.tool", agent="A", via="agent",
                            **activity.about(app.config, "user:bob", '"{agent}" looked at {dataset}.', text, agent="A"))
    tab = Tab(app, "a", "bob")

    def lines():
        replies = [tab.get("state"), tab.get("activity")]
        rows = [[row for row in reply.get_json()[key] if "looked at" in row["text"]] for reply, key in zip(replies, ("activity_tail", "records"))]
        assert [len(found) for found in rows] == [2, 2]
        return replies, [row for found in rows for row in found]
    assert all("SECRETPARENT" in row["dataset"] for row in lines()[1]), "it was theirs to see then"
    access.set_restricted(app.config, "bob", True)
    if granted:
        access.add_grant(app.config, "bob", "dir", os.path.dirname(path), actor="root")
    replies, rows = lines()
    assert not any("SECRET" in reply.get_data(as_text=True) for reply in replies)
    if granted:
        assert {(row["text"], row["dataset"], row["dataset_text"]) for row in rows} == {('"A" looked at lab/x.zarr.', "lab/x.zarr", "lab/x.zarr")}
        assert all(reply.get_json()["dataset_names"]["lab/x.zarr"] == "lab/x.zarr" for reply in replies)
    else:
        assert {row["text"] for row in rows} == {'"A" looked at x.zarr, which you can no longer open.'} and not any("dataset" in row for row in rows)
