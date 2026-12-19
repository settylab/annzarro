"""What a restricted user's page receives of an agent's document, texts and dataset names: one function cuts them before anything is
checked, hashed or kept (``page_text.as_shown``), and a name that two datasets bear is never taken for the first of them."""
import hashlib
import json
import sys

import pytest

from annzarro.server import access
from annzarro.server.agent import activity, datasets, limits, proposals, renders, store
from annzarro.tests.server.agent_helpers import Page, make_token, make_world, upload
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_mcp import call, on_disk
from annzarro.tests.server.test_agent_names import restricted_world
from annzarro.tests.server.test_agent_proposals import TILE, World, doc
from annzarro.tests.server.test_agent_renders import CLAIM, png, uri

CONSENT = {"selection": "deadbeef", "hosts": ["rest.example.org"]}


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


def restrict(world):
    access.set_restricted(world.app.config, "alice", True)
    access.add_grant(world.app.config, "alice", "store", on_disk(world.app, "a.zarr"), actor="root")


@pytest.fixture
def world(tmp_path):
    """alice, restricted to a.zarr, with an agent that may use it."""
    made = World(tmp_path, auth=True)
    restrict(made)
    return made


def strict(reply):
    """The reply as JSON in which no object holds one key twice."""
    def once(pairs):
        assert len({key for key, _ in pairs}) == len(pairs), [key for key, _ in pairs]
        return dict(pairs)
    text = reply.get_data(as_text=True)
    try:
        return json.loads(text, object_pairs_hook=once)
    except json.JSONDecodeError as error:
        problem = str(error)
    raise AssertionError(f"the reply is not JSON: {problem}")


def config_of(wanted, panel=TILE):
    return wanted["view"]["layout"]["panelConfigs"][panel]


def titled(title):
    wanted = doc()
    config_of(wanted)["title"] = title
    return wanted


def document_of(world, made):
    body = strict(world.page.get(f"proposals/{made['proposal']}"))
    assert hashlib.sha256(body["document"].encode("utf-8")).hexdigest() == made["sha256"] == body["sha256"]
    return json.loads(body["document"])


def render(world, wanted, reason="To look."):
    payload, is_error = call(world.client, world.token, "render", {"dataset": "a.zarr", "set": wanted, "reason": reason})
    assert not is_error, payload
    return payload


def consent_by_path(root):
    wanted = doc("gene-set-a")
    config_of(wanted, "gene-set-a").update({f"{root}/consent": CONSENT, f"{root}/autoUpdate": True})
    return wanted


# ---- a key is never cut --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("root", ["prefix", "data"])
def test_a_path_before_a_key_never_makes_it_the_users_own_key(world, root):
    root = sys.prefix if root == "prefix" else world.app.config["data_dir"]
    payload, is_error = world.propose(set=consent_by_path(root))
    assert is_error and payload["error"] == "check_failed", payload
    [found] = payload["findings"]
    assert (found["code"], found["path"]) == ("path_left", "set.view.layout.panelConfigs.gene-set-a")
    assert root not in json.dumps(payload) and strict(world.page.get("state"))["proposals"] == []


def test_a_path_before_a_key_never_makes_it_the_users_own_key_in_a_drawing(world):
    wanted = doc()
    config_of(wanted)[f"{sys.prefix}/consent"] = CONSENT
    made = render(world, wanted)
    assert made["status"] == "invalid" and made["findings"][0]["code"] == "path_left", made
    assert strict(world.page.get("state"))["renders"] == []


def test_a_text_that_is_a_path_again_once_one_is_cut_is_refused(world):
    root = sys.prefix
    first = root.index("/", 1)
    title = f"{root[:first]}/{root}/{root[first + 1:]}/b.zarr"          # the inner path goes, and its two ends are the path again
    payload, is_error = world.propose(set=titled(title))
    assert is_error and payload["error"] == "check_failed", payload
    assert [(f["code"], f["path"]) for f in payload["findings"]] == [("path_left", f"set.view.layout.panelConfigs.{TILE}.title")]


