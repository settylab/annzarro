"""``annzarro agent check``: the steps of amendment 2's table, in order, stopping at the first failure.

No code and no secret is sent. :func:`check_reach` is also the first thing ``agent connect`` does, so a pairing
code is never spent on, or leaked to, a server that is not the one the Connect text names.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field
from typing import Optional

from annzarro.agent.bridge import transport
from annzarro.agent.wire import HELLO_PATH, INSTANCE_HEADER  # noqa: F401  (HELLO_PATH: its old home)
from annzarro.agent.bridge.transport import Connection, StepError
from annzarro.utils.plain_http import UNDECLARED_PROXY, UNDECLARED_PROXY_MESSAGE

MIN_INSTANCE_CHARS = 8
_HEX = re.compile(r"^[0-9a-f]+$")


@dataclass
class Reach:
    ok: bool
    step: str  # the failing step, or "done"
    message: str
    instance: Optional[str] = None
    hello: dict = field(default_factory=dict)
    connection: Optional[Connection] = None  # open and verified when ok; the caller closes it


def normalise_instance(value: str) -> str:
    v = (value or "").strip().lower()
    if len(v) < MIN_INSTANCE_CHARS or len(v) > 32 or not _HEX.match(v):
        raise ValueError(f"--instance must be the first {MIN_INSTANCE_CHARS} or more hexadecimal characters of the "
                         f"instance id shown in the Connect text.")
    return v


PLAIN_HTTP_MESSAGE = ("This address is plain HTTP over a network; AnnZarro does not pair over it. Use HTTPS (--cert-sha256 "
                      "pins the server's own certificate) or, where AnnZarro has no sign-in, run `annzarro agent connect --local` "
                      "on the computer it runs on.")


def unknown_host_message(host: str) -> str:
    """The sentence for ``pairing: "unknown_host"`` and for a ``403 unknown_host`` (M2-CONTRACT 3c item 1).

    ``host`` is the bridge's own argument (the host of the address it was given), never text from an answer.
    """
    return (f"AnnZarro does not accept agents under the name {transport.shown_host(host)}. Use the address from the "
            f"Connect text; if this is that address, the site's administrator has to set agent.public_url.")


def _short(instance: str) -> str:
    return instance[:4] + "…"


def _classify_answer(conn: Connection, ans: transport.Answer, url: str) -> Optional[Reach]:
    """The AnnZarro step: is what answered at ``hello`` AnnZarro with an agent interface?"""
    if 300 <= ans.status < 400:
        host = transport.shown_host(urllib.parse.urlsplit(urllib.parse.urljoin(url + HELLO_PATH, ans.location or "")).hostname or "")
        return Reach(False, "annzarro",
                     f"`{url}` answered, but not as AnnZarro: a sign-in page of `{host}`. Something in front of "
                     f"AnnZarro asks for its own sign-in; an agent cannot pass it. Ask the administrator to let "
                     f"`/mcp` through, or run on AnnZarro's own machine.")
    body = ans.json()
    if ans.status == 404:
        return Reach(False, "annzarro",
                     f"No agent interface at `{url}`: it is switched off, or this is not AnnZarro 0.10 or later.")
    if ans.status != 200 or not isinstance(body, dict) or body.get("annzarro") is not True:
        return Reach(False, "annzarro",
                     f"`{url}` is a web server without AnnZarro at this path. Check the path prefix.")
    return None


def check_reach(url: str, instance: str, proxy: Optional[str] = None, ca_file: Optional[str] = None,
                pin: Optional[str] = None, env=None, keep_open: bool = False) -> Reach:
    """Run the steps. ``instance`` is the id (or its first 8 or more characters) the Connect text names.

    Raises ``ValueError`` for an argument that is malformed (before anything is sent).
    """
    expected = normalise_instance(instance)
    conn = Connection(url, proxy=proxy, ca_file=ca_file, pin=pin, env=env)
    shown = conn.target.url
    try:
        conn.open()  # name, connection, proxy, TLS (and the pin), each with its own sentence
        ans = conn.request("GET", HELLO_PATH)
    except StepError as e:
        conn.close()
        return Reach(False, e.step, e.message)
    failed = _classify_answer(conn, ans, shown)
    if failed:
        conn.close()
        return failed
    hello = ans.json()
    actual = str(hello.get("instance") or "").lower()
    header = ans.headers.get(INSTANCE_HEADER.lower())
    if not _HEX.match(actual) or len(actual) != 32 or (header is not None and header.lower() != actual):
        conn.close()
        return Reach(False, "annzarro", f"`{shown}` answered like AnnZarro but without a valid instance id. "
                                         f"The code was not sent.")
    if not actual.startswith(expected):
        conn.close()
        return Reach(False, "instance",
                     f"This is AnnZarro, but another one (`{_short(actual)}`) than the Connect text names "
                     f"(`{_short(expected)}`). A tunnel or port may point at a different server. The code was not sent.",
                     instance=actual)
    pairing = hello.get("pairing")
    if pairing == "insecure":
        conn.close()
        why = UNDECLARED_PROXY_MESSAGE if hello.get("transport_reason") == UNDECLARED_PROXY else PLAIN_HTTP_MESSAGE
        return Reach(False, "pairing", why, instance=actual, hello=hello)
    if pairing == "unknown_host":
        conn.close()
        return Reach(False, "pairing", unknown_host_message(conn.target.host), instance=actual, hello=hello)
    if pairing != "open":  # only "open" sends a code or a token
        conn.close()
        return Reach(False, "pairing", "Agent connections are not enabled on this AnnZarro.", instance=actual,
                     hello=hello)
    # Plain HTTP beyond this computer: only where the server itself says the request came over plain HTTP and it takes that (sign-in
    # on). A server that sees loopback or HTTPS there (a port forwarder in front) has not decided to take plain HTTP.
    if conn.target.scheme == "http" and not conn.target.is_loopback and hello.get("transport") != "http":
        conn.close()
        return Reach(False, "pairing", PLAIN_HTTP_MESSAGE, instance=actual, hello=hello)
    if not keep_open:
        conn.close()
    return Reach(True, "done", f"Reached AnnZarro `{actual[:8]}` at `{shown}`. Pairing is open.", instance=actual,
                 hello=hello, connection=conn if keep_open else None)
