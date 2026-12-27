"""``annzarro agent connect ADDRESS AZC1-...``: connect an agent by a key of its own (contract 0.10.0, 6.3).

Every run does the same things in the same order, so the agent only ever runs its command again: read the string, choose the way, ask
AnnZarro for the request that waits, look whether the saved connection works, and only then make a new key and print its request code.
Nothing on the server changes before the user has pasted that code."""
from __future__ import annotations

import os
import shlex
import time
from typing import NamedTuple, Optional

from annzarro.agent import fingerprint, keys, messages, signed, wire

from . import agreement, records, sentences, transport, ways
from .sentences import CannotConnect, Said

KEY_LIFE_S = 86400                  # a waiting key older than this is not used again


class Asked(NamedTuple):
    """One run of the command."""
    place: ways.Place
    invite: str                     # the invitation's 16 characters; empty on way A
    name: str
    again: bool
    home: Optional[str]
    state_dir: Optional[str] = None     # way A: the AnnZarro's, whose run file says where it is


def connect(address: str, text: str, name: str, again: bool = False, proxy: Optional[str] = None, ca_file: Optional[str] = None,
            home: Optional[str] = None) -> Said:
    """What to print; the command then ends with status 0. ``address``: one, or a list in the order they are tried. Raises CannotConnect, records.RecordError and UserFacingError (a bad address)."""
    places, invite = read_prompt(address, text, proxy, ca_file)
    name = messages.clean_name(name) or "Agent"
    if not messages.own_name(name):
        raise CannotConnect(sentences.NOT_YOUR_NAME)
    asked = Asked(places[0], invite, name, again, home)
    try:
        reached = _reach(asked, places)
        asked = asked._replace(place=reached.place)
        with records.Files(reached.hello["instance"], name, home).hold() as files:
            said = go_on(asked, agreed(asked, reached), files)
    except signed.SignedWayError as error:
        raise CannotConnect(failed(error, asked.place.url, asked.place.port)) from None
    return Said("\n".join([*reached.notes, said.text]), said.next)


def read_prompt(address, text, proxy=None, ca_file=None):
    """``(places, invitation)`` of a prompt's addresses and string. Nothing is sent, and nothing will be for a version that is retired here."""
    urls = dict.fromkeys(transport.parse_url(one).url for one in ([address] if isinstance(address, str) else address))
    try:
        prompt = fingerprint.read_connect_string(text)
    except fingerprint.NotCopiedRight:
        raise CannotConnect(sentences.COPIED_WRONGLY) from None
    except ValueError:
        raise CannotConnect(sentences.NOT_A_STRING) from None
    agreement.prompt_usable()
    ca = ca_file and os.path.abspath(os.path.expanduser(ca_file))
    return [ways.Place(url, prompt.port, prompt.fingerprint, ca=ca, proxy=proxy) for url in urls], prompt.invitation


def check(address: str, text: str, proxy: Optional[str] = None, ca_file: Optional[str] = None) -> Said:
    """``annzarro agent check ADDRESS AZC1-...``: the way an agent would take, and how it is protected. Only ``hello`` is asked, and nothing is
    saved. Raises as :func:`connect` does."""
    (place,), _ = read_prompt(address, text, proxy, ca_file)
    reached = ways.choose(place)
    coming = ways.held(reached.side)["next_server_key"]
    version = agreement.agree(reached.hello.get("versions"), agreement.PROMPT).version
    return Said("\n".join([*reached.notes, f"This is the AnnZarro of this prompt, instance {reached.hello['instance'][:8]}. "
                           f"{sentences.way_words(reached.way, place.target.scheme)}. "
                           f"{sentences.protection(reached.way, reached.hello.get('hybrid') is True, version)}",
                           *([sentences.next_key(coming)] if coming else [])]))


