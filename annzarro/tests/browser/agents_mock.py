"""The agent routes of M2-CONTRACT section 3, mocked through Playwright's route interception, for the page's browser tests.

The mock answers exactly the shapes of section 3 and 3a of the contract, and enforces the guards the page must live with:
login off needs the owner header on every route but ``hello`` and ``owner`` (else ``403 {"error": "locked"}``), an
``Authorization`` header is refused (``bearer_not_accepted``), and five wrong unlock keys a minute are ``429``. Every request is
recorded, so a test can assert what the page sent (and what it never sent). The integrator moves these tests to the real server
when server-core lands; the mock's answers are the contract, not a guess about the server.
"""
import base64
import json
import re
import time

from annzarro.server.agent import page_routes, proposal_form

INSTANCE = "3f9c21ab6d0e4c57a1b2c3d4e5f60718"
OWNER_KEY = "0123456789abcdef0123456789abcdef"
OWNER_TOKEN = "azown_" + "t" * 40
ROUTE = re.compile(r".*/api/v1/agent/.*")
#: a 1 x 1 PNG, the layout image of a proposal that was drawn first
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpUhQAAAABJRU5ErkJggg==")


def grant(gid="g1", name="Claude Code", status="allowed", datasets=("fixture_small.zarr",), **over):
    base = {"id": gid, "name": name, "status": status, "created": "2026-12-11T14:00:00Z", "last_used": None, "last_address": None,
            "datasets": list(datasets), "level": "ask", "level_page": None, "max_level": "change", "see_view": False,
            "scopes": {d: {"images": "ask", "values": False} for d in datasets},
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
        self.proposals = []           # rows as the server's store holds them (proposal_form.row), with "text" and "findings" beside
        self.activity = []
        self.dataset_names = {}       # what the server says each path is called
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

    def propose(self, document, *, pid=None, gid="g1", agent="Claude Code", dataset="fixture_small.zarr", mode="replace",
                description="A proposal.", reason="To look.", findings=(), render=None, now=None):
        """A pending proposal of ``document``, made as ``propose_view`` makes one: the same preparation, hash and row. Returns the row."""
        pid = pid or f"{len(self.proposals) + 1:032x}"
        row, text = proposal_form.row(pid=pid, user="owner", grant=gid, agent=agent, dataset=dataset, mode=mode,
                                      description=description, reason=reason, findings=list(findings), render=render,
                                      document=proposal_form.prepare(document, description), now=time.time() if now is None else now)
        self.proposals.append({**row, "text": text, "findings": list(findings)})
        self.bump()
        return self.proposals[-1]

    def end(self, pid, status, why=None):
        """What the agent, the clock or another tab does to a proposal."""
        row = next(p for p in self.proposals if p["id"] == pid)
        row.update(status=status, why=why, decided_ts=time.time(), reviewing_until=None)
        self.bump()

    def state(self):
        return {"policy": {**self.policy, "reach": self.reach}, "login": self.login, "owner_warning": not self.login and not self.reach["desktop"],
                "grants": [{**g, "paused": bool(g["paused"] or self.paused)} for g in self.grants], "pairing": ({"live": True, "expires": self.pairing["expires"]} if self.pairing else None), "renders": [{"always_offered": self.policy.get("images") != "ask", **r} for r in self.renders], "drawn": self.drawn,
                "proposals": [proposal_form.public(p, "card", now=time.time()) for p in self.proposals if p["status"] == "pending"],
                "activity_tail": self.activity, "paused": self.paused,
                "dataset_names": self.dataset_names}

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
        if isinstance(payload, bytes):
            route.fulfill(status=status, headers=out, body=payload)
            return
        route.fulfill(status=status, headers=out, body="" if status == 304 else json.dumps(payload))

    def proposal_answer(self, method, pid, op, body):
        """``proposals/<id>[/image|accept|decline|result]`` of contract section 3, with the store's rules of section 4.3."""
        row = next((p for p in self.proposals if p["id"] == pid), None)
        if row is None:
            return 404, {"error": "not_found"}, {}
        now = time.time()
        if method == "GET" and not op:
            return 200, proposal_form.public(row, "page", now=now, document=row["text"], findings=row["findings"]), {"Cache-Control": "no-store"}
        if method == "GET" and op == "image":
            return (200, PNG, {"Content-Type": "image/png"}) if row["render"] else (404, {"error": "not_found"}, {})
        if method != "POST" or op not in ("accept", "decline", "result"):
            return 404, {"error": "not_found"}, {}
        validate = {"accept": proposal_form.accept_body, "decline": proposal_form.decline_body, "result": proposal_form.result_body}[op]
        upload = validate(body)
        if upload is None:
            return 400, {"error": "bad_body"}, {}
        if op != "result" and row["status"] != "pending":
            return 409, {"error": "not_pending", "status": row["status"]}, {}
        if op != "decline" and upload["sha256"] != row["sha256"]:
            return 409, {"error": "hash_mismatch"}, {}
        if op == "accept":
            if upload["auto"]:
                return 403, {"error": "level", "why": "level_ask"}, {}
            row.update(status="accepted", applied="by_user", decided_ts=now, reviewing_until=None)
        elif op == "decline":
            row.update(status="declined", decided_ts=now, reviewing_until=None)
        else:
            wanted = "accepted" if upload["phase"] == "accepted" else "pending"
            if row["status"] != wanted:
                return 200, {"kept": False}, {}
            if upload["phase"] == "preview":
                row["reviewing_until"] = now + proposal_form.REVIEW_S
                row["expires_ts"] = max(row["expires_ts"], row["reviewing_until"])
            elif upload["phase"] == "discarded":
                row["reviewing_until"] = None
            row["results"][upload["phase"]] = {"at": now, **proposal_form.own_result(row, upload)}
        self.bump()
        return 200, ({"kept": True} if op == "result" else {"status": row["status"]}), {}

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
                self.pairing = {"code": "K7QF-2MXD-9HRT-W4PC", "expires": "2099-01-01T00:00:00Z"}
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
        m = re.fullmatch(r"proposals/([^/]+)(?:/(image|accept|decline|result))?", path)
        if m:
            return self.proposal_answer(method, m.group(1), m.group(2), body)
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
