"""The Content-Security-Policy of the HTML documents: the real control for
outbound requests.

Every host the browser may contact comes from a key's ``outbound_hosts`` at the
value the requester resolves, so the policy, the CSP and the client agree. Only
``connect-src`` is set: it covers ``fetch``, XHR, ``sendBeacon``, ``EventSource``
and WebSocket, and a fuller policy would break Plotly's regl (``new Function``)
and ``index.html``'s inline scripts. The browser then refuses a host the
administrator turned off even from a modified client or a script in the console.

``data:`` and ``blob:`` stay allowed: plot export fetches them.
"""
import logging
from typing import List, Optional

from flask import Response

from .resolver import PolicyEngine

logger = logging.getLogger(__name__)

#: what a document may always connect to
BASE_SOURCES = ("'self'", "data:", "blob:")


def csp_hosts(engine: PolicyEngine, user: Optional[str] = None) -> List[str]:
    """The external hosts ``user`` may contact, sorted: the ``outbound_hosts`` of
    every key at its effective value, except keys whose ``gated_by`` key is off."""
    resolved = engine.resolve_all(user)
    hosts = set()
    for key in engine.registry.with_outbound_hosts():
        if any(resolved[g].value in engine.registry.keys[g].type.off for g in key.gated_by):
            continue
        hosts.update(h.lower() for h in key.outbound_hosts(resolved[key.name].value, engine.config))
    return sorted(hosts)


def connect_src(engine: Optional[PolicyEngine], user: Optional[str] = None) -> str:
    """The ``connect-src`` directive for a requester; with no way to tell (no
    engine, or a failure), the one that allows no external host."""
    hosts: List[str] = []
    if engine is not None:
        try:
            hosts = csp_hosts(engine, user)
        except Exception:
            logger.exception("Could not compute the Content-Security-Policy hosts; allowing none")
    return " ".join(("connect-src",) + BASE_SOURCES + tuple(f"https://{h}" for h in hosts))


#: what the app page adds to ``connect-src``: its code comes from this server, and it is not framed.
#: No ``'unsafe-eval'``: the bundled Plotly is plotly.js's strict build (scripts/build-plotly-bundle.sh passes ``--strict true``),
#: whose regl shader programs are precompiled, so nothing compiles code from a string at run time. A rebuild without that flag
#: draws no WebGL plot under this policy. Inline scripts, event-handler attributes, ``javascript:`` URLs and scripts from other
#: hosts stay refused, which is what an injected string needs.
APP_PAGE_SOURCES = "script-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"


#: the agents' stage document calls nobody but this server (M2 contract 3h item 5). ``'self'`` for code, ``data:`` and ``blob:`` for the
#: images Plotly and the export make, inline styles as the page has them. Sent as a header and, because with login off the page hands the
#: document to the frame as ``srcdoc`` (no header reaches it), as a ``<meta>`` of the document too. ``frame-ancestors`` is header-only.
STAGE_POLICY = ("default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; font-src 'self' data:; object-src 'none'; base-uri 'self'")


def app_page_sources(inline_script_hash: Optional[str] = None) -> str:
    """``APP_PAGE_SOURCES``, with the one inline script the page has (its import map, static_versions.py)
    admitted by its hash: it holds no code, only the names of files."""
    if not inline_script_hash:
        return APP_PAGE_SOURCES
    return APP_PAGE_SOURCES.replace("script-src 'self'", f"script-src 'self' {inline_script_hash}", 1)


def stage_policy(inline_script_hash: Optional[str] = None) -> str:
    """``STAGE_POLICY``, with the stage document's import map admitted by its hash as on the app page: a navigated stage frame
    (sign-in on, the desktop lane) gets this header and no other, and without the hash the browser refuses the map."""
    if not inline_script_hash:
        return STAGE_POLICY
    return STAGE_POLICY.replace("script-src 'self'", f"script-src 'self' {inline_script_hash}", 1)


def apply(response: Response, engine: Optional[PolicyEngine], user: Optional[str] = None,
          external: bool = True, app_page: bool = False, framed_by_self: bool = False,
          inline_script_hash: Optional[str] = None) -> Response:
    """Put the CSP on an HTML document's response. ``external`` False (the login
    page) allows no external host whatever the policy says. The policy decides
    per requester, so the document is never cached or shared. ``app_page`` adds
    ``APP_PAGE_SOURCES`` (the app's own page, whose one inline script is its import map). ``framed_by_self`` (the agents' stage
    document, and nothing else) lets this origin's own pages frame it: ``frame-ancestors 'self'`` instead of ``'none'``."""
    policy = connect_src(engine if external else None, user)
    page_sources = app_page_sources(inline_script_hash)
    if framed_by_self:
        page_sources = page_sources.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
    response.headers["Content-Security-Policy"] = f"{policy}; {page_sources}" if app_page else policy
    if framed_by_self:
        response.headers["Content-Security-Policy"] = f"{stage_policy(inline_script_hash)}; frame-ancestors 'self'"
    response.headers["Cache-Control"] = "no-store"
    vary = response.headers.get("Vary")
    if "cookie" not in (vary or "").lower():
        response.headers["Vary"] = f"{vary}, Cookie" if vary else "Cookie"
    return response
