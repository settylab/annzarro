"""The agent routes of M2-CONTRACT section 3, mocked through Playwright's route interception, for the page's browser tests.

The mock answers exactly the shapes of section 3 and 3a of the contract, and enforces the guards the page must live with:
login off needs the owner header on every route but ``hello`` and ``owner`` (else ``403 {"error": "locked"}``), an
``Authorization`` header is refused (``bearer_not_accepted``). Every request is recorded, so a test can assert what the page sent
(and what it never sent).

Unlock and Lock are not written here. ``POST owner``, ``DELETE owner`` and the ``locked`` refusal are answered by the server's own
routes and page guard (``owner_routes``, ``guard.page_guard``) over a state directory of the mock's own: a wrong key is
``invalid_key`` however many came before, a key works once, and Lock ends every owner token. Only the first key and the first token
are fixed (``OWNER_KEY``, ``OWNER_TOKEN``), so that a test can name them.

The user's decisions (a grant's routes, Pause all, Revoke all) are the server's too: ``page_routes`` over that state directory. ``grants`` and
``paused`` stay plain values a test sets and reads: they are written to the store before a decision and read from it after, and the
version of each is the store's. ``elsewhere`` is a decision on another page of the user.
"""
import base64
import contextlib
import json
import os
import re
import secrets
import shutil
import tempfile
import time
import weakref
import zlib
from types import SimpleNamespace
from unittest import mock as patching
from urllib.parse import parse_qs, urlsplit

from flask import Blueprint, Flask, jsonify

from annzarro.server.agent import (AgentState, datasets as datasets_module, grants as grant_rules, guard, guides as guides_module, levels, owner, owner_routes, page_routes,
                                   proposal_form, proposals, quiet, state as state_module, store)

INSTANCE = "3f9c21ab6d0e4c57a1b2c3d4e5f60718"
OWNER_KEY = "0123456789abcdef0123456789abcdef"
OWNER_TOKEN = owner.TOKEN_PREFIX + "t" * 40
#: the example of the contract (0.10.0, 5.2): AnnZarro's key, and the connect string of a prompt
SERVER_KEY = "AZS1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-EV"
CONNECT = "AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF"
ROUTE = re.compile(r".*/api/v1/agent/.*")
DECISION = re.compile(r"grants/([^/]+)/(allow|deny|revoke|pause|resume|scope|level)|pause-all|revoke-all")
KEPT = ("status", "datasets", "see_view", "scopes", "paused")      # what the store holds of a row and a decision may change
#: a 1 x 1 PNG, the layout image of a proposal that was drawn first
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpUhQAAAABJRU5ErkJggg==")


def grant(gid="g1", name="Claude Code", status="allowed", datasets=("fixture_small.zarr",), **over):
    base = {"id": gid, "name": name, "status": status, "created": "2026-12-11T14:00:00Z", "last_used": None, "last_address": None,
            "datasets": list(datasets), "level": "ask", "level_page": None, "max_level": "change", "see_view": False,
            "scopes": {d: {"images": "ask", "values": False} for d in datasets},
            "paused": False, "expires": "2027-01-10T14:00:00Z"}
    base.update(over)
    return base


def _owner_app(state_dir):
    """The server's own owner and page routes, and one route behind its page guard that says whether a request is an unlocked page's."""
    app = Flask(__name__)
    app.config.update(SECRET_KEY=secrets.token_hex(16), state_dir=state_dir, auth_enabled=False, agent={"connections": True},
                      allowed_hosts=["lab.example.org"], user_file=os.path.join(state_dir, "users.json"))      # the audit log beside it
    app.extensions["annzarro_agent"] = AgentState(instance=INSTANCE)
    bp = Blueprint("agent", __name__)
    owner_routes.add_to(bp)
    page_routes.add_to(bp)
    bp.add_url_rule("/_unlocked", "unlocked", guard.page_guard(lambda: jsonify({})), methods=["GET"])
    app.register_blueprint(bp)
    return app