def test_a_reason_that_is_a_path_again_once_one_is_cut_is_refused(world):
    """The texts beside the set are held to the same end as the set: hiding them once more must change nothing."""
    root = sys.prefix
    first = root.index("/", 1)
    reason = f"as in {root[:first]}/{root}/{root[first + 1:]}/b.zarr"
    payload, is_error = world.propose(reason=reason)
    assert is_error and payload["error"] == "check_failed", payload
    assert [(f["code"], f["path"]) for f in payload["findings"]] == [("path_left", "reason")]
    made = render(world, doc(), reason=reason)
    assert made["status"] == "invalid" and [(f["code"], f["path"]) for f in made["findings"]] == [("path_left", "reason")], made


def test_a_drawing_queued_before_its_user_was_restricted_is_cut_when_it_is_claimed(tmp_path):
    world = World(tmp_path, auth=True)
    assert world.page.post(f"grants/{world.gid}/scope", {"dataset": "a.zarr", "images": "on"}).status_code == 200
    made = render(world, titled(f"from {world.app.config['data_dir']}/b.zarr"))
    restrict(world)
    reply = world.page.post(f"renders/{made['id']}/claim", {"kind": "same"})
    assert reply.status_code == 200 and config_of(strict(reply)["document"])["title"] == "from b.zarr"


def test_a_drawing_queued_before_its_user_was_restricted_ends_where_a_path_cannot_be_left_out(tmp_path):
    world = World(tmp_path, auth=True)
    assert world.page.post(f"grants/{world.gid}/scope", {"dataset": "a.zarr", "images": "on"}).status_code == 200
    wanted = doc()
    config_of(wanted)[f"{sys.prefix}/consent"] = CONSENT
    made = render(world, wanted)
    restrict(world)
    reply = world.page.post(f"renders/{made['id']}/claim", {"kind": "same"})
    assert (reply.status_code, strict(reply)) == (409, {"error": "path_left"})
    told = call(world.client, world.token, "get_render", {"id": made["id"]})[0]
    assert told["status"] == "failed" and told["status_why"].startswith("The set names a folder this user is not shown"), told
    assert not render(world, doc()).get("findings"), "the queue is free"


# ---- a value is cut, and the agent is told ----------------------------------------------------------------------------------------

def test_a_cut_value_is_told_with_its_place(world):
    data = world.app.config["data_dir"]
    wanted = doc(subset={"where": [{"col": "cell_type", "op": "==", "value": f"{data}/T"}]})
    made = world.ok(set=wanted, reason=f"As in {data}/notes.")
    assert document_of(world, made)["view"]["subset"]["where"][0]["value"] == "T"
    told = [f for f in made["findings"] if f["code"] == "path_left_out"]
    assert [f["path"] for f in told] == ["reason", "set.view.subset.where[0].value"] and data not in json.dumps(made)
    assert [f["code"] for f in world.ok(set=doc())["findings"]] == [], "nothing cut, nothing said"


@pytest.mark.parametrize("title", ["one\n{data}/b.zarr", 'say "{data}" here', "{data}", "a\t{data}/b.zarr and {data}\\"])
def test_the_page_gets_the_document_that_was_hashed_whatever_stands_beside_a_path(world, title):
    made = world.ok(set=titled(title.format(data=world.app.config["data_dir"])))
    document = document_of(world, made)
    assert world.app.config["data_dir"] not in json.dumps(document)
    assert [f["code"] for f in made["findings"]] == ["path_left_out"]


def test_a_text_that_is_only_a_path_is_refused(world):
    payload = world.refused("text_required", description=world.app.config["data_dir"])
    assert payload["message"].startswith("description holds nothing but a path")


