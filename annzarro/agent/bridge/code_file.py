"""``agent connect --code-file``: the pairing code travels in a file, so it is in no process's arguments (M2-CONTRACT 3k).

``<agent home>/pairing/<instance>.code``, in a folder only the user can open. The folder closes the file, so the file's
own mode does not matter: an agent's file tool that writes 0644 is enough.
"""
from __future__ import annotations

import os
import stat
import time
from pathlib import Path
from typing import Optional

from annzarro.agent import wire
from annzarro.agent.bridge import tokens
from annzarro.utils import private_files

MAX_BYTES = 64
CODE_LIFE_S = wire.PAIRING_TTL_S  # the code's ten minutes

EXPOSED = ("The code file could be read by other users of this computer, so the code was not used. Ask the user for a new "
           "code and run this command again.")
NOT_OWN_FOLDER = ("`{path}` is a link, is not a folder or is not yours, so the code file in it was not used. Move it away "
                  "and run this command again.")
NOT_PLAIN = ("The code file is not a small plain file of yours, so it was not used and was removed. Run this command "
             "again.")
A_FOLDER = ("`{path}` is a folder, so it was not used and nothing was sent. Remove it and run this command again.")
WRITE_HERE = ("Write the pairing code into this file with a file-writing tool, not with a shell command, then run this "
              "command again:\n{path}")


class CodeFileError(Exception):
    """A sentence for the agent. Nothing of the code is ever in it."""


def path_of(instance: str, home: Optional[str] = None) -> Path:
    """``instance``: hexadecimal, as the command was given it (checked by the caller, so it is a plain file name)."""
    return tokens.agents_dir(home) / "pairing" / f"{instance}.code"


def _remove(path: Path) -> None:
    try:
        path.unlink()  # a link is removed, never what it names
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        pass


def _folder(directory: Path) -> os.stat_result:
    """The folder as it stands (made 0700 where it is missing), never through a link and never another user's."""
    agents = directory.parent
    private_files.makedirs(agents)
    private_files.tighten(agents)
    if os.stat(agents).st_uid != os.getuid():      # its owner could swap the folder the code is written into
        raise CodeFileError(NOT_OWN_FOLDER.format(path=agents))
    if not os.path.lexists(directory):
        private_files.makedirs(directory)
    st = os.lstat(directory)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise CodeFileError(NOT_OWN_FOLDER.format(path=directory))
    return st


def take(instance: str, home: Optional[str] = None) -> Optional[str]:
    """The code from the file, which is removed before this returns; None where there is no file yet (the first run).

    The first run leaves the folder empty and private for the agent to write into.
    """
    path = path_of(instance, home)
    mode = stat.S_IMODE(_folder(path.parent).st_mode)
    if os.path.isdir(path) and not os.path.islink(path):  # not removed: what is in it is not the bridge's to delete
        raise CodeFileError(A_FOLDER.format(path=path))
    for left in path.parent.iterdir():
        if time.time() - left.lstat().st_mtime > CODE_LIFE_S:
            _remove(left)
    if not os.path.lexists(path):
        os.chmod(path.parent, 0o700)  # the bridge's own folder, never the state directory
        for left in path.parent.iterdir():
            _remove(left)
        return None
    if mode & 0o077:
        _remove(path)
        os.chmod(path.parent, 0o700)
        raise CodeFileError(EXPOSED)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)  # a pipe in its place does not hang the open
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_size > MAX_BYTES:
                raise CodeFileError(NOT_PLAIN)
            data = os.read(fd, MAX_BYTES)
        finally:
            os.close(fd)
    except OSError:
        raise CodeFileError(NOT_PLAIN) from None
    finally:
        _remove(path)  # before any network step
    return data.decode("utf-8", "replace").strip() or "-"  # an empty file is a malformed code, not a first run
