"""
Remote zarr stores: which URLs count as remote, who may open them, and how.

A dataset path is either a local filesystem path or a URL with one of the
schemes in ``REMOTE_SCHEMES``. Remote paths are only ever read through zarr
(h5ad is read with h5py from local disk), and every remote open goes through
``open_remote_group`` so the access policy is enforced in exactly one place.

Why there is a policy at all: a remote dataset path makes the SERVER issue
outbound requests to a URL the CLIENT chose. On a single-user desktop that is
the user fetching their own data. On a hosted instance it is server-side
request forgery: any visitor can point the server at cloud metadata endpoints
(``http://169.254.169.254/``), services on its private network, or buckets the
server's own credentials can read. So the default depends on where the server
runs (see ``RemotePolicy.from_config``).
"""

import asyncio
import os
import logging
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import urllib.parse
from dataclasses import dataclass, replace
from typing import Any, Dict, Mapping, Optional, Tuple

import zarr

from . import unconsolidated, zarr_open
from annzarro.utils.host_words import hw
from .user_error import own

logger = logging.getLogger(__name__)

_ZARR_V3 = int(zarr.__version__.split(".")[0]) >= 3

# scheme -> the fsspec implementation package that serves it
REMOTE_SCHEMES = {
    "s3": "s3fs",
    "gs": "gcsfs",
    "gcs": "gcsfs",
    "http": "aiohttp",
    "https": "aiohttp",
}

INSTALL_HINT = "pip install 'annzarro[remote]'"

# Hosts a server bound only to the loopback interface listens on. Anything
# else (0.0.0.0, a LAN address, a hostname) is reachable by other machines.
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}

_MODES = ("auto", "allow", "deny")
_CREDENTIALS = ("anonymous", "environment")

ENV_MODE = "ANNZARRO_REMOTE_STORES"
ENV_ALLOWLIST = "ANNZARRO_REMOTE_ALLOWLIST"
ENV_CREDENTIALS = "ANNZARRO_REMOTE_CREDENTIALS"
ENV_CONNECT_TIMEOUT = "ANNZARRO_REMOTE_CONNECT_TIMEOUT"
ENV_READ_TIMEOUT = "ANNZARRO_REMOTE_READ_TIMEOUT"
ENV_CHUNK_CACHE = "ANNZARRO_REMOTE_CHUNK_CACHE_MB"
ENV_REQUEST_TIMEOUT = "ANNZARRO_REMOTE_REQUEST_TIMEOUT"

DEFAULT_CONNECT_TIMEOUT_S = 10.0
DEFAULT_READ_TIMEOUT_S = 30.0
DEFAULT_CHUNK_CACHE_MB = 256
# The overall time one request may spend on remote reads. A hosted server
# matches the 120 s proxy_read_timeout the deployment guide recommends: past it
# the client is gone anyway. A single-user server allows more, so a slow link
# does not start failing, but still ends: nobody else's threads wait on it,
# only the user's own, and a dead host must not hang the desktop forever.
DEFAULT_REQUEST_TIMEOUT_S = 120.0
DEFAULT_SINGLE_USER_REQUEST_TIMEOUT_S = 600.0


class RemoteAccessDenied(PermissionError):
    """The server's remote-store policy forbids opening this URL."""

    own_words = True


class RemoteDependencyError(ImportError):
    """The optional packages needed to read this URL scheme are not installed."""

    own_words = True


class RemoteTimeout(TimeoutError):
    """A remote store did not connect or answer within the configured timeout."""


class RemoteDeadlineExceeded(RemoteTimeout):
    """One request spent its whole ``remote_request_timeout_s`` on a remote store."""

    def __init__(self, seconds: float, host: str = ""):
        self.seconds, self.host = seconds, host
        super().__init__(deadline_message(seconds, host))


def deadline_message(seconds: float, host: str = "") -> str:
    where = f"Remote store {host}" if host else "The remote store"
    return (f"{where} did not deliver the data within the {seconds:g}s limit for one request "
            f"(server.remote_request_timeout_s); the connection was closed. "
            f"The host is slow or not answering; try again later")


def find_deadline_exceeded(exc: BaseException) -> Optional[RemoteDeadlineExceeded]:
    """The ``RemoteDeadlineExceeded`` in ``exc``'s cause/context chain, if any.

    zarr and the reader wrap errors (``RuntimeError``, ``ValueError``) around
    the one the filesystem raised; the route still has to name this cause.
    """
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, RemoteDeadlineExceeded):
            return exc
        exc = exc.__cause__ or exc.__context__
    return None


# Timeouts arrive as different types per backend: aiohttp's ServerTimeoutError
# and asyncio's TimeoutError (both TimeoutError on Python >= 3.11), botocore's
# Connect/ReadTimeoutError (not TimeoutError at all), urllib3's, or wrapped by
# zarr or this reader in a RuntimeError. So match on the whole cause chain.
_TIMEOUT_NAMES = {"TimeoutError", "ServerTimeoutError", "ConnectTimeoutError",
                  "ReadTimeoutError", "ConnectTimeout", "ReadTimeout",
                  "SocketTimeoutError", "ConnectionTimeoutError"}


def raise_if_timeout(exc: BaseException) -> None:
    """Re-raise a timeout as ``RemoteTimeout``; do nothing for anything else.

    The reader has dozens of ``except Exception`` fallbacks that turn a read
    failure into an empty result (HTTP 200, no data). Harmless-ish for a
    corrupt local file; for a remote store that merely went quiet it means a
    stall is shown as "this column is empty". Each fallback calls this first,
    so a timeout always reaches the route and becomes a 504.
    """
    if is_timeout(exc):
        if isinstance(exc, RemoteTimeout):
            raise exc
        exceeded = find_deadline_exceeded(exc)
        if exceeded is not None:
            raise exceeded
        raise RemoteTimeout(f"Remote store did not respond in time: "
                            f"{type(exc).__name__}: {exc}") from exc


