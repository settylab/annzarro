"""``annzarro agent connect --local`` and ``--app`` by a key (contract 0.10.0, 6.4): the agent runs as the user on AnnZarro's computer.

The run file names the door and AnnZarro's key. Inside that connection both sides prove the run secret, the agent sends its public key, and
the user presses Allow in the page they want it in: no code of any kind. From then on the agent is like every other one, and the steps are
those of ``key_connect``. Where the run file names no door (an older AnnZarro, or ``agent.entrance: false``) today's way with a token goes
on (``connect.connect_local``)."""
from __future__ import annotations

import base64
import socket
from typing import Optional

from annzarro.agent import fingerprint, keys, messages, signed

from . import key_connect, local, records, sentences, transport, ways
from .sentences import CannotConnect, Said


def place_of(run: local.RunFile, next_key: Optional[str] = None) -> ways.Place:
    door = transport.parse_url(run.entrance)
    return ways.Place(run.url, door.port, fingerprint.read(run.server_key), next_key, host=door.host)


def connect(run: local.RunFile, name: str, again: bool = False, home: Optional[str] = None, wait: bool = True) -> Said:
    """``run``: a run file that names a door. ``wait``: for a moment, whether the user presses Allow. Raises as :func:`key_connect.connect` does."""
    name = messages.clean_name(name) or "Agent"
    try:
        session = local.LocalSession(run)
        session.verify_server()
    except local.LocalError as error:
        raise CannotConnect(elsewhere(run) or Said(str(error), sentences.TELL)) from None
    run = session.run                                   # read once more where AnnZarro's key has changed since
    place = place_of(run)
    asked = key_connect.Asked(place, "", name, again, home, state_dir=str(run.path.parent.parent))

    def ask(key):
        return _ask(session, name, key)
    with session:
        try:
            reached = ways.try_door(place)
            if reached.hello["instance"] != run.instance:
                raise CannotConnect(Said(f"{local.NOT_THE_SERVER} Your proof was not sent.", sentences.TELL))
            with records.Files(run.instance, name, home).hold() as files:
                reached = key_connect.agreed(asked, reached)
                return key_connect.go_on(asked, reached, files, lambda files, lines: _request(asked, reached, files, ask, lines, wait))
        except ways.DoorShut as shut:
            raise CannotConnect(sentences.BUSY if shut.busy else sentences.nothing_answers(run.entrance)) from None
        except signed.SignedWayError as error:
            raise CannotConnect(key_connect.failed(error, run.entrance, place.port)) from None


def elsewhere(run: local.RunFile) -> Optional[Said]:
    """Nothing here proved the run file's secret, and the file was written on another computer: a home folder that two share."""
    if not run.host or run.host == socket.gethostname():
        return None
    return Said(f"This AnnZarro was started on {run.host}. Run the agent there, or use the prompt from its Agents panel.", sentences.TELL)


def _ask(session, name, key) -> None:
    try:
        session.verify_server()                         # its nonce lives 30 s, and the lock may have been waited for longer
        session.connect_key(name, base64.b64encode(keys.spki(key.public_key())).decode("ascii"))
    except local.LocalError as error:
        raise CannotConnect(Said(str(error), sentences.TELL)) from None


def _request(asked, reached, files, ask, lines, wait) -> Said:
    """A new request: a key is made, the user is asked, and with ``wait`` the first ``collect`` waits a moment for the answer."""
    request, key = key_connect.make_request(asked, reached, files)
    ask(key)
    if not wait:
        return Said("\n".join(lines), sentences.not_yet_here(asked.name))
    said = key_connect.collect_waiting(asked, reached, files, request, key)
    if said is None:
        raise CannotConnect(sentences.LOST)
    return Said("\n".join([*lines, said.text]), said.next)
