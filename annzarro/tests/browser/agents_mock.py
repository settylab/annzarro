"""The agent routes of M2-CONTRACT section 3, mocked through Playwright's route interception, for the page's browser tests.

The mock answers exactly the shapes of section 3 and 3a of the contract, and enforces the guards the page must live with:
login off needs the owner header on every route but ``hello`` and ``owner`` (else ``403 {"error": "locked"}``), an
``Authorization`` header is refused (``bearer_not_accepted``), and five wrong unlock keys a minute are ``429``. Every request is
recorded, so a test can assert what the page sent (and what it never sent). The integrator moves these tests to the real server
when server-core lands; the mock's answers are the contract, not a guess about the server.
"""
import json
import re

from annzarro.server.agent import page_routes

INSTANCE = "3f9c21ab6d0e4c57a1b2c3d4e5f60718"
OWNER_KEY = "0123456789abcdef0123456789abcdef"
OWNER_TOKEN = "azown_" + "t" * 40
ROUTE = re.compile(r".*/api/v1/agent/.*")


def grant(gid="g1", name="Claude Code", status="allowed", datasets=("fixture_small.zarr",), **over):
    base = {"id": gid, "name": name, "status": status, "created": "2026-12-11T14:00:00Z", "last_used": None, "last_address": None,
            "datasets": list(datasets), "level": "ask", "see_view": False, "scopes": {d: {"images": "ask", "values": False} for d in datasets},
            "paused": False, "expires": "2027-01-10T14:00:00Z"}
    base.update(over)
    return base