def is_timeout(exc: BaseException) -> bool:
    """True if ``exc`` or anything in its cause/context chain is a timeout."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, TimeoutError) or type(exc).__name__ in _TIMEOUT_NAMES:
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def remote_scheme(path: Any) -> Optional[str]:
    """Return the lower-cased URL scheme if ``path`` names a remote store."""
    if not isinstance(path, str) or "://" not in path:
        return None
    scheme = path.split("://", 1)[0].lower()
    return scheme if scheme in REMOTE_SCHEMES else None


def is_remote_path(path: Any) -> bool:
    return remote_scheme(path) is not None


def validate_remote_url(url: str) -> urllib.parse.SplitResult:
    """Reject remote URLs whose shape this server will not open.

    - Credentials in the URL (``https://user:pass@host``) and query strings
      (pre-signed URLs) are refused: dataset paths are logged, cached as keys
      and echoed in responses, so a secret placed in one leaks everywhere.
      Credentials come from the environment instead (``remote_credentials``).
      A zarr store is also a directory of keys; a query string cannot be
      carried onto each key, so pre-signed URLs would not work anyway.
    - ``.`` and ``..`` segments are refused so a URL cannot climb out of an
      allow-listed prefix after an HTTP server normalises it.
    """
    if any(c in url for c in "\t\r\n"):        # urlsplit leaves them out: it would be another address
        raise own(ValueError(f"Remote dataset URL must not contain a tab or a line break: {url!r}"))
    parts = urllib.parse.urlsplit(url)
    if not parts.netloc:
        raise own(ValueError(f"Remote dataset URL has no host or bucket: {url!r}"))
    if parts.username is not None or parts.password is not None:
        raise own(ValueError(
            "Remote dataset URLs must not embed credentials; configure "
            "remote_credentials: environment and use the standard credential "
            "environment variables or profile instead"))
    if parts.query or parts.fragment:
        raise own(ValueError(
            "Remote dataset URLs must not carry a query string or fragment "
            "(pre-signed URLs are not supported for zarr stores)"))
    segments = parts.path.split("/")
    if "." in segments or ".." in segments:
        raise own(ValueError(f"Remote dataset URL must not contain '.' or '..' segments: {url!r}"))
    return parts


def _seconds(value: Any, key: str) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number of seconds, got {value!r}")
    if not seconds > 0:
        raise ValueError(f"{key} must be positive, got {value!r}")
    return seconds


def _request_timeout(value: Any, config: Mapping[str, Any]) -> Optional[float]:
    """``remote_request_timeout_s``: unset picks the default for this kind of
    server, 0 is off (None), anything else is the number of seconds."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return (DEFAULT_REQUEST_TIMEOUT_S if hosted_reasons(config)
                else DEFAULT_SINGLE_USER_REQUEST_TIMEOUT_S)
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"remote_request_timeout_s must be a number of seconds, got {value!r}")
    if seconds < 0:
        raise ValueError(f"remote_request_timeout_s must be >= 0 (0 turns it off), got {value!r}")
    return seconds or None


def _split_list(value: Any) -> Tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        value = value.split(",")
    # an address begins with its scheme and never holds a line break (the end of a file, say); a blank at its end belongs to it
    return tuple(str(v).lstrip().rstrip("\t\r\n") for v in value if str(v).strip())


_MODE_ALIASES = {"true": "allow", "yes": "allow", "on": "allow",
                 "false": "deny", "no": "deny", "off": "deny"}


def _normalise_mode(value: Any) -> str:
    if isinstance(value, bool):
        return "allow" if value else "deny"
    mode = str(value).strip().lower()
    mode = _MODE_ALIASES.get(mode, mode)
    if mode not in _MODES:
        raise ValueError(f"remote_stores must be one of {_MODES}, got {value!r}")
    return mode


@dataclass(frozen=True)
class _Prefix:
    scheme: str
    netloc: str
    path: str  # '' or '/a/b/' -- always ends with '/' when non-empty

    @classmethod
    def parse(cls, entry: str) -> "_Prefix":
        if not is_remote_path(entry):
            raise ValueError(
                f"remote_allowlist entry {entry!r} must be a URL with one of the "
                f"schemes {sorted(REMOTE_SCHEMES)}")
        parts = validate_remote_url(entry)
        path = parts.path.rstrip("/")
        return cls(parts.scheme.lower(), parts.netloc.lower(), path + "/" if path else "")

    def matches(self, parts: urllib.parse.SplitResult) -> bool:
        # Compare host exactly and the path on a '/' boundary, so neither
        # https://data.example.org.evil.com nor s3://bucket-other slips past
        # https://data.example.org or s3://bucket.
        if parts.scheme.lower() != self.scheme or parts.netloc.lower() != self.netloc:
            return False
        return (parts.path.rstrip("/") + "/").startswith(self.path or "/")

    def __str__(self) -> str:
        return f"{self.scheme}://{self.netloc}{self.path}"


