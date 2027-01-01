"""How deep a request may be nested, and what is written indented (annzarro/utils/json_bounds.py)."""
import io
import json
import re
import tracemalloc
from pathlib import Path

import pytest

import annzarro
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)
from annzarro.server import panel_sets
from annzarro.utils import json_bounds

one_folder = pytest.mark.parametrize("hosted", ["above"], indirect=True)
TOO_DEEP = "The request is nested too deeply."
DEEPEST = 920          # said here too: a change of the program's number is seen


def body(levels, values=0, **more):
    """A set whose ``view`` is ``levels`` lists, one in the other, around ``values`` ones; the whole is one deeper."""
    nested = "[" * levels + ",".join("1" * values) + "]" * levels
    return ('{"view": ' + nested + "".join(f', "{key}": {json.dumps(value)}' for key, value in more.items()) + "}").encode()


def post(client, route, data):
    return client.post(f"/api/v1/sessions/{route}", data=data, content_type="application/json")


def stored(app, name):
    """The file of the set ``name``."""
    [path] = Path(panel_sets.resolve(app.config).path).rglob(f"{name}.json")
    return path


@one_folder
def test_a_set_just_under_the_bound_is_saved_handled_and_handed_on(hosted):  # noqa: F811
    alice = login(hosted, "alice")
    deep = DEEPEST - 1          # inside the body's own object
    for route, more in (("save", {"name": "deep"}), ("rename", {"old_name": "deep", "new_name": "other"}),
                        ("duplicate", {"source_name": "other", "new_name": "third"}), ("owner", {"name": "third", "owner": "bob"})):
        data = body(deep, **more) if route == "save" else json.dumps(more).encode()
        reply = post(alice, route, data)
        assert reply.status_code == 200, (route, reply.status_code, reply.get_json())
    for route in ("list", "load?name=other", "export?name=other", "exists?name=other"):
        reply = alice.get(f"/api/v1/sessions/{route}")
        assert reply.status_code == 200, (route, reply.status_code, reply.data[:300])
    handed_on = alice.get("/api/v1/sessions/export?name=other").data
    reply = alice.post("/api/v1/sessions/import", data={"file": (io.BytesIO(handed_on), "set.json"), "name": "imported"})
    assert reply.status_code == 200, (reply.status_code, reply.get_json())


@one_folder
def test_one_level_more_is_refused_in_the_words_there_are(hosted):  # noqa: F811
    alice = login(hosted, "alice")
    reply = post(alice, "save", body(DEEPEST, name="deeper"))
    assert (reply.status_code, reply.get_json()) == (400, {"error": TOO_DEEP, "reason": "bad_request"})
    reply = alice.post("/api/v1/sessions/import", data={"file": (io.BytesIO(body(DEEPEST, name="deeper")), "set.json")})
    assert reply.status_code == 400 and reply.get_json()["error"].startswith("Invalid session file"), reply.get_json()
    token = {"X-AnnZarro-CSRF": __import__("annzarro.tests.server.admin_helpers", fromlist=["x"]).csrf_of(alice)}
    assert alice.put("/api/v1/admin/policy", json={"dataset.panel_sets.write": "all"}, headers=token).status_code == 200
    text = json.dumps("[" * (DEEPEST + 1) + "]" * (DEEPEST + 1))          # the set sent as a text in a flat body
    reply = alice.post("/api/v1/dataset/panel-sets/save", query_string={"dataset_path": "in.zarr"}, headers=token,
                       data=('{"name": "deeper", "set": ' + text + "}").encode(), content_type="application/json")
    assert (reply.status_code, reply.get_json()["error"]) == (400, TOO_DEEP), reply.get_json()


@one_folder
def test_what_is_written_is_about_as_long_as_what_was_sent(hosted):  # noqa: F811
    alice = login(hosted, "alice")
    sent = body(900, values=5000, name="deep")
    assert len(sent) < 13_000
    tracemalloc.start()
    try:
        reply = post(alice, "save", sent)
        handed_on = alice.get("/api/v1/sessions/export?name=deep")
        most = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert (reply.status_code, handed_on.status_code) == (200, 200), (reply.get_json(), handed_on.data[:300])
    held = stored(hosted, "deep").stat().st_size
    print(f"MEMORY sent={len(sent)} stored={held} handed_on={len(handed_on.data)} most={most}")
    assert held < 3 * len(sent) and len(handed_on.data) < 3 * len(sent), (held, len(handed_on.data))
    assert most < 8 * 2 ** 20, most


