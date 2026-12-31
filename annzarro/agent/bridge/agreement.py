"""Which protection version an agent goes on with (contract 0.10.0, 8.2 to 8.4): one function, for the encrypted door and the signed way.

AnnZarro says which versions it offers in ``hello``, in every signed answer and in a ``426``. All three come from the holder of its key, so nobody
on the way can take one out. **An agent never goes down**: ``best`` is the best version this AnnZarro ever offered, and less than that stops
the agent until the user says that AnnZarro was changed on purpose (``connect --again``)."""
from __future__ import annotations

from typing import NamedTuple

from annzarro.agent import versions, wire

from . import sentences
from .sentences import CannotConnect

#: the version of the prompts this release can read: the digit of their prefix
PROMPT = int(wire.CONNECT_PREFIX[-1])


class Agreed(NamedTuple):
    version: int                    # to go on with
    best: int                       # the best this AnnZarro ever offered


def agree(offered, used, best=0, again=False, sent=False) -> Agreed:
    """``offered``: AnnZarro's list. ``used``: the version of the connection, or of the prompt. ``again``: the user wants to connect anew, so what
    was offered before does not count. ``sent``: a request of the agent had left already. Raises CannotConnect."""
    try:
        if not isinstance(offered, (list, tuple)):
            raise TypeError
        offered = versions.read(versions.written(offered))
    except (TypeError, ValueError):
        raise CannotConnect(sentences.something_answered(200)) from None
    newest = max(offered)
    if newest < best and not again:
        raise CannotConnect(sentences.offers_less(best, newest, sent))
    version = max((v for v in offered if v in versions.KNOWN and v >= used), default=None)
    if version is None:
        raise CannotConnect(sentences.no_longer_accepted(max(versions.KNOWN)))
    return Agreed(version, newest)              # which is below ``best`` only where the user wants to connect anew


def usable(used) -> None:
    """Before anything is sent: whether this release still uses the version of a saved connection."""
    if used in versions.RETIRED:
        raise CannotConnect(sentences.retired_connection(used))
    if used not in versions.KNOWN:
        raise CannotConnect(sentences.unknown_version(used))


def prompt_usable() -> None:
    """The same for the version of a prompt."""
    if PROMPT in versions.RETIRED:
        raise CannotConnect(sentences.retired_prompt(PROMPT))


def number(record, field) -> int:
    """A version in a saved record; 1 where an older record has none."""
    said = (record or {}).get(field)
    return said if type(said) is int and said > 0 else 1
