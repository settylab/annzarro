"""A per-run secret for the server that ``annzarro export`` starts for itself.

The export command runs a server on a loopback port for the length of one run. Without more, any local
user could read the dataset through that port meanwhile, bypassing the file's permissions. When the
``ANNZARRO_REQUIRE_TOKEN`` variable is set, every request must carry the same value in the
``X-AnnZarro-Token`` header or it is refused with 403, whatever the route (pages, scripts and data alike).
The command makes 32 random bytes for each run, hands them to the server in its environment and to its
browser as an extra header, so nothing else on the machine can use the port.

This is not an authentication mode for sites: it is read once at start, from the environment only.
"""

import hmac
import os

HEADER = "X-AnnZarro-Token"
ENV = "ANNZARRO_REQUIRE_TOKEN"


def install(app) -> bool:
    """Refuse requests without the token when ``ANNZARRO_REQUIRE_TOKEN`` is set; returns whether it is."""
    token = os.environ.get(ENV)
    if not token:
        return False
    expected = token.encode("utf-8")

    @app.before_request
    def _require_token():
        from flask import Response, request
        given = request.headers.get(HEADER, "").encode("utf-8")
        if not hmac.compare_digest(given, expected):
            return Response("forbidden\n", status=403, mimetype="text/plain")
        return None

    return True
