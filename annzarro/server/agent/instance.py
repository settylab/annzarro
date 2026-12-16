"""The instance id (amendment 2, "What the server exposes").

128 random bits as 32 lowercase hex characters, made at the first start and kept in ``<state_dir>/instance-id`` (0600), the same in
every worker and across restarts. It is not a secret: it tells two AnnZarro servers apart, so an agent's program can refuse to send a
code to the wrong one. Only an agent-enabled server makes the file (off means absent).
"""
from __future__ import annotations

import os
import re
import secrets
import tempfile
from pathlib import Path
from annzarro.agent import wire
from annzarro.utils import private_files

FILE_NAME = "instance-id"
HEADER = wire.INSTANCE_HEADER
_VALID = re.compile(wire.HEX32_PATTERN)


def state_dir(config) -> Path:
    """The server's state directory (``server.state_dir``, else the user's default)."""
    from annzarro.utils import paths
    given = config.get("state_dir")
    return Path(given).expanduser() if given else paths.user_state_dir()


def _read(path: Path):
    try:
        text = path.read_text(encoding="ascii").strip()
    except (FileNotFoundError, UnicodeDecodeError):
        return None
    return text if _VALID.match(text) else None


def instance_id(config) -> str:
    """The id of this installation, made on first use. Two workers starting together get the same one: the file is written whole to a
    private temporary name and hard-linked into place, so a reader never sees half of it."""
    directory = state_dir(config)
    path = directory / FILE_NAME
    found = _read(path)
    if found:
        return found
    private_files.makedirs(directory)
    fresh = secrets.token_hex(16)
    fd, tmp = tempfile.mkstemp(prefix=".instance-id_", dir=str(directory))
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(fresh + "\n")
        os.chmod(tmp, 0o600)
        try:
            os.link(tmp, path)
        except FileExistsError:
            pass
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    found = _read(path)
    if not found:
        raise RuntimeError(f"{path} exists but does not hold an instance id; remove it to make a new one")
    return found
