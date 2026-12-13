"""
Files and folders that only their owner reads, whatever the umask.

``open(path, "w")``, ``os.makedirs`` and ``logging.FileHandler`` take their mode from the umask: 0664 and 0775 at umask
002, readable by every account at 022. What AnnZarro keeps in its state, cache and configuration folders is made with
these instead: files 0600, folders 0700. ``makedirs(mode=0o700)`` is not enough, because the mode reaches only the last
folder and its parents still take the umask's.

What exists already is closed when it is this user's own (:func:`tighten`). The state directory is never changed: its
mode is the operator's.

On Windows the modes do nothing and nothing here fails.
"""
import logging
import os
import stat

from .paths import user_state_dir

logger = logging.getLogger(__name__)

DIR_MODE = 0o700
FILE_MODE = 0o600

_POSIX = hasattr(os, "getuid")


def _closable(path, st) -> bool:
    """A regular file or folder of this user's that group or others can reach. Never the state directory, and never
    a device such as ``/dev/null`` given as a log file."""
    if not _POSIX or st.st_uid != os.getuid() or not st.st_mode & 0o077:
        return False
    if stat.S_ISDIR(st.st_mode):
        return os.path.realpath(path) != os.path.realpath(user_state_dir())
    return stat.S_ISREG(st.st_mode)


def tighten(path) -> None:
    """Take group's and others' access from ``path`` when it is this user's own file or folder. A link is left alone:
    what it points to may serve another purpose. Never raises."""
    try:
        st = os.lstat(path)
        if _closable(path, st):
            os.chmod(path, st.st_mode & 0o7700)
    except FileNotFoundError:
        pass
    except OSError as error:
        logger.warning("%s stays readable by others: %s", path, error)


def closed(folder) -> bool:
    """Whether ``folder`` is closed to group and others, so what is in it is its owner's alone."""
    try:
        return _POSIX and not os.stat(folder).st_mode & 0o077
    except OSError:
        return False


def makedirs(path) -> None:
    """``os.makedirs(path, exist_ok=True)`` with every folder it makes 0700. Folders already there keep their mode."""
    missing, folder = [], os.fspath(path)
    while folder and not os.path.isdir(folder):
        missing.append(folder)
        folder = os.path.dirname(folder.rstrip(os.sep))
    for folder in reversed(missing):
        try:
            os.mkdir(folder, DIR_MODE)
        except FileExistsError:
            if not os.path.isdir(folder):
                raise
            continue                    # someone else made it just now: it is theirs to set
        os.chmod(folder, DIR_MODE)      # a umask may also take the owner's bits


def private_dir(path) -> None:
    """A folder that is AnnZarro's own: made 0700, and closed when it was there already and is this user's."""
    makedirs(path)
    tighten(path)


def _opener(path, flags):
    return os.open(path, flags, FILE_MODE)


def open_private(path, mode="w", **kwargs):
    """:func:`open` for writing or appending: the file is 0600, also one that was there with a wider mode."""
    handle = open(path, mode, opener=_opener, **kwargs)
    try:
        st = os.fstat(handle.fileno())
        if _POSIX and st.st_uid == os.getuid() and stat.S_ISREG(st.st_mode) and st.st_mode & 0o777 != FILE_MODE:
            os.fchmod(handle.fileno(), FILE_MODE)
    except OSError as error:
        logger.warning("%s stays readable by others: %s", path, error)
    return handle


class PrivateFileHandler(logging.FileHandler):
    """A log file only its owner reads. Every (re)open goes through :func:`open_private`, so a log that was rotated away
    is started again at 0600."""

    def _open(self):
        return open_private(self.baseFilename, self.mode, encoding=self.encoding, errors=self.errors)
