"""
The panel-set export route behind the Load dialog's Download button
(GET /api/v1/sessions/export): it returns the stored document as a file, and it
reads nothing outside the panel-set directory.
"""
import json
import os

import pytest

from annzarro.server import panel_sets
from annzarro.server.core import create_app


@pytest.fixture
def app(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    return create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp_path / "t.log"),
                       "auth_enabled": False})


def test_export_returns_the_stored_document_as_an_attachment(app):
    c = app.test_client()
    body = {"name": "my-set", "dataset": "", "datasetName": "", "constants": {"a": 1},
            "panelConfigs": {}, "styleOnly": True, "view": {"v": 1, "sessionStyles": {"x": 1}}}
    assert c.post("/api/v1/sessions/save", json=body).status_code == 200
    stored = c.get("/api/v1/sessions/load", query_string={"name": "my-set"}).get_json()
    reply = c.get("/api/v1/sessions/export", query_string={"name": "my-set"})
    assert reply.status_code == 200
    assert "attachment" in reply.headers["Content-Disposition"] and "my-set.json" in reply.headers["Content-Disposition"]
    assert json.loads(reply.get_data(as_text=True)) == stored
    assert stored["view"] == body["view"]


@pytest.mark.parametrize("name", ["../secret", "..%2Fsecret", "/etc/passwd", "a/../../secret"])
def test_a_name_cannot_reach_outside_the_sets_directory(app, tmp_path, name):
    (tmp_path / "secret.json").write_text(json.dumps({"name": "secret", "leak": True}))
    reply = app.test_client().get("/api/v1/sessions/export", query_string={"name": name})
    assert reply.status_code in (400, 404)
    assert "leak" not in reply.get_data(as_text=True)


def test_a_file_outside_the_sets_directory_is_refused(app, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"name": "outside", "leak": True}))
    c = app.test_client()
    for path in (outside, tmp_path / "data" / "nope.json", "/etc/hosts"):
        reply = c.get("/api/v1/sessions/export", query_string={"file": str(path)})
        assert reply.status_code in (400, 403, 404)
        assert "leak" not in reply.get_data(as_text=True)


def test_a_symlink_out_of_the_sets_directory_is_refused(app, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"name": "outside", "leak": True}))
    directory = panel_sets.directory(app.config)
    os.makedirs(directory, exist_ok=True)
    link = os.path.join(directory, "linked.json")
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    c = app.test_client()
    for query in ({"file": link}, {"name": "linked"}):
        reply = c.get("/api/v1/sessions/export", query_string=query)
        assert "leak" not in reply.get_data(as_text=True), query


def test_the_downloaded_file_names_no_absolute_path_and_no_fields(app):
    c = app.test_client()
    store = {"path": "sub/a.zarr", "abs": "/MARK_home/sub/a.zarr", "name": "a.zarr",
             "fp": {"v": 1, "n_obs": 3, "meta": "m", "groups": {"obs": "g"}, "fields": {"obs": ["MARK_field"]}}}
    body = {"name": "s", "dataset": "sub/a.zarr", "datasetName": "", "datasetAbs": "/MARK_home/sub/a.zarr", "constants": {},
            "panelConfigs": {}, "styleOnly": True, "view": {"v": 1, "store": store}}
    assert c.post("/api/v1/sessions/save", json=body).status_code == 200
    reply = c.get("/api/v1/sessions/export", query_string={"name": "s"})
    text = reply.get_data(as_text=True)
    assert reply.status_code == 200 and "MARK" not in text, text
    got = json.loads(text)
    assert got["dataset"] == "sub/a.zarr" and got["view"]["store"]["path"] == "sub/a.zarr"
    assert got["view"]["store"]["fp"] == {"v": 1, "n_obs": 3, "meta": "m", "groups": {"obs": "g"}}
    # the server's own copy keeps what it was given
    assert c.get("/api/v1/sessions/load", query_string={"name": "s"}).get_json()["datasetAbs"]