def failed(error: signed.SignedWayError, address: str, port=0) -> Said:
    """The sentence for a request that brought nothing that can be used. ``port``: of the encrypted door, for an AnnZarro that takes agents only there."""
    if isinstance(error, signed.WayOff):
        return sentences.way_off(port)
    if isinstance(error, signed.SomethingAnswered):
        # the request was sent, and what became of it is not known
        return sentences.unknown_host(address, asked_only=False) if error.unknown_host else sentences.something_answered(error.status)
    if isinstance(error, signed.WrongKey):
        return sentences.wrong_key(error, address)
    return sentences.LOST if error.may_have_happened else sentences.nothing_answers(address)


# ---- the way -----------------------------------------------------------------------------------------------------------------------------

def _reach(asked: Asked, places) -> ways.Reached:
    """A new prompt chooses the way anew. With one that was used before, an agent of the door stays there, and one on the page's port looks
    for the door once a day."""
    waiting, *others = _known(asked)
    # of the request that waits with this very invitation, else of the connection, which an older prompt is about
    before = next((r for r in ([waiting] if waiting and last_invite(waiting) == asked.invite else []) + [*others, waiting]
                   if r and asked.invite in seen(r)), None)
    if before is None:
        return ways.choose(*places)
    if before["way"] == wire.WAY_ENTRANCE:
        try:
            return ways.try_doors(places)
        except ways.DoorShut as shut:
            if shut.busy and any(ways.switched_off(place) for place in places):
                raise CannotConnect(sentences.SWITCHED_OFF) from None
            raise CannotConnect(sentences.BUSY if shut.busy else sentences.door_gone(asked.place.port)) from None
    return ways.choose(*places, door=time.time() - (before.get("tried_entrance") or 0) >= ways.TRY_AGAIN_S)


def _known(asked) -> tuple:
    """What this computer has of the agent at the AnnZarro of this prompt: the request that waits, the connection, a request that ended."""
    key = asked.place.server_key
    mine = [f for f in records.known(asked.home) if f.files.slug == records.slug(asked.name)]
    mine.sort(key=lambda f: not records.holds(f.record or f.waiting, key, announced=False))
    return (next((f.waiting for f in mine if records.holds(f.waiting, key)), None), next((f.record for f in mine if records.holds(f.record, key)), None),
            records.ended_request(asked.home, asked.name, key))


def seen(record) -> list:
    """The invitations this record was given, the newest last."""
    given = record.get("invites")
    return [i for i in given if isinstance(i, str)] if isinstance(given, list) else []


def last_invite(request) -> str:
    """The invitation its request code was made with; empty for a request of way A."""
    given = request.get("invite")
    return given if isinstance(given, str) else (seen(request) or [""])[-1]


def agreed(asked, reached) -> ways.Reached:
    """``reached`` with the protection version, judged before anything of the agent's own is sent. The request that waits with this very
    invitation says what was offered before, else the connection and the request that ended."""
    waiting, *others = _known(asked)
    before = [waiting] if waiting and last_invite(waiting) == asked.invite else [*others, waiting]
    best = max((agreement.number(r, "best_version") for r in before if r), default=0)
    return reached._replace(agreed=agreement.agree(reached.hello.get("versions"), agreement.PROMPT, best, again=asked.again))


# ---- the steps, under the lock -----------------------------------------------------------------------------------------------------------

def go_on(asked, reached, files, new_request=None) -> Said:
    """``new_request(files, lines)``: how a request is made where nothing that was saved works."""
    files = files.of(asked.place.server_key, asked.place.url)
    lines, waiting = [], files.waiting()
    if waiting and not records.holds(waiting[0], asked.place.server_key):
        waiting = None                                  # of another AnnZarro with this instance id; a new request takes its place
    if (waiting and waiting[0]["way"] == wire.WAY_ENTRANCE and reached.way == wire.WAY_PAGE and asked.invite in seen(waiting[0])):
        waiting = None                                  # it was made at the door, and this is no new prompt: not to be asked for here
    if waiting:
        said = collect_waiting(asked, reached, files, *waiting)
        if said is not None:
            return said
    saved = files.connection()
    # where another key's connection has this address the user decides first, by a paste
    if saved and not asked.again and not files.others_at(asked.place.url) and records.holds(saved[0], asked.place.server_key):
        said = _connected_already(asked, reached, files, *saved)
        if said is not None:
            return said
        told = collect(reached, saved[1], asked.name, "", asked.place.port)
        if told.get("status") == "ended":
            lines = [sentences.ended_before(told.get("why"))]
    return (new_request or (lambda files, lines: _print_code(asked, reached, files, lines)))(files, lines)


