"""One HTTPS or HTTP request, made step by step so that a failure says which hop failed.

The steps are the rows of the check table (amendment 2): name, connection, proxy, TLS. Each raises its own
exception with the sentence the agent can act on. There is no switch to skip certificate verification.
"""
from __future__ import annotations

import base64
import errno
import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import select
import socket
import ssl
import time
import urllib.parse
from dataclasses import dataclass
from typing import Optional

from annzarro.agent import fingerprint as fingerprints, keys, version1, wire
from annzarro.agent.wait import REPLY_TIMEOUT_S
from annzarro.core.user_error import UserFacingError
from annzarro.utils.loopback import is_loopback

logger = logging.getLogger(__name__)

TIMEOUT_S = 15.0
MAX_BODY = 8 * 1024 * 1024
BUSY_PAUSES_S = (0.5, 1.0)        # chosen: before the second and the third try where the entrance closed at once

SOCKS_MISSING = ("The proxy {proxy} is a SOCKS proxy, and SOCKS support is not installed. Install the optional extra "
                 "annzarro[socks] (it adds PySocks), then run the command again.")


class StepError(Exception):
    """A failed step. ``step`` is one of name, connection, proxy, tls, annzarro, instance, pairing."""
    step = "step"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NameFailed(StepError):
    step = "name"


class ConnectionFailed(StepError):
    step = "connection"


class ConnectionClosed(ConnectionFailed):
    """The connection ended (the server said ``Connection: close``, or it broke). Nothing reopens it by itself. ``refused``: the far end
    said, inside TLS, that it does not take this side's certificate, so it read no request: ``expired`` or ``unknown``."""
    refused = None


class ProxyFailed(StepError):
    step = "proxy"


class TlsFailed(StepError):
    step = "tls"


class PinChanged(TlsFailed):
    """The certificate is not the pinned one (the token file's pin, or ``--cert-sha256``)."""


class AnotherKey(TlsFailed):
    """The far end does not hold the key this connection was asked for."""


class DoorBusy(ConnectionFailed):
    """The entrance closed every try at once: all its places are taken."""


class _ClosedAtOnce(Exception):
    """The far end closed the connection in the handshake."""


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    prefix: str  # no trailing slash

    @property
    def origin(self) -> str:
        default = 443 if self.scheme == "https" else 80
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{self.scheme}://{host}" + ("" if self.port == default else f":{self.port}")

    @property
    def url(self) -> str:
        return self.origin + self.prefix

    @property
    def is_loopback(self) -> bool:
        return is_loopback(self.host, names=True)


def parse_url(url: str) -> Target:
    parts = urllib.parse.urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UserFacingError(f"'{url}' is not an http:// or https:// address.")
    if parts.username or parts.password:
        raise UserFacingError("The address must not carry a user name or password.")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise UserFacingError(f"'{url}' has an invalid port.") from None
    return Target(parts.scheme, parts.hostname, port, parts.path.rstrip("/"))


# ---------------------------------------------------------------------------------------------------- proxies

