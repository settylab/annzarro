"""An exclusive lock on an open file, between processes: ``flock``, on Windows the first byte."""
import os

try:
    import fcntl
except ImportError:                 # Windows
    fcntl = None
    import msvcrt


def take(fd) -> None:
    """Take the lock now, or raise BlockingIOError where another process or another open file has it."""
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except PermissionError as error:
        raise BlockingIOError(error.errno, "locked") from None


def close(fd) -> None:
    """Close the file, which ends the lock where it was taken; on Windows it is ended first, since closing alone may take its time."""
    if fcntl is None:
        try:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:             # it was not taken
            pass
    os.close(fd)
