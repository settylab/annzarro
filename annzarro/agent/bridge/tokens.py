"""The token file: ``~/.annzarro/agents/<instance>.json``, mode 0600, in a 0700 directory.

It records the URL, the full instance id and the certificate pin, so a later mismatch stops with a message.
The token is never printed and never leaves this file except in the ``Authorization`` header to the recorded URL.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Optional
from annzarro.agent import wire
from annzarro.utils import private_files

_INSTANCE = re.compile(wire.HEX32_PATTERN)


class TokenFileError(Exception):
    pass


def agents_dir(home: Optional[str] = None) -> Path:
    base = Path(home).expanduser() if home else Path(os.environ.get("ANNZARRO_AGENT_HOME") or "~/.annzarro").expanduser()
    return base / "agents"


def token_path(instance: str, home: Optional[str] = None) -> Path:
    if not _INSTANCE.match(instance):
        raise TokenFileError("Not an instance id.")
    return agents_dir(home) / f"{instance}.json"


def save(record: dict, home: Optional[str] = None) -> Path:
    """Write the record atomically with mode 0600 (never briefly wider)."""
    path = token_path(record["instance"], home)
    private_files.makedirs(path.parent)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    _check_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def _check_dir(directory: Path) -> None:
    """The token directory must be this user's and no wider than 0700; otherwise a token is neither written nor read.

    ``~/.annzarro`` can be group-writable (umask 007), so another account may have made ``agents/`` first, and could
    then delete or replace entries (review M1-r2 L4).
    """
    st = directory.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise TokenFileError(f"The token directory {directory} is not private to you (mode {oct(st.st_mode & 0o777)}); "
                             f"it holds secrets, so it is not used. Make it yours with mode 0700, or move it away.")


def _check_mode(path: Path) -> None:
    st = path.stat()
    if st.st_mode & 0o077 or st.st_uid != os.getuid():
        raise TokenFileError(f"The token file {path} is not private to you (mode {oct(st.st_mode & 0o777)}); "
                             f"it holds a secret, so it is not used. Fix its permissions or connect again.")


def load(instance: str, home: Optional[str] = None) -> dict:
    path = token_path(instance, home)
    try:
        _check_dir(path.parent)
        _check_mode(path)
        rec = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise TokenFileError(f"No saved connection for instance {instance[:8]}. Run `annzarro agent connect` first.") from None
    except (OSError, ValueError) as e:
        raise TokenFileError(f"The token file {path} cannot be read ({e.__class__.__name__}).") from None
    if not isinstance(rec, dict) or rec.get("instance") != instance or not rec.get("token") or not rec.get("url"):
        raise TokenFileError(f"The token file {path} is not valid; connect again.")
    return rec


def find_by_url(url: str, home: Optional[str] = None) -> dict:
    """The saved connection for ``url`` (exact match after trimming a trailing slash)."""
    want = url.rstrip("/")
    d = agents_dir(home)
    found = []
    if d.is_dir():
        for p in sorted(d.glob("*.json")):
            if _INSTANCE.match(p.stem):
                try:
                    rec = load(p.stem, home)
                except TokenFileError:
                    continue
                if rec["url"].rstrip("/") == want:
                    found.append(rec)
    if not found:
        raise TokenFileError(f"No saved connection for {url}. Run `annzarro agent connect {url} --instance ID --code-file` first.")
    if len(found) > 1:
        raise TokenFileError(f"More than one saved connection for {url}; name one with --instance.")
    return found[0]