class AgentMock:
    def __init__(self, login=False, owner=True, reach=None, policy=None):
        self.login = login
        self.visitors_agents = None      # how many agents visitors have, where they may have any
        state_dir = tempfile.mkdtemp(prefix="agents-mock-")
        weakref.finalize(self, shutil.rmtree, state_dir, ignore_errors=True)
        self.app = _owner_app(state_dir)
        self._first_token = True
        self.token = None            # the token the tests seed into a page's storage; None: nobody unlocked yet
        self._start(owner)
        self.grants = []
        self.renders = []
        self.drawn = []
        self.details = {}               # render id -> its `panels_detail`, for `GET renders/<id>` (Add to view)
        self.images = {}                # render id -> its `images`, for the same route (the pictures of a check)
        self.proposals = []           # rows as the server's store holds them (proposal_form.row), with "text" and "findings" beside
        self.guides = []              # rows as `GET state` has them (guides.cards): one that waits has no page
        self.activity = []
        self.dataset_names = {}       # what the server says each path is called
        self.other_files = set()      # datasets that are not the open one though they bear its name (is_open)
        self.older_activity = []      # served by `activity?before=` (paging back through the log)
        self.last_query = ""
        self.pairing = None           # {code, expires}: what `POST pairing` returned; `state` carries only {live, expires} (the code is shown once)
        self.views = []               # the bodies the validator took
        self.paused = False
        self.version = 1
        self.requests = []
        self.reach = {"server_port": 8765, "prefix": "", "https": False, "listen_loopback": True, "proxy": None, "hosted": False,
                      "machine": "node01", "desktop": False, "local_connect": True, "elsewhere": None, "program": None, **(reach or {})}
        self.policy = {"images": "on", "values": False, "public_url": None, "reach_note": None, **(policy or {})}

    # -- owner proof: the server's module -----------------------------------
    @contextlib.contextmanager
    def _fixed_secrets(self):
        """While this holds, the server's module makes ``OWNER_KEY`` as a key, and ``OWNER_TOKEN`` as the mock's first token (every
        later token is random, as on the server: two unlocked pages hold different ones)."""
        def token_urlsafe(size):
            first, self._first_token = self._first_token, False
            return OWNER_TOKEN[len(owner.TOKEN_PREFIX):] if first else secrets.token_urlsafe(size)
        with patching.patch.object(owner, "secrets", SimpleNamespace(token_hex=lambda size: OWNER_KEY, token_urlsafe=token_urlsafe)):
            yield

    def _start(self, unlocked):
        assert owner.prepare_run_dir(self.app.config) is None
        with self._fixed_secrets():
            assert owner.make_unlock_key(self.app.config)[0] == OWNER_KEY      # what `annzarro agent unlock` printed
        if unlocked:
            self.token = self.unlock_elsewhere()

    def unlock_elsewhere(self):
        """An owner token of another page (or of this one, at the start), as an unlock makes it."""
        with self._fixed_secrets():
            return owner.issue_token(self.app.config)

    def live(self, token):
        """Whether the server's module still takes ``token``."""
        return owner.token_valid(self.app.config, token)

    def _server(self, method, path, url, headers, data=None):
        """``(status, JSON)`` of the server's own route for this request."""
        at = urlsplit(url)
        sent = {k: v for k, v in headers.items() if k in ("authorization", "content-type", "origin", "referer", "sec-fetch-site",
                                                          owner.HEADER.lower())}
        # the datasets of a test need not be on the disk: every name is one the user may read
        with self._fixed_secrets(), patching.patch.object(datasets_module, "resolve", lambda config, user, text: text):
            reply = self.app.test_client().open(path, method=method, base_url=f"{at.scheme}://{at.netloc}", headers=sent, data=data)
        return reply.status_code, reply.get_json(silent=True)

    # -- the user's decisions: the server's routes ---------------------------
    def _to_store(self):
        """The rows and ``paused`` as a test left them, in the server's store; a row's version stays what it was."""
        config, now, ids = self.app.config, time.time(), {g["id"] for g in self.grants}
        config["agent"] = {"connections": True, "images": self.policy["images"], "values": self.policy["values"]}

        def put(data):
            data["grants"] = {gid: held for gid, held in data["grants"].items() if gid in ids}
            for row in self.grants:
                held = data["grants"].setdefault(row["id"], {"id": row["id"], "user": grant_rules.OWNER, "created_ts": now, "last_used_ts": None,
                                                             "expires_ts": now + 86400, "token_hash": f"hash-{row['id']}"})
                held.update(name=row["name"], **{key: row[key] for key in KEPT})
            if self.paused != data["paused"].get(grant_rules.OWNER, False):
                data["paused"][grant_rules.OWNER] = self.paused
        store.update(config, put)

        def hold(rows):
            for row in self.grants:
                was = rows.pop(row["id"], {})
                if row["level"] != "ask":
                    same = (was.get("level"), was.get("page")) == (row["level"], row["level_page"])
                    rows[row["id"]] = was if same else {"level": row["level"], "page": row["level_page"], "until": now + levels.LEASE_S, "images": "a mark"}
        levels._update(config, hold)

    def _from_store(self):
        data = store.read(self.app.config)
        self.paused = data["paused"].get(grant_rules.OWNER, False)
        for row in self.grants:
            held = json.loads(json.dumps(data["grants"][row["id"]]))
            now = levels.of(self.app.config, held)
            row.update(level=now["level"], level_page=now["level_page"], **{key: held[key] for key in KEPT})
        self.bump()

    def _shown(self, row):
        """A row as ``GET state`` and the replies give it."""
        data = store.read(self.app.config)
        return {"images": grant_rules.images_told(self.app.config, data, data["grants"][row["id"]]), **row,
                "paused": bool(row["paused"] or self.paused), "version": grant_rules.version(data, data["grants"][row["id"]])}

    def _decide(self, method, path, url, headers, body):
        """The server's own answer to a decision, each grant in it as the test's row shows it."""
        self._to_store()
        if self.login:       # the server app here has no sign-in: the session's place is taken by a token the page never sees
            headers = {**headers, owner.HEADER.lower(): owner.issue_token(self.app.config)}
        status, told = self._server(method, f"/api/v1/agent/{path}", url, {**headers, "content-type": "application/json"}, json.dumps(body or {}))
        self._from_store()
        rows = {row["id"]: self._shown(row) for row in self.grants}
        if "grants" in told:
            told.update(grants=list(rows.values()), dataset_names=self.dataset_names)
        if "grant" in told:
            told.update(grant=rows[told["grant"]["id"]], dataset_names=self.dataset_names)
        return status, {**rows[told["id"]], "dataset_names": self.dataset_names} if told.get("id") in rows else told, {}

    def elsewhere(self, path, body=None):
        """A decision on another page of the user, made on the state as it is now."""
        self._to_store()
        at = DECISION.fullmatch(path).group(1)
        version = self._shown(next(g for g in self.grants if g["id"] == at))["version"] if at else grant_rules.user_version(store.read(self.app.config), grant_rules.OWNER)
        status, told, _ = self._decide("POST", path, "http://127.0.0.1/", {owner.HEADER.lower(): owner.issue_token(self.app.config)}, {**(body or {}), "version": version})
        assert status == 200, told
        return told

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

    def offer_guide(self, *steps, gid="g1", agent="Claude Code", dataset="fixture_small.zarr", title="Colors"):
        """A guide that waits: ``steps`` are ``(control, text)``."""
        row = {"id": f"{len(self.guides) + 1:032x}", "grant": gid, "agent": agent, "dataset": dataset, "title": title, "status": "waiting", "page": None,
               "steps": [{"control": control, "panel": None, "text": text} for control, text in steps], "created": "2026-12-11T14:00:00Z", "expires": "2099-01-01T00:00:00Z"}
        self.guides.append(row)
        self.bump()
        return row

    def guide_answer(self, gid, op, body):
        """``guides/<id>/start|decline|end``: the server's shapes, and what they do to the row."""
        row = next((g for g in self.guides if g["id"] == gid), None)
        if row is None:
            return 404, {"error": "not_found"}, {}
        shape = {"start": guides_module.START_BODY, "decline": guides_module.DECLINE_BODY, "end": guides_module.END_BODY}[op]
        if shape.refusal(body) is not None:
            return 400, {"error": "bad_body"}, {}
        if op == "start" and not (body.get("here") and body.get("dataset")) and not self.is_open(row["dataset"], body.get("dataset")):
            return 409, {"error": "other_dataset", "next": guides_module.NOT_OPEN}, {}
        if op == "start":
            row.update(status="running", page=body["page"])
        else:
            self.guides.remove(row)
        self.bump()
        return 200, {"status": "running" if op == "start" else "declined" if op == "decline" else "done" if body["done"] else "ended"}, {}

    def end(self, pid, status, why=None):
        """What the agent, the clock or another tab does to a proposal."""
        row = next(p for p in self.proposals if p["id"] == pid)
        row.update(status=status, why=why, decided_ts=time.time(), reviewing_until=None)
        self.bump()

    def is_open(self, dataset, opened):
        """What ``datasets.is_open`` finds by the real files. There are none here: one name is one dataset, but for those in ``other_files``."""
        return bool(opened) and dataset not in self.other_files and os.path.basename(opened) == os.path.basename(dataset)

    def _against(self, rows, opened):
        return [{**row, "is_open": any(self.is_open(d, opened) for d in row.get("datasets", [row.get("dataset", "")]))} for row in rows]

    def state(self, token=None, opened=None):
        self._to_store()
        state = self._state(token)
        return {**state, **{key: self._against(state[key], opened) for key in ("grants", "renders", "drawn", "proposals", "guides")}}

    def _state(self, token):
        unlock = state_module._unlock(self.app.config, token)      # when the asking page's unlock ends, as the server says it
        return {**({"owner": unlock} if unlock else {}),
                "policy": {**self.policy, "reach": self.reach}, "login": self.login, "owner_warning": not self.login and not self.reach["desktop"],
                "version": grant_rules.user_version(store.read(self.app.config), grant_rules.OWNER), "grants": [self._shown(g) for g in self.grants], "pairing": ({"live": True, "expires": self.pairing["expires"]} if self.pairing else None), "renders": list(self.renders), "drawn": self.drawn,
                "proposals": [proposal_form.public(p, "card", now=time.time()) for p in self.proposals if p["status"] == "pending"],
                "guides": self.guides,
                "activity_tail": self.activity, "paused": self.paused,
                "quiet": quiet.told(store.read(self.app.config), grant_rules.OWNER, time.time()),
                "dataset_names": self.dataset_names, "requests": [],
                **({} if self.visitors_agents is None else {"visitors_agents": self.visitors_agents})}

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
        if path == "owner" and request.method in ("POST", "DELETE") and not self.login:      # with login on the server has no such route
            self._to_store()
            status, payload = self._server(request.method, "/api/v1/agent/owner", request.url, headers, request.post_data_buffer)
            if request.method == "DELETE":
                self._from_store()          # Lock ends the levels
            extra = {"Cache-Control": "no-store"}
        else:
            status, payload, extra = self.answer(request.method, path, headers, body, request.url)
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
        here = self.is_open(row["dataset"], upload["dataset"])
        if op == "accept":
            if not upload["dataset"] or here == upload["here"]:
                return 409, {"error": "other_dataset", "next": proposals.OPEN_CHANGED}, {}
            if upload["auto"]:
                return 403, {"error": "level", "why": "level_ask"}, {}
            row.update(status="closed" if upload["here"] else "accepted", applied=None if upload["here"] else "by_user", decided_ts=now, reviewing_until=None)
        elif op == "decline":
            row.update(status="declined" if here else "closed", decided_ts=now, reviewing_until=None)
        else:
            wanted = "accepted" if upload["phase"] == "accepted" else "pending"
            if not here:
                upload.update(panels=None, subset=None)
            if row["status"] != wanted or not (here or upload["phase"] == "discarded"):
                return 200, {"kept": False}, {}
            if upload["phase"] == "preview":
                row["reviewing_until"] = now + proposal_form.REVIEW_S
                row["expires_ts"] = max(row["expires_ts"], row["reviewing_until"])
            elif upload["phase"] == "discarded":
                row["reviewing_until"] = None
            row["results"][upload["phase"]] = {"at": now, **proposal_form.own_result(row, upload)}
        self.bump()
        return 200, ({"kept": True} if op == "result" else {"status": row["status"]}), {}

    def answer(self, method, path, headers, body, url):
        if headers.get("authorization", "").lower().startswith("bearer"):
            return 403, {"error": "bearer_not_accepted"}, {}
        if path == "hello" and getattr(self, "hello_fail", False):
            return 500, {"error": "starting"}, {}
        if path == "hello" and getattr(self, "hello_missing", False):
            return 404, {"error": "not_found"}, {}
        if path == "hello":
            return 200, {"annzarro": True, "instance": INSTANCE, "mcp": "/mcp", "protocol": 1}, {}
        if path == "owner" and self.login:
            return 404, {"error": "not_found"}, {}
        if not self.login:
            status, refusal = self._server("GET", "/_unlocked", url, headers)
            if status != 200:
                return status, refusal, {}
        if path == "state":
            opened = parse_qs(self.last_query).get("open", [None])[0]
            etag = f'W/"{self.version}-{zlib.crc32((opened or "").encode())}"'
            agent = headers.get("user-agent", "")          # Playwright cannot give WebKit a 304: there the whole state comes each time
            if headers.get("if-none-match") == etag and ("AppleWebKit" not in agent or "Chrome" in agent):
                return 304, None, {"ETag": etag}
            return 200, self.state(headers.get(owner.HEADER.lower()), opened), {"ETag": etag}
        if path == "prompt" and method == "POST":
            return 200, {"connect": CONNECT, "expires": "2099-01-01T00:00:00Z", "port": 8051, "server_key": SERVER_KEY}, {}
        if re.fullmatch(r"pages/[0-9a-f]{16}/bye", path) and method == "POST":
            return 200, {"bye": True}, {}
        if path == "pairing":
            if method == "POST":
                self.pairing = {"code": "K7QF-2MXD-9HRT-W4PC", "expires": "2099-01-01T00:00:00Z"}
                self.bump()
                return 200, self.pairing, {}
            self.pairing = None
            self.bump()
            return 200, {"ok": True}, {}
        if path == "later":        # the server's own route, over the rows as the test left them
            self._to_store()
            status, told = self._server(method, "/api/v1/agent/later", url, {**headers, "content-type": "application/json"}, json.dumps(body or {}))
            self.bump()
            return status, told, {}
        if path == "revoke-visitors":
            self.visitors_agents, n = 0, self.visitors_agents
            self.bump()
            return 200, {"revoked": n}, {}
        if DECISION.fullmatch(path):
            return self._decide(method, path, url, headers, body)
        m = re.fullmatch(r"proposals/([^/]+)(?:/(image|accept|decline|result))?", path)
        if m:
            return self.proposal_answer(method, m.group(1), m.group(2), body)
        m = re.fullmatch(r"guides/([^/]+)/(start|decline|end)", path)
        if m and method == "POST":
            return self.guide_answer(m.group(1), m.group(2), body)
        m = re.fullmatch(r"renders/([^/]+)/(consent|decline|cancel)", path)
        if m:
            r = next((r for r in self.renders if r["id"] == m.group(1)), None)
            if r is None:
                return 404, {"error": "no_such_render"}, {}
            r["status"] = {"consent": "queued", "decline": "declined", "cancel": "cancelled"}[m.group(2)]
            self.bump()
            return 200, r, {}
        m = re.fullmatch(r"renders/([^/]+)", path)
        rows = [r for r in [*self.renders, *self.drawn] if m and r["id"] == m.group(1)]
        if m and method == "GET" and (rows or m.group(1) in self.details or m.group(1) in self.images):
            details = self.details.get(m.group(1), [])
            configs = {p["id"]: {"id": p["id"], "type": p.get("type")} for r in rows for p in r.get("panels") or []}      # what a drawing is of, as the server says it
            configs |= {pid: config for it in details for pid, config in it["panel_set"]["document"]["view"]["layout"]["panelConfigs"].items()}
            return 200, {"id": m.group(1), "document": {"view": {"layout": {"panelConfigs": configs}}}, "panels_detail": details, "images": self.images.get(m.group(1), [])}, {}
        m = re.fullmatch(r"renders/([^/]+)/panels/[^/]+/png", path)
        if m and method == "GET" and m.group(1) in self.images:
            return 200, PNG, {"Content-Type": "image/png"}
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
