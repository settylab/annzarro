"""A key as people copy it: ``AZS1-XXXX-...`` for AnnZarro's key, ``AZA1-XXXX-...`` for what an agent prints (the request code);
and the connect string ``AZC1-XXXX-...``, which carries AnnZarro's fingerprint, an invitation and the port for agents.

The first 200 bits of SHA-384, 5 bits a character, and two check characters. The prefix says whose it is and which version defines the
hash, the cut and the check. It is public. The check is there for copying only, so that a mistake is told from another key: it finds
every single wrong character after the prefix and every two neighbours that changed places. It proves nothing about who made the text.

Standard library only, so that the agent's side can read and compare one without loading ``cryptography``.
"""
from __future__ import annotations

import hashlib
import hmac
from typing import NamedTuple

from annzarro.agent import wire

_PREFIXES = (wire.SERVER_KEY_PREFIX, wire.AGENT_KEY_PREFIX)
_CONNECT_LENGTH = wire.FINGERPRINT_LENGTH + wire.PAIRING_LENGTH + 4        # the last four: the port's 16 bits and 4 bits that are zero
_CHECK_LENGTH = 2
_CHECK_PRIME = 1021        # the largest prime that two characters (10 bits) hold


class NotCopiedRight(ValueError):
    """It has the form of a key, request code or connect string, and its check characters do not fit."""


class Connect(NamedTuple):
    """What a connect string holds: the fingerprint as :func:`of` writes it, the invitation's 16 characters without its check
    characters, and the port for agents, 0 where there is none."""
    fingerprint: str
    invitation: str
    port: int


def _written(prefix: str, letters: str) -> str:
    return "-".join([prefix, *(letters[i:i + 4] for i in range(0, len(letters), 4))])


def _characters(data: bytes, count: int) -> str:
    """The first ``count`` * 5 bits of SHA-384 over ``data``, as characters."""
    digest = hashlib.sha384(data).digest()
    number = int.from_bytes(digest, "big") >> (len(digest) * 8 - count * 5)
    return "".join(wire.PAIRING_ALPHABET[number >> 5 * i & 31] for i in reversed(range(count)))


def check_characters(letters: str) -> str:
    """The two characters that follow ``letters`` (upper case, no separators, no prefix): the remainder by 1021 of the number they make
    in base 32, the first character the most significant digit and a digit its place in the alphabet. ``ABCD`` gives ``CG``."""
    rest = 0
    for letter in letters:
        rest = (rest * 32 + wire.PAIRING_ALPHABET.index(letter)) % _CHECK_PRIME
    return wire.PAIRING_ALPHABET[rest // 32] + wire.PAIRING_ALPHABET[rest % 32]


def of(data: bytes, prefix: str) -> str:
    """The text for ``data``: for ``wire.SERVER_KEY_PREFIX`` the key's SubjectPublicKeyInfo (DER)."""
    if prefix not in _PREFIXES:
        raise ValueError("Not a kind of key.")
    letters = _characters(data, wire.FINGERPRINT_LENGTH)
    return _written(prefix, letters + check_characters(letters))


def _letters(text: str, prefix: str, length: int):
    """The ``length`` characters between ``prefix`` and the check characters; None where ``text`` has not that form."""
    if not isinstance(text, str) or not text.isascii():      # ascii first: upper() turns some other letters into ours
        return None
    plain = "".join(text.split()).replace("-", "").upper()
    letters, check = plain[len(prefix):-_CHECK_LENGTH], plain[-_CHECK_LENGTH:]
    if not plain.startswith(prefix) or len(letters) != length or not set(letters + check) <= set(wire.PAIRING_ALPHABET):
        return None
    if check != check_characters(letters):
        raise NotCopiedRight("Not copied correctly: a character is wrong.")
    return letters


def read(text: str) -> str:
    """``text`` as :func:`of` writes it, whatever its case, hyphens and white space. The caller looks at the prefix.

    :class:`NotCopiedRight` where the check fails, ValueError for anything else that is none. Neither repeats the text, which may be
    something else the user had copied."""
    for prefix in _PREFIXES:
        letters = _letters(text, prefix, wire.FINGERPRINT_LENGTH)
        if letters:
            return _written(prefix, letters + check_characters(letters))
    raise ValueError("Not a key or a request code.")


def matches(text: str, data: bytes, prefix: str) -> bool:
    """Whether ``text`` is what :func:`of` gives for these, compared in constant time. False for what is no such text."""
    try:
        given = read(text)
    except ValueError:
        return False
    return hmac.compare_digest(given, of(data, prefix))


def connect_string(server_key: str, invitation: str, port: int) -> str:
    """The connect string for AnnZarro's fingerprint, the invitation's 16 characters and the port for agents (0: there is none)."""
    key = _letters(server_key, wire.SERVER_KEY_PREFIX, wire.FINGERPRINT_LENGTH)
    if not key or len(invitation) != wire.PAIRING_LENGTH or not set(invitation) <= set(wire.PAIRING_ALPHABET) or not 0 <= port < 1 << 16:
        raise ValueError("Not a key of AnnZarro, an invitation and a port.")
    last = port << 4
    letters = key + invitation + "".join(wire.PAIRING_ALPHABET[last >> 5 * i & 31] for i in reversed(range(4)))
    return _written(wire.CONNECT_PREFIX, letters + check_characters(letters))


def read_connect_string(text: str) -> Connect:
    """What :func:`connect_string` wrote, read as freely as :func:`read` does and with its errors."""
    letters = _letters(text, wire.CONNECT_PREFIX, _CONNECT_LENGTH)
    last = 0
    for letter in (letters or "")[-4:]:
        last = last << 5 | wire.PAIRING_ALPHABET.index(letter)
    if not letters or last & 15:      # version 1 has nothing in those four bits
        raise ValueError("Not a connect string.")
    key = letters[:wire.FINGERPRINT_LENGTH]
    return Connect(_written(wire.SERVER_KEY_PREFIX, key + check_characters(key)), letters[wire.FINGERPRINT_LENGTH:-4], last >> 4)
