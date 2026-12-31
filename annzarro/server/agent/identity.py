"""AnnZarro's own key and certificate: how an agent knows this AnnZarro.

``<state_dir>/agent-identity/`` (0700) holds ``<fingerprint>.key`` (P-384, PKCS#8 PEM), ``<fingerprint>.crt`` and ``identity.json``,
each 0600. The files are named by the key's fingerprint and ``identity.json`` alone says which key is current: another key is written
beside the old one, and replacing that one file is the change, so no reader meets a key and a certificate that do not belong together.

:func:`prepare` makes the first key at a start, :func:`read` finds the current one afterwards; both raise :class:`IdentityError` with
the :class:`owner.Problem` that keeps agents off.

**No start replaces a key or repairs its rights.** Agents know AnnZarro by it, and a key that others could reach may have been copied,
which no change of mode undoes. So a key that is missing, cut short or open to others is a problem for the user, not a reason to make
another. The folder gets its rights when it is made, and is checked from then on.

**The certificate is a frame around the key** and nothing reads it for trust: one that is missing, damaged or not as this version makes
it is made again around the same key, and the fingerprint stays. It names no time of the clock, which may be wrong at a start and put
right later.

**A next key** can be announced ahead of its day (:mod:`.key_change`). From that day on it is the current one for every reader, by
:func:`standing` and the clock, whether or not somebody has written that down yet. The key before it stays the issuer of the
certificates it signed until the last of them has ended.

**A start knows its keys** (``run/known-keys.json``): the one it found or made, and those a deliberate change brought since. Another
one in the folder was put there by hand, or made after the folder was lost; it is not served, and agents are off until a restart.

A first start that ended half way leaves a key that no record names; the next start takes it as the current one. A file that was still
being written goes: it may hold a key, and no one knows it.
"""
from __future__ import annotations

import logging
import os
import shlex
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple, Optional

from annzarro.agent import fingerprint, keys, next_key, wire
from annzarro.server import atomic_store
from annzarro.utils import private_files

from . import owner
from .files import cached
from .instance import state_dir

logger = logging.getLogger(__name__)

DIR = "agent-identity"
RECORD_FILE = "identity.json"
VERSION = 1
OLDEST_LIBRARY = 46         # as in pyproject.toml
#: The certificate's dates. The end is RFC 5280's "no well-defined expiration date" (4.1.2.5). The beginning is a fixed day before any
#: clock (chosen): a certificate from "now" would not be valid yet after a clock that ran ahead is put right.
BEGIN = datetime(1970, 1, 1, tzinfo=timezone.utc)
END = datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

ANNOUNCED_S = next_key.MOST_AHEAD_S
ISSUER_S = 30 * 86400       # the longest life of a certificate
KNOWN_FILE = "known-keys.json"

NEW_KEY = "run `annzarro agent new-key --now`: every agent must then connect again"
COPIED = f"If somebody may have copied AnnZarro's key, {NEW_KEY}"


class IdentityError(Exception):
    """AnnZarro has no key it can use; ``problem`` (an :class:`owner.Problem`) is the whole sentence."""

    def __init__(self, problem):
        super().__init__(problem)
        self.problem = problem


@dataclass(frozen=True)
class Identity:
    """Where the key lies and what agents call it. The key itself is in no object that could be printed."""
    fingerprint: str
    key_file: Path
    certificate_file: Path


def directory(config) -> Path:
    return state_dir(config) / DIR


class Standing(NamedTuple):
    """Which key is what at one moment. ``next``: ``(fingerprint, from)`` or None; ``issuers``: ``(fingerprint, until)`` of the keys before
    whose certificates still pass. Times are seconds of the clock."""
    current: str
    next: Optional[tuple]
    issuers: tuple

    def doors(self, now, grace) -> list:
        """The keys an agent may have signed a message for: the current one, an announced one, and the one before for the ``grace`` seconds
        in which a message made before the change can still arrive."""
        return [self.current, *(self.next[:1] if self.next else ()), *(k for k, until in self.issuers if now < until - ISSUER_S + grace)]


def standing(record, now) -> Standing:
    """The one rule that says which key is current: ``identity.json`` and the clock, nothing else."""
    current, coming = record["current"], record["next"] and (record["next"]["key"], _seconds(record["next"]["from"]))
    issuers = [(row["key"], _seconds(row["until"])) for row in record["issuers"]]
    if coming and now >= coming[1]:
        issuers, current, coming = [*issuers, (current, coming[1] + ISSUER_S)], coming[0], None
    return Standing(current, coming, tuple(row for row in issuers if now < row[1]))


def clock() -> float:
    from . import grants
    return grants.clock()


