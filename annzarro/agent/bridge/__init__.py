"""The agent's side of an AnnZarro connection: ``annzarro agent check | connect | unlock`` and ``annzarro mcp --connect``.

Standard library only (the SOCKS proxy support needs the optional extra ``annzarro[socks]``). Nothing here can turn
certificate checking off: a certificate is trusted by the system store, by ``--ca FILE`` or by a pin
(``--cert-sha256``), and there is no other mode.
"""
