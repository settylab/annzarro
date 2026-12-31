"""Which way an agent takes to AnnZarro (contract 0.10.0, 6.3 step 2): the encrypted door wherever AnnZarro's key answers there, else the
page's own port, where every request and every answer is signed. Of several addresses the door is looked for at each, then the page's port.

The door is reachable if a TLS handshake ends there with AnnZarro's key. Everything else is "not reachable", another key too: whoever can
answer wrongly can also stay silent. **Up by itself, down only at a new prompt:** that rule is the callers'; here is only the choosing."""
from __future__ import annotations

import http.client
import re
import threading
from typing import NamedTuple, Optional

from annzarro.agent import next_key, signed, wire

from . import page_port, sentences, transport
from .agreement import Agreed
from .door import FIRST_DIAL_S, Door
from .sentences import CannotConnect

TRY_AGAIN_S = 86400                 # how often an agent on the page's port looks for the door
MAX_ADDRESSES = 4                   # chosen: of one prompt
SEARCH_S = 40.0                     # chosen: the longest search over all addresses of a prompt; each port of each has an equal share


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
    place: Optional[Place] = None       # where it answered


class DoorShut(Exception):
    """AnnZarro's key did not answer at the door. ``note``: the sentence where another program did."""

    def __init__(self, note=None, busy=False):
        super().__init__("not reachable")
        self.note, self.busy = note, busy


class NotHere(CannotConnect):
    """Nothing answers at the page's port, or a program that is not the AnnZarro of the prompt."""


class WayClosed(CannotConnect):
    """AnnZarro itself said, signed, that it takes no agent at the page's port."""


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


def switched_off(place: Place) -> bool:
    """Whether the page says that agents are off. Its text is not signed, so it may choose a sentence and nothing else; nothing of the agent is sent."""
    try:
        told = page_port.sender(place.url, proxy=place.proxy, ca_file=place.ca)("GET", wire.TEXT_PATH, {}, None)
    except (signed.NotSent, OSError, http.client.HTTPException):
        return False
    return told.status == 200 and wire.AGENTS_OFF.encode("ascii") in told.body


def try_door(place: Place, door: Optional[Door] = None) -> Reached:
    """Raises DoorShut where AnnZarro's key does not answer there."""
    if not place.port:
        raise DoorShut()
    door = door or at_the_door(place, timeout=FIRST_DIAL_S)
    try:
        told = door.hello()
    except signed.NotSent as error:
        step = error.__cause__
        # a program took the connection and did not show AnnZarro's key; everything else is silence
        other = isinstance(step, (transport.TlsFailed, transport.DoorBusy))
        raise DoorShut(sentences.another_program(place.target.host, place.port) if other else None, isinstance(step, transport.DoorBusy)) from None
    except signed.NoAnswer:             # its key answered and then nothing came: the door is there, and no other way is tried
        raise CannotConnect(sentences.nothing_answers(place.url)) from None
    door.timeout = transport.TIMEOUT_S
    learn(door, told.get("next_key"))
    return Reached(wire.WAY_ENTRANCE, door, _checked(told), place=place)


def try_page(place: Place, notes=()) -> Reached:
    side, shown = at_the_page(place), place.url
    try:
        told = side.hello()
    except signed.WrongKey as error:
        kind = CannotConnect if error.unknown_host or error.older else NotHere
        failed = kind(sentences.wrong_key(error, shown))
        failed.may_be_off, failed.answered = error.status == 404, place.url
        raise failed from None
    except signed.WayOff:
        raise WayClosed(sentences.way_off(place.port)) from None
    except signed.NotSent as error:
        step = error.__cause__
        said = (sentences.Said(step.message, sentences.TELL) if isinstance(step, transport.StepError) and not isinstance(step, transport.ConnectionFailed)
                else sentences.nothing_answers(shown))
        if _passes_over(place):
            said = said._replace(text=f"{said.text} {sentences.PROXY_NOT_USED}")
        raise (CannotConnect if isinstance(step, (transport.TlsFailed, transport.ProxyFailed)) else NotHere)(said) from None
    except signed.NoAnswer:
        raise NotHere(sentences.nothing_answers(shown)) from None
    learn(side, told.get("next_key"))
    return Reached(wire.WAY_PAGE, side, _checked(told), tuple(notes), place=place)


def try_doors(places) -> Reached:
    """The first door at which AnnZarro's key answers. Raises DoorShut, with ``notes``: the sentence of each place that has one."""
    notes, busy = {}, False
    for place in places:
        try:
            door = at_the_door(place, timeout=FIRST_DIAL_S)
            return _in_time(len(places), try_door, place, door)
        except DoorShut as shut:
            notes[place], busy = shut.note, busy or shut.busy
        except _TooLong:
            if door.met:                # its key answered: the door is there, and no other way is tried
                raise CannotConnect(sentences.nothing_answers(place.url)) from None
    shut = DoorShut(busy=busy)
    shut.notes = notes
    raise shut


def choose(*places: Place, door=True) -> Reached:
    """The door at every place, else the page's port at every place. ``door=False``: it was looked for a short while ago. Raises NotHere where
    this AnnZarro answers at none, with ``others``: what else is to be said of single places."""
    notes, failed, silent = {}, [], []
    if door:
        try:
            return try_doors(places)
        except DoorShut as shut:
            notes = shut.notes
    for place in places:
        note = notes.get(place)
        try:
            return _in_time(len(places), try_page, place, [note] if note else [])._replace(tried=door)
        except WayClosed:
            raise
        except _TooLong:
            failed.append(NotHere(sentences.nothing_answers(place.url)))
        except CannotConnect as error:
            failed.append(error)
            if getattr(error, "may_be_off", False):
                silent.append((len(failed) - 1, place))
    for at, place in silent:            # only now: a program that is not this AnnZarro is asked nothing more where another address has it
        try:
            if _in_time(len(places), switched_off, place):
                failed[at] = CannotConnect(sentences.SWITCHED_OFF)
        except _TooLong:
            pass
    answered = [error.answered for error in failed if isinstance(error, NotHere) and hasattr(error, "answered")]
    nowhere = failed[0] if len(failed) == 1 else NotHere(sentences.nowhere([place.url for place in places], places[0].port, answered))
    nowhere.at = answered
    nowhere.others = [error.said.text for error in failed if not isinstance(error, NotHere)] + [sentences.PROXY_NOT_USED] * any(map(_passes_over, places))
    raise nowhere


def _passes_over(place) -> bool:
    return not place.proxy and page_port.passed_over(place.url)


class _TooLong(Exception):
    """A try took longer than its share of the search."""


def _in_time(places: int, step, *args):
    """``step(*args)`` within its share of the search, whatever it waits for: a name that does not resolve, or a program that sends one byte
    now and then. A try that is given up has sent nothing but a ``hello``."""
    ended = []

    def run():
        try:
            ended.append((step(*args), None))
        except Exception as error:          # it belongs to the caller
            ended.append((None, error))
        except BaseException as error:      # it too, and it ends this thread
            ended.append((None, error))
            raise
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(SEARCH_S / (2 * places))
    if not ended:
        raise _TooLong()
    found, error = ended[0]
    if error:
        raise error
    return found


def _checked(told) -> dict:
    """A ``hello`` whose maker has AnnZarro's key. What is used of it has the form it must have."""
    instance = told.get("instance")
    if not isinstance(instance, str) or not re.fullmatch(wire.HEX32_PATTERN, instance):
        raise CannotConnect(sentences.something_answered(200))
    return told
