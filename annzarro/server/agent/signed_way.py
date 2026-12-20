"""The signed way: agents over the page's own port, where the entrance cannot be reached (contract 0.10.0, 7.3 and 4.4).

What passes there can be read and changed, so every request is signed by the agent's key and every answer by AnnZarro's. The messages and
their fields stand in ``annzarro/agent/messages.py`` (``SIGNED``), for both sides.

:class:`SignedWay` sits before the application. **Nothing outside a signed message is read:** it verifies the signature, then builds the
request the application gets from the signed fields alone, and the answer from the signed fields of an answer. So no code behind it can see
a header, a cookie or a name that somebody on the way put there, and none of today's checks for browsers and tokens applies.

**The one exception is ``Host``, read only to refuse:** a name this server does not know gets ``403 unknown_host`` before anything else, so that a web
page whose name was pointed at this computer cannot use the signed way. That answer is not signed. The name is judged as for any other agent
route: by the rule of every route (``host_rule.answered``), and by that of the agent routes (``guard.host_refusal``), which holds with sign-in too.

A request is taken in this order: the grant and the signature by its key; the nonce, its age and its one use (:mod:`.nonces`); then whatever
``guard.agent_guard`` asks of that key at the entrance. **Everything that says "refused" comes after the nonce was spent.** Somebody on the
way can send a request again and hand over the second answer in place of the first, so before that point AnnZarro can only say that the
nonce was refused, which the agent takes for "the call may have happened". ``unknown_agent`` is the exception: there is no key to ask.

An answer holds the hash of the whole message it answers, so it fits no other request, whoever made that one."""
from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl

from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response
from werkzeug.wsgi import get_input_stream

from annzarro.agent import keys, messages, wire
from annzarro.server import host_rule, jsonlog, listeners
from annzarro.server.policy import agents as settings

from . import guard, hello, identity, key_change, key_check, key_grants, mcp, nonces, store

logger = logging.getLogger(__name__)

#: the routes of a signed request. ``collect`` has a signature of its own, in its body.
ROUTES = frozenset({("GET", wire.HELLO_PATH), ("GET", wire.GUIDE_PATH), ("POST", wire.MCP_PATH), ("DELETE", wire.MCP_PATH)})
CHALLENGE = "challenge"
OFF = "plain_http_off"
#: what the application is told of the connection itself; the rest of its request is made from signed fields
_CONNECTION = ("REMOTE_ADDR", "REMOTE_PORT", "SERVER_NAME", "SERVER_PORT", "SERVER_PROTOCOL", "wsgi.version", "wsgi.url_scheme", "wsgi.errors",
               "wsgi.multithread", "wsgi.multiprocess", "wsgi.run_once", "waitress.client_disconnected", "gunicorn.socket", "werkzeug.socket")


@dataclass
class Signed:
    """What the application finds under ``listeners.SIGNED``. ``key``: the agent's, whose signature verified; None for a ``collect``, whose
    view puts the signed message and its nonce here. ``way``: the word of ``key_check`` for this connection."""
    way: str
    key: Optional[key_grants.Key] = None
    message: Optional[bytes] = None
    nonce: Optional[str] = None


def off(config, way) -> bool:
    """Whether the signed way is closed here: the administrator's word about plain http."""
    return way != key_check.SITE_HTTPS and not settings.setting(config, "agent.plain_http")


def doors(config) -> list:
    """The keys of AnnZarro's a message may be signed for: while a key changes the agent may hold either (``Standing.doors``)."""
    return identity.with_standing(config, lambda folder, now: now.doors(identity.clock(), nonces.LIFE_S))


def _json(error, status, **more):
    return Response(json.dumps({"error": error, **more}) + "\n", status=status, mimetype="application/json", headers={"Cache-Control": "no-store"})


