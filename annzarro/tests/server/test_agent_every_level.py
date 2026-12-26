"""What the user chose for an agent, its level and its Images, for datasets it has under the rule "every dataset I can open here"."""
import os

import pytest

from annzarro.server.agent import every, levels, renders, store
from annzarro.tests.server.agent_keys import connected
from annzarro.tests.server.test_agent_every_dataset import ask, decide, no_kept_walk, site, take_away  # noqa: F401
from annzarro.tests.server.test_agent_proposals import doc

DAY = 86400


def set_images(tab, gid, images, seen=None):
    return decide(tab, gid, "scope", seen, every_images=images)


def draws(agent, dataset):
    return ask(agent, "render", dataset=dataset, set=doc())


def card(tab, made):
    """The drawing as the page has it, which is then called off: an agent has one waiting at a time."""
    row = next(r for r in tab.poll()["renders"] if r["id"] == made["id"])
    assert tab.post(f"renders/{made['id']}/cancel").status_code == 200
    return row


def waits(tab, made):
    """Whether the drawing waits for the user's press."""
    return card(tab, made)["consent_needed"]


def link(app, name, to):
    os.symlink(os.path.join(app.config["data_dir"], to), os.path.join(app.config["data_dir"], name))


def test_the_level_counts_under_the_rule_as_for_a_dataset_given_by_name(site):  # noqa: F811
    app, _, tab = site
    app.config["agent"]["max_level"] = "change"
    agent, gid, _ = connected(app, tab, every=True)
    for dataset in ("a.zarr", "b.zarr"):
        made = ask(agent, "propose_view", dataset=dataset, set=doc(), mode="replace", description="d", reason="r")
        pid = made["proposal"]
        body = {"sha256": tab.get(f"proposals/{pid}").get_json()["sha256"], "page": tab.page, "auto": True, "names_compared": True, "filters": {}, "dataset": dataset}
        refused = tab.post(f"proposals/{pid}/accept", body)
        assert (refused.status_code, refused.get_json()["why"]) == (403, "level_ask"), dataset
        assert decide(tab, gid, "level", level="change", page=tab.page).status_code == 200
        assert tab.post(f"proposals/{pid}/accept", body).status_code == 200, dataset
        assert decide(tab, gid, "level", level="ask", page=tab.page).status_code == 200


@pytest.mark.parametrize("end", ["taken away", "switched off"])
def test_the_level_applies_nothing_once_the_dataset_is_out(site, end):  # noqa: F811
    app, _, tab = site
    app.config["agent"]["max_level"] = "change"
    agent, gid, _ = connected(app, tab, every=True)
    pid = ask(agent, "propose_view", dataset="b.zarr", set=doc(), mode="replace", description="d", reason="r")["proposal"]
    body = {"sha256": tab.get(f"proposals/{pid}").get_json()["sha256"], "page": tab.page, "auto": True, "names_compared": True, "filters": {}, "dataset": "b.zarr"}
    assert decide(tab, gid, "level", level="change", page=tab.page).status_code == 200
    if end == "taken away":
        assert take_away(tab, gid, tab.row(gid)["every"]["read"][0]).status_code == 200
    else:
        assert decide(tab, gid, "every", every=False).status_code == 200
    assert tab.post(f"proposals/{pid}/accept", body).status_code == 409


def test_one_choice_for_the_drawings_of_all_begins_at_ask(site):  # noqa: F811
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert tab.row(gid)["every"]["images"] == "ask" and waits(tab, draws(agent, "a.zarr")) is True
    old = tab.row(gid)["version"]
    assert set_images(tab, gid, "on").status_code == 200 and tab.row(gid)["every"]["images"] == "on"
    assert waits(tab, draws(agent, "b.zarr")) is False
    late = set_images(tab, gid, "off", seen=old)
    assert late.status_code == 200, "it lowers, so it always applies"
    assert draws(agent, "b.zarr")["status"] == "declined"
    late = set_images(tab, gid, "on", seen=old)
    assert (late.status_code, late.get_json()["error"]) == (409, "state_moved"), "it raises, so it needs what the user saw"


@pytest.mark.parametrize("images", ["always", None, 7, True])
def test_only_the_three_words_are_taken(site, images):  # noqa: F811
    app, _, tab = site
    _, gid, _ = connected(app, tab, every=True)
    assert set_images(tab, gid, images).status_code == 400 and tab.row(gid)["every"]["images"] == "ask"


@pytest.mark.parametrize("kept", ["missing", "always", None, 1])
def test_a_grant_that_says_nothing_or_no_known_word_asks(site, kept):  # noqa: F811
    app, _, tab = site
    agent, gid, _ = connected(app, tab, every=True)

    def put(data):
        rule = data["grants"][gid]["every"]
        rule.pop("images", None)
        if kept != "missing":
            rule["images"] = kept
    store.update(app.config, put)
    assert tab.row(gid)["every"]["images"] == "ask" and waits(tab, draws(agent, "b.zarr")) is True


def test_always_ends_with_the_rule_and_a_renewal_keeps_it(site):  # noqa: F811
    app, clock, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    says = lambda: tab.row(gid)["every"]["images"]  # noqa: E731
    on = lambda: decide(tab, gid, "every", every=True).status_code  # noqa: E731
    assert set_images(tab, gid, "on").status_code == 200
    clock.on(6 * DAY)
    ask(agent, "whoami")            # it is used, so it does not end itself
    assert on() == 200 and says() == "on"
    clock.on(6 * DAY)
    ask(agent, "whoami")
    clock.on(2 * DAY)
    assert on() == 200 and says() == "ask", "the time ran out in between"
    assert set_images(tab, gid, "on").status_code == 200
    assert decide(tab, gid, "every", every=False).status_code == 200
    refused = set_images(tab, gid, "on")
    assert (refused.status_code, refused.get_json()["error"]) == (404, "dataset_not_in_grant"), "no rule, no choice"
    assert on() == 200 and says() == "ask"