def collect(reached, key, name, invite, port=0) -> dict:
    """``collect`` with this key: ``{"status": ...}``, or CannotConnect where AnnZarro closed this way."""
    reached.side.key = key
    told = reached.side.collect(name, invite)
    if told.get("error") == "plain_http_off":
        raise CannotConnect(sentences.way_off(port))
    if told.get("error") == "name_refused":
        raise CannotConnect(sentences.NAME_NOT_TAKEN)
    return told


def collect_waiting(asked, reached, files, request, key) -> Optional[Said]:
    """What became of the request that waits, or None where this run has to go on without it."""
    invite = last_invite(request)
    same = asked.invite == invite
    told = collect(reached, key, request["name"], invite, asked.place.port)
    code = messages.request_code(invite, keys.spki(key.public_key())) if invite else ""
    status, why = told.get("status"), told.get("why")
    if status == "allowed":
        return _allowed(asked, reached, files, request, key, told)
    if same and status == "waiting" and time.time() - (request.get("made") or 0) < KEY_LIFE_S:
        keys_now = ways.held(reached.side)
        if reached.way != request["way"] or keys_now != {field: request.get(field) for field in keys_now}:
            files.save_waiting(_place_of(asked, reached, request))
        return Said("", sentences.not_yet(code) if code else sentences.not_yet_here(request["name"]))
    if status == "ended":
        if same and why in sentences.PASTE_AGAIN:
            return sentences.ended(why, code)
        files.drop_waiting(request)
        if same:
            raise CannotConnect(sentences.ended(why, code))
    elif status == "invitation_ended":
        files.drop_waiting(request)
        if same and invite:                             # without one the user was never asked: it is asked again
            raise CannotConnect(sentences.INVITATION_ENDED)
    elif status != "waiting":
        raise CannotConnect(sentences.LOST)
    return None


def _allowed(asked, reached, files, request, key, told) -> Said:
    certificate = checked_certificate(told, key) if reached.way == wire.WAY_ENTRANCE else None
    user = messages.clean_name(told["user"]) if isinstance(told.get("user"), str) else None
    record = {**_place_of(asked, reached, request), "version": reached.agreed.version,
              "grant": _grant(told), "user": user, "expires": str(told.get("expires") or "")[:40]}
    record.pop("made", None)
    before = files.connection()
    replaced = bool(files.others_at(record["url"])) or before is not None and not records.holds(before[0], record["server_key"])
    files.allowed(record, key, certificate)
    name, scheme = record["name"], asked.place.target.scheme
    lines = [f"Connected as '{name}' to instance {files.instance[:8]}{f', in the account of {user}' if user else ''}. "
             f"{sentences.way_words(reached.way, scheme)}. {sentences.protection(reached.way, reached.hello.get('hybrid') is True, reached.agreed.version)}"]
    if replaced:
        lines.append(sentences.replaced(record["url"]))
    if told.get("page") != "open":
        lines += sentences.page_hint(name, told.get("page"), False)
    return Said("\n".join(lines), use_tools(asked.place, name))


def _grant(told) -> str:
    grant = told.get("grant")
    if not isinstance(grant, str) or not 0 < len(grant) <= 64 or not grant.isalnum():
        raise CannotConnect(sentences.LOST)
    return grant


def checked_certificate(told, key) -> str:
    """The certificate of an ``allowed``, if it is one for this key."""
    import ssl
    pem = told.get("certificate")
    try:
        if len(pem) < 20000 and keys.spki_of(ssl.PEM_cert_to_DER_cert(pem)) == keys.spki(key.public_key()):
            return pem
    except (TypeError, ValueError):
        pass
    raise CannotConnect(sentences.LOST)


