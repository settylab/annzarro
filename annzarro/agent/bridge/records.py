"""What the helper keeps of the agents on this computer that connect by a key (contract 0.10.0, 5.1 and 7.2).

In ``<agent home>/agents/`` (0700), each file 0600: ``<instance>.<name>.json`` is a connection, with its ``.key`` and, for the entrance, its
``.crt``. A request the user has not allowed yet has ``.waiting.json`` and ``.waiting.key``, and never touches the connection's files before it
was allowed. ``.seen.json`` keeps the invitations of a request that ended, and the best version it was offered. ``.lock`` is held while ``connect`` runs. ``<name>`` is :func:`slug` of the agent's name, so two agents never share a key.

A connection belongs to the instance, the name **and AnnZarro's key**: another key with the same instance id, at another address, has files of
its own beside the first ones, ``<instance>.<name>.<the first characters of that key>.…`` (:meth:`Files.of`). That part is only a name and
decides nothing: whose a file is, the whole key in its record says. The lock is one for all of them.

The agent home is ``~/.annzarro-agent``, outside AnnZarro's state folder: that folder is the thing people copy. Connections with a token stay
where they are (``tokens.py``)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple, Optional

from annzarro.agent import fingerprint, keys, wire
from annzarro.utils import private_files

from . import local

try:
    import fcntl
except ImportError:                 # Windows
    fcntl = None

HOME = "~/.annzarro-agent"
LOCK_S = 120                        # chosen: another run may hold it for a ``collect`` that waits, and its questions before that
MAX_INVITES = 64                    # chosen: the invitations an agent remembers; each lives an hour
_NAMED = re.compile(r"^([0-9a-f]{32})\.([^.]+)(?:\.([A-Z2-9]{8,40}))?\.json$")
TAGS = (8, 16, 40)                  # how much of a key is in the name of its files: more, where another key has the same beginning
_TEXTS = ("url", "instance", "server_key", "way")


class RecordError(Exception):
    """A sentence for the agent. Nothing of a key is ever in it."""


class InUse(RecordError):
    """Another process holds the files now."""


def home_dir(home: Optional[str] = None) -> Path:
    return Path(home or os.environ.get("ANNZARRO_AGENT_HOME") or HOME).expanduser()


def agents_dir(home: Optional[str] = None) -> Path:
    return home_dir(home) / "agents"


def slug(name: str) -> str:
    """The name as a part of a file name: lower case, every run of other characters than letters and digits as one ``-``."""
    name = unicodedata.normalize("NFC", name.lower())
    short = re.sub(r"-+", "-", "".join(c if c.isalnum() else "-" for c in name)) or "-"
    if len(os.fsencode(short)) <= 80:
        return short
    return short[:16] + "-" + hashlib.sha256(name.encode("utf-8", "surrogatepass")).hexdigest()[:16]


class Files:
    """The files of one agent at one AnnZarro. ``tag``: in their names, where they lie beside those of another key."""

    def __init__(self, instance: str, name: str, home: Optional[str] = None, tag: Optional[str] = None):
        if not re.match(wire.HEX32_PATTERN, instance):
            raise RecordError("Not an instance id.")
        self.instance, self.slug, self.home, self.tag, self.folder = instance, slug(name), home, tag, agents_dir(home)

    def path(self, end: str) -> Path:
        tag = f"{self.tag}." if self.tag and end != "lock" else ""
        return self.folder / f"{self.instance}.{self.slug}.{tag}{end}"

    def of(self, server_key: str, url: str) -> "Files":
        """Those for AnnZarro's key ``server_key`` at ``url``, while :meth:`hold` is held: where a connection with this key is, else the one at
        this very address (which a new one replaces once it is allowed), else a request alone that is either's, else files nobody has."""
        mine = [f for f in known(self.home, broken=True) if (f.files.instance, f.files.slug) == (self.instance, self.slug)]
        mine.sort(key=lambda f: not holds(f.record or f.waiting, server_key, announced=False))       # any site can announce any key as its next
        alone = [f for f in mine if f.waiting and not f.record]
        for found in (*(f for f in mine if holds(f.record, server_key)), *(f for f in mine if f.record and f.record["url"] == url),
                      *(f for f in alone if holds(f.waiting, server_key)), *(f for f in alone if f.waiting["url"] == url),
                      *(f for f in mine if not f.record and not f.waiting)):         # one that cannot be read: reading it says so
            return found.files
        taken, letters = {f.files.tag for f in mine}, server_key.replace("-", "")[len(wire.SERVER_KEY_PREFIX):]
        return Files(self.instance, self.slug, self.home, next(tag for tag in (None, *(letters[:n] for n in TAGS)) if tag not in taken))

    def others_at(self, url: str) -> list:
        """The files of this agent's other connections at this address."""
        return [f.files for f in known(self.home) if (f.files.instance, f.files.slug) == (self.instance, self.slug) and f.files.tag != self.tag
                and f.record and f.record["url"] == url]

    @property
    def certificate(self):
        """The certificate's file and its key's, for the entrance; None without a certificate."""
        return (str(self.path("crt")), str(self.path("key"))) if self.path("crt").exists() else None

    # ---- reading ---------------------------------------------------------------------------------------------------------------------

    def _read(self, end: str) -> Optional[bytes]:
        path = self.path(end)
        try:
            local._private(self.folder, True)
            local._private(path, False)
            return path.read_bytes()
        except FileNotFoundError:
            return None
        except PermissionError:
            raise RecordError(f"{path} or its folder is not private to you; it holds a secret, so it is not used. Make the folder "
                              f"yours with mode 0700 and the file 0600, or move them away.") from None
        except OSError as error:
            raise RecordError(f"{path} cannot be read ({type(error).__name__}).") from None

    def _pair(self, kind: str):
        """``(record, private key)`` of ``kind`` ("" or "waiting."), or None where there is none or only a part of one."""
        data, pem = self._read(kind + "json"), self._read(kind + "key")
        if data is None or pem is None:
            return None
        try:
            record = json.loads(data.decode("utf-8"))
            if not (isinstance(record, dict) and all(isinstance(record.get(field), str) for field in _TEXTS) and record["instance"] == self.instance):
                raise ValueError
            return record, keys.from_pem(pem)
        except (ValueError, RecursionError):
            raise RecordError(f"{self.path(kind + 'json')} or its key is not valid. Move both away and connect again.") from None

    def connection(self):
        return self._pair("")

    def waiting(self):
        return self._pair("waiting.")

    def stamp(self, end: str = "json"):
        """Changes whenever the record does; None where there is none."""
        try:
            found = self.path(end).stat()
        except OSError:
            return None
        return found.st_mtime_ns, found.st_ino

    # ---- writing: only while :meth:`hold` is held --------------------------------------------------------------------------------------

    def _write(self, end: str, data: bytes) -> None:
        try:
            fd, temporary = tempfile.mkstemp(dir=str(self.folder), prefix=".tmp-")         # 0600
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                os.replace(temporary, self.path(end))
            except BaseException:
                _remove(Path(temporary))
                raise
        except OSError as error:
            raise RecordError(f"{self.path(end)} cannot be written ({type(error).__name__}).") from None

    def _write_json(self, end: str, record: dict) -> None:
        self._write(end, (json.dumps(record, indent=2) + "\n").encode("ascii"))

    def save_record(self, record: dict) -> None:
        self._write_json("json", record)

    def save_waiting(self, record: dict, key=None) -> None:
        if key is not None:
            _remove(self.path("waiting.json"))          # never an old request beside a new key
            self._write("waiting.key", keys.to_pem(key))
        self._write_json("waiting.json", record)

    def save_certificate(self, pem: str) -> None:
        self._write("crt", pem.encode("ascii"))

    def allowed(self, record: dict, key, certificate: Optional[str]) -> None:
        """The request became the connection, the only one of this agent at its address. Where this stops half-way the waiting files are still
        there, and the next ``connect`` is told ``allowed`` again and does it again."""
        if certificate:
            self.save_certificate(certificate)
        else:
            _remove(self.path("crt"))
        self._write("key", keys.to_pem(key))
        self.save_record(record)
        for other in self.others_at(record["url"]):
            for end in ("json", "key", "crt"):
                _remove(other.path(end))
        self.drop_waiting()

    def drop_waiting(self, ended: Optional[dict] = None) -> None:
        """``ended``: the request, where it became no connection. Its invitations stay known: none of them is a new prompt later."""
        if ended:
            self._write_json("seen.json", {field: ended.get(field) for field in (*_TEXTS, "invites", "best_version")})
        for end in ("waiting.json", "waiting.key"):
            _remove(self.path(end))

    @contextmanager
    def hold(self, timeout: float = LOCK_S):
        """One ``connect`` at a time for this agent: two that start together would make two keys."""
        try:
            private_files.makedirs(self.folder)
            private_files.tighten(self.folder)
            local._private(self.folder, True)
        except OSError:
            raise RecordError(f"The folder {self.folder} cannot be used: it must be yours and open to nobody else (mode 0700).") from None
        fd = None
        try:
            if fcntl is not None:
                fd = _locked(self.path("lock"), timeout)
            yield self
        finally:
            if fd is not None:
                os.close(fd)                # which ends the lock


