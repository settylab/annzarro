"""Pairing codes (amendment 1, "Pairing and approval"; M2-CONTRACT 3h items 1 and 7, 3j): 16 characters of an unambiguous 32-letter
alphabet, shown ``XXXX-XXXX-XXXX-XXXX`` once, ten minutes, one use, one live code per user. The first 8 are its **finder**, the whole
16 its secret.

The store never holds a code or a part of one. It holds, under one salt of 16 random bytes made once, ``finder``: SHA-256 of the salt
and the first 8 characters, and ``digest``: ``scrypt`` of all 16 (a reader of the file can search the finder's 40 bits and then faces
the other 40 behind the slow hash).

**The limit belongs to the code.** A try is hashed once, fast, and compared with every live code's finder; one that finds none is
refused there: nothing hashed slowly, counted or written. One that finds a code spends one of that code's tries
(:func:`limits.code_try`) before the slow hash. So a caller who was never given the finder can delay nobody, and no count is kept by
address. The count is the server's, not a worker's. **A wrong try voids nobody's code.** Pure operations on the store's dict (see ``grants``).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from annzarro.agent import wire

from . import limits

ALPHABET = wire.PAIRING_ALPHABET
LENGTH = wire.PAIRING_LENGTH
FINDER = 8                  # the first characters, which find the code
TTL_S = wire.PAIRING_TTL_S

# chosen: about 16 MiB and some tens of milliseconds a try
SCRYPT = {"name": "scrypt", "n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
PBKDF2 = {"name": "pbkdf2-hmac-sha256", "rounds": 200_000, "dklen": 32}      # chosen, where hashlib has no scrypt


def kdf() -> dict:
    return dict(SCRYPT if hasattr(hashlib, "scrypt") else PBKDF2)


def digest(code: str, salt: bytes) -> str:
    """The slow hash of a normal-form code, as hex."""
    how = kdf()
    if how["name"] == "scrypt":
        return hashlib.scrypt(code.encode("ascii"), salt=salt, n=how["n"], r=how["r"], p=how["p"], dklen=how["dklen"]).hex()
    return hashlib.pbkdf2_hmac("sha256", code.encode("ascii"), salt, how["rounds"], how["dklen"]).hex()


def finder_of(code: str, salt: bytes) -> str:
    """The fast hash of a normal-form code's first half, as hex."""
    return hashlib.sha256(salt + code[:FINDER].encode("ascii")).hexdigest()


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def shown(code: str) -> str:
    return "-".join(code[n:n + 4] for n in range(0, len(code), 4))


def normal(text):
    """``text`` as a code, or None when it cannot be one (wrong length or characters)."""
    if not isinstance(text, str) or len(text) > 40:
        return None
    code = text.replace("-", "").replace(" ", "").upper()
    return code if len(code) == LENGTH and all(c in ALPHABET for c in code) else None


def _whole(entry) -> bool:
    return "digest" in entry and "finder" in entry


def _prune(data, now):
    data["codes"] = {u: c for u, c in data["codes"].items() if _whole(c) and c["expires_ts"] > now}
    data.pop("attempts", None)


def prepare(data) -> dict:
    """A new code, hashed. The slow part of :func:`make`: call it before the store lock is taken."""
    salt = data.get("salt") or secrets.token_hex(16)
    code, raw = new_code(), bytes.fromhex(salt)
    return {"code": code, "salt": salt, "finder": finder_of(code, raw), "digest": digest(code, raw)}


def make(data, user, now, ready=None, account=None) -> dict:
    """The user's one live code (a new one voids the old): ``{"code": "K7QF-2MXD-9HRT-W4PC", "expires_ts"}``. The answer is the only
    copy."""
    _prune(data, now)
    ready = ready or prepare(data)
    if data.setdefault("salt", ready["salt"]) != ready["salt"]:      # another request made the store's salt meanwhile
        ready = prepare(data)
    data["codes"][user] = {"finder": ready["finder"], "digest": ready["digest"], "kdf": kdf(), "made_ts": now,
                           "expires_ts": now + TTL_S}
    accounts = data.setdefault("code_accounts", {})       # beside the code, not in it: the users-table id it was made for
    accounts.pop(user, None)
    if account is not None:
        accounts[user] = account
    return {"code": shown(ready["code"]), "expires_ts": data["codes"][user]["expires_ts"]}


def void(data, user) -> bool:
    return data["codes"].pop(user, None) is not None


def current(data, user, now):
    """``{"expires_ts"}`` of the user's live code, or None."""
    code = data["codes"].get(user)
    if code is None or not _whole(code) or code["expires_ts"] <= now:
        return None
    return {"expires_ts": code["expires_ts"]}


def _matching(data, key, value, now):
    """The users whose live code holds ``value`` under ``key``. Every code is compared, whichever matches."""
    found = []
    for name, entry in data["codes"].items():
        if hmac.compare_digest(str(entry.get(key, "")).encode(), value.encode()) and entry["expires_ts"] > now:
            found.append(name)
    return found


def look(config, data, value, now):
    """One try of what a caller presented: ``(user, digest, None)`` when it is a live code, ``(None, None, wait)`` when the code it
    finds has no try left for ``wait`` seconds, else ``(None, None, None)``. The slow hash: call it before the store lock is taken.
    Raises limits.Unavailable when the try of a found code cannot be counted."""
    wanted = normal(value)
    if wanted is None:
        return None, None, None
    salt = bytes.fromhex(data.get("salt") or "00" * 16)
    finder = finder_of(wanted, salt)
    if not _matching(data, "finder", finder, now):
        return None, None, None
    wait = limits.code_try(config, finder)
    if wait is not None:
        return None, None, wait
    found = digest(wanted, salt)
    users = _matching(data, "digest", found, now)
    return (users[-1], found, None) if users else (None, None, None)


def uncounted(data, value, now):
    """The digest of ``value`` when it finds a live code, else None, **without** counting a try. Only for voiding a code that arrived
    unprotected when no try can be had for it (used up, or not countable): such a code is never left live, and :func:`redeem` still
    voids only on all 16."""
    wanted = normal(value)
    if wanted is None:
        return None
    salt = bytes.fromhex(data.get("salt") or "00" * 16)
    if not _matching(data, "finder", finder_of(wanted, salt), now):
        return None
    return digest(wanted, salt)


def redeem(data, found, now):
    """Spend the code with the digest ``found``: ``(user, entry)``, or ``(None, None)``."""
    users = _matching(data, "digest", found, now)
    if not users:
        return None, None
    entry = data["codes"].pop(users[-1])
    _prune(data, now)
    return users[-1], entry
