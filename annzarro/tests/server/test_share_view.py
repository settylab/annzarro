"""The view that comes with a share link: kept on the server, without places and without what is the owner's own, and told to the link's guests only."""
import os

import pytest

from annzarro.server import share_links, share_view
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_share_guest import site     # noqa: F401
from annzarro.tests.server.test_share_routes import API, made, world     # noqa: F401

VIEW = f"{API}/view"


def view_of(own, **more):
    where = {"op": "and", "conditions": [{"path": "obs/A", "op": "in", "values": ["x"]}]}
    config = {"title": "Cells", "consent": True}
    return {"v": 1, "store": {"path": own, "abs": own, "name": "a.zarr"}, "constants": {"focusedGene": "g0"},
            "subset": {"n": 50, "seed": 1, "where": where, "intent": {"size": 50, "where": where}},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-1"}], "panelConfigs": {"cell-plot-1": config}},
            "unknown": own, **more}


def opened(alice, own, app, **body):
    link, jane = made(alice, own, **body), Browser(app)
    assert jane.post(f"{API}/open", {"token": link["token"]}).status_code == 200
    return link["id"], jane


def files(app):
    folder = share_view.folder(app.config)
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def test_the_guest_gets_the_view_with_its_cells_and_without_places(world):     # noqa: F811
    app, own, alice, _ = world
    _, jane = opened(alice, own, app, view=view_of(own))
    reply = jane.get(VIEW)
    view = reply.get_json()["view"]
    assert reply.status_code == 200 and "no-store" in reply.headers["Cache-Control"]
    assert view["subset"] == {"n": 50, "seed": 1, "where": view_of(own)["subset"]["where"]}
    assert set(view) == {"v", "constants", "subset", "layout"} and view["layout"]["panelConfigs"]["cell-plot-1"]["title"] == "Cells"
    assert os.path.dirname(own) not in reply.get_data(as_text=True)


def test_what_is_the_owners_to_give_does_not_go_along(world):     # noqa: F811
    from annzarro.agent.schema import user_owned_keys
    app, own, alice, _ = world
    view = view_of(own)
    view["layout"]["panelConfigs"]["cell-plot-1"].update({key: True for key in user_owned_keys()})
    _, jane = opened(alice, own, app, view=view)
    assert user_owned_keys() and not user_owned_keys() & set(jane.get(VIEW).get_json()["view"]["layout"]["panelConfigs"]["cell-plot-1"])


@pytest.mark.parametrize("place", ["description", "title", "condition", "key"])
def test_a_view_that_tells_a_folder_is_refused_and_no_link_is_made(world, place):     # noqa: F811
    app, own, alice, _ = world
    view, said = view_of(own), f"from {own}"
    if place == "description":
        view["description"] = said
    elif place == "title":
        view["layout"]["panelConfigs"]["cell-plot-1"]["title"] = said
    elif place == "condition":
        view["subset"]["where"]["conditions"][0]["values"] = [said]
    else:
        view["layout"]["panelConfigs"]["cell-plot-1"]["colors"] = {said: "#ffffff"}
    reply = alice.post(f"{API}/links", {"view": view}, query_string={"dataset_path": own})
    assert (reply.status_code, reply.get_json()["reason"]) == (400, "view_has_path")
    assert alice.get(f"{API}/links").get_json()["links"] == [] and files(app) == []


def _titled(own, text):
    view = view_of(own)
    view["layout"]["panelConfigs"]["cell-plot-1"]["title"] = text
    return view


WITH_A_FOLDER = [
    "from /srv/other/place", "/home/someone/data.zarr", "(/srv/other/place)", "%2Fsrv%2Fother%2Fplace", "see %252Fsrv%252Fother", "\\/srv\\/other\\/place",
    "/var/lib/lab/patients.zarr", "/var/folders/ab/x", "/raw/lab/study/x.zarr", "path=/srv/other", "file:///srv/x", "file%3A%2F%2F%2Fsrv", "C:\\data\\x", "from D:/data/x", "C%3A%5Cdata", "\\\\host\\share\\x"]


