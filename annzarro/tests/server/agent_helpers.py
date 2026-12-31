"""Shared setup of the agent interface tests (design 0.10.0, M2 contract): an app with agents on and a state directory of its own,
and probe routes behind each guard, so that a guard is tested on its own whatever routes the lane has built so far."""
import os

from flask import g, jsonify, session

from annzarro.server import listeners
from annzarro.server.agent import guard
from annzarro.server.agent import owner
from annzarro.tests.conftest import _BrowsesLikeAPage
from annzarro.tests.server.admin_helpers import make_app

BEARER = "azagt_" + "A" * 43      # well formed, belongs to no grant
OTHER_SITE = "https://evil.example"


#: how a request reaches a hosted site over the site's own https: only there a one-time code and its token are given and taken
HOSTED = {"base_url": "https://localhost", "environ_base": {"REMOTE_ADDR": "198.51.100.7"}}


class SiteClient(_BrowsesLikeAPage):
    """A client whose requests with a one-time code or a token come as :data:`HOSTED`, and whose ``local/...`` ones as a program of this computer
    without a certificate at the entrance, unless the test says how they come itself. Every other request comes from this computer, as with
    Flask's own client."""

    def open(self, *args, **kw):
        path = args[0] if args and isinstance(args[0], str) else ""
        if not {"base_url", "environ_base", "environ_overrides"} & set(kw):
            if path.startswith(("/mcp", "/api/v1/agent/pair", "/api/v1/agent/guide")):
                kw.update(HOSTED)
            elif path.startswith("/api/v1/agent/local/"):
                kw.update(environ_overrides={listeners.ENTRANCE: True, listeners.PEER_CERT: None})
        return super().open(*args, **kw)


def state_dir_of(tmp_path):
    path = tmp_path / "state"
    if not path.exists():
        path.mkdir(mode=0o700, parents=True)
        os.chmod(path, 0o700)
    return path


def make_agent_app(tmp_path, auth=False, probes=False, **config):
    """An app with ``agent.connections`` on and ``state_dir`` under ``tmp_path``. ``probes`` adds one route per guard
    (``/mcp/_probe`` behind ``agent_guard``, ``/api/v1/agent/_probe_page`` behind ``page_guard``, ``_probe_proof`` behind
    ``open_route(proof=True)``)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    config.setdefault("state_dir", str(state_dir_of(tmp_path)))
    config.setdefault("agent", {"connections": True})
    app = make_app(tmp_path, auth=auth, **config)
    app.test_client_class = SiteClient
    if probes:
        def agent_view():
            return jsonify({"bearer": g.agent_bearer, "grant": g.agent_grant["id"], "session_user": session.get("user_id")})

        def page_view():
            return jsonify({"user": g.agent_user})
        def proof_view():
            return jsonify({"ok": True})
        app.add_url_rule("/api/v1/agent/_probe_proof", "agent.probe_proof", guard.open_route(proof_view, proof=True), methods=["POST"])
        app.add_url_rule("/mcp/_probe", "agent.probe_agent", guard.agent_guard(agent_view), methods=["GET", "POST"])
        app.add_url_rule("/api/v1/agent/_probe_page", "agent.probe_page", guard.page_guard(page_view), methods=["GET", "POST"])
    return app


def kept(app, name, user=None):
    """What AnnZarro keeps of the dataset the page calls ``name``: its whole path. ``app``: the app, its config or a page of it."""
    from annzarro.server.agent import datasets
    app = getattr(app, "app", app)
    if isinstance(app, dict):
        return datasets.whole(app, user, name)
    with app.app_context():
        return datasets.whole(app.config, user, name)


def make_token(app, user=None, name="Test agent", allow=True, datasets=None, **allow_options):
    """A real token of a new grant for ``user`` (a login name, or None for the owner). Allowed with ``datasets`` unless ``allow`` is
    False: the grant is made through the store, as ``pair`` does, and allowed as the page's Allow does."""
    from annzarro.server.agent import grants, store, tokens
    config = app.config

    def run(data):
        grant, token = grants.create(data, grants.user_key(user), name, "127.0.0.1", grants.clock(),
                                     account=tokens.account_of(config, grants.user_key(user)))
        if allow:
            grants.allow(data, grants.user_key(user), grant["id"], [kept(app, d, user) for d in datasets or []], allow_options.get("see_view", False), grants.clock(),
                         seen=grants.version(data, grant))
        return grant["id"], token
    return store.update(config, run)[::-1]