def use_tools(place, name) -> str:
    """With the proxy the caller named, but for one with a password in it. A program cannot know surely how it was started (by its path, by uvx),
    so the sentence says both."""
    proxy = f" --proxy {shlex.quote(place.proxy)}" if place.proxy and "@" not in place.proxy else ""
    return (f"Use AnnZarro's tools through the MCP server `annzarro mcp --connect {shlex.quote(place.url)} --name {shlex.quote(name)}{proxy}`. "
            f"If you ran this command with something else in place of `annzarro`, such as `{wire.PROGRAM_BY_UVX}`, use that here too.")


def _place_of(asked, reached, record) -> dict:
    """The record with the address, AnnZarro's keys, the way and the invitation of this run."""
    tried = int(time.time()) if reached.tried else record.get("tried_entrance") if reached.way == wire.WAY_PAGE else None
    return {**record, "url": asked.place.url, "port": asked.place.port, **ways.held(reached.side), "ca": asked.place.ca, "way": reached.way,
            "tried_entrance": tried, "best_version": reached.agreed.best, "state_dir": asked.state_dir or record.get("state_dir"),
            "invites": seen(record) if asked.invite in (*seen(record), "") else [*seen(record), asked.invite][-records.MAX_INVITES:]}


def _connected_already(asked, reached, files, record, key) -> Optional[Said]:
    """"Already connected", or None: the grant has ended, or the prompt is another user's."""
    agreement.usable(agreement.number(record, "version"))
    side = reached.side
    side.key, new_prompt = key, asked.invite not in (*seen(record), "")
    if reached.way == wire.WAY_ENTRANCE:
        if files.certificate is None:                                  # it comes up from the page's port
            told = collect(reached, key, record["name"], "")
            if told.get("status") != "allowed":
                return None
            files.save_certificate(checked_certificate(told, key))
        side.certificate = files.certificate
    else:
        side.grant = record["grant"]
    answer = side.request("GET", wire.HELLO_PATH + (f"?invite={asked.invite}" if asked.invite else ""))
    told = answer.json()
    agent = told.get("agent") if answer.status == 200 and isinstance(told, dict) else None
    if not isinstance(agent, dict) or new_prompt and agent.get("user") is not True:
        return None
    now = {**_place_of(asked, reached, record), "version": max(reached.agreed.version, agreement.number(record, "version"))}
    moved = (now["url"], now["port"]) != (record["url"], record.get("port"))
    if now != record:
        files.save_record(now)
    lines = []
    if record["way"] == wire.WAY_PAGE and reached.way == wire.WAY_ENTRANCE:
        lines.append(sentences.MOVED_UP)
    lines.append(f"Already connected as '{record['name']}' to instance {files.instance[:8]}.{' The address was updated.' if moved else ''} "
                 f"To connect anew, add `--again`.")
    lines += sentences.page_hint(record["name"], agent.get("page"), new_prompt)
    return Said("\n".join(lines), use_tools(asked.place, record["name"]))


def make_request(asked, reached, files):
    """``(request, key)``, saved before anything of them is shown or sent."""
    key = keys.new_key()
    waiting, record, ended = _known(asked)
    before = list(dict.fromkeys(invite for one in (ended, record, waiting) if one for invite in seen(one)))
    request = {**_place_of(asked, reached, {"instance": files.instance, "name": asked.name, "invites": before}), "invite": asked.invite, "version": agreement.PROMPT,
               "made": int(time.time())}
    files.save_waiting(request, key)
    return request, key


def _print_code(asked, reached, files, lines) -> Said:
    _, key = make_request(asked, reached, files)
    code = messages.request_code(asked.invite, keys.spki(key.public_key()))
    return Said("\n".join([*lines, *sentences.readable(reached.way, asked.place.target.scheme), f"Request code: {code}"]), sentences.PASTE)
