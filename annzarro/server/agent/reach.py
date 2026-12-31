"""What the server knows about how it is reached (amendment 2, "What can be known"), for the page's Connect prompt.

Only server-side facts; the page adds its own (the address in the browser, the secure context). Nothing here is a secret.
``machine`` is given only where ``/status`` would show it to this user: an administrator where login is on, anyone where login is off
and the server listens on loopback only. ``elsewhere`` is the name a prompt gives an agent on another computer (contract 0.10.0, 6.5), where
the server listens beyond loopback: to the owner of a server without sign-in, and to an administrator. ``program``, the path of the
``annzarro`` command beside this server, goes to the same two; the desktop app knows its own.
"""
from __future__ import annotations

import os
import socket
import sys
import sysconfig

from flask import request

from annzarro.utils import host_words
from . import guard


def _loopback_only(config) -> bool:
    return str(config.get("host") or "127.0.0.1").lower() in guard.LOOPBACK_NAMES


def _proxy(config):
    if int(config.get("proxy_count", 0) or 0) > 0:
        return "declared"
    if any(h in request.headers for h in ("X-Forwarded-For", "X-Forwarded-Proto", "X-Forwarded-Host")):
        return "undeclared"
    return None


def _machine_shown(config) -> bool:
    if config.get("auth_enabled", False):
        from annzarro.server import permissions
        return bool(permissions.current_user()[1])
    return _loopback_only(config)


def _elsewhere(config):
    if _loopback_only(config) or config.get("auth_enabled", False) and not _machine_shown(config):
        return None
    return socket.gethostname()


def _program(config):
    if config.get("auth_enabled", False) and not _machine_shown(config) or desktop():
        return None
    path = os.path.join(sysconfig.get_path("scripts"), "annzarro.exe" if os.name == "nt" else "annzarro")
    return {"path": path, "platform": sys.platform} if os.access(path, os.X_OK) else None


def desktop() -> bool:
    """Whether this is the desktop app's server: utils/host_words is the one reader (M3-CONTRACT 10.0)."""
    return host_words.is_desktop()


def facts(config, *, local_connect: bool, visitor: bool = False) -> dict:
    """``visitor``: without what a page that proved nothing is not told: the computer's name and how AnnZarro runs on it."""
    return {"server_port": int(config.get("port", 8000) or 8000), "prefix": request.script_root or "",
            "https": bool(config.get("https_enabled")), "listen_loopback": _loopback_only(config), "proxy": _proxy(config),
            "machine": socket.gethostname() if not visitor and _machine_shown(config) else None,
            "elsewhere": None if visitor else _elsewhere(config),
            "program": None if visitor else _program(config),
            "desktop": desktop(), "local_connect": bool(local_connect),
            "host_known": guard.asked_host_refusal() is None, "hosted": guard.hosted_site()}
