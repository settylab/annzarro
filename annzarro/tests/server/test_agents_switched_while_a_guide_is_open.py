"""The administrator's switches while a guide is open: each is answered and written."""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from annzarro.server import share_policy
from annzarro.server.admin import overlay
from annzarro.server.policy import agents
from annzarro.tests.server.admin_helpers import unsafe_headers
from annzarro.tests.server.share_browser import Browser
from annzarro.tests.server.test_agent_guides import World, _unmetered          # noqa: F401  (autouse)

SOON_S = 8


def test_agents_are_switched_while_a_guide_is_open(tmp_path, monkeypatch):
    world = World(tmp_path, auth=True)
    app, config = world.app, world.app.config
    world.made()
    dead, back = threading.Event(), threading.Event()
    for name in ("stat", "lstat", "open", "listdir", "scandir", "readlink"):
        def ask(path, *args, _real=getattr(os, name), **kwargs):
            if dead.is_set() and isinstance(path, (str, os.PathLike)) and "a.zarr" in os.fspath(path):
                back.wait(SOON_S * 4)
            return _real(path, *args, **kwargs)
        monkeypatch.setattr(os, name, ask)
    root = Browser(app, "root").client

    def stored():
        with open(overlay.path(config), encoding="utf-8") as file:
            return json.load(file)["policy"]
    threads = ThreadPoolExecutor(4)
    dead.set()
    try:
        for key, value in [(agents.KEY, False), (agents.KEY, True), (agents.KEY, False), (share_policy.LINKS, "off")]:
            sent = threads.submit(root.open, "/api/v1/admin/policy", method="PUT", json={key: value}, headers=unsafe_headers(root))
            assert sent.result(timeout=SOON_S).status_code == 200, (key, value)
            assert stored()[key] == value
    finally:
        back.set()
        threads.shutdown()
