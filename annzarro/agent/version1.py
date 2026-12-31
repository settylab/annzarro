"""Protection version 1 of a connection between an agent and AnnZarro (contract 0.10.0, 8.1): TLS 1.3, one cipher suite and two key
exchanges. Both sides apply this one rule, each to its own end. Standard library only."""
from __future__ import annotations

import ssl

#: its place in ``versions.KNOWN``
NUMBER = 1
SUITE = "TLS_AES_256_GCM_SHA384"
HYBRID = "X25519MLKEM768"
CLASSICAL = "secp384r1"


def has_hybrid() -> bool:
    """Whether this Python's OpenSSL has the post-quantum key exchange."""
    return ssl.OPENSSL_VERSION_INFO >= (3, 5)


def restrict(context) -> None:
    """Put version 1 into ``context``, as far as this Python can say it; :func:`agreed` looks at the rest."""
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    if hasattr(context, "set_groups"):             # Python 3.15
        context.set_groups(f"{HYBRID}:{CLASSICAL}" if has_hybrid() else CLASSICAL)
        context.set_ciphersuites(SUITE)
    elif not has_hybrid():
        context.set_ecdh_curve(CLASSICAL)


def agreed(sock) -> bool:
    """Whether the handshake of ``sock`` ended on version 1."""
    if sock.cipher()[0] != SUITE:
        return False
    return not hasattr(sock, "group") or str(sock.group()).lower() in (HYBRID.lower(), CLASSICAL)