def test_a_user_who_is_shown_paths_gets_the_document_as_it_was_written(tmp_path):
    world = World(tmp_path, auth=True)
    data = world.app.config["data_dir"]
    made = world.ok(set=titled(f"from {data}/b.zarr"), reason=f"See {data}.")
    assert config_of(document_of(world, made))["title"] == f"from {data}/b.zarr" and made["findings"] == []
    assert strict(world.page.get("state"))["proposals"][0]["reason"] == f"See {data}."


def test_a_text_with_a_path_before_a_quote_leaves_the_agents_state_readable(world):
    world.ok(reason=f'see {sys.prefix}" x')
    assert strict(world.page.get("state"))["proposals"][0]["reason"] == 'see " x'
    made = world.ok(reason=f'see {sys.prefix}" x', description=f'the folder "{world.app.config["data_dir"]}" is read')
    [card] = strict(world.page.get("state"))["proposals"]
    assert card["reason"] == 'see " x' and card["description"] == 'the folder "" is read'
    document_of(world, made)
    render(world, doc(), reason=f'see {sys.prefix}" x')
    assert strict(world.page.get("state"))["renders"][0]["why"] == 'see " x'


def test_a_drawings_reason_is_cut_before_it_is_shortened(world):
    """A path that stands across the 200th character: shortened first, its start is no path any more and stays."""
    root = sys.prefix
    made = render(world, doc(), reason="x" * (200 - len(root)) + f" {root}/b.zarr")
    assert [f["path"] for f in made["findings"]] == ["reason"]
    kept = renders.read(world.app.config)["requests"][made["id"]]["reason"]
    assert kept == "x" * (200 - len(root)) + " b.zarr"


def test_places_take_no_room_until_they_are_told(world):
    """Below a long key every value once held its own copy of the key."""
    import tracemalloc
    from annzarro.server.agent import page_text

    n = 32000
    document = {"k" * n: ["a"] * (n // 4)}
    tracemalloc.start()
    found = page_text._strings(document)
    size = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert len(found) == n // 4 + 1
    assert size < 200 * n, f"{size} bytes for {n} characters of key and {n // 4} values"          # chosen: it takes some 40 for each
    long = titled("x")
    config_of(long)["n" * 5000] = [f"{world.app.config['data_dir']}/b.zarr"] * 3
    told = [f for f in render(world, long).get("findings", []) if f["code"].startswith("path_left")]
    assert len(told) == 3 and all(len(f["path"]) <= page_text.PLACE_CHARS for f in told), told


# ---- a drawing and the proposal it goes with ----------------------------------------------------------------------------------------

def draw(world, monkeypatch, wanted):
    """A finished drawing of ``wanted``, made by the user's page."""
    assert world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "images": "on"}).status_code == 200
    rid = render(world, wanted)["id"]
    body = strict(world.page.post(f"renders/{rid}/claim", {"kind": "same"}))
    headers = {CLAIM: body["claim"]}
    image = {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.0, "browser": "Chrome/1"}
    assert world.page.put(f"renders/{rid}/panels/{TILE}", image, headers=headers).status_code == 200
    assert world.page.post(f"renders/{rid}/done", {}, headers=headers).status_code == 200
    return rid, body["document"]


def test_a_drawing_of_a_set_that_names_a_path_is_of_the_set_the_user_is_shown(world, monkeypatch):
    wanted = titled(f"from {world.app.config['data_dir']}/b.zarr")
    made = render(world, wanted)
    assert [(f["code"], f["path"]) for f in made.get("findings", [])] == [("path_left_out", f"set.view.layout.panelConfigs.{TILE}.title")]
    assert config_of(renders.document_of(world.app.config, made["id"]))["title"] == "from b.zarr"
    call(world.client, world.token, "cancel_render", {"id": made["id"]})
    rid, drawn = draw(world, monkeypatch, wanted)
    assert config_of(drawn)["title"] == "from b.zarr"
    assert world.ok(set=wanted, render=rid)["status"] == "pending"