def prepare(config, instance, start=None) -> Identity:
    """The key and certificate of this AnnZarro, made where there are none yet. Processes that start together get the same. ``start``: the
    process this start is named by (``owner.owner_pid``); a worker that joins a start which has its key already makes none."""
    start = owner.owner_pid() if start is None else start
    joins = owner.under_gunicorn() and start == owner.owner_pid() and _known(config).get("pid") == start

    def first_or_current(folder):
        with atomic_store.locked(str(folder / RECORD_FILE)):
            _remove_unfinished(folder)
            record = _record(folder)
            if record is None and joins:
                raise _no_key(folder)
            if record is None:
                name = _left_by_a_first_start(folder) or _first_key(config, folder)
                _frame(folder, name, instance)
                _make_current(folder, name)
                record = _record(folder)
            now = standing(record, clock())
            if joins:
                _see_that_it_is_known(config, now.current)
            _frame(folder, now.current, instance)
            if now.next:
                _frame(folder, now.next[0], instance)
            if not joins:
                _knows(config, {"pid": start, "keys": [now.current, *(now.next[:1] if now.next else ())]})
            return _identity(folder, now.current)
    return _in_folder(config, first_or_current, make=not joins)


def read(config) -> Identity:
    """The current key, checked. Writes nothing and takes no lock."""
    return signer(config)[0]


def signer(config):
    """``(the current key's Identity, the private key)``, checked as in :func:`read`: for who signs with it. It is kept nowhere."""
    return with_standing(config, lambda folder, now: (_identity(folder, now.current), _key(folder, now.current)))


def with_standing(config, step):
    """``step(folder, standing)`` for a reader of the files it names. A change of key may take one away in between: then it is asked again."""
    def run(folder):
        while True:
            record = _record(folder)
            if record is None:
                raise _no_key(folder)
            now = standing(record, clock())
            try:
                _see_that_it_is_known(config, now.current)
                return step(folder, now)
            except (IdentityError, OSError, ValueError):            # an SSLError is an OSError
                if _record(folder) == record and standing(record, clock()) == now:
                    raise
    return _in_folder(config, run, make=False)


def look(config) -> Standing:
    """The standing for who asks at every request: from the cached record, with no look at the keys themselves."""
    return standing(_looked(config), clock())


def due(config) -> bool:
    """Whether the clock has brought a change that the record does not say yet."""
    record = _looked(config)
    return standing(record, clock()) != standing(record, 0)


def _looked(config):
    folder = directory(config)
    record = cached(str(folder / RECORD_FILE), None).get()
    if record is None:
        raise _no_key(folder)
    if not _has_our_form(record):
        raise _unreadable(folder / RECORD_FILE, "this AnnZarro does not know its form")
    return record


def next_public(config, now: Standing):
    """``(SubjectPublicKeyInfo, from)`` of the announced key, or None."""
    return now.next and (_public(str(_certificate_file(directory(config), now.next[0])), now.next[0]), now.next[1])


@lru_cache(maxsize=8)
def _public(certificate_file, name) -> bytes:
    """The public key called ``name``. The name is its hash, so a found one stays right."""
    import ssl
    spki = keys.spki_of(ssl.PEM_cert_to_DER_cert(Path(certificate_file).read_text(encoding="ascii")))
    if not fingerprint.matches(name, spki, wire.SERVER_KEY_PREFIX):
        raise ValueError("The certificate holds another key.")
    return spki


# ---- the keys of this start -------------------------------------------------------------------------------------------------------

def _known(config) -> dict:
    try:
        found = atomic_store.read_json(str(owner.run_dir(config) / KNOWN_FILE), {})
        return found if isinstance(found, dict) and isinstance(found.get("keys"), list) else {}
    except (OSError, ValueError):
        return {}


def _knows(config, record) -> None:
    if owner.run_dir(config).is_dir():          # without it nothing serves
        atomic_store.write_json(str(owner.run_dir(config) / KNOWN_FILE), record)


def know(config, name, only=False) -> None:
    """A deliberate change brings the key ``name``; ``only``: and no other is served any more. Nothing where no start has left its list."""
    found = _known(config)
    if found:
        _knows(config, {**found, "keys": [name] if only else [*(k for k in found["keys"] if k != name), name]})


def forget(config, name) -> None:
    """The key ``name`` was replaced: it is not served again, whoever puts it back."""
    found = _known(config)
    if name in found.get("keys", ()):
        _knows(config, {**found, "keys": [k for k in found["keys"] if k != name]})


def is_known(config, name) -> bool:
    """Whether this start serves the key ``name``. Yes where no start has left its list."""
    known = _known(config)
    return not known or name in known["keys"]


def _see_that_it_is_known(config, name) -> None:
    if not is_known(config, name):
        raise IdentityError(owner.Problem(f"{directory(config)} holds another key than the one this AnnZarro serves, and nobody changed it with "
                                          "AnnZarro", advice=f"Restore the folder, or restart AnnZarro to use the key that is there now, or {NEW_KEY}"))


