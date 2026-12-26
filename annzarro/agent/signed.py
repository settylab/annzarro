"""The agent's half of the signed way (contract 0.10.0, 7.3): requests over the page's own port, where the entrance cannot be reached.

:class:`SignedWay` signs each request with the agent's key and takes an answer only with AnnZarro's signature over all of it. The messages
come from ``messages.SIGNED``, as on the server's side. It holds no file and opens no connection: ``send`` does (``bridge/page_port.py``
makes one), and records, waiting files and sentences are the caller's.

**Nothing outside a signed message is used**: no other header, no redirect, no text of an answer that fails. Where the signature is missing
or wrong, not even the status says anything about the call. Each error says by ``may_have_happened`` whether the request could have been
carried out; a request is never sent a second time here.
"""
from __future__ import annotations

import base64
import http.client
import json
import secrets
import threading
import time
from typing import NamedTuple, Optional

from annzarro.agent import fingerprint, keys, messages, versions as protection, wire

NONCE_S = 50                # chosen: a nonce lives 60 s from when it was made, and the answer that brought it was on its way for some of them
PROVED_S = 5                # chosen: a request leaves at most this long after the ``hello`` whose signature verified arrived


class Raw(NamedTuple):
    """What ``send(method, path, headers, body)`` returns: ``headers`` as ``(name, value)`` pairs, one that came twice twice.
    ``peer``: where the answer came from, for ``send(..., to=peer)``; None where that cannot be asked for."""
    status: int
    headers: list
    body: bytes
    peer: Optional[tuple] = None


class Answer(NamedTuple):
    """An answer of AnnZarro, whose signature verified. ``next_key``: the text of the announced next key, empty while there is none."""
    status: int
    content_type: str
    body: bytes
    versions: str
    next_key: str

    def json(self):
        return _json(self.body)


class SignedWayError(Exception):
    """``status``: of the answer that came, None where none did."""
    may_have_happened = False

    def __init__(self, status=None):
        super().__init__(f"{type(self).__name__} (status {status})" if status else type(self).__name__)
        self.status = status


class NotSent(SignedWayError):
    """For ``send`` to raise: nothing of the request left. Any ``OSError`` or ``HTTPException`` of it says that some may have."""


class NoAnswer(SignedWayError):
    """``hello`` got no answer, or one without a nonce to sign a request with. Nothing but the question was sent."""


class WrongKey(SignedWayError):
    """``hello`` is not signed by the key the agent holds. Nothing but the question was sent. ``older``: the answer looks like that of an
    AnnZarro before 0.10. ``unknown_host``: it says that it takes no agents under the name that was dialled. Neither is signed, so they may
    choose a sentence and nothing else."""
    older = unknown_host = False


class WayOff(SignedWayError):
    """AnnZarro says, signed, that it takes agents only at its entrance (``agent.plain_http``)."""


class SomethingAnswered(SignedWayError):
    """The answer is not signed by AnnZarro, or answers something else. ``unknown_host``: as in :class:`WrongKey`."""
    may_have_happened = True
    unknown_host = False


class MayHaveHappened(SignedWayError):
    """No answer came, or AnnZarro refused the nonce: somebody on the way may have sent the request before, and kept its answer."""
    may_have_happened = True