def test_a_drawing_made_before_the_user_was_restricted_still_goes_with_its_proposal(tmp_path, monkeypatch):
    world = World(tmp_path, auth=True)
    wanted = titled(f"from {world.app.config['data_dir']}/b.zarr")
    rid, drawn = draw(world, monkeypatch, wanted)
    assert "b.zarr" in config_of(drawn)["title"]
    restrict(world)
    assert world.ok(set=wanted, render=rid)["status"] == "pending"


# ---- one name, two datasets --------------------------------------------------------------------------------------------------------

NAME = "a/pub/d.zarr"


def namesakes(tmp_path, *grants):
    """bob, restricted to ``grants``. With all three, ``x1/a/pub/d.zarr`` and ``y1/a/pub/d.zarr`` are both shown as ``a/pub/d.zarr``."""
    app = make_world(tmp_path, auth=True)
    for folder in ("x1/a/pub", "y1/a/pub", "z1/b/pub"):
        make_rich_store(tmp_path / "data" / folder / "d.zarr", zarr2=True)
    access.set_restricted(app.config, "bob", True)
    for folder in grants or ("x1/a", "y1/a/pub", "z1/b/pub"):
        access.add_grant(app.config, "bob", "dir", str(tmp_path / "data" / folder), actor="root")
    return app, Page(app, "bob"), [str(tmp_path / "data" / folder / "d.zarr") for folder in ("x1/a/pub", "y1/a/pub")]


def test_a_name_two_datasets_bear_is_refused_wherever_the_page_sends_it(tmp_path):
    app, page, (x, y) = namesakes(tmp_path)
    _, waiting = page.pair(name="One")
    _, gid = page.pair(name="Two")
    assert page.post(f"grants/{gid}/allow", {"datasets": ["b/pub/d.zarr"], "see_view": True}).status_code == 200
    before = store.read(app.config)["grants"]
    for reply, code, error in (
            (page.post(f"grants/{waiting}/allow", {"datasets": [NAME]}), 400, "bad_datasets"),
            (page.post(f"grants/{gid}/scope", {"dataset": NAME, "add": True}), 404, "not_found"),
            (page.post(f"grants/{gid}/scope", {"dataset": NAME, "images": "off"}), 404, "dataset_not_in_grant"),
            (page.put("view", upload(NAME)), 409, "no_view_grant")):
        assert (reply.status_code, reply.get_json().get("error")) == (code, error), reply.get_json()
        assert reply.get_json() == {"error": error, "next": datasets.NAMESAKES_PAGE}
    for text in (NAME, x, y):
        with app.app_context():
            assert datasets.resolve(app.config, "bob", text) is None
    assert {k: v["datasets"] for k, v in store.read(app.config)["grants"].items()} == {k: v["datasets"] for k, v in before.items()}
    missing = page.post(f"grants/{gid}/scope", {"dataset": "a/pub/none.zarr", "add": True})
    assert (missing.status_code, missing.get_json()) == (404, {"error": "not_found"})


def test_a_name_is_not_taken_for_another_dataset_that_is_shown_by_a_shorter_one(tmp_path):
    """x is granted by itself too, so it is shown as ``d.zarr``; ``a/pub/d.zarr`` is what the page calls y, and fits x as well."""
    app, page, (x, y) = namesakes(tmp_path)
    access.add_grant(app.config, "bob", "store", x, actor="root")
    with app.app_context():
        assert [access.display_path("bob", path) for path in (x, y)] == ["d.zarr", NAME]
    _, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": [NAME]}).status_code == 400
    assert page.post(f"grants/{gid}/allow", {"datasets": ["d.zarr"]}).status_code == 200
    assert store.read(app.config)["grants"][gid]["datasets"] == [x]