def _in_folder(config, step, make):
    problem = owner.permission_problem(config)
    if problem:
        raise IdentityError(problem)
    folder = directory(config)
    try:
        _library()
        if not _there(folder, stat.S_ISDIR):
            if not make:
                raise _no_key(folder)
            private_files.makedirs(folder)          # 0700 whatever the umask
            _there(folder, stat.S_ISDIR)            # another start may have made it just now
        return step(folder)
    except atomic_store.LockTimeout:
        raise IdentityError(owner.Problem(f"another program holds {folder}", advice="Stop the other AnnZarro, then start this one again")) from None
    except OSError as error:
        logger.warning("Agents: %s cannot be used: %s", folder, error)
        raise IdentityError(owner.Problem(f"AnnZarro could not read or write its key in {folder}", advice="AnnZarro's log says why")) from None
    except ImportError as error:
        logger.warning("Agents: the Python library cryptography cannot be loaded: %s", error)
        raise IdentityError(owner.Problem("the Python library `cryptography` cannot be loaded", advice="Install AnnZarro again")) from None


def _identity(folder, name) -> Identity:
    return Identity(name, _key_file(folder, name), _certificate_file(folder, name))


def _key_file(folder, name) -> Path:
    return folder / f"{name}.key"


def _certificate_file(folder, name) -> Path:
    return folder / f"{name}.crt"


def _library() -> None:
    """``cryptography`` is there and new enough; the package asks for it, and an install that left the dependencies out may have another."""
    import cryptography
    version = getattr(cryptography, "__version__", "0")          # an empty folder of that name is a module without one
    if int(version.split(".")[0]) < OLDEST_LIBRARY:
        raise ImportError(f"it is version {version}, and AnnZarro needs {OLDEST_LIBRARY} or later")


# ---- the steps of a key: made, framed, made current (under the lock of the record) ------------------------------------------------

def _new_key(folder) -> str:
    """Write a new key; returns its fingerprint. It is nobody's key until :func:`_make_current`."""
    key = keys.new_key()
    name = _fingerprint(key)
    atomic_store.write_bytes(str(_key_file(folder, name)), keys.to_pem(key))
    logger.info("Agents: AnnZarro made a key in %s.", folder)
    return name


def _frame(folder, name, instance) -> None:
    """See that the key ``name`` has its certificate."""
    key, path = _key(folder, name), _certificate_file(folder, name)
    if not _frames(_bytes(path), key, instance):
        atomic_store.write_bytes(str(path), _certificate(key, instance))


def _first_key(config, folder) -> str:
    """A new key where there is none, unless agents were allowed with one that is gone: they would meet a stranger."""
    from . import grants, store
    known = sum(1 for g in store.read(config)["grants"].values() if g.get("key") and g["status"] == "allowed" and grants.live(g, clock()))
    if known:
        raise IdentityError(owner.Problem(
            f"AnnZarro's key is gone ({folder} is missing or empty), and {known} agent{' was' if known == 1 else 's were'} allowed with it",
            advice=f"AnnZarro makes no new key by itself. Restore the folder, or {NEW_KEY}"))
    return _new_key(folder)


def _make_current(folder, name) -> None:
    write_record(folder, name, datetime.now(timezone.utc).isoformat())


def write_record(folder, current, made, coming=None, issuers=()) -> None:
    """Replace the record: from here on every reader goes by it. ``coming`` and ``issuers`` as in :class:`Standing`."""
    atomic_store.write_json(str(folder / RECORD_FILE), {
        "version": VERSION, "current": current, "made": made, "next": coming and {"key": coming[0], "from": _iso(coming[1])},
        "issuers": [{"key": name, "until": _iso(until)} for name, until in issuers]})


def _iso(when) -> str:
    return datetime.fromtimestamp(when, timezone.utc).isoformat()


def _seconds(text) -> float:
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ValueError("A time without a zone.")
    return when.timestamp()


def _remove_unfinished(folder) -> None:
    """What a write that was killed left behind. Every writer holds the lock, so none of these is being written."""
    for name in os.listdir(folder):
        if name.startswith(".") and name.endswith(".tmp"):
            try:
                os.unlink(folder / name)
            except OSError as error:
                logger.warning("Agents: %s could not be removed: %s", folder / name, type(error).__name__)


def _left_by_a_first_start(folder):
    """The fingerprint of the one key that lies there without a record, or None in a folder that never had a key."""
    names = [n for n in os.listdir(folder) if not n.startswith(".")]        # a dot: a file that was being written
    made = [n.removesuffix(".key") for n in names if n.endswith(".key")]
    if len(made) == 1:
        return made[0]
    if made or any(n.endswith(".crt") for n in names):
        raise _unreadable(folder / RECORD_FILE, "it is gone, and it alone says which key is current")
    return None