@one_folder
def test_a_set_like_the_pages_is_written_as_before(hosted):  # noqa: F811
    alice = login(hosted, "alice")
    group = {"logic": "AND", "criteria": [{"data": "gene", "condition": "=", "value": ["a"]}]}
    for _ in range(8):          # groups in groups, more than the filter builder is used for
        group = {"logic": "OR", "criteria": [group]}
    panels = {f"panel-{i}": {"type": "gene-table", "state": {"searchBuilder": group, "selected": [f"g{k}" for k in range(2000)]}} for i in range(8)}
    assert post(alice, "save", json.dumps({"name": "page", "panelConfigs": panels}).encode()).status_code == 200
    text = stored(hosted, "page").read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), indent=2) and len(text) > 100_000
    handed_on = alice.get("/api/v1/sessions/export?name=page").get_data(as_text=True)
    assert handed_on == json.dumps(json.loads(handed_on), indent=2)


@one_folder
def test_a_large_set_is_written_on_one_line_and_reads_back_the_same(hosted):  # noqa: F811
    alice = login(hosted, "alice")
    cells = [f"cell-{i:07d}" for i in range(90_000)]
    assert post(alice, "save", json.dumps({"name": "large", "constants": {"cells": cells}}).encode()).status_code == 200
    text = stored(hosted, "large").read_text(encoding="utf-8")
    assert "\n" not in text and json.loads(text)["constants"]["cells"] == cells
    assert json.loads(alice.get("/api/v1/sessions/export?name=large").data)["constants"]["cells"] == cells


@one_folder
def test_a_deep_set_that_was_stored_indented_is_opened_listed_and_renamed(hosted):  # noqa: F811
    alice = login(hosted, "alice")
    assert post(alice, "save", json.dumps({"name": "old"}).encode()).status_code == 200
    path = stored(hosted, "old")
    held = json.loads(path.read_text(encoding="utf-8"))
    nested = []
    for _ in range(200):
        nested = [nested]
    path.write_text(json.dumps({**held, "view": nested}, indent=2), encoding="utf-8")
    assert alice.get("/api/v1/sessions/load?name=old").status_code == 200
    assert "old" in alice.get("/api/v1/sessions/list").get_data(as_text=True)
    assert post(alice, "rename", json.dumps({"old_name": "old", "new_name": "new"}).encode()).status_code == 200
    assert json.loads(stored(hosted, "new").read_text(encoding="utf-8"))["view"] == nested


#: The other places of the program that write with an indentation: none writes what a request brought.
OTHERS = {
    ("cli.py", "}, indent=2)"),
    ("core/cost_limits.py", 'return json.dumps(body, indent=2) + "\\n"'),          # the server's own limits
    ("core/dataset_panel_sets.py", "json.dump(doc, fh, indent=4 if fmt == 2 else 2)"),          # a store's own listing; the sets in it are texts
    ("export.py", "print(json.dumps(result.as_dict(), indent=2))"),
    ("export.py", 'print(json.dumps({"dataset": str(dataset), "panel_sets": sets}, indent=2))'),
    ("export.py", 'print(json.dumps({"dataset": str(dataset), "panels": listed}, indent=2))'),
    ("paths_command.py", 'print(json.dumps(report, indent=2) if args.format == "json" else render(report))'),
    ("store_command.py", "print(json.dumps(report, indent=2))"),
    ("server/path_display.py", 'text = json.dumps(value, indent=indent).replace("\\n", "\\n" + " " * indent)'),          # given what layout() said
    ("server/path_display.py", "def own(value, indent=None):"),
    ("server/path_display.py", "def set_shown(doc, indent=None):"),
    ("server/atomic_store.py", "def write_json(path, data, mode=0o600, indent=2, durable=True):"),
}


def test_no_place_writes_with_an_indentation_without_asking():
    package = Path(annzarro.__file__).parent
    found = set()
    for path in package.rglob("*.py"):
        where = path.relative_to(package).as_posix()
        if where.startswith(("tests/", "desktop/scripts/")) or where == "utils/json_bounds.py":
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"\bindent=(?!None\b|indent\b)", line) and "json_bounds.layout(" not in line:
                found.add((where, line.strip()))
    assert found - OTHERS == set(), "ask json_bounds.layout(value, indent), or say here why not"


@pytest.mark.parametrize("value, indent", [([[1]], 2), ("x" * (1 << 21), None), ({"a": "x"}, 2)], ids=["flat", "long", "small"])
def test_layout_of(value, indent):
    assert json_bounds.layout(value, 2) == indent
