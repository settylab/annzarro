"""Pairing codes (amendment 1, "Pairing and approval"): 8 characters of an unambiguous 32-letter alphabet (40 bits), shown
``XXXX-XXXX``, ten minutes, one use, void after five wrong tries, attempts limited per address, one live code per user.

The code is kept in the store (mode 0600) in the clear for its ten minutes so that the panel can show it again after a reload; a
redemption looks it up by comparing in constant time. Pure operations on the store's dict (see ``grants``).
"""
from __future__ import annotations

import hmac
import secrets

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no I and O (and no 0 and 1): 32 characters
LENGTH = 8
TTL_S = 600
MAX_WRONG = 5
ADDRESS_TRIES = 10          # wrong or malformed tries per address and minute
ADDRESS_WINDOW_S = 60


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def shown(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def normal(text):
    """``text`` as the stored code, or None when it cannot be one (wrong length or characters)."""
    if not isinstance(text, str) or len(text) > 40:
        return None
    code = text.replace("-", "").replace(" ", "").upper()
    return code if len(code) == LENGTH and all(c in ALPHABET for c in code) else None


def _prune(data, now):
    data["codes"] = {u: c for u, c in data["codes"].items() if c["expires_ts"] > now}
    data["attempts"] = {a: [t for t in ts if t > now - ADDRESS_WINDOW_S] for a, ts in data["attempts"].items()}
    data["attempts"] = {a: ts for a, ts in data["attempts"].items() if ts}


def make(data, user, now) -> dict:
    """The user's one live code (a new one voids the old). ``{"code": "K7QF-2MXD", "expires_ts"}``."""
    _prune(data, now)
    code = new_code()
    data["codes"][user] = {"code": code, "expires_ts": now + TTL_S, "wrong": 0}
    return {"code": shown(code), "expires_ts": data["codes"][user]["expires_ts"]}


def void(data, user) -> bool:
    return data["codes"].pop(user, None) is not None


def current(data, user, now):
    code = data["codes"].get(user)
    if code is None or code["expires_ts"] <= now:
        return None
    return {"code": shown(code["code"]), "expires_ts": code["expires_ts"]}


def redeem(data, code, address, now):
    """``(user, None)`` for the user a code belongs to, spending it; else ``(None, reason)``, ``reason`` being ``rate_limited`` or
    ``invalid_code``. It returns instead of raising so that the caller's update still writes the wrong try: it counts against the
    address (``ADDRESS_TRIES`` a minute) and against every live code, which is void after ``MAX_WRONG``."""
    _prune(data, now)
    tries = data["attempts"].get(address, [])
    if len(tries) >= ADDRESS_TRIES:
        return None, "rate_limited"
    wanted = normal(code)
    if wanted is not None:
        for user, entry in list(data["codes"].items()):
            if hmac.compare_digest(entry["code"].encode(), wanted.encode()):
                del data["codes"][user]
                return user, None
    data["attempts"][address] = tries + [now]
    for user, entry in list(data["codes"].items()):
        entry["wrong"] += 1
        if entry["wrong"] >= MAX_WRONG:
            del data["codes"][user]
    return None, "invalid_code"