def hosted_reasons(config: Mapping[str, Any]) -> Tuple[str, ...]:
    """Why this server is NOT a local single-user instance; empty if it is.

    The one place ``remote_stores: auto`` decides "desktop or hosted". Keep it
    the only one: an explicit hosted-mode setting, when the server grows one,
    should be read here and nowhere else.
    """
    # An explicit server.hosted (set by the WSGI entry point, or by the
    # operator) is the same switch that turns on path confinement and the
    # exposure warning, so the two can never disagree about the deployment.
    hosted = config.get("hosted")
    if hosted is not None:
        return ("server.hosted is true",) if hosted else ()
    reasons = []
    if config.get("auth_enabled", False):
        reasons.append("auth is enabled")
    host = str(config.get("host", "127.0.0.1")).strip().lower()
    if host not in _LOOPBACK_HOSTS and not host.startswith("127."):
        reasons.append(f"host {host} is not loopback")
    if int(config.get("proxy_count", 0) or 0) > 0:
        reasons.append("server is behind a proxy")
    return tuple(reasons)


@dataclass(frozen=True)
class RemotePolicy:
    """Effective remote-store policy: whether, which, and with what credentials.

    ``enabled`` False refuses every remote URL. With a non-empty ``allowlist``
    only URLs under one of its prefixes are opened, and HTTP redirects are
    refused so an allow-listed host cannot bounce the server elsewhere.
    ``credentials`` is ``anonymous`` (unsigned requests) or ``environment``
    (the backend's standard credential chain: AWS_* variables, AWS_PROFILE /
    ~/.aws, instance roles; Google application default credentials).
    """
    enabled: bool = True
    allowlist: Tuple[_Prefix, ...] = ()
    credentials: str = "anonymous"
    reason: str = "library default"
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT_S
    read_timeout: float = DEFAULT_READ_TIMEOUT_S
    chunk_cache_mb: int = DEFAULT_CHUNK_CACHE_MB
    request_timeout: Optional[float] = None  # seconds per request; None = no limit

    @property
    def restricted(self) -> bool:
        return bool(self.allowlist)

    @classmethod
    def from_config(cls, config: Optional[Mapping[str, Any]] = None,
                    environ: Optional[Mapping[str, str]] = None) -> "RemotePolicy":
        """Resolve the policy from the flat server config plus env overrides.

        Keys (``server:`` section of the YAML config, flat in Flask config):

        ``remote_stores``  ``auto`` (default) | ``allow`` | ``deny``
            ``auto`` allows remote stores only when the server is a local,
            single-user instance: bound to a loopback host, auth disabled and
            not behind a reverse proxy (``proxy_count`` 0). Otherwise remote
            stores are disabled unless ``remote_allowlist`` is set, in which
            case only those prefixes are allowed.
        ``remote_allowlist``  list (or comma-separated string) of URL prefixes
        ``remote_credentials``  ``anonymous`` (default) | ``environment``
        ``remote_connect_timeout_s`` / ``remote_read_timeout_s``  seconds
            (default 10 / 30) to establish a connection / between bytes read
        ``remote_chunk_cache_mb``  in-memory LRU of raw store bytes, per open
            remote store (default 256; 0 disables)

        ``remote_request_timeout_s``  seconds one request may spend on remote
            reads in total, however many chunks (the two timeouts above bound
            a single wait, so a host trickling a byte every 29 s never trips
            them). Unset: 120 on a hosted server, 600 on a single-user one;
            0 turns it off

        ``ANNZARRO_REMOTE_STORES``, ``_ALLOWLIST``, ``_CREDENTIALS``,
        ``_CONNECT_TIMEOUT``, ``_READ_TIMEOUT``, ``_REQUEST_TIMEOUT`` and
        ``_CHUNK_CACHE_MB`` override the config keys.
        """
        config = config or {}
        environ = os.environ if environ is None else environ

        mode = _normalise_mode(environ.get(ENV_MODE, config.get("remote_stores", "auto")))
        raw_allowlist = _split_list(environ.get(ENV_ALLOWLIST, config.get("remote_allowlist")))
        allowlist = tuple(_Prefix.parse(e) for e in raw_allowlist)
        credentials = str(environ.get(ENV_CREDENTIALS,
                                      config.get("remote_credentials", "anonymous"))).strip().lower()
        if credentials not in _CREDENTIALS:
            raise ValueError(f"remote_credentials must be one of {_CREDENTIALS}, got {credentials!r}")
        connect_timeout = _seconds(environ.get(ENV_CONNECT_TIMEOUT, config.get(
            "remote_connect_timeout_s", DEFAULT_CONNECT_TIMEOUT_S)), "remote_connect_timeout_s")
        try:
            chunk_cache_mb = int(environ.get(ENV_CHUNK_CACHE, config.get(
                "remote_chunk_cache_mb", DEFAULT_CHUNK_CACHE_MB)))
        except (TypeError, ValueError):
            raise ValueError("remote_chunk_cache_mb must be a whole number of MB")
        if chunk_cache_mb < 0:
            raise ValueError("remote_chunk_cache_mb must be >= 0 (0 disables it)")
        read_timeout = _seconds(environ.get(ENV_READ_TIMEOUT, config.get(
            "remote_read_timeout_s", DEFAULT_READ_TIMEOUT_S)), "remote_read_timeout_s")

        request_timeout = _request_timeout(
            environ.get(ENV_REQUEST_TIMEOUT, config.get("remote_request_timeout_s")), config)

        if mode == "deny":
            enabled, reason = False, "remote_stores: deny"
        elif mode == "allow":
            enabled, reason = True, "remote_stores: allow"
        else:
            hosted = hosted_reasons(config)
            if not hosted:
                enabled, reason = True, "remote_stores: auto (local single-user server)"
            elif allowlist:
                enabled, reason = True, f"remote_stores: auto ({', '.join(hosted)}; allowlist only)"
            else:
                enabled, reason = False, (f"remote_stores: auto ({', '.join(hosted)}; "
                                          f"set remote_allowlist or remote_stores: allow)")
        return cls(enabled=enabled, allowlist=allowlist, credentials=credentials,
                   reason=reason, connect_timeout=connect_timeout, read_timeout=read_timeout,
                   chunk_cache_mb=chunk_cache_mb, request_timeout=request_timeout)

    def describe(self) -> str:
        if not self.enabled:
            return f"remote stores disabled [{self.reason}]"
        scope = ", ".join(str(p) for p in self.allowlist) if self.allowlist else "any URL"
        return (f"remote stores allowed for {scope}; credentials={self.credentials}; "
                f"timeouts connect={self.connect_timeout:g}s read={self.read_timeout:g}s "
                f"request={'off' if self.request_timeout is None else f'{self.request_timeout:g}s'}; "
                f"chunk cache {self.chunk_cache_mb} MB/store "
                f"[{self.reason}]")

    def check(self, url: str) -> urllib.parse.SplitResult:
        """Raise ``RemoteAccessDenied`` unless this policy permits ``url``."""
        parts = validate_remote_url(url)
        if not self.enabled:
            raise RemoteAccessDenied(
                hw("remoteDisabled", reason=self.reason, where=ADMIN_WHERE))
        if self.allowlist and not any(p.matches(parts) for p in self.allowlist):
            raise RemoteAccessDenied(
                f"Remote dataset URL is not under an allowed prefix "
                f"(remote_allowlist: {', '.join(str(p) for p in self.allowlist)})")
        return parts

    def storage_options(self, url: str) -> Dict[str, Any]:
        """fsspec ``storage_options`` for opening ``url`` under this policy.

        Every backend gets a connect and a read timeout. Without them a store
        that accepts the connection and then goes quiet holds a server thread
        for aiohttp's 5-minute default -- or indefinitely for gcsfs, which
        passes ``timeout=None`` on every request.
        """
        scheme = remote_scheme(url)
        anonymous = self.credentials == "anonymous"
        if scheme == "s3":
            options = {"config_kwargs": {"connect_timeout": self.connect_timeout,
                                         "read_timeout": self.read_timeout}}
            if anonymous:
                options["anon"] = True
            return options
        if scheme in ("gs", "gcs"):
            # gcsfs hands requests_timeout to every aiohttp request, which
            # overrides any session-level timeout.
            options = {"requests_timeout": self._aiohttp_timeout()}
            if anonymous:
                options["token"] = "anon"
            return options
        if scheme in ("http", "https"):
            client_kwargs = {"timeout": self._aiohttp_timeout()}
            if self.restricted:
                client_kwargs["raise_for_status"] = _http_status_restricted
                return {"allow_redirects": False, "client_kwargs": client_kwargs}
            client_kwargs["raise_for_status"] = _http_status
            return {"client_kwargs": client_kwargs}
        return {}

    def _aiohttp_timeout(self):
        import aiohttp
        # sock_read bounds the gap between bytes, not the whole transfer, so a
        # large chunk on a slow but live link still completes.
        return aiohttp.ClientTimeout(total=None, sock_connect=self.connect_timeout,
                                     sock_read=self.read_timeout)


