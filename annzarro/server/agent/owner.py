"""Owner proof (amendment 4): the run directory and the owner tokens.

With login off there is one agent user, the owner, and a page is the owner's only when it holds an owner token. This module holds what
the guards need of it: the 0700 run directory that only the server's own user may use, and the token store. The key exchange and the
run file's secret (the local handshake) are added to this module by the steps that build them.

Owner tokens live in ``<state_dir>/run/owner-tokens.json``: only the SHA-256 of a token is stored, so a copy of the file is not a
token. The file is in the run directory, which the server empties at start and at a clean stop, so a token ends with the server.
Workers read the file through ``files.cached`` (one ``stat`` per request, and a fresh read while the file is young).
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import time
from pathlib import Path

from annzarro.server import atomic_store
from .files import cached
from .instance import state_dir

logger = logging.getLogger(__name__)

RUN_DIR = "run"
TOKENS_FILE = "owner-tokens.json"
TOKEN_PREFIX = "azown_"
HEADER = "X-AnnZarro-Owner"
#: Tokens kept at once; the oldest go first (a page that was locked or closed does not hand its token back).
MAX_TOKENS = 20


def run_dir(config) -> Path:
    return state_dir(config) / RUN_DIR


def permission_problem(config):
    """Why the run directory cannot be trusted, or None. The state directory and ``run/`` must belong to the server's user and be
    closed to group and others; the server never repairs them, and with a problem it starts with agent features off."""
    if not hasattr(os, "getuid"):
        return None   # Windows has no such modes; the desktop app is single-user
    for path in (state_dir(config), run_dir(config)):
        try:
            st = os.stat(path)
        except FileNotFoundError:
            continue
        if st.st_uid != os.getuid():
            return f"{path} is owned by another user"
        if st.st_mode & 0o077:
            return f"{path} is open to group or others (mode {st.st_mode & 0o777:04o}); it must be 0700"
    return None


def prepare_run_dir(config):
    """Create ``run/`` (0700) when it is missing; return the problem found by :func:`permission_problem`, or None."""
    directory = run_dir(config)
    if not directory.exists():
        problem = permission_problem(config)
        if problem:
            return problem
        state_dir(config).mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.mkdir(mode=0o700, exist_ok=True)
    return permission_problem(config)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _tokens_path(config) -> str:
    return str(run_dir(config) / TOKENS_FILE)


def issue_token(config) -> str:
    """A new owner token (the caller has checked a key or the desktop app's proof). The run directory must be prepared."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    entry = {"hash": _digest(token), "created": time.time()}

    def add(data):
        rows = data.setdefault("tokens", [])
        rows.append(entry)
        del rows[:-MAX_TOKENS]
    atomic_store.update_json(_tokens_path(config), add, default={"tokens": []})
    return token


def token_valid(config, token) -> bool:
    """Whether ``token`` is a live owner token of this server."""
    if not isinstance(token, str) or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        return False
    path = _tokens_path(config)
    if not os.path.exists(path):
        return False
    data = cached(path, {"tokens": []}).get()
    wanted = _digest(token)
    return any(row.get("hash") == wanted for row in data.get("tokens", []) if isinstance(row, dict))


def revoke_token(config, token) -> bool:
    """End one token (the panel's Lock). True when it was there."""
    wanted = _digest(token) if isinstance(token, str) else None
    path = _tokens_path(config)
    if not wanted or not os.path.exists(path):
        return False

    def drop(data):
        rows = data.get("tokens", [])
        kept = [r for r in rows if r.get("hash") != wanted]
        data["tokens"] = kept
        return len(kept) != len(rows)
    return atomic_store.update_json(path, drop, default={"tokens": []})


def clear_tokens(config) -> None:
    """Every token ends: at start and at a clean stop."""
    path = _tokens_path(config)
    if os.path.exists(path):
        atomic_store.update_json(path, lambda data: data.update(tokens=[]), default={"tokens": []})
