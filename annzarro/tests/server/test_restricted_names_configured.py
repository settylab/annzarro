"""
The lists of folders answer a restricted user alike, however the server's data directories are written in its configuration.
"""
import os

import pytest

from annzarro.server import access
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401
from annzarro.tests.server.test_restricted_names_shown import API


@pytest.fixture(params=["link", "relative", "second"])
def configured(hosted, tmp_path, monkeypatch, request):  # noqa: F811
    """bob is granted ``team/pub``; the data directory that holds it is configured through a link, by a relative path, or as the second one."""
    real = os.path.join(hosted.data, "team", "pub")
    make_rich_store(os.path.join(real, "d.zarr"))
    os.symlink(hosted.data, tmp_path / "alias")
    spelled = str(tmp_path / "alias")
    if request.param == "relative":
        beside = os.path.join(os.path.dirname(hosted.data), "beside")
        os.mkdir(beside)
        monkeypatch.chdir(beside)
        spelled = os.path.relpath(hosted.data)
    if request.param == "second":
        (tmp_path / "first").mkdir()
        monkeypatch.setitem(hosted.config, "data_dir", str(tmp_path / "first"))
        monkeypatch.setitem(hosted.config, "allowed_dirs", [spelled])
    else:
        monkeypatch.setitem(hosted.config, "data_dir", spelled)
    access.add_grant(hosted.config, "bob", "dir", real, actor="alice")
    hosted.spelled, hosted.real = spelled, real
    return hosted


@pytest.mark.parametrize("folder", ["nope", "in.zarr/nope", "../nope", "/nope"])
def test_a_folder_that_is_not_there_reads_alike_in_every_listing(configured, folder):
    bob = login(configured, "bob")
    replies = [bob.get(API + f"datasets/{route}", query_string={"q": "in", "folder": folder}) for route in ("folder", "search", "text-search")]
    assert [(reply.status_code, reply.get_json()) for reply in replies] == [(404, {"error": "Folder not found", "reason": "not_found"})] * 3
