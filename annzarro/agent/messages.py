"""The texts that the agent's side and AnnZarro must build byte for byte alike when an agent connects by a request code (contract 0.10.0,
section 6): the invitation, the request code, the message a ``collect`` signs, and the three messages of the signed way (7.3). Standard
library only.

**The invitation** is 16 characters of the pairing alphabet and two check characters. **The request code** is made from the invitation and the
agent's public key, and is what the user pastes: it names one key, and only together with an invitation of that user. Both are public.

**The signed way** is an agent's use of the page's own port. :data:`SIGNED` is the contract's list, word for word, and the only place where
the fields of its messages are named: both sides build every message from it (:func:`signed`) and read every header by it (:data:`HEADERS`).
Nothing that travels beside these fields is read by either side. A new field is a new message name, never a header without a signature.
"""
from __future__ import annotations

import hashlib
import re
from typing import NamedTuple

from annzarro.agent import fingerprint, wire

REQUEST_LABEL = "annzarro request v1"
COLLECT_LABEL = "annzarro collect v1"
NAME_CHARS = 40
NOT_IN_A_NAME = "\"'`<>\\"


def clean_name(text) -> str:
    """The name an agent gave itself: at most ``NAME_CHARS`` characters of printable ASCII without ``"'`<>\\``; any other character is
    ``?`` (M2-CONTRACT 3h item 8). A name is a label a program gives itself, and this one rule ends look-alike letters, invisible
    fillers and quote break-outs."""
    kept = "".join(c if " " <= c <= "~" and c not in NOT_IN_A_NAME else "?" for c in str(text)[:1000])
    return " ".join(kept.split())[:NAME_CHARS].strip()


TAKEN = "annzarro"
_LOOKS_LIKE = str.maketrans("042@135$", "oazaiess")          # the signs of a name that read as a letter of it
_OFFICE = re.compile("(your|the)*((administrator|admin|security|system|support)s?)+")


def _one_letter_from_it(letters) -> bool:
    """Whether a part of ``letters`` is AnnZarro's name with one letter more, less or another, or with two neighbours exchanged."""
    size = len(TAKEN)
    near = {TAKEN[:i] + TAKEN[i + 1:] for i in range(size)}          # one letter less
    near |= {TAKEN[:i] + TAKEN[i + 1] + TAKEN[i] + TAKEN[i + 2:] for i in range(size - 1)}
    parts = [letters[i:i + size] for i in range(len(letters) - size + 1)]
    longer = [letters[i:i + size + 1] for i in range(len(letters) - size)]
    return (any(one in letters for one in near) or any(sum(c != t for c, t in zip(part, TAKEN)) <= 1 for part in parts)
            or any(part[:i] + part[i + 1:] == TAKEN for part in longer for i in range(size + 1)))


def _claims_an_office(letters) -> bool:
    """Whether the whole name is an office's, with or without "your" or "the" before it, and with up to two letters that are no ASCII."""
    if letters.count("?") > 2:
        return False
    tries = [letters]
    for _ in range(letters.count("?")):
        tries = [one.replace("?", c, 1) for one in tries for c in "abcdefghijklmnopqrstuvwxyz"]
    return any(_OFFICE.fullmatch(one) for one in tries)


def own_name(name) -> bool:
    """Whether ``name`` (of :func:`clean_name`) is an agent's own: False where AnnZarro's stands in it, in any case, with spaces or signs
    between, with a digit for a letter, one letter from it, or with up to two letters that are no ASCII (``?``); and where it is an office's."""
    letters = "".join(c for c in name.lower().translate(_LOOKS_LIKE) if c.isalnum() or c == "?")
    if _one_letter_from_it(letters) or _claims_an_office(letters):
        return False
    parts = [letters[i:i + len(TAKEN)] for i in range(len(letters) - len(TAKEN) + 1)]
    return TAKEN not in letters.replace("?", "") and not any(
        part.count("?") <= 2 and all(c in (t, "?") for c, t in zip(part, TAKEN)) for part in parts)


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