def test_the_administrators_cap_holds_for_all_of_them(site):  # noqa: F811
    app, _, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    assert set_images(tab, gid, "on").status_code == 200
    app.config["agent"]["images"] = "ask"
    assert waits(tab, draws(agent, "b.zarr")) is True
    assert set_images(tab, gid, "off").status_code == 200
    refused = set_images(tab, gid, "on")
    assert (refused.status_code, refused.get_json()["error"]) == (403, "images_not_offered")


@pytest.mark.parametrize("named,rule", [("off", "on"), ("ask", "on"), ("on", "ask"), ("on", "off")])
@pytest.mark.parametrize("given,asked", [("b.zarr", "link.zarr"), ("link.zarr", "b.zarr")])
@pytest.mark.parametrize("first", ["name", "rule"])
def test_what_the_user_chose_for_a_file_wins_over_the_rule_by_whatever_path(site, given, asked, named, rule, first):  # noqa: F811
    app, _, tab = site
    link(app, "link.zarr", "b.zarr")
    agent, gid, _ = connected(app, tab, every=True)

    def by_name():
        assert decide(tab, gid, "scope", dataset=given, add=True).status_code == 200
        entry = tab.row(gid)["datasets"][-1]
        assert decide(tab, gid, "scope", dataset=entry, images=named).status_code == 200
    if first == "name":
        by_name()
    assert set_images(tab, gid, rule).status_code == 200
    if first == "rule":
        by_name()
    for dataset in (given, asked):
        made = draws(agent, dataset)
        if isinstance(made, str):
            assert dataset == asked and made == "dataset_not_in_grant", "a path the list does not have is no name"
            continue
        if named == "off":
            assert made["status"] == "declined", dataset
        else:
            assert waits(tab, made) is (named == "ask"), dataset


@pytest.mark.parametrize("strict", ["a.zarr", "link.zarr"])
def test_of_two_entries_of_one_file_the_stricter_counts(site, strict):  # noqa: F811
    """A link given by name that was pointed at another dataset the agent has by name too."""
    app, _, tab = site
    link(app, "link.zarr", "b.zarr")
    agent, gid, _ = connected(app, tab, datasets=["a.zarr", "link.zarr"])
    app.config["agent"]["values"] = True
    for entry in tab.row(gid)["datasets"]:
        off = os.path.basename(entry) == strict
        assert decide(tab, gid, "scope", dataset=entry, images="off" if off else "on").status_code == 200
        if not off:
            assert decide(tab, gid, "scope", dataset=entry, values=True).status_code == 200
    os.unlink(os.path.join(app.config["data_dir"], "link.zarr"))
    link(app, "link.zarr", "a.zarr")
    for called in ("a.zarr", "link.zarr"):
        assert draws(agent, called)["status"] == "declined", called
        assert ask(agent, "render", dataset=called, set=doc(), formats=["svg"]) == "values_scope_needed", called


def test_values_are_no_part_of_it_however_the_dataset_is_named(site):  # noqa: F811
    app, _, tab = site
    app.config["agent"]["values"] = True
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert set_images(tab, gid, "on").status_code == 200
    assert ask(agent, "render", dataset="b.zarr", set=doc(), formats=["svg"]) == "values_scope_needed"


def test_a_waiting_drawing_follows_the_choice_and_ends_with_the_dataset(site):  # noqa: F811
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert set_images(tab, gid, "on").status_code == 200
    status = lambda made: renders.read(app.config)["requests"][made["id"]]["status"]  # noqa: E731
    made = draws(agent, "b.zarr")
    path = next(p for p in tab.row(gid)["every"]["read"] if p.endswith("b.zarr"))
    assert status(made) == "queued" and take_away(tab, gid, path).status_code == 200 and status(made) == "declined"
    made = draws(agent, "a.zarr")
    assert set_images(tab, gid, "ask").status_code == 200 and waits(tab, made) is True
    made = draws(agent, "a.zarr")
    assert set_images(tab, gid, "off").status_code == 200 and status(made) == "declined"


def test_each_datasets_drawing_is_named_beyond_those_whose_first_use_is(site, monkeypatch):  # noqa: F811
    monkeypatch.setattr(every, "READ_NAMED", 0)
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert set_images(tab, gid, "on").status_code == 200
    for dataset in ("a.zarr", "b.zarr"):
        card(tab, draws(agent, dataset))
    told = tab.get("activity").get_json()
    asked = [told["dataset_names"][r["dataset"]] for r in told["records"] if "asked to draw" in r["text"]]
    assert sorted(asked) == ["a.zarr", "b.zarr"] and not [r for r in told["records"] if "for the first time" in r["text"]]


def test_the_card_offers_always_only_where_the_press_has_a_dataset_to_hold_for(site):  # noqa: F811
    app, _, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    assert card(tab, draws(agent, "a.zarr"))["always_offered"] is True and card(tab, draws(agent, "b.zarr"))["always_offered"] is False


def test_a_level_ends_when_the_cap_falls_before_the_next_accept(site):  # noqa: F811
    app, _, tab = site
    app.config["agent"]["max_level"] = "change"
    _, gid, _ = connected(app, tab, every=True)
    assert decide(tab, gid, "level", level="change", page=tab.page).status_code == 200
    app.config["agent"]["max_level"] = "ask"
    grant = store.read(app.config)["grants"][gid]
    assert levels.may_apply(app.config, grant, {}, tab.page) == (False, "above_cap")