class SignedWay:
    def __init__(self, app, inner):
        self.app, self.inner = app, inner

    def __call__(self, environ, start_response):
        step = self._step(environ)
        if step is None:
            return self.inner(environ, start_response)
        key_change.follow(self.app.config, self.app.extensions["annzarro_agent"].instance)
        try:
            # a page whose name was rebound to this computer has that name here; an agent has an address or a name of this server
            config = self.app.config
            refusal = guard.host_refusal(config, environ, environ.get("HTTP_HOST", "")) if host_rule.answered(config, environ) else {"error": "unknown_host"}
            reply = _json(status=403, **refusal) if refusal else step(environ)
        except HTTPException as error:                  # the body: too long, or the client went away in the middle
            reply = _json("too_large" if error.code == 413 else "bad_request", error.code)
        except identity.IdentityError as error:
            logger.warning("Agents: nothing can be signed: %s", error)
            reply = _json("no_key", 503)
        return reply(environ, start_response)

    def _step(self, environ):
        """Who answers this request; None: the application, as if this were not here."""
        if listeners.on_entrance(environ) or "annzarro_agent" not in self.app.extensions:
            return None
        asked = (environ["REQUEST_METHOD"], environ.get("PATH_INFO", ""))
        if asked == ("GET", wire.HELLO_PATH) and CHALLENGE in dict(_query(environ)):
            return self._hello
        if asked == ("POST", wire.COLLECT_PATH):
            return self._collect
        return self._request if asked in ROUTES and _header(wire.SIGNATURE_HEADER) in environ else None

    # ---- the three questions ------------------------------------------------------------------------------------------------------

    def _hello(self, environ):
        """AnnZarro proves its key to anybody who asks. The public key is in the body: the caller holds its fingerprint."""
        config, path = self.app.config, _path(environ)
        given = dict(_query(environ))
        if not _fits(environ, {CHALLENGE, "invite"}) or not hello.CHALLENGE.fullmatch(given[CHALLENGE]) or not path.isascii() or wire.FIELD_SEP in path:
            return _json("bad_request", 400)
        key = identity.signer(config)[1]
        if off(config, guard.way_of(environ, config)):
            status, told = 403, {"error": OFF}
        else:
            status, told = 200, hello.said(config, self.app.extensions["annzarro_agent"].instance)
        body = json.dumps({**told, "public_key": base64.b64encode(keys.spki(key.public_key())).decode("ascii")}).encode("ascii")
        signature = keys.sign(key, messages.signed(messages.HELLO, {
            CHALLENGE: given[CHALLENGE], "path": path, "status": str(status), "body-hash": messages.digest(body)}))
        return _reply(status, body, {"Content-Type": "application/json", wire.SIGNATURE_HEADER: signature})

    def _request(self, environ):
        config, way = self.app.config, guard.way_of(environ, self.app.config)
        body = _body(environ, mcp.MAX_BODY)
        said = {name: environ.get(_header(header), "") for name, header in messages.HEADERS[messages.REQUEST].items()}
        key = identity.signer(config)[1]
        try:
            could_be = [messages.signed(messages.REQUEST, {
                "door": door, "way": wire.WAY_PAGE, "method": environ["REQUEST_METHOD"], "path": _path(environ),
                "body-hash": messages.digest(body), **said}) for door in doors(config)]
        except ValueError:
            return _json("bad_request", 400)
        grant = store.read(config)["grants"].get(said["grant"])
        if grant is None or not grant.get("spki"):
            # no key to verify it with; the answer is bound to this one message, so it is of use to nobody else
            return self._answer(config, key, _json("unknown_agent", 401), said["nonce"], could_be[0])
        spki = base64.b64decode(grant["spki"])
        public, signature = keys.from_spki(spki), environ[_header(wire.SIGNATURE_HEADER)]
        message = next((one for one in could_be if keys.verified(public, one, signature)), None)
        if message is None:
            return _json("unknown_agent", 401)
        if not nonces.fresh(config, said["nonce"]) or not nonces.spend(config, grant["id"], said["nonce"]):
            reply = _json("nonce_refused", 401)
        elif off(config, way):
            reply = _json(OFF, 403)
        elif not _fits(environ, {"invite"} if environ["PATH_INFO"] == wire.HELLO_PATH else set()):
            reply = _json("bad_request", 400)
        else:
            reply = self._inside(environ, body, Signed(way, key=key_grants.key_of(spki)), said)
        return self._answer(config, key, reply, said["nonce"], message)

    def _collect(self, environ):
        """The body carries the signature, and the view verifies it (:mod:`.collect`). Without one the answer is not signed either."""
        signed = Signed(guard.way_of(environ, self.app.config))
        body = _body(environ, guard.PROOF_BODY)
        reply = self._inside({**environ, "QUERY_STRING": ""}, body, signed, {"content-type": "application/json"})
        if signed.message is None:
            return _reply(reply.status_code, reply.get_data(), {"Content-Type": reply.headers.get("Content-Type", "")})
        return self._answer(self.app.config, identity.signer(self.app.config)[1], reply, signed.nonce, signed.message)

    # ---- what the application gets, and what leaves ---------------------------------------------------------------------------------

    def _inside(self, environ, body, signed, said):
        """The application's answer to a request that holds the signed fields and nothing else."""
        clean = {name: environ[name] for name in _CONNECTION if name in environ}
        clean.update({"REQUEST_METHOD": environ["REQUEST_METHOD"], "SCRIPT_NAME": "", "PATH_INFO": environ["PATH_INFO"],
                      "QUERY_STRING": environ.get("QUERY_STRING", ""), "CONTENT_TYPE": said["content-type"], "CONTENT_LENGTH": str(len(body)),
                      "wsgi.input": _whole(body), listeners.SIGNED: signed})
        versions = messages.HEADERS[messages.REQUEST]["versions"]
        if said.get("versions"):
            clean[_header(versions)] = said["versions"]
        reply = Response.from_app(self.inner, clean, buffered=True)
        if jsonlog.ROUTE_GROUP_KEY in clean:
            environ[jsonlog.ROUTE_GROUP_KEY] = clean[jsonlog.ROUTE_GROUP_KEY]        # the server's own count of its requests
        return reply

    def _answer(self, config, key, reply, nonce, message):
        """``reply`` with AnnZarro's signature, and of its headers only those in it. ``message``: what it answers."""
        body, coming = reply.get_data(), key_change.announced(config)
        values = {"nonce": nonce, "status": f"{reply.status_code:03d}", "content-type": reply.headers.get("Content-Type", ""),
                  "next-nonces": ",".join(filter(None, (nonces.make(config), nonces.make(config)))), "next-key": coming.text() if coming else "",
                  "versions": ",".join(map(str, hello.VERSIONS)), "body-hash": messages.digest(body), "request-hash": messages.digest(message)}
        signature = keys.sign(key, messages.signed(messages.ANSWER, values))
        headers = {header: values[name] for name, header in messages.HEADERS[messages.ANSWER].items()}
        return _reply(reply.status_code, body, {**headers, wire.SIGNATURE_HEADER: signature})


def _reply(status, body, headers):
    reply = Response(body, status=status)
    del reply.headers["Content-Type"]                   # werkzeug's own, where the answer has none
    for name, value in {**headers, "Cache-Control": "no-store"}.items():
        if value:
            reply.headers[name] = value
    return reply


def _whole(body):
    from io import BytesIO
    return BytesIO(body)


def _body(environ, limit) -> bytes:
    return get_input_stream(environ, max_content_length=limit).read()


def _header(name) -> str:
    """Where the environment of a request has the header ``name``."""
    name = name.upper().replace("-", "_")
    return name if name == "CONTENT_TYPE" else f"HTTP_{name}"


def _path(environ) -> str:
    """The path below the application's root, with its query as it came."""
    query = environ.get("QUERY_STRING", "")
    return environ["PATH_INFO"] + (f"?{query}" if query else "")


def _query(environ) -> list:
    return parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)


def _fits(environ, names) -> bool:
    """Whether the query has only ``names``, each once."""
    asked = [name for name, _ in _query(environ)]
    return set(asked) <= names and len(asked) == len(set(asked))
