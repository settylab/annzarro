"""A key as people copy it: ``AZS1-XXXX-...`` for AnnZarro's key, ``AZA1-XXXX-...`` for what an agent prints (the request code).

The first 200 bits of SHA-384, 5 bits a character, and two check characters. The prefix says whose it is and which version defines the
hash, the cut and the check. It is public. The check is there for copying only, so that a mistake is told from another key: it finds
every single wrong character after the prefix and every two neighbours that changed places. It proves nothing about who made the text.

Standard library only, so that the agent's side can read and compare one without loading ``cryptography``.
"""
from __future__ import annotations

import hashlib
import hmac

from annzarro.agent import wire

_PREFIXES = (wire.SERVER_KEY_PREFIX, wire.AGENT_KEY_PREFIX)
_CHECK_LENGTH = 2
_CHECK_PRIME = 1021        # the largest prime that two characters (10 bits) hold


class NotCopiedRight(ValueError):
    """It has the form of a key or request code, and its check characters do not fit."""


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


def read(text: str) -> str:
    """``text`` as :func:`of` writes it, whatever its case, hyphens and white space. The caller looks at the prefix.

    :class:`NotCopiedRight` where the check fails, ValueError for anything else that is none. Neither repeats the text, which may be
    something else the user had copied."""
    if isinstance(text, str) and text.isascii():      # ascii first: upper() turns some other letters into ours
        plain = "".join(text.split()).replace("-", "").upper()
        for prefix in _PREFIXES:
            letters, check = plain[len(prefix):-_CHECK_LENGTH], plain[-_CHECK_LENGTH:]
            if plain.startswith(prefix) and len(letters) == wire.FINGERPRINT_LENGTH and set(letters + check) <= set(wire.PAIRING_ALPHABET):
                if check != check_characters(letters):
                    raise NotCopiedRight("Not copied correctly: a character is wrong.")
                return _written(prefix, letters + check)
    raise ValueError("Not a key or a request code.")


def matches(text: str, data: bytes, prefix: str) -> bool:
    """Whether ``text`` is what :func:`of` gives for these, compared in constant time. False for what is no such text."""
    try:
        given = read(text)
    except ValueError:
        return False
    return hmac.compare_digest(given, of(data, prefix))
