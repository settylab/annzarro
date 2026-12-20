"""The protection versions of a connection between an agent and AnnZarro (contract 0.10.0, section 8), for both sides: which ones this release
has, and how a side says which it has. What version 1 is stands in :mod:`.version1`. Standard library only.

A list travels as ``1`` or ``1,2``: whole numbers without leading zeros, each greater than the one before. So a list that came twice, or was
put together on the way, is no list. Nobody is asked to go lower: see :func:`better`."""
from __future__ import annotations

import re

from annzarro.agent import messages

#: every version this release has, the oldest first
KNOWN = (1,)
#: versions an earlier release had and this one does not use any more, because they are no longer safe: an agent does not even dial with one
RETIRED = ()
#: where an agent says its list with each request, on either way; on the signed way it is a signed field
HEADER = messages.HEADERS[messages.REQUEST]["versions"]
_LIST = re.compile(r"[1-9][0-9]{0,2}(,[1-9][0-9]{0,2}){0,15}")        # chosen: far more than there will be


def written(versions) -> str:
    return ",".join(map(str, versions))


def read(text) -> tuple:
    """The versions in ``text``; ValueError for anything :func:`written` does not write."""
    if not isinstance(text, str) or not _LIST.fullmatch(text):
        raise ValueError("Not a list of versions.")
    found = tuple(map(int, text.split(",")))
    if list(found) != sorted(set(found)):
        raise ValueError("Not a list of versions.")
    return found


def better(used, mine, theirs):
    """The best version that both lists have, where it is above ``used``; else None."""
    return max((version for version in set(mine) & set(theirs) if version > used), default=None)
