"""``POST /api/v1/export/python``: the dataset's path is in the file only where this user is shown it."""
import os

import pytest

from annzarro.tests.headless.test_python_script import a_view
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (a fixture)
from annzarro.tests.server.rich_store import make_rich_store


def ask(client, dataset, **more):
    body = {"view": a_view(), "panel": "cell-plot-1", "width": 700, "height": 500, "scale": 2, "background": "opaque", **more}
    return client.post("/api/v1/export/python", query_string={"dataset_path": dataset}, json=body)


def test_a_server_of_ones_own_writes_the_path(tmp_path, monkeypatch):
    from annzarro.server.core import create_app
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    store = tmp_path / "data" / "Zürich \"x\".zarr"
    make_rich_store(store)
    app = create_app({"data_dir": str(store.parent), "auth_enabled": False})
    client = app.test_client()
    reply = ask(client, store.name)
    assert reply.status_code == 200, reply.get_json()
    assert reply.get_json()["name"] == "cell-plot-1.py"
    assert f"DATASET = {ascii(str(store))}  #" in reply.get_json()["script"]
    behind = client.post("/api/v1/export/python", query_string={"dataset_path": store.name}, headers={"X-Forwarded-For": "192.0.2.1"},
                         json={"view": a_view(), "panel": "cell-plot-1"})
    assert "DATASET = ''  #" in behind.get_json()["script"], "through a proxy the reader is on another computer"
    assert ask(client, store.name, panel="cell-plot-9").status_code == 400
    assert ask(client, store.name, width="wide").status_code == 400


@pytest.mark.parametrize("user", ["alice", "bob", "carol"], ids=["administrator", "restricted", "user"])
def test_a_server_with_sign_in_writes_no_path(hosted, user):  # noqa: F811
    reply = ask(login(hosted, user), f"{hosted.data}/in.zarr")
    assert reply.status_code == 200, reply.get_json()
    text = reply.get_json()["script"]
    assert "DATASET = ''  #" in text and str(hosted.data) not in text and os.sep + "srv" + os.sep not in text


def test_a_dataset_that_is_not_the_users_is_refused(hosted):  # noqa: F811
    reply = ask(login(hosted, "bob"), f"{hosted.data}/out.zarr")
    assert reply.status_code != 200
