"""The texts that the agent's side and AnnZarro must build byte for byte alike when an agent connects by a request code (contract 0.10.0,
section 6): the invitation, the request code and the message a ``collect`` signs. Standard library only.

**The invitation** is 16 characters of the pairing alphabet and two check characters. **The request code** is made from the invitation and the
agent's public key, and is what the user pastes: it names one key, and only together with an invitation of that user. Both are public.
"""
from __future__ import annotations

from annzarro.agent import fingerprint, wire

REQUEST_LABEL = "annzarro request v1"
COLLECT_LABEL = "annzarro collect v1"


def written_invitation(letters: str) -> str:
    """The invitation's 16 characters as people copy it: ``4Z6Q-Q4KH-L6CY-WH27-A8``."""
    whole = letters + fingerprint.check_characters(letters)
    return "-".join(whole[i:i + 4] for i in range(0, len(whole), 4))


def read_invitation(text) -> str:
    """The 16 characters of an invitation, with or without its check characters, read without regard to case, hyphens and spaces.
    :class:`fingerprint.NotCopiedRight` where the check characters do not fit, ValueError for anything else that is none."""
    if not isinstance(text, str) or len(text) > 100 or not text.isascii():
        raise ValueError("Not an invitation.")
    plain = "".join(text.split()).replace("-", "").upper()
    letters, check = plain[:wire.PAIRING_LENGTH], plain[wire.PAIRING_LENGTH:]
    if len(letters) != wire.PAIRING_LENGTH or len(check) not in (0, 2) or not set(plain) <= set(wire.PAIRING_ALPHABET):
        raise ValueError("Not an invitation.")
    if check and check != fingerprint.check_characters(letters):
        raise fingerprint.NotCopiedRight("Not copied correctly: a character is wrong.")
    return letters


def message(*fields) -> bytes:
    """The fields of a signed message, in their order, joined by one NUL."""
    return wire.FIELD_SEP.join(fields).encode("utf-8")


def request_code(invitation: str, spki: bytes) -> str:
    """``AZA1-...`` for the invitation's 16 characters and the agent's public key (SubjectPublicKeyInfo, DER)."""
    return fingerprint.of(message(REQUEST_LABEL, invitation, "") + spki, wire.AGENT_KEY_PREFIX)


def collect_message(door: str, way: str, instance: str, invitation: str, nonce: str, name: str) -> bytes:
    """What the agent signs to collect. ``door``: the fingerprint of the key it holds for AnnZarro; ``way``: the listener it uses
    (``wire.WAY_ENTRANCE``, ``wire.WAY_PAGE``); ``invitation``: its 16 characters, or nothing. The name is last: it is the agent's own text."""
    return message(COLLECT_LABEL, door, way, instance, invitation, nonce, name)
