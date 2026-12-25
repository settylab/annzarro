"""AnnZarro's encrypted door, from the agent's side (contract 0.10.0, 7.1): each request on a connection of its own, to the holder of
AnnZarro's key and to nobody else, with the agent's certificate where it has one. That leaves only for the certificate of AnnZarro's that a
connection without it has met.

:class:`Door` answers the same questions as :class:`signed.SignedWay` and raises the same errors, so what stands on them need not ask which
way is in use."""
from __future__ import annotations

import base64
import json
import time
from typing import Optional

from annzarro.agent import fingerprint, keys, messages, signed, versions, wire

from . import transport

FIRST_DIAL_S = 5.0                  # chosen by the contract: how long a door that says nothing is waited for
LISTEN_S = 1.0                      # chosen: how long a refusal is listened for before the empty question is written
_NEXT_KEY = messages.HEADERS[messages.ANSWER]["next-key"]


class Door:
    way = wire.WAY_ENTRANCE

    def __init__(self, host: str, port: int, door: str, next_door: Optional[str] = None, key=None, certificate=None, proxy: Optional[str] = None,
                 timeout: float = transport.TIMEOUT_S):
        """``door``, ``next_door``: the fingerprints of AnnZarro's key. ``certificate``: the files of the agent's certificate and key.
        ``proxy``: only one the caller named; the environment's is never used."""
        self.url = transport.Target("https", host, port, "").origin
        self.door, self.next_door = fingerprint.read(door), None
        if next_door:
            self._coming(fingerprint.read(next_door))
        self.key, self.certificate, self.proxy, self.timeout = key, certificate, proxy, timeout
        self.instance, self._nonce, self._until = None, None, 0.0
        self._shown = None              # AnnZarro's certificate, once its key has answered

    @property
    def doors(self) -> tuple:
        """The fingerprints that are taken now, as :attr:`signed.SignedWay.doors`."""
        return (self.door, self.next_door) if self.next_door else (self.door,)

    def accept(self, public_key) -> str:
        """Take this key too, as :meth:`signed.SignedWay.accept`."""
        door = fingerprint.of(public_key, wire.SERVER_KEY_PREFIX)
        self._coming(door)
        return door

    def _coming(self, door) -> None:
        self.next_door = door if door != self.door else self.next_door

    def _ask(self, method, path, body, content_type, certificate, listen=0.0):
        """Raises NotSent where no connection was made, and ConnectionFailed where it broke afterwards. ``listen``: the seconds a refusal of
        the certificate is listened for before anything is written. ``body``: the bytes, or what makes them of the key that answered."""
        connection = transport.Connection(self.url, self.door, self.next_door, proxy=self.proxy, certificate=certificate, timeout=self.timeout, shown_before=self._shown)
        try:
            connection.open()
        except transport.StepError as error:
            raise signed.NotSent() from error
        self._shown = connection.shown
        if connection.key == self.next_door:            # the next key has answered: the old one is not taken again
            self.door, self.next_door = connection.key, None
        with connection:
            why = connection.refusal(listen) if listen else None
            if why:
                refused = transport.ConnectionClosed("The certificate was refused.")
                refused.refused = why
                raise refused
            body = body(connection.key) if callable(body) else body
            headers = {versions.HEADER: versions.written(versions.KNOWN), **({"Content-Type": content_type} if content_type else {})}
            return connection.request(method, path, body or None, headers)

    def hello(self) -> dict:
        """What AnnZarro says of itself to anybody. Raises NotSent or NoAnswer."""
        try:
            told = self._ask("GET", wire.HELLO_PATH, None, "", None).json()
        except transport.StepError:
            raise signed.NoAnswer() from None
        if not isinstance(told, dict) or told.get("annzarro") is not True:
            raise signed.NoAnswer()
        self.instance, self._nonce, self._until = told.get("instance"), told.get("nonce"), time.monotonic() + signed.NONCE_S
        return told

    @property
    def met(self) -> bool:
        """Whether AnnZarro's key has answered."""
        return self._shown is not None

    def _ask_as_agent(self, *what, **how):
        """:meth:`_ask` with the agent's certificate. AnnZarro may have its key in a new certificate since: that is learned once more, by a
        connection without the agent's. Before that nothing was sent."""
        if self.certificate and not self.met:
            self.hello()
        try:
            return self._ask(*what, self.certificate, **how)
        except signed.NotSent as error:
            if not isinstance(error.__cause__, transport.AnotherCertificate):
                raise
        self.hello()
        return self._ask(*what, self.certificate, **how)

    def request(self, method, path, body=b"", content_type="") -> signed.Answer:
        """One request with the agent's certificate. Raises NotSent, NoAnswer or MayHaveHappened; nothing is sent twice."""
        try:
            return _answer(self._ask_as_agent(method, path, body, content_type))
        except transport.StepError as error:
            # with a body the alert that says why is often lost, so one empty question asks for it. Refused there, the request was never read.
            why = getattr(error, "refused", None) or self._refused()
        if why is None:
            raise signed.MayHaveHappened()
        told = {"error": "ended", "why": "expired"} if why == "expired" else {"error": "unknown_agent"}
        return signed.Answer(401, "application/json", json.dumps(told).encode("ascii"), "", "")

    def _refused(self) -> Optional[str]:
        try:
            self._ask_as_agent("GET", wire.HELLO_PATH, None, "", listen=LISTEN_S)
        except transport.StepError as error:
            return getattr(error, "refused", None)
        except (signed.NotSent, signed.NoAnswer):
            pass
        return None

    def collect(self, name, invite="") -> dict:
        if not self._nonce or time.monotonic() >= self._until:
            self.hello()
        nonce, self._nonce = self._nonce, None
        if not isinstance(nonce, str) or not nonce or not isinstance(self.instance, str):
            raise signed.NoAnswer(200)
        try:
            told = self._ask("POST", wire.COLLECT_PATH, lambda door: collect_body(self.key, door, self.way, self.instance, invite, nonce, name),
                             "application/json", None).json()
        except transport.StepError:
            raise signed.MayHaveHappened() from None
        if isinstance(told, dict) and told.get("error") == "nonce_refused":
            raise signed.MayHaveHappened(401)
        return told if isinstance(told, dict) else {}


def collect_body(key, door, way, instance, invite, nonce, name) -> bytes:
    signature = keys.sign(key, messages.collect_message(door, way, instance, invite, nonce, name))
    return json.dumps({"key": base64.b64encode(keys.spki(key.public_key())).decode("ascii"), "name": name, "invite": invite, "nonce": nonce,
                       "door": door, "way": way, "signature": signature}).encode("ascii")


def _answer(got: transport.Answer) -> signed.Answer:
    return signed.Answer(got.status, got.headers.get("content-type", ""), got.body, got.headers.get(versions.HEADER.lower(), ""),
                         got.headers.get(_NEXT_KEY.lower(), ""))
