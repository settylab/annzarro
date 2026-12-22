"""Files that several processes use at once: an exclusive lock on an open one (``flock``, on Windows its first byte), and patience on
Windows, where a file that is open can not be replaced and one that is being replaced can not be opened."""
import os
import time

try:
    import fcntl
except ImportError:                 # Windows
    fcntl = None
    import msvcrt

BUSY_S = 1.0                        # chosen: another program reads or replaces a small file for a moment


def patiently(call, *args, **more):
    """``call(...)``, on Windows again for up to ``BUSY_S`` seconds while it is refused; elsewhere once."""
    end = time.monotonic() + BUSY_S
    while True:
        try:
            return call(*args, **more)
        except PermissionError as error:
            if not may_pass(error) or time.monotonic() >= end:
                raise
            time.sleep(0.02)


def may_pass(error) -> bool:
    """Whether the refusal may only mean that another program has the file now."""
    return fcntl is None and isinstance(error, PermissionError)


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