# --- the per-request deadline ---------------------------------------------
#
# The two timeouts above bound one wait. A host that sends a byte every 29 s
# never trips a 30 s read timeout, so a chunk of a megabyte holds the request
# thread (and zarr's task) for about a year. The deadline bounds the REQUEST:
# it is set when the request starts and every filesystem coroutine that
# request awaits is cut off when it runs out.
#
# It lives in a ContextVar because zarr 3 and fsspec both hand their
# coroutines to an event loop thread with run_coroutine_threadsafe, which
# copies the calling thread's context into the task. So the coroutine sees the
# deadline of the request thread that is waiting for it, and concurrent
# requests keep separate deadlines even on one shared filesystem instance.

_deadline: ContextVar[Optional[Tuple[float, float]]] = ContextVar(
    "annzarro_remote_deadline", default=None)  # (monotonic end, seconds) or None


def request_deadline(seconds: Optional[float]):
    """Start (or, with None, clear) this thread's deadline; returns the token
    for ``_deadline.reset``. The server calls it at the start of every request
    and clears it at the end, so a reused thread never carries an old one."""
    return _deadline.set(None if not seconds else (time.monotonic() + seconds, seconds))


@contextmanager
def deadline(seconds: Optional[float]):
    """A deadline for work outside a request (background jobs, scripts)."""
    token = request_deadline(seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def at_most(seconds: float):
    """A deadline within the one there is: the earlier of the two holds."""
    now = _deadline.get()
    return deadline(seconds if now is None else max(0.001, min(seconds, now[0] - time.monotonic())))


#: the filesystem coroutines zarr 2/3 and the fingerprint reach the network through
_BOUNDED = ("_cat_file", "_cat_ranges", "_cat", "_info", "_ls", "_exists", "_isfile",
            "_isdir", "_find", "_size", "_get_file")
_bound_lock = threading.Lock()


def _host_of(args: tuple) -> str:
    """The host or bucket a filesystem call is about, for the message."""
    target = args[0] if args else None
    if isinstance(target, (list, tuple)):
        target = target[0] if target else None
    if not isinstance(target, str) or not target:
        return ""
    if "://" in target:
        return urllib.parse.urlsplit(target).netloc
    return target.split("/", 1)[0]


_looks_only = ContextVar("annzarro_looks_only", default=False)     # file_marks asks: what comes is no part of any reply
_reads = [0, float("-inf")]     # what this process reads from any store on the network: how much is out, when the last one ended


@contextmanager
def counted():
    """A read of a store on the network; also of what another process has read of one and left on the disk."""
    with _bound_lock:
        _reads[0] += 1
    try:
        yield
    finally:            # one that failed or was cut off counts as well
        with _bound_lock:
            _reads[:] = _reads[0] - 1, time.monotonic()


def read_since(when: float) -> bool:
    """Whether anything was read from a store on the network since ``when``, by whomever in this process, or is being read."""
    with _bound_lock:
        return _reads[0] > 0 or _reads[1] >= when


def bound_by_deadline(fs):
    """Cut ``fs``'s network coroutines off at the current deadline (idempotent).

    fsspec caches filesystem instances by their arguments, so one instance
    serves every request; the deadline is therefore read per call, from the
    calling task's context, never kept on the instance. ``asyncio.wait_for``
    cancels the read at the deadline: aiohttp closes the socket and the
    request thread gets ``RemoteDeadlineExceeded``.
    """
    with _bound_lock:
        if getattr(fs, "_annzarro_deadline", False):
            return fs
        for name in _BOUNDED:
            original = getattr(fs, name, None)
            if original is None:
                continue
            bounded = _bounded(original, name)
            setattr(fs, name, bounded)
            # fsspec bound the sync twin (cat_file, ...) to the coroutine at init
            sync_twin = getattr(fs, name[1:], None)
            if sync_twin is not None and getattr(fs, "loop", None) is not None:
                from fsspec.asyn import sync_wrapper
                setattr(fs, name[1:], _own_timeout(sync_wrapper(bounded, obj=fs)))
        fs._annzarro_deadline = True
    return fs


def _own_timeout(call):
    """``call`` (a sync twin) raising our ``RemoteDeadlineExceeded`` itself, not fsspec's ``FSTimeoutError`` around it.

    fsspec's ``sync`` turns every ``asyncio.TimeoutError`` into ``FSTimeoutError from`` it, and from Python 3.11 that is the builtin
    ``TimeoutError``, which our deadline error is. The cause chain still names it (``find_deadline_exceeded``), but a caller that
    catches ``RemoteDeadlineExceeded`` would miss it.
    """
    def own(*args, **kwargs):
        try:
            return call(*args, **kwargs)
        except Exception as exc:
            if type(exc).__name__ == "FSTimeoutError" and isinstance(exc.__cause__, RemoteDeadlineExceeded):
                raise exc.__cause__ from None
            raise
    return own


def _bounded(original, name):
    async def bounded(*args, **kwargs):
        if _looks_only.get():
            return await within(*args, **kwargs)
        with counted():
            return await within(*args, **kwargs)

    async def within(*args, **kwargs):
        current = _deadline.get()
        if current is None:
            return await original(*args, **kwargs)
        end, seconds = current
        left = end - time.monotonic()
        if left <= 0:
            raise RemoteDeadlineExceeded(seconds, _host_of(args))
        try:
            return await asyncio.wait_for(original(*args, **kwargs), left)
        except asyncio.TimeoutError as exc:
            # a socket timeout inside the call is raised the same way; only
            # a timeout at the deadline is ours
            if isinstance(exc, RemoteTimeout) or time.monotonic() < end - 0.05:
                raise
            raise RemoteDeadlineExceeded(seconds, _host_of(args)) from exc

    bounded.__name__ = name
    return bounded


async def _http_status(response) -> None:
    """aiohttp response hook: a 403 on a key is a MISSING key.

    Zarr probes for keys that legitimately do not exist (``.zattrs``,
    ``zarr.json``, empty chunks). S3 -- and every CloudFront/HTTP front end on
    a bucket -- answers those with 403, not 404, unless the caller may list
    the bucket. fsspec raises a generic ClientResponseError for that, which
    zarr treats as a hard failure, so a public AnnData store on S3 could not
    be opened at all. FileNotFoundError is what fsspec raises for 404 and what
    zarr reads as "key absent".
    """
    if response.status == 403:
        raise FileNotFoundError(f"HTTP 403 for {response.url} (treated as a missing key)")


async def _http_status_restricted(response) -> None:
    """As ``_http_status``, and a 3xx under an allowlist is an error, not data.

    With ``allow_redirects=False`` aiohttp hands the 3xx response back and
    fsspec only raises for status >= 400, so without this hook the redirect
    body would be parsed as zarr metadata.
    """
    if 300 <= response.status < 400:
        raise RemoteAccessDenied(
            f"Remote store answered with a redirect (HTTP {response.status}); "
            f"redirects are not followed when remote_allowlist is set")
    await _http_status(response)


# The policy for code that never configures one (the reader used as a library,
# scripts, tests) is permissive: there is no other user to protect. The server
# replaces it at startup via ``configure_remote_policy``.
_policy = RemotePolicy()


def configure_remote_policy(config: Optional[Mapping[str, Any]] = None,
                            environ: Optional[Mapping[str, str]] = None) -> RemotePolicy:
    global _policy
    _policy = RemotePolicy.from_config(config, environ)
    logger.info("Remote store policy: %s", _policy.describe())
    if _policy.enabled and not _policy.restricted and (config or {}).get("auth_enabled"):
        logger.warning("Remote stores are allowed for ANY URL on a server with auth enabled; "
                       "every user can make this server fetch arbitrary URLs. "
                       "Consider setting remote_allowlist.")
    return _policy


def get_remote_policy() -> RemotePolicy:
    return effective_remote_policy(_policy)


def check_remote_access(url: str) -> None:
    get_remote_policy().check(url)


def require_backend(url: str) -> None:
    """Raise ``RemoteDependencyError`` if ``url``'s fsspec backend is missing."""
    scheme = remote_scheme(url)
    needed = ["fsspec", REMOTE_SCHEMES[scheme]]
    missing = []
    for module in needed:
        try:
            __import__(module)
        except ImportError:
            missing.append(module)
    if missing:
        raise RemoteDependencyError(
            f"Reading {scheme}:// datasets needs the optional package(s) "
            f"{', '.join(missing)}; install them with: {INSTALL_HINT}")


def _is_missing_group(exc: BaseException) -> bool:
    # zarr 3: GroupNotFoundError subclasses FileNotFoundError.
    # zarr 2: GroupNotFoundError is a ValueError; a missing .zmetadata is a KeyError.
    return isinstance(exc, (FileNotFoundError, KeyError)) or type(exc).__name__ == "GroupNotFoundError"


def _zarr2_store():
    """zarr 2's ``FSStore``. Before 2.18 it leaves out every piece whose request failed, and zarr reads those as zeros: there this one does as
    2.18 does, which leaves out what is not there and raises every other error."""
    if tuple(int(part) for part in zarr.__version__.split(".")[:2]) >= (2, 18):
        return zarr.storage.FSStore

    class TellingFSStore(zarr.storage.FSStore):
        def getitems(self, keys, **kwargs):
            asked, found = {self._normalize_key(key): key for key in keys}, {}
            for name, value in self.map.getitems(list(asked), on_error="return").items():
                if isinstance(value, BaseException) and not isinstance(value, self.exceptions):
                    raise value
                if not isinstance(value, BaseException):
                    found[asked[name]] = value
            return found
    return TellingFSStore


def open_remote_group(url: str, policy: Optional[RemotePolicy] = None):
    """Open the zarr group at ``url`` read-only, enforcing the remote policy.

    Raises:
        ValueError: malformed URL, or the URL holds an array rather than a group
        ZarrFormatError: a group is there, and zarr 3 cannot read its metadata
        RemoteAccessDenied: the policy refuses the URL, or the store refused
            the (anonymous) request
        RemoteDependencyError: the scheme's optional backend is not installed
        FileNotFoundError: no zarr group at the URL
        RemoteTimeout: no connection or no answer within the policy's timeouts
        RuntimeError: any other failure (network, DNS, TLS, ...)
    """
    policy = policy or get_remote_policy()
    policy.check(url)
    require_backend(url)
    # fsspec keys are paths; a trailing '/' would produce '//.zgroup'.
    target = url.rstrip("/")
    options = policy.storage_options(target)

    missing = (f"No readable zarr group at {url}: it does not exist"
               + (" or it needs credentials (remote_credentials: environment)"
                  if policy.credentials == "anonymous"
                  and remote_scheme(url) not in ("http", "https") else ""))
    # Exceptions the store reads as "key absent". Deliberately NOT OSError as a
    # whole: a timeout is an OSError, and zarr fills an "absent" chunk with
    # the fill value -- a stalled read would come back as zeros, not an error.
    missing_key = (FileNotFoundError, IsADirectoryError, NotADirectoryError)
    if remote_scheme(url) == "s3":
        # s3fs raises PermissionError for a 403, which is how S3 says
        # "no such key" to a caller without ListBucket (see _http_status).
        missing_key += (PermissionError,)
    try:
        if _ZARR_V3:
            # zarr 3 reads consolidated metadata on its own when present.
            store = _fsspec_store(target, options, missing_key, policy)
            try:
                group = zarr.open_group(store, mode="r")
            except Exception as exc:
                if _is_missing_group(exc) and _has_metadata(store):
                    from .zarr_reader import ZarrFormatError
                    raise own(ZarrFormatError(f"The dataset at {url} is there, but AnnZarro cannot read its metadata: "
                                              "it is damaged or not complete.")) from exc
                raise
            consolidated = getattr(group.metadata, "consolidated_metadata", None) is not None
        else:
            # zarr 2's FSStore defaults to treating every IOError as absent.
            FSStore = _zarr2_store()
            store = FSStore(target, mode="r", exceptions=(KeyError,) + missing_key, **options)
            bound_by_deadline(store.fs)
            # zarr 2 must be asked for consolidated metadata. One .zmetadata
            # request replaces a request per member: ms versus seconds remotely.
            try:
                group = zarr.open_consolidated(store, mode="r")
                consolidated = True
            except KeyError:
                group = zarr.open_group(store, mode="r")
                consolidated = False
        if not consolidated and remote_scheme(url) in ("http", "https"):
            # HTTP has no listing primitive. Without .zmetadata, member names
            # (obs columns, obsm/layers keys) are only discoverable if the
            # server renders HTML directory indexes; most object stores and
            # CDNs do not, and the dataset then looks empty though every
            # named read still works.
            logger.warning("Remote store %s has no consolidated metadata (.zmetadata); over "
                           "HTTP its members may not be listable. Consolidate it with "
                           "zarr.consolidate_metadata() or serve it via s3:// / gs://.", url)
        return group
    except Exception as exc:
        error = _classify_open_error(exc, url, policy, missing)
        if error is exc:
            raise
        raise error from exc


#: So long an address has to say what its files are known by: a request waits for it before its read, which has a longer time
MARKS_WAIT_S = 3.0


def file_marks(url: str, keys) -> list:
    """What each of the files ``keys`` of the store at ``url`` is known by, asked all at once and without its content: the tag the
    store gives it, else its time and size. None for one that is not there, or cannot be asked for: over http the two are one answer."""
    import fsspec
    from fsspec.asyn import sync
    policy = get_remote_policy()
    policy.check(url)
    require_backend(url)
    target = url.rstrip("/")
    fs, base = fsspec.core.url_to_fs(target, **policy.storage_options(target))
    bound_by_deadline(fs)
    fs.invalidate_cache()               # a listing kept from before says nothing of now

    async def one(key):
        try:
            said = await fs._info(f"{base}/{key}")
        except (FileNotFoundError, PermissionError):
            return None
        first = lambda *names: next((str(said[name]) for name in names if said.get(name)), "")      # noqa: E731
        return first("ETag", "etag", "md5Hash", "Content-MD5") or f"{first('Last-Modified', 'LastModified', 'updated')} {first('size')}"

    async def every():
        _looks_only.set(True)
        return await asyncio.gather(*(one(key) for key in keys))
    with at_most(MARKS_WAIT_S):
        return sync(fs.loop, every)


def _has_metadata(store) -> bool:
    """Whether the root of a store that zarr 3 found no group in has a group's metadata file: zarr says "not found" for a damaged one too."""
    from zarr.core.buffer import default_buffer_prototype
    from zarr.core.sync import sync
    try:
        return any(sync(store.get(name, default_buffer_prototype())) is not None for name in ("zarr.json", ".zgroup"))
    except Exception:
        return False


def _fsspec_store(target: str, options: Dict[str, Any], missing_key: tuple,
                  policy: RemotePolicy):
    """The zarr 3 store for a remote open: plain, or with a chunk cache.

    The reader caches decoded RESULTS keyed by the exact request, so asking
    for gene 5 after gene 0 re-downloads every chunk both share -- for a CSR
    X that is the whole indices/data arrays, every time. ``_LRUFsspecStore``
    keeps recently read raw bytes in memory instead, bounded per open store
    by ``remote_chunk_cache_mb``; the reader keeps at most
    ``cache_dataset_limit`` remote roots open, which bounds the total.

    It is a small subclass of FsspecStore rather than zarr's own
    ``zarr.experimental.cache_store.CacheStore`` because that only exists in
    newer zarr 3 releases (absent in 3.1.3, for one), and this must behave
    the same on every zarr 3 the package accepts. zarr 2 is not cached: its
    LRUStoreCache around FSStore turned a timed-out chunk read back into a
    missing chunk (zeros, HTTP 200).
    """
    from zarr.storage import FsspecStore
    cls = FsspecStore
    if policy.chunk_cache_mb > 0:
        global _LRUFsspecStore
        if _LRUFsspecStore is None:
            _LRUFsspecStore = _define_lru_store(FsspecStore)
        cls = _LRUFsspecStore
    cached = cls is not FsspecStore
    # zarr 3.0 to 3.3 mis-reads some consolidated listings: the store hands zarr a repaired .zmetadata (zarr_open.py)
    if zarr_open.listing_bug_possible():
        cls = zarr_open.repairing(cls)
    cls = unconsolidated.own_members(cls, empty_alone=True)
    store = cls.from_url(target, storage_options=options, read_only=True,
                         allowed_exceptions=missing_key)
    bound_by_deadline(store.fs)
    if cached:
        store._lru_max = policy.chunk_cache_mb * 1024 * 1024
    return store


_LRUFsspecStore = None


def _define_lru_store(base):
    class LRUFsspecStore(base):
        """FsspecStore with an in-memory LRU of raw reads.

        A read is kept under its key and byte range: a whole chunk file, or, in
        a sharded store, the shard's index and each inner chunk, which zarr
        fetches as range requests. Only successful reads are kept: a missing
        key or any error (a timeout above all) is never cached, so a failed
        read is retried next time rather than remembered. Every operation
        runs on zarr's single event loop with no await between lookup and
        update, so the OrderedDict needs no lock.
        """

        def _lru(self):
            # Instances zarr derives from this one (with_read_only, ...) start
            # with an empty cache rather than sharing state.
            if "_lru_data" not in self.__dict__:
                self._lru_data = OrderedDict()
                self._lru_bytes = 0
                self.__dict__.setdefault("_lru_max", 0)
            return self._lru_data

        async def get(self, key, prototype, byte_range=None):
            cache = self._lru()
            # zarr 3.0's ByteRequest classes are not hashable; their repr names the range
            slot = (key, None if byte_range is None else repr(byte_range))
            if slot in cache:
                cache.move_to_end(slot)
                return cache[slot]
            value = await super().get(key, prototype, byte_range)
            if value is not None:
                size = len(value)
                if 0 < size <= self._lru_max:
                    cache[slot] = value
                    self._lru_bytes += size
                    while self._lru_bytes > self._lru_max:
                        _, old = cache.popitem(last=False)
                        self._lru_bytes -= len(old)
            return value

    return LRUFsspecStore


def timeout_message(url: str, policy: Optional[RemotePolicy] = None) -> str:
    policy = policy or get_remote_policy()
    return (f"Remote store {url} did not respond in time (connect timeout "
            f"{policy.connect_timeout:g}s, read timeout {policy.read_timeout:g}s; "
            f"see remote_connect_timeout_s / remote_read_timeout_s)")


def _classify_open_error(exc: Exception, url: str, policy: RemotePolicy,
                         missing: str) -> Exception:
    """The typed error ``open_remote_group`` promises, for whatever was raised."""
    exceeded = find_deadline_exceeded(exc)
    if exceeded is not None:
        return exceeded
    if is_timeout(exc):
        return RemoteTimeout(timeout_message(url, policy))
    if _is_missing_group(exc):
        return own(FileNotFoundError(missing))
    if isinstance(exc, RemoteAccessDenied):
        return exc
    if isinstance(exc, ValueError):
        if "contains an array" in str(exc).lower():
            return own(ValueError(f"URL points at a zarr array, not an AnnData group: {url}"))
        return exc
    if isinstance(exc, PermissionError):
        hint = (" The store may require credentials; set remote_credentials: environment."
                if policy.credentials == "anonymous" else "")
        return RemoteAccessDenied(f"Remote store refused access to {url}.{hint}")
    return RuntimeError(f"Could not open remote store {url}: {type(exc).__name__}: {exc}")


REMOTE_KEY = "feature.remote_stores"
ADMIN_WHERE = "Admin > Data sources > Remote datasets"


def _access_from_settings(mode: str, listed) -> Optional[Dict[str, Any]]:
    """The policy-registry value (``off`` | ``allowlist`` | ``any``) the YAML settings
    ``remote_stores`` and ``remote_allowlist`` come to, as ``RemotePolicy.from_config``
    reads them; None for ``auto`` with no allowlist, which is the default (off on a
    hosted server, any location on a local one) and not a decision of the operator."""
    if mode == "deny":
        return {"mode": "off", "allowlist": []}
    if listed:
        return {"mode": "allowlist", "allowlist": list(listed)}
    return {"mode": "any", "allowlist": []} if mode == "allow" else None


def _read_remote_config(config: Mapping[str, Any]) -> Tuple[bool, Any, bool]:
    """``(found, raw, from_env)`` of ``server.remote_stores`` / ``remote_allowlist``
    and their environment variables (which win, either way) for the policy registry.
    Values the package ships (``base.yaml``) do not count as set; ``auto`` with no
    allowlist is not a decision either, so an administrator may widen it."""
    from annzarro.server.policy import config_lookup
    env_mode, env_list = os.environ.get(ENV_MODE, "").strip(), os.environ.get(ENV_ALLOWLIST, "")
    env_list = env_list if env_list.strip() else ""     # a blank at the end of its last address belongs to that
    found_mode, yaml_mode = config_lookup(config, "server.remote_stores")
    found_list, yaml_list = config_lookup(config, "server.remote_allowlist")
    mode = _normalise_mode(env_mode or (yaml_mode if found_mode else "auto"))
    listed = _split_list(env_list or (yaml_list if found_list else None))
    value = _access_from_settings(mode, listed)
    if value is None:
        return False, None, False
    return True, value, bool(env_mode or env_list)


def _default_remote_access(config: Mapping[str, Any]) -> Dict[str, Any]:
    return {"mode": "off" if hosted_reasons(config) else "any", "allowlist": []}


def _declare_policy_keys() -> None:
    """``server.remote_stores`` and ``remote_allowlist`` as one policy key, which the
    administrator may set under Data sources. The YAML or an environment variable is
    the operator's ceiling: the administrator can narrow it, never widen it."""
    from annzarro.server.policy import Key, RemoteAccess, declare
    from annzarro.server.policy.registry import policy_guide
    declare(Key(
        name=REMOTE_KEY, type=RemoteAccess(), default=_default_remote_access, scope="server", combine="restrict",
        area="data", section="data", config_reader=_read_remote_config, client=False,
        guide=policy_guide(REMOTE_KEY, "deployment/admin.html"), label="Remote datasets", yaml_path="server.remote_stores",
        description="Which s3://, gs://, gcs:// and http(s):// locations the server may open datasets from: none, only listed "
                    "locations, or any. Default: none on a shared server, any location on a single-user local one. The config "
                    "file (server.remote_stores, server.remote_allowlist) is an upper limit that an admin can narrow, not widen. "
                    "Gene Set Analysis switches do not affect it."))


_declare_policy_keys()


# -- the effective policy ------------------------------------------------------

_engine = None


def bind_policy_engine(eng) -> None:
    """Let the policy read the administrator's setting (called when the app's engine is made)."""
    global _engine
    _engine = eng


def _app_engine():
    try:
        from flask import current_app, has_app_context
        if has_app_context():
            from annzarro.server.policy import engine
            return engine(current_app._get_current_object())
    except (KeyError, ImportError):
        pass
    return _engine


_effective_cache: Tuple[Any, Any, Optional[RemotePolicy]] = (None, None, None)


def effective_remote_policy(base: RemotePolicy) -> RemotePolicy:
    """``base`` (from the configuration) with the administrator's setting applied, when
    an administrator set one. Read on every call, so a change takes effect without a
    restart, in every worker (the stored setting is checked by its stat stamp)."""
    global _effective_cache
    eng = _app_engine()
    if eng is None or REMOTE_KEY not in eng.registry.keys:
        return base
    version = eng.version()
    cached = _effective_cache
    if cached[0] is eng and cached[1] == (version, id(base)) and cached[2] is not None:
        return cached[2]
    resolution = eng.resolve(REMOTE_KEY)
    if resolution.source != "admin":
        result = base
    else:
        value = resolution.value
        if value["mode"] == "off":
            result = replace(base, enabled=False, allowlist=(),
                             reason=f"switched off by an administrator ({ADMIN_WHERE})")
        else:
            prefixes = tuple(_Prefix.parse(e) for e in value["allowlist"])
            result = replace(base, enabled=True, allowlist=prefixes,
                             reason="set by an administrator (" + ADMIN_WHERE + ")")
    _effective_cache = (eng, (version, id(base)), result)
    return result