class SignedWay:
    """``door`` and ``next_door``: the fingerprints (``AZS1-...``) of AnnZarro's key and, where one was announced, its next key. ``key`` and
    ``grant``: the agent's private key and, once it is allowed, the id of its grant. ``versions``: the list the agent says with each request,
    this release's own where None. Threads may share one object."""

    def __init__(self, send, door, next_door=None, key=None, grant=None, versions=None, clock=time.monotonic):
        self._send, self.key, self.grant, self._clock = send, key, grant, clock
        self.versions = protection.written(protection.KNOWN) if versions is None else versions
        self._doors = list(dict.fromkeys(fingerprint.read(text) for text in (door, next_door) if text))
        self._public = {}               # fingerprint -> the public key, learned from a ``hello``
        self._nonces = []               # (until, nonce, peer) of each ``hello`` that no request has followed yet
        self._lock = threading.Lock()
        self.door = None                # the fingerprint that signed last: what a request is signed for
        self.instance = None

    # ---- the questions ------------------------------------------------------------------------------------------------------------

    def hello(self, invite=None) -> dict:
        """Ask AnnZarro to prove its key. Returns what it says of itself; its nonce is kept for the next request. Raises WrongKey, WayOff,
        NoAnswer or NotSent; none of the agent's own has been sent then."""
        told, nonce = self._hello(invite)
        with self._lock:
            self._nonces = [one for one in self._nonces if one[0] > self._clock()] + [nonce]
        return told

    def _hello(self, invite=None):
        """``(what it says, (until, nonce, peer))``."""
        challenge = secrets.token_hex(16)
        path = f"{wire.HELLO_PATH}?challenge={challenge}" + (f"&invite={invite}" if invite else "")
        try:
            raw = self._send("GET", path, {"Accept-Encoding": "identity"}, None)
        except (OSError, http.client.HTTPException):
            raise NoAnswer() from None
        until = self._clock() + PROVED_S
        told = _json(raw.body)
        told = told if isinstance(told, dict) else {}
        door, public = self._key_in(told.get("public_key"))
        signature = _once(raw.headers, wire.SIGNATURE_HEADER)
        if public is None or not signature or not keys.verified(public, messages.signed(messages.HELLO, {
                "challenge": challenge, "path": path, "status": f"{raw.status:03d}", "body-hash": messages.digest(raw.body)}), signature):
            wrong = WrongKey(raw.status)
            wrong.older = told.get("annzarro") is True and "versions" not in told
            wrong.unknown_host = _unknown_host(raw)
            raise wrong
        if raw.status != 200:
            raise WayOff(raw.status)
        with self._lock:
            self._public[door], self.instance = public, told.get("instance")
            self._met(door)
        return told, (until, told.get("nonce"), raw.peer)

    def request(self, method, path, body=b"", content_type="") -> Answer:
        """One request with the agent's signature. ``path`` is below the address of AnnZarro, with its query. An answer of AnnZarro is returned
        whatever its status; everything else raises."""
        nonce, door, peer = self._take()
        values = {"door": door, "way": wire.WAY_PAGE, "grant": self.grant or "", "method": method, "path": path, "nonce": nonce,
                  "versions": self.versions, "content-type": content_type, "body-hash": messages.digest(body)}
        message = messages.signed(messages.REQUEST, values)
        headers = {header: values[name] for name, header in messages.HEADERS[messages.REQUEST].items() if values[name]}
        return self._ask(method, path, {**headers, wire.SIGNATURE_HEADER: keys.sign(self.key, message)}, body, nonce, message, peer)

    def collect(self, name, invite="") -> dict:
        """``collect`` (6.3 step 4): what AnnZarro says of this key. ``invite`` is the invitation's 16 characters, or nothing."""
        nonce, door, peer = self._take()
        message = messages.collect_message(door, wire.WAY_PAGE, self.instance, invite, nonce, name)
        body = json.dumps({"key": base64.b64encode(keys.spki(self.key.public_key())).decode("ascii"), "name": name, "invite": invite, "nonce": nonce,
                           "door": door, "way": wire.WAY_PAGE, "signature": keys.sign(self.key, message)}).encode("ascii")
        answer = self._ask("POST", wire.COLLECT_PATH, {}, body, nonce, message, peer)
        told = answer.json()
        return told if isinstance(told, dict) else {}

    @property
    def doors(self) -> tuple:
        """The fingerprints that are taken now: AnnZarro's key, and an announced next one. For the caller's record."""
        return tuple(self._doors)

    def _met(self, door) -> None:
        """Under the lock: this key has just signed. The next key is the current one from then on, and the one before it is not taken again."""
        if door not in self._doors:
            return                      # it was dropped while its answer was on the way
        if door != self._doors[0]:
            self._doors = [door]
            self._public = {door: self._public[door]}
        self.door = door

    def accept(self, public_key) -> str:
        """Take answers signed by this key too (SubjectPublicKeyInfo, DER): an announced next key. Whether to believe the announcement is the
        caller's decision, from an :class:`Answer`. Returns its fingerprint."""
        door, public = fingerprint.of(public_key, wire.SERVER_KEY_PREFIX), keys.from_spki(public_key)
        with self._lock:
            self._doors = [self._doors[0], door] if door != self._doors[0] else self._doors
            self._public = {one: key for one, key in {**self._public, door: public}.items() if one in self._doors}      # not one announced before
        return door

    # ---- nonces: each for one request -----------------------------------------------------------------------------------------------

    def _take(self):
        """``(nonce, door, peer)`` of a ``hello`` whose signature has just verified: the caller's, or a new one, which no other thread sees.
        The nonces an answer brings are not used: between it and the next request the address may have come to lead elsewhere."""
        with self._lock:
            found = next((one for one in self._nonces if one[0] > self._clock()), None) if self.door else None
            if found:
                self._nonces.remove(found)
        _, nonce, *peer = found or self._hello()[1]
        if not isinstance(nonce, str) or not nonce:
            raise NoAnswer(200)
        return nonce, self.door, peer[0] if peer else None

    # ---- answers --------------------------------------------------------------------------------------------------------------------

    def _ask(self, method, path, headers, body, nonce, message, peer) -> Answer:
        with self._lock:
            before = dict(self._public)
        try:
            raw = self._send(method, path, {**headers, "Accept-Encoding": "identity"}, body or None, **({"to": peer} if peer else {}))
        except (OSError, http.client.HTTPException):
            raise MayHaveHappened() from None
        answer = self._read(raw, nonce, message, before)
        told = answer.json() if answer.status == 401 else None
        if isinstance(told, dict) and told.get("error") == "nonce_refused":
            with self._lock:
                self._nonces = []
            raise MayHaveHappened(answer.status)
        return answer

    def _read(self, raw, nonce, message, before) -> Answer:
        """The answer, if AnnZarro signed every field of it as the answer to ``message``. ``before``: the keys that were taken when it was sent;
        another thread may have met the next key since."""
        said = {name: _once(raw.headers, header) for name, header in messages.HEADERS[messages.ANSWER].items()}
        signature = _once(raw.headers, wire.SIGNATURE_HEADER)
        other = SomethingAnswered(raw.status)
        other.unknown_host = _unknown_host(raw)
        if signature is None or None in said.values():
            raise other
        try:
            signed = messages.signed(messages.ANSWER, {**said, "nonce": nonce, "status": f"{raw.status:03d}", "body-hash": messages.digest(raw.body),
                                                       "request-hash": messages.digest(message)})
        except ValueError:
            raise other from None
        with self._lock:
            known = list({**before, **self._public}.items())
        door = next((door for door, public in known if keys.verified(public, signed, signature)), None)
        if door is None:
            raise other
        with self._lock:
            self._met(door)
        return Answer(raw.status, said["content-type"], raw.body, said["versions"], said["next-key"])

    def _key_in(self, text):
        """``(fingerprint, public key)`` where ``text`` is a key this agent holds the fingerprint of."""
        try:
            spki = base64.b64decode(text, validate=True)
            door = next((door for door in self._doors if fingerprint.matches(door, spki, wire.SERVER_KEY_PREFIX)), None)
            return (door, keys.from_spki(spki)) if door else (None, None)
        except (ValueError, TypeError):
            return None, None


def _unknown_host(raw) -> bool:
    """Whether an answer without AnnZarro's signature says that it takes no agents under the name that was dialled."""
    told = _json(raw.body) if raw.status == 403 else None
    return isinstance(told, dict) and told.get("error") == "unknown_host"


def _once(headers, name):
    """The value of a header, empty where it is absent; None where it came twice."""
    found = [value for key, value in headers if key.lower() == name.lower()]
    return None if len(found) > 1 else found[0] if found else ""


def _json(body):
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