class AgentMock:
    def __init__(self, login=False, owner=True, reach=None, policy=None):
        self.login = login
        self.token = OWNER_TOKEN if owner else None     # the token the server holds; None: nobody unlocked yet
        self.grants = []
        self.renders = []
        self.drawn = []
        self.activity = []
        self.older_activity = []      # served by `activity?before=` (paging back through the log)
        self.last_query = ""
        self.pairing = None           # {code, expires}: what `POST pairing` returned; `state` carries only {live, expires} (the code is shown once)
        self.views = []               # the bodies the validator took
        self.paused = False
        self.version = 1
        self.wrong_keys = 0
        self.requests = []
        self.reach = {"server_port": 8765, "prefix": "", "https": False, "listen_loopback": True, "proxy": None, "cert_sha256": None,
                      "machine": "node01", "hints": [], "desktop": False, "local_connect": True, **(reach or {})}
        self.policy = {"images": "on", "values": False, "public_url": None, "reach_note": None, **(policy or {})}

    # -- state -------------------------------------------------------------
    def bump(self):
        self.version += 1

    def state(self):
        return {"policy": {**self.policy, "reach": self.reach}, "login": self.login, "owner_warning": not self.login and not self.reach["desktop"],
                "grants": [{**g, "paused": bool(g["paused"] or self.paused)} for g in self.grants], "pairing": ({"live": True, "expires": self.pairing["expires"]} if self.pairing else None), "renders": [{"always_offered": self.policy.get("images") != "ask", **r} for r in self.renders], "drawn": self.drawn,
                "activity_tail": self.activity, "paused": self.paused}

    def count(self, method, tail):
        return [r for r in self.requests if r["method"] == method and r["path"].endswith(tail)]

    # -- routing -----------------------------------------------------------
    def install(self, context):
        context.route(ROUTE, self.handle)

    def handle(self, route):
        request = route.request
        path, _, self.last_query = request.url.split("/api/v1/agent/", 1)[1].partition("?")
        headers = {k.lower(): v for k, v in request.headers.items()}
        try:
            body = request.post_data_json if request.post_data else None
        except Exception:
            body = None
        if method_is_lock_abort := (request.method == "DELETE" and path == "owner" and getattr(self, "lock_abort", False)):
            self.requests.append({"method": request.method, "path": path, "headers": headers, "body": None, "url": request.url})
            route.abort()
            return
        self.requests.append({"method": request.method, "path": path, "headers": headers, "body": body, "url": request.url})
        status, payload, extra = self.answer(request.method, path, headers, body)
        out = {"X-AnnZarro-Instance": INSTANCE, "Content-Type": "application/json", **extra}
        route.fulfill(status=status, headers=out, body="" if status == 304 else json.dumps(payload))

    def answer(self, method, path, headers, body):
        if headers.get("authorization", "").lower().startswith("bearer"):
            return 403, {"error": "bearer_not_accepted"}, {}
        if path == "hello" and getattr(self, "hello_fail", False):
            return 500, {"error": "starting"}, {}
        if path == "hello" and getattr(self, "hello_missing", False):
            return 404, {"error": "not_found"}, {}
        if path == "hello":
            return 200, {"annzarro": True, "instance": INSTANCE, "mcp": "/mcp", "pairing": "open", "protocol": 1}, {}
        if path == "owner" and method == "POST":
            if (body or {}).get("key") == OWNER_KEY and self.wrong_keys < 5:
                self.token = OWNER_TOKEN
                return 200, {"token": OWNER_TOKEN, "instance": INSTANCE}, {}
            self.wrong_keys += 1
            return (429 if self.wrong_keys > 5 else 403), {"error": "wrong_key"}, {}
        if not self.login and (self.token is None or headers.get("x-annzarro-owner") != self.token):
            return 403, {"error": "locked"}, {}
        if path == "owner" and method == "DELETE":      # contract 3b: ends the token the request carries
            self.token = None
            return 200, {"locked": True}, {}
        if path == "state":
            etag = f'W/"{self.version}"'
            if headers.get("if-none-match") == etag:
                return 304, None, {"ETag": etag}
            return 200, self.state(), {"ETag": etag}
        if path == "pairing":
            if method == "POST":
                self.pairing = {"code": "K7QF-2MXD", "expires": "2099-01-01T00:00:00Z"}
                self.bump()
                return 200, self.pairing, {}
            self.pairing = None
            self.bump()
            return 200, {"ok": True}, {}
        m = re.fullmatch(r"grants/([^/]+)/(allow|deny|revoke|pause|resume|scope)", path)
        if m:
            g = next((g for g in self.grants if g["id"] == m.group(1)), None)
            if g is None:
                return 404, {"error": "no_such_grant"}, {}
            op = m.group(2)
            if op == "allow":
                g.update(status="allowed", datasets=body["datasets"], see_view=bool(body["see_view"]),
                         scopes={d: {"images": "ask", "values": False} for d in body["datasets"]})
            elif op == "deny":
                g["status"] = "denied"
            elif op == "revoke":
                g["status"] = "revoked"
            elif op in ("pause", "resume"):
                g["paused"] = op == "pause"
            elif op == "scope" and set(body) == {"see_view"}:
                g["see_view"] = bool(body["see_view"])
            elif op == "scope":
                g["scopes"][body["dataset"]] = {"images": body["images"], "values": bool(body.get("values", False))}
            self.bump()
            return 200, g, {}
        if path in ("pause-all", "revoke-all"):
            if path == "revoke-all":
                for g in self.grants:
                    g["status"] = "revoked"
            else:
                self.paused = bool((body or {}).get("paused", True))      # contract 3b: false is Resume all; an agent's own pause stays
            self.bump()
            return 200, ({"paused": self.paused} if path == "pause-all" else {"ok": True}), {}
        m = re.fullmatch(r"renders/([^/]+)/(consent|decline|cancel)", path)
        if m:
            r = next((r for r in self.renders if r["id"] == m.group(1)), None)
            if r is None:
                return 404, {"error": "no_such_render"}, {}
            r["status"] = {"consent": "queued", "decline": "declined", "cancel": "cancelled"}[m.group(2)]
            self.bump()
            return 200, r, {}
        if path.startswith("activity"):
            query = dict(q.split("=", 1) for q in (self.last_query or "").split("&") if "=" in q)
            older = [a for a in self.older_activity if not query.get("before") or a["id"] < query["before"]]
            page = older[:2]
            return 200, {"records": page, "before": page[-1]["id"] if older[2:] else None}, {}
        if path == "view":
            # a body is taken only through the server's own validator (M2-CONTRACT 3h item 2): a hand-written 200 is what kept M11 green
            upload = page_routes.view_upload(body)
            if upload is None:
                return 400, {"error": "bad_view"}, {}
            self.views.append(upload)
            return 200, {"kept": True}, {}
        return 404, {"error": "not_found"}, {}