def owner_headers(app):
    """Headers of an unlocked page: a fresh owner token (the key exchange is tested with its own route)."""
    assert owner.prepare_run_dir(app.config) is None
    return {owner.HEADER: owner.issue_token(app.config)}


class Page:
    """The user's page as a client: signed in as ``user`` (login on), or unlocked with an owner token (login off). It is a page that has
    just read the state: a decision that does not name a ``version`` carries the one now (``seen``). A test about an older state says so."""

    def __init__(self, app, user=None):
        self.app, self.user = app, user
        if app.config.get("auth_enabled"):
            from annzarro.tests.server.admin_helpers import login
            self.client = login(app, user or "alice")
            self.headers = {}
        else:
            self.client = app.test_client()
            self.headers = owner_headers(app)

    def _send(self, method, path, **kw):
        headers = {**self.headers, **kw.pop("headers", {})}
        return getattr(self.client, method)(f"/api/v1/agent/{path}", headers=headers, **kw)

    def get(self, path, **kw):
        return self._send("get", path, **kw)

    def seen(self, path):
        """The version now of what ``path`` decides on (the user's own for ``pause-all``), or None where there is none."""
        from annzarro.server.agent import grants, renders, store
        kind, _, rest = path.partition("/")
        gid, _, op = rest.partition("/")
        data = store.read(self.app.config)
        if path == "pause-all":
            return grants.user_version(data, grants.user_key((self.user or "alice") if self.app.config.get("auth_enabled") else None))
        if kind == "renders" and op == "consent":
            gid = (renders.read(self.app.config)["requests"].get(gid) or {}).get("grant")
        elif kind != "grants" or op not in ("allow", "resume", "scope", "level"):
            return None
        return grants.version(data, data["grants"][gid]) if gid in data["grants"] else None

    def post(self, path, body=None, **kw):
        body = {} if body is None else body
        seen = self.seen(path) if isinstance(body, dict) and "version" not in body else None
        return self._send("post", path, json=body if seen is None else {**body, "version": seen}, **kw)

    def put(self, path, body=None, **kw):
        return self._send("put", path, json=body, **kw)

    def delete(self, path, **kw):
        return self._send("delete", path, **kw)

    def pair(self, name="Test agent", client=None, **kw):
        """Make a code on this page and redeem it as an agent: ``(token, grant id)``."""
        code = self.post("pairing").get_json()["code"]
        reply = (client or self.app.test_client()).post("/api/v1/agent/pair", json={"code": code, "name": name}, **kw)
        assert reply.status_code == 200, reply.get_data()
        body = reply.get_json()
        return body["token"], body["grant"]


PAGE_ID = "0123456789abcdef"


def upload(dataset="a.zarr", view=None, panels=None, page=PAGE_ID, **extra):
    """A ``PUT view`` body as the page sends it (M2-CONTRACT 3h item 2)."""
    return {"page": page, "dataset": dataset, "view": {"v": 1} if view is None else view, "panels": panels, "dormant": 0, **extra}


def keep_view(config, user, dataset="a.zarr", view=None, panels=None, page=PAGE_ID, dormant=0):
    """A view put straight into the store, past the route."""
    from annzarro.server.agent import views
    return views.put(config, user, page, dataset, {"v": 1} if view is None else view, panels, dormant)


def view_of(config, user):
    """The newest kept view of ``user``, whatever its dataset."""
    from annzarro.server.agent import views
    return views.get(config, user, lambda name: name)


def make_world(tmp_path, auth=False, **config):
    """An app with two small datasets in its data directory, agents on, and (login on) users root, alice and bob."""
    from annzarro.server.auth import AuthManager
    from annzarro.tests.server.rich_store import make_rich_store
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    make_rich_store(tmp_path / "data" / "a.zarr", zarr2=True)
    make_rich_store(tmp_path / "data" / "b.zarr", zarr2=True)
    app = make_agent_app(tmp_path, auth=auth, **config)
    if auth:
        manager = AuthManager(user_file=str(tmp_path / "users" / "users.json"))
        if not manager.get_user("bob"):
            manager.create_user("bob", "correct horse battery")
    return app
