"""The agent's side of an AnnZarro connection: ``annzarro agent check | connect | unlock`` and ``annzarro mcp --connect``.

AnnZarro is known by its key. Nothing here can turn the checking of a site's certificate off: it is trusted by the system store or by
``--ca FILE``, and there is no other mode. SOCKS proxies need the optional extra ``annzarro[socks]``.
"""
