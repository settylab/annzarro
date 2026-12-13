"""Pairing codes (amendment 1, "Pairing and approval"; M2-CONTRACT 3h items 1 and 7): 8 characters of an unambiguous 32-letter
alphabet (40 bits), shown ``XXXX-XXXX`` once, ten minutes, one use, one live code per user.

The store never holds a code. It holds ``scrypt(code, salt)`` (a code has 40 bits, so a plain or keyed fast hash would fall to anyone
who read the file: 2**40 of them are minutes of work), one salt of 16 random bytes made once, and the parameters. A try is hashed once,
outside the store's lock, and compared with every live code's digest in constant time.

**A wrong try voids nobody's code** and writes nothing: what keeps guessing hopeless is 2**40 codes, ten minutes, and a caller's own
limit (``ADDRESS_TRIES`` a minute per address; loopback, which every local user and tunnel shares, ``LOOPBACK_TRIES`` for all of it),
decided before the hash. Pure operations on the store's dict (see ``grants``).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from . import limits
from .guard import is_loopback

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no I and O (and no 0 and 1): 32 characters
LENGTH = 8
TTL_S = 600
ADDRESS_TRIES = 10          # tries per caller and minute (chosen)
LOOPBACK_TRIES = 60         # for loopback as a whole (chosen)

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


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def shown(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def normal(text):
    """``text`` as a code, or None when it cannot be one (wrong length or characters)."""
    if not isinstance(text, str) or len(text) > 40:
        return None
    code = text.replace("-", "").replace(" ", "").upper()
    return code if len(code) == LENGTH and all(c in ALPHABET for c in code) else None


def _prune(data, now):
    data["codes"] = {u: c for u, c in data["codes"].items() if "digest" in c and c["expires_ts"] > now}
    data.pop("attempts", None)


def prepare(data) -> dict:
    """A new code, hashed. The slow part of :func:`make`: call it before the store lock is taken."""
    salt = data.get("salt") or secrets.token_hex(16)
    code = new_code()
    return {"code": code, "salt": salt, "digest": digest(code, bytes.fromhex(salt))}


def make(data, user, now, ready=None, account=None) -> dict:
    """The user's one live code (a new one voids the old): ``{"code": "K7QF-2MXD", "expires_ts"}``. The answer is the only copy."""
    _prune(data, now)
    ready = ready or prepare(data)
    if data.setdefault("salt", ready["salt"]) != ready["salt"]:      # another request made the store's salt meanwhile
        ready = prepare(data)
    data["codes"][user] = {"digest": ready["digest"], "kdf": kdf(), "made_ts": now, "expires_ts": now + TTL_S}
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
    if code is None or "digest" not in code or code["expires_ts"] <= now:
        return None
    return {"expires_ts": code["expires_ts"]}


def limited(address):
    """Count one try of ``address``: None when it may be made, else the seconds to wait. Ask before :func:`presented`."""
    if is_loopback(address):
        return limits.unproven("pair:loopback", LOOPBACK_TRIES)
    return limits.unproven(limits.address_key("pair", address), ADDRESS_TRIES)


def presented(data, code):
    """The digest of what a caller presented, hashed once, or None when it is not shaped like a code (nothing is hashed then). It is
    hashed also when no code is live, so that the time of an answer does not say whether somebody is pairing."""
    wanted = normal(code)
    if wanted is None:
        return None
    return digest(wanted, bytes.fromhex(data.get("salt") or "00" * 16))


def holder(data, found, now):
    """The user whose live code has the digest ``found``, or None. Every code is compared, whichever matches."""
    user = None
    for name, entry in data["codes"].items():
        same = hmac.compare_digest(str(entry.get("digest", "")).encode(), str(found).encode())
        if same and entry["expires_ts"] > now:
            user = name
    return user


def redeem(data, found, now):
    """Spend the code with the digest ``found``: ``(user, entry)``, or ``(None, None)``."""
    user = holder(data, found, now)
    if user is None:
        return None, None
    entry = data["codes"].pop(user)
    _prune(data, now)
    return user, entry
