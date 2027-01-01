"""Where a path really is: what is asked before anything is given by a path."""
import errno
import os
import stat

_LINKS = 40         # as Linux counts them
_MISSING = getattr(os.path, "ALLOW_MISSING", None)      # Python 3.11.13, 3.12.11, 3.13.4 and later


#: Errors that are an answer, mostly a lasting one: this account may not go in there, the links lead in a circle, there can be no such name.
_LASTING = (errno.EACCES, errno.EPERM, errno.ELOOP, errno.ENAMETOOLONG, errno.EINVAL)
#: The same as Windows numbers them; Python has one ``errno``, EINVAL, for most of its other errors, a failing disk's among them.
_LASTING_ON_WINDOWS = (5, 123, 161, 206, 1921)          # access denied, no such name can be, the name is too long, the links lead in a circle
#: What some Windows drives always say when asked for a real path: they do not offer it (ERROR_INVALID_FUNCTION, _NOT_SUPPORTED,
#: _INVALID_PARAMETER, _UNRECOGNIZED_VOLUME). The path counts there as ``realpath`` gives it.
_NOT_OFFERED = (1, 50, 87, 1005)


def lasting(exc) -> bool:
    """Whether the error of :func:`real_place` is an answer; else nothing is known just now, and the next look may tell."""
    windows = getattr(exc, "winerror", None)
    return windows in _LASTING_ON_WINDOWS if windows else exc.errno in _LASTING


def real_place(path) -> str:
    """``os.path.realpath(path)``; what is not there goes on as it is written, as it does there.

    ``realpath`` also goes on past a link that it could not look at, and then gives the link's own place. Here that is an ``OSError``: whoever
    decides by the path what may be read, written or shown has no answer then."""
    path = os.fspath(path)
    try:
        return _look(path)
    except OSError as exc:
        if getattr(exc, "winerror", None) in _NOT_OFFERED:
            return os.path.realpath(path)
        raise


def _look(path):
    if _MISSING is not None:
        try:
            return os.path.realpath(path, strict=_MISSING)
        except (FileNotFoundError, NotADirectoryError):      # a name below a file; Python 3.11 says the first of some loops
            pass
    return _step_by_step(path, _LINKS)


def _step_by_step(path, links):
    try:
        return os.path.realpath(path, strict=True)
    except (FileNotFoundError, NotADirectoryError):
        above, name = os.path.split(path)
    if above == path:
        return os.path.abspath(path)
    above = _step_by_step(above, links)
    if name in ("", os.curdir):
        return above
    if name == os.pardir:
        return os.path.dirname(above)
    here = os.path.join(above, name)
    try:
        if not stat.S_ISLNK(os.lstat(here).st_mode):
            return here
    except (FileNotFoundError, NotADirectoryError):
        return here
    if not links:
        raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), here)
    return _step_by_step(os.path.join(above, os.readlink(here)), links - 1)