@dataclass(frozen=True)
class Proxy:
    scheme: str  # http, socks4, socks4a, socks5, socks5h
    host: str
    port: int
    username: Optional[str] = None
    password: Optional[str] = None

    @property
    def shown(self) -> str:
        """The proxy as it may be shown: never with credentials."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{self.scheme}://{host}:{self.port}"

    @property
    def is_socks(self) -> bool:
        return self.scheme.startswith("socks")


def parse_proxy(value: str) -> Proxy:
    parts = urllib.parse.urlsplit(value.strip() if "://" in value else "http://" + value.strip())
    scheme = parts.scheme.lower()
    if scheme not in ("http", "socks4", "socks4a", "socks5", "socks5h"):
        raise UserFacingError(f"The proxy scheme '{scheme}' is not supported (http, socks4, socks4a, socks5, socks5h).")
    if not parts.hostname:
        raise UserFacingError("The proxy address has no host.")
    default = 1080 if scheme.startswith("socks") else 8080
    try:
        port = parts.port or default
    except ValueError:
        raise UserFacingError("The proxy address has an invalid port.") from None
    return Proxy(scheme, parts.hostname, port, urllib.parse.unquote(parts.username) if parts.username else None,
                 urllib.parse.unquote(parts.password) if parts.password else None)


def _no_proxy_matches(host: str, no_proxy: str) -> bool:
    host = host.lower().strip("[]")
    for item in (x.strip().lower() for x in no_proxy.split(",")):
        if not item:
            continue
        if item == "*":
            return True
        item = item.lstrip(".")
        if host == item or host.endswith("." + item):
            return True
    return False


def proxy_from_environment(target: Target, env=None) -> Optional[Proxy]:
    """The proxy the environment names for ``target``: HTTPS_PROXY (HTTP_PROXY for plain http), then ALL_PROXY.

    NO_PROXY is honoured, and a loopback target never uses an environment proxy (an explicit ``--proxy`` does).
    """
    env = os.environ if env is None else env
    if target.is_loopback:
        return None

    def get(name: str) -> str:
        return env.get(name) or env.get(name.lower()) or ""

    if _no_proxy_matches(target.host, get("NO_PROXY")):
        return None
    value = (get("HTTPS_PROXY") if target.scheme == "https" else get("HTTP_PROXY")) or get("ALL_PROXY")
    return parse_proxy(value) if value else None


# ------------------------------------------------------------------------------------------------- connecting

def _resolve(host: str, port: int) -> list:
    try:
        return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise NameFailed(f"`{host}` does not resolve from this machine. It may be a name that exists only on the "
                         f"user's network.") from None
    except UnicodeError:
        raise NameFailed(f"`{host}` is not a valid host name.") from None


def _connect_direct(target: Target, timeout: float = TIMEOUT_S) -> socket.socket:
    last: Optional[OSError] = None
    for family, kind, proto, _canon, addr in _resolve(target.host, target.port):
        sock = socket.socket(family, kind, proto)
        sock.settimeout(timeout)
        try:
            sock.connect(addr)
            return sock
        except OSError as e:
            last = e
            sock.close()
    shown = f"{target.host}:{target.port}"
    raise ConnectionFailed(
        f"Nothing answers at `{shown}` from this machine ({_reason(last)}). If the user reaches AnnZarro through an "
        f"SSH tunnel, the tunnel exists on their computer, not here. Ask where AnnZarro runs: `agent connect` works over "
        f"HTTPS (--cert-sha256 pins the server's own certificate), or with --local on that computer where AnnZarro has no "
        f"sign-in.")


#: our words for a network failure; the library's text goes to the log (stderr), never into a message an agent reads
_FAILURES = ((socket.timeout, "timed out"), (TimeoutError, "timed out"), (ConnectionRefusedError, "connection refused"),
             (ConnectionResetError, "connection reset"), (ConnectionAbortedError, "connection aborted"), (BrokenPipeError, "connection closed"),
             (socket.gaierror, "the name does not resolve"), (FileNotFoundError, "no such file"), (PermissionError, "permission denied"),
             (ssl.SSLError, "TLS error"))
#: OpenSSL's verification results a user can act on
_VERIFY = {9: "certificate not yet valid", 10: "certificate has expired", 18: "self-signed certificate",
           19: "self-signed certificate in the chain", 20: "its issuer is not known here", 21: "its issuer is not known here",
           62: "the certificate names another host", 64: "the certificate names another address"}


def _reason(e: Optional[BaseException]) -> str:
    if not e:
        return "failed"
    logger.warning("Network failure: %s%s", type(e).__name__, f": {e}" if isinstance(e, OSError) else "")      # others quote the far end
    for kind, words in _FAILURES:
        if isinstance(e, kind):
            return words
    return errno.errorcode.get(getattr(e, "errno", None), "failed")


def _proxy_failure(proxy: Proxy, why: str = "") -> ProxyFailed:
    extra = f" ({why})" if why else ""
    return ProxyFailed(f"The proxy `{proxy.shown}` did not accept the connection{extra}.")


def _connect_via_http_proxy(target: Target, proxy: Proxy, timeout: float = TIMEOUT_S) -> socket.socket:
    sock = None
    try:
        sock = socket.create_connection((proxy.host, proxy.port), timeout=timeout)
    except socket.gaierror:
        raise ProxyFailed(f"The proxy `{proxy.shown}` does not resolve from this machine.") from None
    except OSError as e:
        raise _proxy_failure(proxy, _reason(e)) from None
    try:
        host = f"[{target.host}]" if ":" in target.host else target.host
        lines = [f"CONNECT {host}:{target.port} HTTP/1.1", f"Host: {host}:{target.port}"]
        if proxy.username is not None:
            token = base64.b64encode(f"{proxy.username}:{proxy.password or ''}".encode()).decode()
            lines.append(f"Proxy-Authorization: Basic {token}")
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(4096)
            if not chunk:
                raise _proxy_failure(proxy, "it closed the connection")
            head += chunk
            if len(head) > 65536:
                raise _proxy_failure(proxy, "its answer was not HTTP")
        status = head.split(b"\r\n", 1)[0].decode("latin-1")
        bits = status.split(" ", 2)
        if len(bits) < 2 or not bits[0].startswith("HTTP/") or not bits[1].isdigit():
            raise _proxy_failure(proxy, "its answer was not HTTP")
        if bits[1] != "200":
            note = "it asks for credentials" if bits[1] == "407" else f"it answered {bits[1]}"
            raise _proxy_failure(proxy, note)
        return sock
    except ProxyFailed:
        sock.close()
        raise
    except OSError as e:
        sock.close()
        raise _proxy_failure(proxy, _reason(e)) from None


def _connect_via_socks(target: Target, proxy: Proxy, timeout: float = TIMEOUT_S) -> socket.socket:
    try:
        import socks  # PySocks, the optional extra annzarro[socks]
    except ImportError:
        raise ProxyFailed(SOCKS_MISSING.format(proxy=f"`{proxy.shown}`")) from None
    kinds = {"socks4": (socks.SOCKS4, False), "socks4a": (socks.SOCKS4, True),
             "socks5": (socks.SOCKS5, False), "socks5h": (socks.SOCKS5, True)}
    ptype, remote_dns = kinds[proxy.scheme]
    dest = target.host
    if not remote_dns:  # socks5 / socks4 resolve here: the name step
        dest = _resolve(target.host, target.port)[0][4][0]
    sock = socks.socksocket()
    sock.set_proxy(ptype, proxy.host, proxy.port, rdns=remote_dns, username=proxy.username, password=proxy.password)
    sock.settimeout(timeout)
    try:
        sock.connect((dest, target.port))
    except socks.ProxyConnectionError:
        sock.close()
        raise _proxy_failure(proxy) from None
    except socks.ProxyError as e:
        sock.close()
        logger.warning("SOCKS proxy: %s", e)
        raise _proxy_failure(proxy, "the proxy refused the request") from None
    except OSError as e:
        sock.close()
        raise _proxy_failure(proxy, _reason(e)) from None
    return sock


def connect_socket(target: Target, proxy: Optional[Proxy], timeout: float = TIMEOUT_S) -> socket.socket:
    """``timeout``: for each address that is tried, and for the TLS handshake that follows on the socket."""
    if proxy is None:
        return _connect_direct(target, timeout)
    return (_connect_via_socks if proxy.is_socks else _connect_via_http_proxy)(target, proxy, timeout)


def make_context(ca_file: Optional[str]) -> ssl.SSLContext:
    """Verification is always on: the system store, or the given authority file. Nothing weakens it."""
    ctx = ssl.create_default_context()
    if ca_file:
        try:
            ctx.load_verify_locations(cafile=ca_file)
        except (OSError, ssl.SSLError) as e:
            raise TlsFailed(f"The certificate authority file `{ca_file}` cannot be read ({_reason(e)}).") from None
    return ctx


def fingerprint(der: bytes) -> str:
    return hashlib.sha256(der).hexdigest()


def normalise_pin(value: str) -> str:
    pin = value.strip().lower().replace(":", "")
    if len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin):
        raise UserFacingError("The certificate fingerprint must be 64 hexadecimal digits (SHA-256).")
    return pin


def make_pinned_context() -> ssl.SSLContext:
    """The context of a connection that is trusted by its pin alone (``--cert-sha256``; DECISIONS 2026-12-12, Q12 (a)).

    Chain and host name are not checked here: the leaf certificate's SHA-256 is the whole decision, and
    :func:`wrap_tls` compares it before a byte of any request is written. Only the holder of that certificate's key
    completes the handshake. This is not an ``--insecure`` mode: it exists only for a connection that carries a pin,
    and no code path reaches it without one.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