def test_a_dataset_that_gets_a_namesake_is_no_longer_drawn_or_proposed(tmp_path):
    """The page opens a dataset by the name it is shown, so a drawing of the one would be a picture of the other."""
    app, page, (x, y) = namesakes(tmp_path, "y1/a/pub", "z1/b/pub")
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": [NAME]}).status_code == 200
    assert store.read(app.config)["grants"][gid]["datasets"] == [y]
    assert page.post(f"grants/{gid}/scope", {"dataset": NAME, "images": "on"}).status_code == 200
    client, args = app.test_client(), {"dataset": NAME, "set": doc()}
    made, is_error = call(client, token, "render", args)
    assert not is_error, made
    access.add_grant(app.config, "bob", "dir", str(tmp_path / "data" / "x1" / "a"), actor="root")
    claim = page.post(f"renders/{made['id']}/claim", {"kind": "same"})
    assert (claim.status_code, claim.get_json()) == (409, {"error": "not_waiting"}), "it ended as for any dataset the user cannot read"
    for tool, more in (("describe_dataset", {}), ("render", {"set": doc()}),
                       ("propose_view", {"set": doc(), "mode": "add", "description": "D", "reason": "R"})):
        payload, is_error = call(client, token, tool, {"dataset": NAME, **more})
        assert is_error and (payload["error"], payload.get("next")) == ("not_in_scope", datasets.NAMESAKES_AGENT), payload
    other, is_error = call(client, token, "describe_dataset", {"dataset": "b/pub/d.zarr"})
    assert is_error and "next" not in other


def test_a_dataset_the_user_cannot_read_gets_no_word_of_a_namesake(tmp_path):
    app, page, (x, y) = namesakes(tmp_path, "y1/a/pub", "z1/b/pub")
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": [NAME]}).status_code == 200
    access.remove_grant(app.config, "bob", str(tmp_path / "data" / "y1" / "a" / "pub"))
    client = app.test_client()
    for name in (NAME, "d.zarr", y):
        payload, is_error = call(client, token, "describe_dataset", {"dataset": name})
        assert is_error and payload["error"] == "not_in_scope", payload
        assert "next" not in payload and "same name" not in json.dumps(payload) and "rename" not in json.dumps(payload), payload


def test_an_agent_is_not_told_of_a_name_it_was_not_given(tmp_path):
    app, page, _ = namesakes(tmp_path)
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": ["b/pub/d.zarr"]}).status_code == 200
    payload, is_error = call(app.test_client(), token, "describe_dataset", {"dataset": NAME})
    assert is_error and payload["error"] == "not_in_scope" and "next" not in payload


def test_the_page_and_the_agent_number_two_datasets_of_one_name_alike(tmp_path):
    app, page, (x, y) = namesakes(tmp_path)
    token, gid = make_token(app, "bob", datasets=[y, x])
    only_y, gid_y = make_token(app, "bob", name="Other", datasets=[y])
    state = strict(page.get("state"))
    rows = {row["id"]: row for row in state["grants"]}
    assert sorted(rows[gid]["datasets"]) == [NAME, f"{NAME} (2)"] and set(rows[gid]["scopes"]) == set(rows[gid]["datasets"])
    client = app.test_client()
    for one, row in ((token, rows[gid]), (only_y, rows[gid_y])):
        told = call(client, one, "whoami")[0]
        assert told["datasets"] == row["datasets"] and set(told["scopes"]) == set(row["scopes"])
        assert all(state["dataset_names"][name] == name for name in row["datasets"])
    assert rows[gid_y]["datasets"] == [rows[gid]["datasets"][0]], "the number is the dataset's, whichever others are beside it"


def test_two_spellings_of_one_dataset_are_one_entry(tmp_path):
    app, page = restricted_world(tmp_path)
    (tmp_path / "data" / "group" / "team" / "link.zarr").symlink_to(tmp_path / "data" / "group" / "team" / "d.zarr")
    _, gid = page.pair()
    made = page.post(f"grants/{gid}/allow", {"datasets": ["team/d.zarr", "team/link.zarr"]})
    assert made.status_code == 200 and strict(made)["datasets"] == ["team/d.zarr"] == list(strict(made)["scopes"])


