"""AnnZarro's next key as it is announced (contract 0.10.0, 5.4), written and read by this one module on both sides.

``hello`` says it as ``{"key": <SubjectPublicKeyInfo, base64>, "from": <ISO time>}``; the header ``X-AnnZarro-Next-Key``, which is a signed field
on the page's side, as ``<key>;<from>``. A helper believes it only inside a connection or a signed answer it already trusts."""
from __future__ import annotations

import base64
import time
from datetime import datetime, timezone
from typing import NamedTuple, Optional

from annzarro.agent import fingerprint, keys, messages, wire

HEADER = messages.HEADERS[messages.ANSWER]["next-key"]
MOST_AHEAD_S = 8 * 86400        # an agent that did not come in that time has ended, unused for 7 days


class NextKey(NamedTuple):
    spki: bytes
    begins: float               # seconds since 1970

    @property
    def fingerprint(self) -> str:
        return fingerprint.of(self.spki, wire.SERVER_KEY_PREFIX)

    def said(self) -> dict:
        return {"key": base64.b64encode(self.spki).decode("ascii"), "from": datetime.fromtimestamp(self.begins, timezone.utc).isoformat()}

    def text(self) -> str:
        return ";".join(self.said().values())


def read(said, now=None) -> Optional[NextKey]:
    """The announced key from either form. None where there is none, where it is no key of ours, or where its day is more than 8 days
    ahead: a key far in the future would be a second one that nobody notices."""
    try:
        key, begins = said.split(";") if isinstance(said, str) else (said["key"], said["from"])
        spki, when = base64.b64decode(key, validate=True), datetime.fromisoformat(begins)
        keys.from_spki(spki)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    if when.tzinfo is None or when.timestamp() > (time.time() if now is None else now) + MOST_AHEAD_S:
        return None
    return NextKey(spki, when.timestamp())