PIN_OFFER = ", or use the fingerprint from the Connect text (`--cert-sha256`)"


def wrap_tls(sock: socket.socket, target: Target, ca_file: Optional[str], pin: Optional[str]) -> ssl.SSLSocket:
    """TLS over ``sock``. With ``pin`` the leaf certificate's SHA-256 alone decides; without it, verification is full."""
    if pin is not None:
        return _wrap_pinned(sock, target, pin)
    ctx = make_context(ca_file)
    try:
        return ctx.wrap_socket(sock, server_hostname=target.host)
    except ssl.SSLCertVerificationError as e:
        sock.close()
        logger.warning("Certificate of %s: %s", target.host, e)
        why = _VERIFY.get(getattr(e, "verify_code", None), "verification failed")
        raise TlsFailed(
            f"The certificate of `{target.host}` is not trusted here ({why}). "
            f"Do not turn verification off. Ask the user for the certificate authority file (`--ca FILE`){PIN_OFFER}.") from None
    except (ssl.SSLError, OSError) as e:
        sock.close()
        raise TlsFailed(_handshake_failure(target, e)) from None


def _handshake_failure(target: Target, e: BaseException) -> str:
    return (f"`{target.host}` did not complete a TLS handshake ({_reason(e)}). Check that the address "
            f"is https:// only where the server speaks TLS.")


