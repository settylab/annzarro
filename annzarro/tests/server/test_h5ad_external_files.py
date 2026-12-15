"""An .h5ad that holds external links, virtual datasets or external storage is refused by default (M2-CONTRACT 3l, operator
2026-12-15); ``server.follow_h5ad_external_files`` follows them. A plain .h5ad, and one whose legacy categorical refers to an
object inside the file, open as always. The own-files refusal wins whatever the setting is."""
import re

import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.server import confinement
from annzarro.server.agent import limits
from annzarro.tests.server.test_own_files import (CALLS, H5_ROUTES, MARKER, OWN, READS, World, _call, _call_tools, _h5_link_kinds,
                                                   _h5ad, _no_trace, _own_h5)

SAYS = "this file links to other files; reading them is off (server.follow_h5ad_external_files)"
KINDS = ["external-link", "virtual", "virtual-same-file", "external-storage"]


@pytest.fixture(autouse=True)
def _reset():
    limits.reset()
    yield
    limits.reset()
    store_confine.configure(True, None)


def _world(tmp_path, name, monkeypatch, auth=False, agents=False, **config):
    folder = tmp_path / name
    folder.mkdir()
    return World(folder, monkeypatch, auth, agents, **config)


def _make(world, kind):
    """An .h5ad in the data folder of ``world`` that holds a link of ``kind`` to a file that is NOT the server's own (a file in
    ``outside/``), only an object reference inside the file (``reference``), or nothing (``plain``)."""
    import h5py
    outside = world.tmp / "outside"
    outside.mkdir(exist_ok=True)
    other = outside / "other.h5"
    _own_h5(other)
    raw = outside / "raw.bin"
    raw.write_bytes(b"0123456789abcdef")
    path = world.data / f"{kind}.h5ad"
    _h5ad(path)
    with h5py.File(path, "a") as fh:
        if kind == "external-link":
            fh["elsewhere"] = h5py.ExternalLink(str(other), "/s")
        elif kind == "virtual":
            layout = h5py.VirtualLayout(shape=(len(MARKER) * 8,), dtype=np.uint8)
            layout[:] = h5py.VirtualSource(str(other), "s", shape=(len(MARKER) * 8,))
            fh.create_virtual_dataset("virtual", layout)
        elif kind == "virtual-same-file":
            fh["source"] = np.arange(8, dtype=np.uint8)
            layout = h5py.VirtualLayout(shape=(8,), dtype=np.uint8)
            layout[:] = h5py.VirtualSource(".", "source", shape=(8,))
            fh.create_virtual_dataset("virtual", layout)
        elif kind == "external-storage":
            fh.create_dataset("stored", shape=(16,), dtype=np.uint8, external=[(str(raw), 0, 16)])
        elif kind == "reference":
            members = fh.create_dataset("legacy_categories", data=np.array([b"a", b"b"]))
            codes = fh.create_dataset("legacy_codes", data=np.array([0, 1, 0], dtype=np.int8))
            codes.attrs["categories"] = members.ref
        else:
            assert kind == "plain", kind
    return path


def _answers(world, path):
    out = []
    for url, name, query in H5_ROUTES:
        response = world.client.get(url, query_string={name: str(path), **query})
        _no_trace(response, url)
        out.append(response)
    return out


@pytest.mark.parametrize("kind", KINDS)
def test_an_h5ad_that_links_to_other_files_is_refused_by_default(tmp_path, monkeypatch, kind):
    world = _world(tmp_path, "off", monkeypatch, follow_h5ad_external_files=False)
    refused = _answers(world, _make(world, kind))
    for (url, _, _), response in zip(H5_ROUTES, refused):
        if url == "/api/v1/datasets/details":              # the listing answers 200 with no counts, for any file it cannot read
            assert response.get_json()["cells"] is None and response.get_json()["genes"] is None, response.get_json()
            continue
        assert response.status_code >= 400, (url, response.get_data(as_text=True)[:300])
        assert SAYS in response.get_data(as_text=True), (url, response.get_data(as_text=True)[:300])
    text = "".join(r.get_data(as_text=True) + str(r.headers) for r in refused) + world.log.read_text()
    assert str(world.tmp / "outside") not in text and "other.h5" not in text and "raw.bin" not in text
    assert "server.follow_h5ad_external_files is off" in world.log.read_text()


@pytest.mark.parametrize("kind", KINDS)
def test_the_setting_on_follows_the_links(tmp_path, monkeypatch, kind):
    world = _world(tmp_path, "on", monkeypatch, follow_h5ad_external_files=True)
    for (url, _, _), response in zip(H5_ROUTES[:4], _answers(world, _make(world, kind))):
        assert response.status_code == 200, (url, response.get_data(as_text=True)[:300])


def test_the_server_refuses_when_the_setting_is_not_given(tmp_path, monkeypatch):
    assert confinement.follows_h5ad_external_files({}) is False
    assert confinement.follows_h5ad_external_files({"follow_h5ad_external_files": True}) is True
    assert confinement.follows_h5ad_external_files({"follow_h5ad_external_files": "false"}) is False
    import os
    import yaml
    import annzarro
    base = yaml.safe_load(open(os.path.join(os.path.dirname(annzarro.__file__), "config", "base.yaml")))
    assert base["server"]["follow_h5ad_external_files"] is False
    schema = yaml.safe_load(open(os.path.join(os.path.dirname(annzarro.__file__), "config", "schema.yaml")))
    assert "follow_h5ad_external_files" in str(schema)


@pytest.mark.parametrize("kind", ["plain", "reference"])
def test_a_plain_h5ad_and_a_reference_inside_the_file_open_by_default(tmp_path, monkeypatch, kind):
    world = _world(tmp_path, "off", monkeypatch, follow_h5ad_external_files=False)
    for (url, _, _), response in zip(H5_ROUTES, _answers(world, _make(world, kind))):
        assert response.status_code == 200, (url, response.get_data(as_text=True)[:300])
        assert SAYS not in response.get_data(as_text=True)


