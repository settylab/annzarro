"""Which way an agent takes to AnnZarro (contract 0.10.0, 6.3 step 2): the encrypted door wherever AnnZarro's key answers there, else the
page's own port, where every request and every answer is signed.

The door is reachable if a TLS handshake ends there with AnnZarro's key. Everything else is "not reachable", another key too: whoever can
answer wrongly can also stay silent. **Up by itself, down only at a new prompt:** that rule is the callers'; here is only the choosing."""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

from annzarro.agent import next_key, signed, wire

from . import page_port, sentences, transport
from .agreement import Agreed
from .door import FIRST_DIAL_S, Door
from .sentences import CannotConnect

TRY_AGAIN_S = 86400                 # how often an agent on the page's port looks for the door


class Place(NamedTuple):
    """Where an AnnZarro is, and the key it must hold."""
    url: str                        # the page's address, as ``transport.Target.url`` writes it
    port: int                       # the door's; 0: there is none
    server_key: str
    next_key: Optional[str] = None
    ca: Optional[str] = None
    proxy: Optional[str] = None     # one the caller named
    host: Optional[str] = None      # the door's, where it is not the page's

    @property
    def target(self) -> transport.Target:
        return transport.parse_url(self.url)


class Reached(NamedTuple):
    way: str
    side: object                    # a Door or a SignedWay
    hello: dict
    notes: tuple = ()               # sentences on the way there
    tried: bool = False             # the door was looked for first, and is not there
    agreed: Optional[Agreed] = None     # the protection version, once the agent's record was looked at


class DoorShut(Exception):
    """AnnZarro's key did not answer at the door. ``note``: the sentence where another program did."""

    def __init__(self, note=None, busy=False):
        super().__init__("not reachable")
        self.note, self.busy = note, busy


def at_the_door(place: Place, key=None, certificate=None, timeout=transport.TIMEOUT_S) -> Door:
    return Door(place.host or place.target.host, place.port, place.server_key, place.next_key, key=key, certificate=certificate, proxy=place.proxy, timeout=timeout)


def at_the_page(place: Place, key=None, grant=None) -> signed.SignedWay:
    return signed.SignedWay(page_port.sender(place.url, proxy=place.proxy, ca_file=place.ca), place.server_key, place.next_key, key=key, grant=grant)


def learn(side, said) -> None:
    """``said``: the next key as AnnZarro announces it, in a ``hello`` or with an :class:`signed.Answer`: both came from the holder of its key."""
    coming = next_key.read(said) if said else None
    if coming:
        side.accept(coming.spki)


def held(side) -> dict:
    """The keys a side takes now, as a record has them."""
    current, *coming = side.doors
    return {"server_key": current, "next_server_key": coming[0] if coming else None}


def try_door(place: Place, invite=None, timeout=FIRST_DIAL_S) -> Reached:
    """Raises DoorShut where AnnZarro's key does not answer there."""
    if not place.port:
        raise DoorShut()
    door = at_the_door(place, timeout=timeout)
    try:
        told = door.hello(invite)
    except signed.NotSent as error:
        step = error.__cause__
        # a program took the connection and did not show AnnZarro's key; everything else is silence
        other = isinstance(step, (transport.TlsFailed, transport.DoorBusy))
        raise DoorShut(sentences.another_program(place.target.host, place.port) if other else None, isinstance(step, transport.DoorBusy)) from None
    except signed.NoAnswer:             # its key answered and then nothing came: the door is there, and no other way is tried
        raise CannotConnect(sentences.nothing_answers(place.url)) from None
    door.timeout = transport.TIMEOUT_S
    learn(door, told.get("next_key"))
    return Reached(wire.WAY_ENTRANCE, door, _checked(told))


def try_page(place: Place, invite=None, notes=()) -> Reached:
    side, shown = at_the_page(place), place.url
    try:
        told = side.hello(invite)
    except signed.WrongKey as error:
        raise CannotConnect(sentences.wrong_key(error, shown)) from None
    except signed.WayOff:
        raise CannotConnect(sentences.way_off(place.port)) from None
    except signed.NotSent as error:
        step = error.__cause__
        if isinstance(step, (transport.ConnectionFailed, type(None))):
            raise CannotConnect(sentences.nothing_answers(shown)) from None
        raise CannotConnect(sentences.Said(step.message.replace(transport.PIN_OFFER, ""), sentences.TELL)) from None
    except signed.NoAnswer:
        raise CannotConnect(sentences.nothing_answers(shown)) from None
    learn(side, told.get("next_key"))
    return Reached(wire.WAY_PAGE, side, _checked(told), tuple(notes))


def choose(place: Place, invite=None, door=True) -> Reached:
    """The door, else the page's port. ``door=False``: it was looked for a short while ago."""
    notes = []
    if door:
        try:
            return try_door(place, invite)
        except DoorShut as shut:
            notes = [shut.note] if shut.note else []
    return try_page(place, invite, notes)._replace(tried=door)


def _checked(told) -> dict:
    """A ``hello`` whose maker has AnnZarro's key. What is used of it has the form it must have."""
    instance = told.get("instance")
    if not isinstance(instance, str) or not re.fullmatch(wire.HEX32_PATTERN, instance):
        raise CannotConnect(sentences.something_answered(200))
    return told