def wrap_version1(sock: socket.socket, target: Target, *held: str, certificate=None) -> ssl.SSLSocket:
    """TLS of protection version 1 over ``sock``, to the AnnZarro whose key has one of the fingerprints ``held``. That key is the whole
    decision: no name and no authority is looked at, and nothing of a request is written before it was compared. The socket's
    ``annzarro_key`` is the one that answered. ``certificate``: the files of an agent's certificate and its key, which go out in the handshake."""
    shown = f"{target.host}:{target.port}"
    differed = f"`{shown}` did not agree to protection version 1 ({{}}). Nothing was sent."
    context = make_pinned_context()
    version1.restrict(context)
    try:
        if certificate:
            context.load_cert_chain(*certificate)
    except (OSError, ssl.SSLError) as e:
        sock.close()
        logger.warning("The agent's certificate cannot be used: %s", type(e).__name__)
        raise TlsFailed("This agent's key or certificate cannot be read here. Nothing was sent.") from None
    try:
        tls = context.wrap_socket(sock)
    except (ssl.SSLEOFError, ssl.SSLZeroReturnError, ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
        sock.close()
        raise _ClosedAtOnce from None
    except (ssl.SSLError, OSError) as e:
        sock.close()
        raise TlsFailed(differed.format(_reason(e))) from None
    try:
        if not version1.agreed(tls):
            raise TlsFailed(differed.format("the cipher suite or the key exchange"))
        try:
            shows = keys.spki_of(tls.getpeercert(binary_form=True) or b"")
            met = next((key for key in held if fingerprints.matches(key, shows, wire.SERVER_KEY_PREFIX)), None)
        except ValueError:
            met = None
        except ImportError as e:
            logger.warning("The library cryptography cannot be loaded: %s", e)
            raise TlsFailed("The Python library `cryptography` cannot be loaded here, so AnnZarro's key cannot be checked. Nothing was sent.") from None
        if met is None:
            raise AnotherKey(f"The program at `{shown}` holds another key than the AnnZarro that was asked for. Nothing was sent.")
        tls.annzarro_key = met
    except BaseException:
        tls.close()
        raise
    return tls


def _certificate_refused(e: BaseException) -> Optional[str]:
    """In TLS 1.3 this side's handshake ends before the far end has looked at its certificate: a refusal is an alert on the first read."""
    said = str(getattr(e, "reason", "") or "").upper() if isinstance(e, ssl.SSLError) else ""
    if "ALERT" not in said or not any(word in said for word in ("CERTIFICATE", "UNKNOWN_CA", "DECRYPT_ERROR", "ACCESS_DENIED")):
        return None
    return "expired" if "EXPIRED" in said else "unknown"


def _wrap_pinned(sock: socket.socket, target: Target, pin: str) -> ssl.SSLSocket:
    try:
        tls = make_pinned_context().wrap_socket(sock, server_hostname=target.host)
    except (ssl.SSLError, OSError) as e:
        sock.close()
        raise TlsFailed(_handshake_failure(target, e)) from None
    der = tls.getpeercert(binary_form=True) or b""
    if not hmac.compare_digest(fingerprint(der), pin):
        tls.close()
        raise PinChanged(
            f"The certificate of `{target.host}` is not the pinned one (SHA-256 {fingerprint(der)[:16]}…, "
            f"pinned {pin[:16]}…). The server's certificate changed, or this is another server. Nothing was sent.")
    return tls


# ------------------------------------------------------------------------------------------------ requests

_CODE_WORD = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_HOST_SHOWN = re.compile(r"[^a-z0-9.:\-]")


def error_word(value) -> Optional[str]:
    """A server's ``error`` field as it may appear in a sentence for an agent: a short snake_case code, else nothing.

    Text a server chose never enters guidance (the original design's Security section, review M1-r2 L2).
    """
    return value if isinstance(value, str) and _CODE_WORD.match(value) else None


def shown_host(host: str) -> str:
    """A host taken from an answer, reduced to the characters a host name has, and cut."""
    clean = _HOST_SHOWN.sub("", (host or "").lower())[:80]
    return clean or "another host"

@dataclass
class Answer:
    status: int
    headers: dict  # lower-case names
    body: bytes
    location: Optional[str] = None

    def json(self):
        try:
            return json.loads(self.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):  # a hostile body too deep to parse is no JSON (L7)
            return None


class Connection:
    """A connection made by the four steps.

    ``request`` never follows a redirect (a redirect is an answer to report) and **never reopens** a connection: a
    closed one raises :class:`ConnectionClosed`, and the caller opens a new one through its own proof (amendment 5:
    every connection repeats the proof, nothing reconnects silently).
    """

    def __init__(self, url: str, proxy: Optional[str] = None, ca_file: Optional[str] = None,
                 pin: Optional[str] = None, env=None, headers: Optional[dict] = None, key: Optional[str] = None,
                 next_key: Optional[str] = None, certificate=None, timeout: float = TIMEOUT_S):
        self.target = parse_url(url)
        self._certificate, self._timeout = certificate, timeout         # of :func:`wrap_version1`; of the dialling and the handshake
        self.key = key                           # AnnZarro's fingerprint: the connection is to its entrance for agents, whoever certifies it
        self.next_key = next_key                 # an announced one: the first time it answers it is ``key``, and the old one is not taken again
        if key and self.target.scheme != "https":
            raise UserFacingError("AnnZarro's key belongs to an https:// address.")
        self._headers = dict(headers or {})      # sent with every request on this connection; never shown
        if self.target.scheme == "http" and (ca_file or pin):
            raise UserFacingError("A certificate pin (--cert-sha256) or authority file (--ca) belongs to an https:// address; "
                             "this address is plain http://, where neither would be used.")
        self.proxy = parse_proxy(proxy) if proxy else proxy_from_environment(self.target, env)
        self.ca_file = ca_file
        self.pin = normalise_pin(pin) if pin else None
        self._conn: Optional[http.client.HTTPConnection] = None

    def open(self) -> "Connection":
        t = self.target
        sock = self._open_keyed() if self.key else connect_socket(t, self.proxy)
        if t.scheme == "https" and not self.key:
            sock = wrap_tls(sock, t, self.ca_file, self.pin)
        conn = http.client.HTTPSConnection(t.host, t.port) if t.scheme == "https" else http.client.HTTPConnection(t.host, t.port)
        conn.sock = sock
        sock.settimeout(REPLY_TIMEOUT_S)          # an answer may be a wait that runs its full length
        self._conn = conn
        return self

    def _open_keyed(self) -> ssl.SSLSocket:
        for pause in (*BUSY_PAUSES_S, None):      # with every place taken the entrance closes a connection at once
            try:
                tls = wrap_version1(connect_socket(self.target, self.proxy, self._timeout), self.target, *filter(None, (self.key, self.next_key)),
                                    certificate=self._certificate)
                if tls.annzarro_key != self.key:
                    self.key, self.next_key = tls.annzarro_key, None
                return tls
            except _ClosedAtOnce:
                if pause is not None:
                    time.sleep(pause)
        raise DoorBusy("AnnZarro's agent door is busy. Try again in a minute.")

    def refusal(self, wait: float) -> Optional[str]:
        """Listens, before anything is written, for the far end's refusal of this side's certificate: "expired", "unknown", or None where
        none came within ``wait`` seconds. The far end closes right after it, and a write into that loses the word."""
        sock = self._conn.sock
        sock.settimeout(wait)
        try:
            sock.recv(1)
        except OSError as e:
            return _certificate_refused(e)
        finally:
            sock.settimeout(REPLY_TIMEOUT_S)
        return None

    @property
    def is_open(self) -> bool:
        return self._conn is not None

    def is_alive(self) -> bool:
        """Open, and not closed by the far end while idle (a server ends a kept-alive connection after a quiet spell).

        A connection nothing was sent on that is readable has been ended (end of stream) or is saying something
        unasked: either way it is not reused. The caller then opens a new one through its own proof, before any byte
        of its next message is written, so nothing is ever sent twice (review M2-bridgefix-2 N1).
        """
        if self._conn is None or self._conn.sock is None:
            return False
        try:
            readable, _, _ = select.select([self._conn.sock], [], [], 0)
        except (OSError, ValueError):
            return False
        return not readable

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self):
        return self.open() if self._conn is None else self

    def __exit__(self, *_):
        self.close()

    def request(self, method: str, path: str, body: Optional[bytes] = None, headers: Optional[dict] = None) -> Answer:
        """``path`` is below the URL's prefix, e.g. ``/api/v1/agent/hello``."""
        if self._conn is None:
            raise ConnectionClosed(f"The connection to `{self.target.host}:{self.target.port}` is closed.")
        hdrs = {"Accept": "application/json", "User-Agent": "annzarro-agent-bridge"}
        hdrs.update(self._headers)
        hdrs.update(headers or {})
        if body is not None:
            hdrs.setdefault("Content-Type", "application/json")
        try:
            self._conn.request(method, self.target.prefix + path, body=body, headers=hdrs)
            resp = self._conn.getresponse()
            data = resp.read(MAX_BODY + 1)
            if resp.length and len(data) <= MAX_BODY:            # ``read`` with a limit does not say that the rest never came
                raise http.client.IncompleteRead(b"", resp.length)
        except (OSError, http.client.HTTPException) as e:
            self.close()
            broke = ConnectionClosed(f"The connection to `{self.target.host}:{self.target.port}` broke ({_reason(e)}).")
            broke.refused = _certificate_refused(e)
            raise broke from None
        if len(data) > MAX_BODY:
            self.close()
            raise ConnectionFailed("The answer was larger than the 8 MiB the bridge accepts.")
        low = {k.lower(): v for k, v in resp.getheaders()}
        if resp.getheader("Connection", "").lower() == "close" or resp.will_close:
            self.close()
        return Answer(resp.status, low, data, low.get("location"))