def _locked(path: Path, timeout: float) -> int:
    end = time.monotonic() + timeout
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError as error:
        raise RecordError(f"{path} cannot be opened ({type(error).__name__}).") from None
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise InUse("Another run of this command for the same agent has not ended. Try again in a minute.") from None
                time.sleep(0.1)
    except OSError as error:
        os.close(fd)
        raise RecordError(f"{path} cannot be locked ({type(error).__name__}).") from None
    except BaseException:
        os.close(fd)
        raise


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


# ---- finding one -----------------------------------------------------------------------------------------------------------------------

class Found(NamedTuple):
    files: Files
    record: Optional[dict]          # the connection, else None
    waiting: Optional[dict]         # the request, else None

    @property
    def name(self) -> str:
        return str((self.record or self.waiting).get("name") or self.files.slug)


def known(home: Optional[str] = None, broken: bool = False) -> list:
    """Every agent of this folder that has a connection or a request, by the records alone: no key is read. ``broken``: with those whose
    records are none."""
    folder, found = agents_dir(home), {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        match = _NAMED.match(path.name.replace(".waiting.json", ".json"))
        if match:
            instance, name, tag = match.groups()
            found[match.groups()] = Files(instance, name, home, tag)         # the slug of a slug is itself
    out = []
    for files in found.values():
        read = []
        for end in ("json", "waiting.json"):
            data = files._read(end)
            try:
                record = json.loads(data) if data else None
                read.append(record if isinstance(record, dict) and all(isinstance(record.get(f), str) for f in _TEXTS) else None)
            except ValueError:
                read.append(None)
        if any(read) or broken:
            out.append(Found(files, *read))
    return out


def ended_request(home: Optional[str], name: str, server_key: str) -> Optional[dict]:
    """What is still known of this agent's last request at this AnnZarro that became no connection."""
    folder = agents_dir(home)
    for path in sorted(folder.glob("*.seen.json")) if folder.is_dir() else ():
        match = _NAMED.match(path.name.replace(".seen.json", ".json"))
        if match and match[2] == slug(name):
            try:
                record = json.loads(Files(match[1], name, home, match[3])._read("seen.json") or b"null")
            except ValueError:
                continue
            if isinstance(record, dict) and holds(record, server_key):
                return record
    return None


def holds(record: Optional[dict], server_key: str, announced: bool = True) -> bool:
    """Whether the record is of the AnnZarro with this key, its current or (``announced``) its announced next one."""
    for field in ("server_key", "next_server_key") if announced else ("server_key",):
        try:
            if record and record.get(field) and fingerprint.read(record[field]) == server_key:
                return True
        except ValueError:
            pass
    return False