def _key(folder, name):
    """The private key in the file ``name`` names."""
    path = _key_file(folder, name)
    pem = _bytes(path)
    if pem is None:
        raise _unreadable(path, "it is gone")
    try:
        key = keys.from_pem(pem)
    except ValueError:
        raise _unreadable(path, "it is not a whole P-384 key") from None
    if _fingerprint(key) != name:
        raise _unreadable(path, "it holds another key than its name says")
    return key


def _fingerprint(key) -> str:
    return fingerprint.of(keys.spki(key.public_key()), wire.SERVER_KEY_PREFIX)


def _record(folder):
    path = folder / RECORD_FILE
    if not _there(path):
        return None
    try:
        record = atomic_store.read_json(str(path))
    except ValueError:
        record = None
    if not _has_our_form(record):
        raise _unreadable(path, "this AnnZarro does not know its form")
    return record


def _has_our_form(record) -> bool:
    """Its names become names of files: nothing but a fingerprint passes."""
    def is_key(name):
        return fingerprint.read(name) == name and name.startswith(wire.SERVER_KEY_PREFIX)
    try:
        coming = record["next"]
        return (record["version"] == VERSION and is_key(record["current"]) and isinstance(record["issuers"], list)
                and (coming is None or is_key(coming["key"]) and _seconds(coming["from"]) > 0)
                and all(is_key(row["key"]) and _seconds(row["until"]) > 0 for row in record["issuers"]))
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


# ---- the certificate ------------------------------------------------------------------------------------------------------------

def _name(instance):
    from cryptography import x509
    return x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, f"AnnZarro {instance}")])


def _certificate(key, instance) -> bytes:
    """Self-signed, and the issuer of its agents' certificates."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    usage = dict.fromkeys(("content_commitment", "key_encipherment", "data_encipherment", "key_agreement", "crl_sign", "encipher_only",
                           "decipher_only"), False)
    return (x509.CertificateBuilder().subject_name(_name(instance)).issuer_name(_name(instance)).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(BEGIN).not_valid_after(END)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, **usage), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA384()).public_bytes(serialization.Encoding.PEM))


def _frames(pem, key, instance) -> bool:
    """Whether ``pem`` is the certificate :func:`_certificate` makes for this key and instance."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    try:
        found = x509.load_pem_x509_certificate(pem or b"")
        found.verify_directly_issued_by(found)
        # the whole file: OpenSSL would take a second certificate in it for an issuer too
        return (found.public_bytes(serialization.Encoding.PEM) == pem and found.public_key() == key.public_key()
                and found.subject == _name(instance) and (found.not_valid_before_utc, found.not_valid_after_utc) == (BEGIN, END))
    except (ValueError, TypeError, InvalidSignature, UnsupportedAlgorithm, x509.InvalidVersion):
        return False


# ---- what can be trusted --------------------------------------------------------------------------------------------------------

def _bytes(path):
    return path.read_bytes() if _there(path) else None


def _there(path, kind=stat.S_ISREG) -> bool:
    """Whether ``path`` exists. Raises where it is not the user's own, is open to others or is another kind of thing (a link too)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    if not kind(st.st_mode):
        raise _untrusted(path, "it is a link" if stat.S_ISLNK(st.st_mode) else "it is not what AnnZarro made", advice=f"Restore it, or {NEW_KEY}")
    if hasattr(os, "getuid"):
        if not owner._is_mine(st):
            raise _untrusted(path, f"it belongs to {owner._user_name(st.st_uid)}", advice=f"Restore it, or {NEW_KEY}")
        if st.st_mode & 0o077:
            raise _untrusted(path, f"other users can reach it, mode {stat.S_IMODE(st.st_mode):04o}",
                             fix=f"chmod -R go-rwx {shlex.quote(str(path if stat.S_ISDIR(st.st_mode) else path.parent))}",
                             advice=COPIED)
    else:
        problem = owner.problem_on_windows(path, f"restore it, or {NEW_KEY}", copied=COPIED)
        if problem:
            raise IdentityError(problem)
    return True


def _untrusted(path, why, **what_to_do) -> IdentityError:
    return IdentityError(owner.Problem(f"{path} cannot be trusted ({why})", **what_to_do))


def _unreadable(path, why) -> IdentityError:
    return IdentityError(owner.Problem(f"AnnZarro's key cannot be read ({path}: {why})", advice=f"Restore {path}, or {NEW_KEY}"))


def _no_key(folder) -> IdentityError:
    return IdentityError(owner.Problem(f"AnnZarro has no key in {folder} yet", advice="It makes one when it starts with agents on"))
