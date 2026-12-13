"""Is an address this computer's loopback: the one predicate the server, the agent guard and the bridge use."""
from __future__ import annotations

import ipaddress

LOOPBACK_NAMES = ("localhost", "localhost.localdomain")


def is_loopback(address, *, names=False, mapped=False) -> bool:
    """Whether ``address`` (an IP address, with or without a zone) is loopback; anything else is not.

    ``names``: also accept ``localhost``, ``localhost.localdomain``, ``*.localhost`` and a bracketed literal (a URL's host).
    ``mapped``: judge an IPv4-mapped IPv6 address by the IPv4 address in it.
    """
    text = address or ""
    if names:
        text = text.strip("[]").lower()
        if text in LOOPBACK_NAMES or text.endswith(".localhost"):
            return True
    try:
        parsed = ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return False
    if mapped:
        parsed = getattr(parsed, "ipv4_mapped", None) or parsed
    return parsed.is_loopback
