"""What the server knows about how it is reached (amendment 2, "What can be known"), for the page's Connect prompt.

Only server-side facts; the page adds its own (the address in the browser, the secure context). Nothing here is a secret.
``machine`` is given only where ``/status`` would show it to this user: an administrator where login is on, anyone where login is off
and the server listens on loopback only. ``elsewhere`` is the name a prompt gives an agent on another computer (contract 0.10.0, 6.5), where
the server listens beyond loopback: to the owner of a server without sign-in, and to an administrator.
"""
from __future__ import annotations

import hashlib
import os
import socket
import ssl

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


def certificate_sha256(config):
    """The SHA-256 of the certificate the server itself presents (only where it terminates TLS), or None."""
    if not config.get("https_enabled"):
        return None
    try:
        with open(config.get("cert_file") or "", "r", encoding="ascii") as f:
            pem = f.read()
        start = pem.index("-----BEGIN CERTIFICATE-----")
        end = pem.index("-----END CERTIFICATE-----", start) + len("-----END CERTIFICATE-----")
        return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem[start:end])).hexdigest()
    except (OSError, ValueError, UnicodeDecodeError):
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


def _hints():
    found = []
    if os.environ.get("SLURM_JOB_ID") or os.environ.get("PBS_JOBID") or os.environ.get("LSB_JOBID"):
        found.append("job")
    if os.environ.get("APPTAINER_CONTAINER") or os.environ.get("SINGULARITY_CONTAINER") or os.path.exists("/.dockerenv"):
        found.append("container")
    if os.environ.get("SSH_CONNECTION"):
        found.append("ssh")
    return found


def desktop() -> bool:
    """Whether this is the desktop app's server: utils/host_words is the one reader (M3-CONTRACT 10.0)."""
    return host_words.is_desktop()


def facts(config, *, local_connect: bool, visitor: bool = False) -> dict:
    """``visitor``: without what a page that proved nothing is not told: the computer's name and how AnnZarro runs on it."""
    return {"server_port": int(config.get("port", 8000) or 8000), "prefix": request.script_root or "",
            "https": bool(config.get("https_enabled")), "listen_loopback": _loopback_only(config), "proxy": _proxy(config),
            "cert_sha256": certificate_sha256(config), "machine": socket.gethostname() if not visitor and _machine_shown(config) else None,
            "elsewhere": None if visitor else _elsewhere(config),
            "hints": [] if visitor else _hints(), "desktop": desktop(), "local_connect": bool(local_connect),
            "host_known": guard.asked_host_refusal() is None}
