"""``static/js/agents/contract.json``: what the server owns and the page (and the desktop app) must agree with, written from the server's own
modules: the page routes with the body each takes, the enumerations (levels, claim kinds, the ways a proposal ends, ...), the limits and
lifetimes the page keeps pace with, the header names, the id patterns and the commands the page prints.

Design 0.10.0, "one source", section 6. Nothing here is typed twice: every value is read from the module that owns it. The file is committed
and held current by ``annzarro/tests/static/test_agent_contract.py``; write it with

    python -m annzarro.server.agent.contract

(modelled on ``python -m annzarro.core.cost_limits``). The page reads it through ``static/js/agents/contract.js``; the desktop app through
``annzarro/desktop/electron/contract.js``.
"""
from __future__ import annotations

import json
import os
from typing import Any

from . import guide_controls, guide_routes
from . import every, grants, instance, levels, owner, pairing, proposal_form, proposal_routes, quiet, render_images, render_routes, renders, views
from . import desktop, key_grants, page_routes, pages, request_routes, stage, visitors
from annzarro.agent import wire
from .shape import INSTANCE_ID, PAGE_ID, SHA256

#: The file, relative to the package's parent
RELPATH = os.path.join("static", "js", "agents", "contract.json")
#: What the page says to run. The CLI parser is the owner of these words: ``test_agent_contract.py`` checks that each one parses.
COMMANDS = {"connect": "annzarro agent connect", "unlock": "annzarro agent unlock"}
#: The agent's tool that pairs, and the client's command that lists servers (what the page's connect text tells an agent to use)
PAIR_TOOL = "pair"
MCP_PATH = wire.MCP_PATH
MCP_COMMAND = MCP_PATH          # an MCP client lists its servers with the command ``/mcp``, spelt like the route
API_ROOT = page_routes.BASE
MODULE = f"{__package__}.contract"


def _routes() -> dict:
    """Every page route: ``{endpoint: {method, path, body}}``. ``path`` is below the interface's root, ``body`` a published shape or None."""
    out = {}
    for module in (page_routes, request_routes, proposal_routes, guide_routes, render_routes):
        for route in module.ROUTES:
            out[route.endpoint] = {"method": route.method, "path": route.path, "body": route.body.published() if route.body else None}
            if route.forms:
                out[route.endpoint]["forms"] = {name: shape.published() for name, shape in route.forms.items()}
    return out


def build() -> dict:
    """The contract as a dict (JSON-able, key order as written)."""
    return {
        "_comment": f"Do not edit: written from the agent interface's own modules by `python -m {MODULE}`.",
        "api": API_ROOT,
        "mcp": MCP_PATH,
        "headers": {"owner": owner.HEADER, "visitor": wire.VISITOR_HEADER, "claim": render_routes.CLAIM_HEADER, "instance": instance.HEADER},
        "patterns": {"page": PAGE_ID, "sha256": SHA256, "instance": INSTANCE_ID},
        "enums": {
            "levels": list(levels.LEVELS),
            "claimKinds": list(renders.CLAIM_AFTER_S),
            "proposalModes": list(proposal_form.MODES),
            "proposalPhases": list(proposal_form.PHASES),
            "proposalEnded": list(proposal_form.ENDED),
            "drawPhases": list(renders.PHASES),
            "renderFinal": list(renders.FINAL),
            "renderActive": list(renders.ACTIVE),
            "renderClaimable": list(renders.CLAIMABLE),
        },
        "limits": {
            "levelLeaseS": levels.LEASE_S,
            "levelRenewS": levels.RENEW_S,
            "unaskedPanels": levels.MAX_UNASKED_PANELS,
            "undosMax": levels.UNDOS_MAX,
            "undoWindowS": levels.UNDO_WINDOW_S,
            "drawLeaseS": renders.LEASE_S,
            "drawHeartbeatS": renders.HEARTBEAT_S,
            "imageSide": render_images.MAX_SIDE,
            "viewKeptS": views.TTL_S,
            "viewResendS": views.RESEND_S,
            "pairingCodeS": pairing.TTL_S,
            "requestS": key_grants.REQUEST_S,
            "everyDatasetS": every.DAYS * 86400,
            "pageAskS": pages.ASK_S,
            "unlockKeyS": owner.KEY_TTL_S,
            "nameChars": grants.NAME_CHARS,
            "visitorStayS": visitors.STAY_S,
            "laterS": quiet.FOR_S,
        },
        "handshake": {"localHello": wire.LOCAL_HELLO_PATH, "localUnlock": wire.LOCAL_UNLOCK_PATH, "owner": f"{API_ROOT}/owner",
                      "fieldSep": wire.FIELD_SEP, "labelServer": wire.LABEL_SERVER, "labelClient": wire.LABEL_CLIENT,
                      "purposeUnlock": wire.PURPOSE_UNLOCK},
        "guideControls": guide_controls.published(),
        "documents": {"stage": stage.ROUTE, "lane": desktop.ROUTE},
        "commands": {**COMMANDS, "pairTool": PAIR_TOOL, "mcp": MCP_COMMAND, "uvx": wire.PROGRAM_BY_UVX, "programFrom": wire.PROGRAM_FROM},
        "routes": _routes(),
    }


def text() -> str:
    return json.dumps(build(), indent=2) + "\n"


def write(root: str) -> str:
    path = os.path.join(root, RELPATH)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text())
    return path


if __name__ == "__main__":   # pragma: no cover
    print(write(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))
