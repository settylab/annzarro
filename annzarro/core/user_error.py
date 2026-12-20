"""Which words of an error a client is told: those AnnZarro wrote, never a library's.

A library's error text can carry sizes, full paths and internals. ``is_own`` is the one place that decides, and ``client_text`` the usual way to ask it: the words of an
error are returned when AnnZarro wrote them, else the caller's own sentence, and the library's text goes to the log. An error is ours when its
class says so (``own_words = True``: ``UserFacingError`` and the typed errors of the readers) or when it was raised through ``own``.
"""
import logging

logger = logging.getLogger(__name__)


def own(exc: BaseException) -> BaseException:
    """``exc``, marked as carrying a message AnnZarro wrote: ``raise own(KeyError("No uns key ..."))``. Never for a text that quotes
    another error."""
    exc.own_words = True
    return exc


def _words(exc: BaseException) -> str:
    return str(exc.args[0]) if isinstance(exc, KeyError) and exc.args else str(exc)      # str() of a KeyError is its repr


def rewrap(exc: BaseException, kind: type, message: str = "") -> BaseException:
    """``exc`` as a ``kind`` for ``raise rewrap(...) from exc``, with ``message`` (``exc``'s own by default, which ``message`` may quote).
    Whose words they are goes along, so ``client_text`` decides about the new error as it would about ``exc``."""
    new = kind(message or _words(exc) or type(exc).__name__)
    new.own_words, new.public = getattr(exc, "own_words", False), getattr(exc, "public", None)
    return new


def is_own(exc: BaseException) -> bool:
    """Whether the whole message of ``exc`` was written by AnnZarro, so that a client may be told it."""
    text = _words(exc)
    return bool(text) and (getattr(exc, "own_words", False) or getattr(exc, "public", None) == text)


def client_text(exc: BaseException, otherwise: str) -> str:
    """What a client is told about ``exc``: its words when they are ours, else ``otherwise`` (with ``exc.public``, the part of a mixed
    message that is ours, if it has one)."""
    if is_own(exc):
        return _words(exc)
    logger.error("%s: %s: %s", otherwise, type(exc).__name__, exc)
    return public_message(otherwise, exc)


def public_message(base: str, exc: BaseException) -> str:
    """``base``, with the words of ``exc`` that were written to be shown (``exc.public``) after it, if it has any."""
    public = getattr(exc, "public", None)
    return f"{base}: {public}" if public else base


class UserFacingError(ValueError):
    """A ``ValueError`` whose message is safe and useful to show."""

    own_words = True
