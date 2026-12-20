"""The nonces agents sign (contract 0.10.0, 6.3 and 7.3): the time, 8 random bytes and a MAC under ``run/collect.key``, as 64 hex characters.

Nothing is stored for one, so anybody may ask for as many as they like. The secret is one for each start, with and without sign-in, so a
nonce ends with the start that gave it.

**A nonce is good for one request** (:func:`spend`). The spent ones are in ``run/nonces.json`` under a lock of its own, so all workers share
them; each with the grant that spent it, so an agent cannot use up a nonce it saw pass for another. A ``collect`` records its nonce with the
grant it makes (:mod:`.collect`)."""
from __future__ import annotations

import hmac
import os
import re
import secrets

from annzarro.server import atomic_store

from . import grants, owner

FILE = "collect.key"
LIFE_S = 60
SPENT_FILE = "nonces.json"
KEEP_S = 2 * LIFE_S         # chosen: a spent nonce is remembered longer than it lives, so a clock set back by a minute gives none a second use
MAX_SPENT = 3000            # chosen: of one agent in that time; it bounds the file an allowed agent can make the server write
_FORM = re.compile(r"[0-9a-f]{64}")


def start(config) -> None:
    """A new secret: once for each start (``owner.start_views``)."""
    path = owner.run_dir(config) / FILE
    stop(config)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as handle:
        handle.write(secrets.token_hex(48))


def stop(config) -> None:
    for name in (FILE, SPENT_FILE):         # the spent ones are of no use without the secret they were made with
        try:
            os.unlink(owner.run_dir(config) / name)
        except OSError:
            pass


def _mac(config, text) -> str:
    secret = bytes.fromhex((owner.run_dir(config) / FILE).read_text(encoding="ascii"))
    if len(secret) != 48:
        raise ValueError("The secret is not whole.")
    return hmac.new(secret, text.encode("ascii"), "sha384").hexdigest()[:32]


def make(config):
    """A new nonce, or None where this start has no secret."""
    text = format(int(grants.clock()), "016x") + secrets.token_hex(8)
    try:
        return text + _mac(config, text)
    except (OSError, ValueError):
        return None


def fresh(config, nonce) -> bool:
    """Whether ``nonce`` is one this start gave in the last ``LIFE_S`` seconds."""
    if not isinstance(nonce, str) or not _FORM.fullmatch(nonce):
        return False
    try:
        mine = hmac.compare_digest(_mac(config, nonce[:32]), nonce[32:])
    except (OSError, ValueError):
        return False
    return mine and -1 < grants.clock() - int(nonce[:16], 16) < LIFE_S


def spend(config, grant_id, nonce) -> bool:
    """Use up ``nonce`` (a :func:`fresh` one) for the agent ``grant_id``, in one locked step. False where it was used before, and where that
    cannot be told or written: such a request is refused."""
    path = str(owner.run_dir(config) / SPENT_FILE)
    try:
        with atomic_store.locked(path):
            oldest = grants.clock() - KEEP_S
            spent = {gid: [n for n in used if int(n[:16], 16) > oldest] for gid, used in atomic_store.read_json(path, {}).items()}
            mine = spent.setdefault(grant_id, [])
            if nonce in mine or len(mine) >= MAX_SPENT:
                return False
            mine.append(nonce)
            atomic_store.write_json(path, {gid: used for gid, used in spent.items() if used}, indent=None, durable=False)
            return True
    except (OSError, atomic_store.LockTimeout, AttributeError, TypeError, ValueError):
        return False
