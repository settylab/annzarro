"""The Data sources section of /admin where one data folder takes its time: the list opens, and the folder is removed there."""
import os
import socket
import threading

import pytest

from annzarro.tests.browser.test_admin_user_access import PASSWORD, sign_in

playwright = pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

from annzarro.server.admin import overlay  # noqa: E402
from annzarro.server.auth import AuthManager  # noqa: E402
from annzarro.server.core import create_app  # noqa: E402

LAG = 20000         # the section asks for some seconds first


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """``(address, folder that waits, another one, waits, answers)`` of a server with two folders an administrator added."""
    first, second = tmp_path / "more" / "first", tmp_path / "more" / "second"
    for folder in (tmp_path / "data", first, second):
        folder.mkdir(parents=True)
    AuthManager(user_file=str(tmp_path / "users.json")).add_user("alice", PASSWORD, is_admin=True)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "t.log"), "secret_key": "browser-test",
                      "auth_enabled": True, "user_file": str(tmp_path / "users.json"), "admin_data_roots": [str(tmp_path / "more")]})
    with app.app_context():
        overlay.update(app.config, lambda data: data.update(data_roots=[{"path": str(first)}, {"path": str(second)}]))
    waits, answers = threading.Event(), threading.Event()
    for name in ("stat", "lstat"):
        def ask(path, *args, _real=getattr(os, name), **kw):
            if waits.is_set() and not isinstance(path, int) and str(first) in os.fsdecode(path):
                answers.wait(120)
            return _real(path, *args, **kw)
        monkeypatch.setattr(os, name, ask)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = make_server("127.0.0.1", port, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}", str(first), str(second), waits, answers
    answers.set()
    server.shutdown()
    thread.join(10)


def test_the_folder_is_removed_from_the_list_that_opens_beside_it(folders):
    """An administrator opens Admin, then the section; the first folder waits from then on."""
    base, first, second, waits, answers = folders
    with playwright.sync_playwright() as p, p.chromium.launch() as browser:
        page, errors = sign_in(browser, base, "alice", "/admin#users")
        page.wait_for_selector("#admin-main tbody tr")
        waits.set()
        page.goto(f"{base}/admin#data")
        page.reload()
        remove = lambda path: page.locator(f'button[data-action="remove"][data-path="{path}"]')       # noqa: E731
        expect(remove(first)).to_be_visible(timeout=LAG)
        expect(page.locator("tr", has=remove(first))).to_contain_text("not known now, a data folder does not answer")
        remove(first).click()
        page.click(f'button[data-action="confirm-remove"][data-path="{first}"]')
        said = page.locator("#data-root-may-be-another")
        expect(said).to_contain_text("another entry in this list may be the same folder", timeout=LAG)
        expect(remove(first)).to_have_count(0)
        answers.set()
        remove(second).click()
        page.click(f'button[data-action="confirm-remove"][data-path="{second}"]')
        expect(remove(second)).to_have_count(0, timeout=LAG)
        page.reload()                   # the configuration's own folder was in doubt as well, and it stays on the list
        page.wait_for_selector("#data-root-add-button", timeout=LAG)
        expect(said).to_have_count(0)
        assert errors == [], errors