def test_a_folder_of_the_computer_is_met_wherever_it_lies_and_however_it_is_written(world):     # noqa: F811
    app, own, alice, _ = world
    ask = lambda text: alice.post(f"{API}/links", {"view": _titled(own, text)}, query_string={"dataset_path": own}).get_json().get("reason")     # noqa: E731
    assert {text: ask(text) for text in WITH_A_FOLDER} == dict.fromkeys(WITH_A_FOLDER, "view_has_path") and files(app) == []


WITHOUT = [
    "TNF/IL2", "HLA-A/B/C", "ng / ml", "cells/ml/h", "log1p(x)/n", "1/2/3", "50% / 50%", "https://example.org/a/b.html", "see http://example.org:80/a/b", "/obs/cell_type", "/var/gene_name", "by /var/gene_name now", "/raw/X", "/raw/var/x",
    "layers/counts/x", "Ratio A:B", "T:/cell", "and/or", "a // b", "/ml", "100%", "%d/%m/%Y", "\\alpha\\beta"]


def test_a_slash_in_a_gene_a_unit_or_an_address_goes_along(world):     # noqa: F811
    app, own, alice, _ = world
    view = _titled(own, "")
    view["layout"]["panelConfigs"]["cell-plot-1"]["colors"] = dict.fromkeys(WITHOUT, "#ffffff")
    _, jane = opened(alice, own, app, view=view)
    assert set(jane.get(VIEW).get_json()["view"]["layout"]["panelConfigs"]["cell-plot-1"]["colors"]) == set(WITHOUT)


@pytest.mark.parametrize("view", ["text", [1], {"v": 1, "description": "x" * share_view.MAX_BYTES}])
def test_no_view_and_one_that_is_too_large_are_refused(world, view):     # noqa: F811
    app, own, alice, _ = world
    reply = alice.post(f"{API}/links", {"view": view}, query_string={"dataset_path": own})
    assert reply.status_code == 400 and files(app) == []


def test_a_link_without_a_view_says_so(world):     # noqa: F811
    app, own, alice, _ = world
    _, jane = opened(alice, own, app)
    assert jane.get(VIEW).get_json() == {"view": None}


def test_nobody_else_is_told_a_view(world):     # noqa: F811
    app, own, alice, stranger = world
    opened(alice, own, app, view=view_of(own))
    _, other = opened(alice, own, app)
    assert other.get(VIEW).get_json() == {"view": None}
    assert stranger.get(VIEW).status_code == 404 and alice.get(VIEW).status_code == 404


def test_the_view_is_gone_with_its_link(world):     # noqa: F811
    app, own, alice, _ = world
    lid, jane = opened(alice, own, app, view=view_of(own))
    opened(alice, own, app, view=view_of(own))
    assert len(files(app)) == 2
    assert alice.post(f"{API}/links/{lid}/end", {}).status_code == 200
    assert jane.get(VIEW).status_code != 200 and len(files(app)) == 1
    with app.app_context():
        share_links.end_all(app.config)
    assert files(app) == []


def test_links_long_over_leave_the_list(world, monkeypatch):     # noqa: F811
    app, own, alice, _ = world
    monkeypatch.setattr(share_links, "KEEP_OVER", 2)
    ids = lambda: {link["id"] for link in alice.get(f"{API}/links").get_json()["links"]}     # noqa: E731
    over = []
    for _ in range(4):
        over.append(made(alice, own)["id"])
        alice.post(f"{API}/links/{over[-1]}/end", {})
    last = made(alice, own, days=1)["id"]
    assert ids() == {*over[-2:], last}
    now = share_links.clock()
    monkeypatch.setattr(share_links, "clock", lambda: now + share_links.KEEP_OVER_S + 2 * share_links.DAY_S)
    with app.app_context():
        assert set(share_links._long_over(share_links.read(app.config), "alice", share_links.clock())) == {*over[-2:], last}