# ---- the signed way ---------------------------------------------------------------------------------------------------------------

SIGNED = """
# message            signed by   field                 where it travels
annzarro hello v1    AnnZarro    "annzarro hello v1"   -
annzarro hello v1    AnnZarro    challenge             query `challenge` of the request, 32 hex
annzarro hello v1    AnnZarro    path                  the request's path below the app's root, with its query, as received
annzarro hello v1    AnnZarro    status                the status line, 3 digits
annzarro hello v1    AnnZarro    body-hash             the body: everything `hello` says is in it (4.3)
annzarro request v1  agent       "annzarro request v1" -
annzarro request v1  agent       door                  - (the fingerprint of AnnZarro's key the helper holds)
annzarro request v1  agent       way                   - (always `page`)
annzarro request v1  agent       grant                 X-AnnZarro-Grant
annzarro request v1  agent       method                the request line
annzarro request v1  agent       path                  the request line: below the app's root, with its query, as sent
annzarro request v1  agent       nonce                 X-AnnZarro-Nonce
annzarro request v1  agent       versions              X-AnnZarro-Versions
annzarro request v1  agent       content-type          Content-Type
annzarro request v1  agent       body-hash             the body
annzarro answer v1   AnnZarro    "annzarro answer v1"  -
annzarro answer v1   AnnZarro    nonce                 - (the request's, or the `collect` body's)
annzarro answer v1   AnnZarro    status                the status line, 3 digits
annzarro answer v1   AnnZarro    content-type          Content-Type
annzarro answer v1   AnnZarro    next-nonces           X-AnnZarro-Next-Nonce: two nonces, comma between; may be empty
annzarro answer v1   AnnZarro    next-key              X-AnnZarro-Next-Key (5.4); empty while none is announced
annzarro answer v1   AnnZarro    versions              X-AnnZarro-Versions (8.2)
annzarro answer v1   AnnZarro    body-hash             the body
annzarro answer v1   AnnZarro    request-hash          - (the SHA-384 of the whole signed message it answers: of the request, or of the `collect`)
"""

HELLO = "annzarro hello v1"
REQUEST = "annzarro request v1"
ANSWER = "annzarro answer v1"


class Field(NamedTuple):
    name: str
    signed_by: str
    where: str

    @property
    def header(self):
        """The header it travels in, or None."""
        found = re.match(r"(X-AnnZarro-[A-Za-z-]+|Content-Type)\b", self.where)
        return found.group(1) if found else None


def _read(text) -> dict:
    """``{message: its fields in their order, without the name of the message}``."""
    fields = {}
    for line in text.strip().splitlines()[1:]:
        label, signed_by, name, where = re.fullmatch(r'(annzarro \w+ v\d+) +(\S+) +("[^"]+"|\S+) +(.+)', line).groups()
        if name != f'"{label}"':
            fields[label].append(Field(name, signed_by, where))
        elif fields.setdefault(label, []):
            raise ValueError("The name of a message comes first.")
    return {label: tuple(rows) for label, rows in fields.items()}


FIELDS = _read(SIGNED)
#: ``{message: {field: the header it travels in}}``: every header a side reads, beside the signature's own
HEADERS = {label: {field.name: field.header for field in fields if field.header} for label, fields in FIELDS.items()}


def signed(label, values) -> bytes:
    """The message ``label`` with ``values`` (``{field: text}``, each field of the list and no other; one that is absent is empty).
    ValueError where a value cannot be in a message."""
    names = [field.name for field in FIELDS[label]]
    if set(values) != set(names):
        raise ValueError("Not the fields of this message.")
    texts = [values[name] for name in names]
    if not all(isinstance(text, str) and text.isascii() and wire.FIELD_SEP not in text for text in texts):
        raise ValueError("Not a text for a signed field.")
    return message(label, *texts)


def digest(data: bytes) -> str:
    """The hash of a body, and of the message an answer answers."""
    return hashlib.sha384(data).hexdigest()
