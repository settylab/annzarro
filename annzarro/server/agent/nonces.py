"""The nonces agents sign (contract 0.10.0, 6.3 and 7.3): the time, 8 random bytes and a MAC under ``run/collect.key``, as 64 hex characters.

Nothing is stored for one, so anybody may ask for as many as they like. The secret is one for each start, with and without sign-in, so a
nonce ends with the start that gave it. Who keeps the spent ones is the business of who takes them."""
from __future__ import annotations

import hmac
import os
import re
import secrets

from . import grants, owner

FILE = "collect.key"
LIFE_S = 60
_FORM = re.compile(r"[0-9a-f]{64}")


def start(config) -> None:
    """A new secret: once for each start (``owner.start_views``)."""
    path = owner.run_dir(config) / FILE
    stop(config)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as handle:
        handle.write(secrets.token_hex(48))


def stop(config) -> None:
    try:
        os.unlink(owner.run_dir(config) / FILE)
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