# ---- names outside the grants --------------------------------------------------------------------------------------------------------

def test_only_the_whole_shown_name_is_a_name(tmp_path):
    """A part of it, or a name that fits a dataset elsewhere, is not looked for among the datasets."""
    app, page = restricted_world(tmp_path)
    for elsewhere in ("aaa", "zzz"):
        make_rich_store(tmp_path / "data" / elsewhere / "team" / "d.zarr", zarr2=True)
    _, gid = page.pair()
    for name in ("sub/c.zarr", "c.zarr", "aaa/team/d.zarr"):
        assert page.post(f"grants/{gid}/allow", {"datasets": [name]}).status_code == 400, name
    assert page.post(f"grants/{gid}/allow", {"datasets": ["team/d.zarr"]}).status_code == 200
    assert store.read(app.config)["grants"][gid]["datasets"] == [str(tmp_path / "data" / "group" / "team" / "d.zarr")]


def test_a_dataset_that_is_not_the_users_is_not_added(tmp_path):
    app, page = restricted_world(tmp_path)
    _, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": ["team/d.zarr"]}).status_code == 200
    for name in ("other/e.zarr", "team/none.zarr", str(tmp_path / "data" / "group" / "other" / "e.zarr")):
        reply = page.post(f"grants/{gid}/scope", {"dataset": name, "add": True})
        assert (reply.status_code, reply.get_json()) == (404, {"error": "not_found"}), name
    assert store.read(app.config)["grants"][gid]["datasets"] == [str(tmp_path / "data" / "group" / "team" / "d.zarr")]


# ---- a record names the dataset before it is shortened ------------------------------------------------------------------------------

@pytest.mark.parametrize("length", [100, 200])
def test_activity_shows_no_folder_above_a_grant_however_long_the_path(tmp_path, length):
    above = "SECRETPARENT" + "x" * length
    app = make_world(tmp_path, auth=True)
    team = tmp_path / "data" / above / "team"
    for name in ("d.zarr", "e.zarr"):
        make_rich_store(team / name, zarr2=True)
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "dir", str(team), actor="root")
    page = Page(app, "bob")
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": ["team/d.zarr"]}).status_code == 200
    assert page.post(f"grants/{gid}/scope", {"dataset": "team/e.zarr", "add": True}).status_code == 200
    client = app.test_client()
    call(client, token, "describe_dataset", {"dataset": "team/d.zarr"})
    made = call(client, token, "propose_view", {"dataset": "team/d.zarr", "set": doc(), "mode": "add", "description": "D", "reason": "R"})[0]
    sha256 = strict(page.get(f"proposals/{made['proposal']}"))["sha256"]
    assert page.post(f"proposals/{made['proposal']}/accept", {"sha256": sha256, "page": "0123456789abcdef"}).status_code == 200
    drawn = call(client, token, "render", {"dataset": "team/d.zarr", "set": doc()})[0]
    assert page.post(f"renders/{drawn['id']}/consent", {}).status_code == 200
    shown = page.get("activity").get_data(as_text=True) + page.get("state").get_data(as_text=True)
    assert "SECRET" not in shown
    records = strict(page.get("activity"))
    texts = [r["text"] for r in records["records"]]
    for said in ('You let "Test agent" work with team/e.zarr.', '"Test agent" described team/d.zarr.', '"Test agent" proposed a change to team/d.zarr.',
                 'You accepted a proposal of "Test agent" for team/d.zarr.', '"Test agent" asked to draw 1 plots of team/d.zarr.',
                 'You let "Test agent" draw 1 plots of team/d.zarr and receive the images.'):
        assert said in texts, (said, texts)
    assert records["dataset_names"] == {"team/d.zarr": "team/d.zarr"}
    assert {r["dataset_text"] for r in records["records"] if "dataset" in r} == {"team/d.zarr"}