@pytest.mark.parametrize("kind", KINDS)
def test_the_answer_is_the_one_of_the_other_own_files_refusals(tmp_path, monkeypatch, kind):
    own = _world(tmp_path, "own", monkeypatch)
    mine = _answers(own, _h5_link_kinds(own, own.state / "kept")["external-link"])
    off = _world(tmp_path, "off", monkeypatch, follow_h5ad_external_files=False)
    ours = _answers(off, _make(off, kind))
    for (url, _, _), a, b in zip(H5_ROUTES, mine, ours):
        assert a.status_code == b.status_code and (a.status_code >= 400 or url.endswith("/details")), (url, a.status_code, b.status_code)
        assert set(a.get_json()) == set(b.get_json()), (url, a.get_json(), b.get_json())
        assert a.get_json().get("reason") == b.get_json().get("reason"), (url, a.get_json(), b.get_json())


@pytest.mark.parametrize("follow", [False, True], ids=["off", "on"])
@pytest.mark.parametrize("kind", ["external-link", "external-storage", "hop", "virtual"])
def test_the_own_files_refusal_wins_whatever_the_setting_is(tmp_path, monkeypatch, kind, follow):
    world = _world(tmp_path, "w", monkeypatch, follow_h5ad_external_files=follow)
    path = _h5_link_kinds(world, world.state / "kept")[kind]
    for (url, _, _), response in zip(H5_ROUTES, _answers(world, path)):
        text = response.get_data(as_text=True)
        assert SAYS not in text, (url, text[:300])
        if not url.endswith("/details"):
            assert response.status_code >= 400 and OWN in text, (url, text[:300])


def _bare(response, world):
    """The answer with the folder of its world and its timings taken out."""
    text = response.get_data(as_text=True).replace(str(world.tmp), "T")
    return re.sub(r'"(seconds|took_ms|elapsed_ms|waited_s|checked_at|modified|size_bytes)":\s*("[^"]*"|[0-9.e-]+|null)', r'"\1":0', text)


@pytest.mark.parametrize("kind", KINDS)
def test_every_read_route_refuses_the_h5ad(tmp_path, monkeypatch, kind):
    """Every read route that opens the file answers the refusal: a route whose answer is the same with the setting on does not
    open the file (it clears a cache, or answers from the server's policy) and is not a read of it."""
    own = _world(tmp_path, "own", monkeypatch)                       # one world at a time: the setting is the process's
    planted = _h5_link_kinds(own, own.state / "kept")["external-link"]
    own_said = [_call(own, method, rule, values, query, str(planted)) for method, rule, values, query in READS]
    own_said = [(r.status_code, _bare(r, own).replace(OWN, SAYS)) for r in own_said]
    off = _world(tmp_path, "off", monkeypatch, follow_h5ad_external_files=False)
    linked = _make(off, kind)
    refused = [_call(off, method, rule, values, query, str(linked)) for method, rule, values, query in READS]
    for (_, rule, _, _), response in zip(READS, refused):
        _no_trace(response, rule)
    kept = [(r.status_code, _bare(r, off)) for r in refused]
    on = _world(tmp_path, "on", monkeypatch, follow_h5ad_external_files=True)
    linked = _make(on, kind)
    checked = 0
    for (method, rule, values, query), mine, theirs in zip(READS, kept, own_said):
        b = _call(on, method, rule, values, query, str(linked))
        if mine == (b.status_code, _bare(b, on)):
            continue
        assert mine[0] == theirs[0] and re.sub(r"[\w-]+\.h5ad", "F.h5ad", mine[1]) == re.sub(r"[\w-]+\.h5ad", "F.h5ad", theirs[1]), (
            rule, mine, theirs)
        checked += 1
    assert checked >= 15, checked


@pytest.mark.parametrize("auth", [False, True], ids=["signin-off", "signin-on"])
@pytest.mark.parametrize("kind", ["external-link", "virtual-same-file"])
def test_every_agent_tool_that_reads_a_dataset_refuses_the_h5ad(tmp_path, monkeypatch, auth, kind):
    off = _world(tmp_path, "off", monkeypatch, auth, True, follow_h5ad_external_files=False)
    refused = _call_tools(off, _make(off, kind).name)
    # the tools answer a refusal of the file by one word, as for the own files' refusal (no sentence of ours or a library's)
    assert refused[0][0] and "cannot_read" in refused[0][1], refused[0]
    for (name, _), (_, text) in zip(CALLS, refused):
        assert str(off.tmp / "outside") not in text and SAYS not in text, name
    assert str(off.tmp / "outside") not in off.log.read_text()
    limits.reset()
    on = _world(tmp_path, "on", monkeypatch, auth, True, follow_h5ad_external_files=True)
    opened = _call_tools(on, _make(on, kind).name)
    assert not opened[0][0] and SAYS not in opened[0][1], opened[0]


def test_the_setting_is_independent_of_the_confinement_of_links(tmp_path, monkeypatch):
    """Links followed, the setting off: this refusal. Links confined, the setting on: the confinement's own refusal."""
    world = _world(tmp_path, "a", monkeypatch, follow_symlinks_outside=True, follow_h5ad_external_files=False)
    assert SAYS in _answers(world, _make(world, "virtual"))[0].get_data(as_text=True)
    confined = _world(tmp_path, "b", monkeypatch, follow_symlinks_outside=False, follow_h5ad_external_files=True)
    text = _answers(confined, _make(confined, "virtual"))[0].get_data(as_text=True)
    assert "refusing to read outside the data folders" in text and SAYS not in text
