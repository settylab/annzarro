"""Panel sets saved in the dataset: who may write, and what the server says about it at start.

Two policy keys, declared here (``DECLARING_MODULES`` imports this module):

* ``dataset.panel_sets.write`` (``off``, ``admins``, ``all``): whether users may save panel sets inside a dataset
  (core/dataset_panel_sets.py). The default is ``off`` everywhere, the desktop app (``ANNZARRO_ELECTRON_MODE=1``, the app's own
  loopback server for its own window) included: saving changes dataset files, so it happens only when someone chooses it. A server
  started with ``annzarro start`` has no admin panel on purpose and may be a shared site, so a loopback bind is no proof of one
  user. Turned on, without login, by ``server.dataset_panel_sets.write: all`` or ``--allow-dataset-writes``; with login by the admin.
* ``dataset.panel_sets.offer_default`` (on by default): whether a dataset's default panel set is offered when it opens.

Where saving is not enabled, users can neither save nor confirm a save on storage without file locking: the policy
refuses before the lock is looked at (``refusal``).
"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

from annzarro.server.policy.registry import Key, declare, policy_guide
from annzarro.server.policy.types import Bool, Enum
from annzarro.utils.host_words import is_desktop  # noqa: F401  (the one reader of the desktop flag; re-exported)

WRITE_KEY = "dataset.panel_sets.write"
OFFER_KEY = "dataset.panel_sets.offer_default"
WRITE_YAML = "server.dataset_panel_sets.write"
OFFER_YAML = "ui.defaults.offer_default_panel_set"
#: Most permissive first: the order ``restrict`` uses.
MODES = ("all", "admins", "off")
#: The Flask endpoints that change a dataset; the key gates them (``requires``).
WRITE_ENDPOINTS = ("dataset_panel_sets_save", "dataset_panel_sets_delete", "dataset_panel_sets_default")

def message(code: str) -> str:
    """The sentence of a refusal by this key (the core's, in the words of the web or of the desktop app)."""
    from annzarro.core.dataset_panel_sets import REFUSALS
    return REFUSALS[code]


# is_desktop: whether this server is the desktop app's own (the write-flag routes, the words, the quiet start); one reader for all


def _default_write(_config) -> str:
    return "off"        # the desktop app too: writing into a dataset is a choice (server.dataset_panel_sets.write: all)


declare(Key(
    name=WRITE_KEY, type=Enum(MODES, off=["off"], aliases={False: "off"}),   # an unquoted `off` in YAML is False
    default=_default_write, scope="server", combine="override",
    area="data", config_path=WRITE_YAML, client=False, routes=WRITE_ENDPOINTS,
    guide=policy_guide(WRITE_KEY, "deployment/admin.html"), label="Save panel sets into datasets",
    description="Whether users may save panel sets inside a dataset (in its uns/annzarro). Off by default, in the desktop "
                "app too. Turning this on lets AnnZarro change dataset files, which it otherwise "
                "never does. Know the risks: (1) every user allowed here writes with the server account's file permissions, "
                "whatever their own; (2) a dataset's default panel set is offered to everyone who opens it; (3) a save "
                "into an .h5ad file changes the file in place, and an interruption (a crash, a power cut, a full disk) at "
                "the wrong millisecond can leave the file's uns unreadable until annzarro store repair is run, with the "
                "expression data intact; on file systems that clone files (APFS, XFS with reflink, Btrfs) the file is "
                "replaced instead, which is safe but gives it a new owner and breaks hard links; on storage without file "
                "locking users are warned that an open elsewhere cannot be detected, and may still save; (4) a save while "
                "another program rewrites the same dataset can be lost, and files open in other programs may see the "
                "change late; (5) the dataset's server caches are rebuilt after a save; (6) backups and checksums of the "
                "dataset change. Admins limits saving to administrators; all allows every signed-in user who can open the "
                "dataset."))

declare(Key(
    name=OFFER_KEY, type=Bool(), default=True, scope="server", combine="restrict", area="data", config_path=OFFER_YAML,
    guide=policy_guide(OFFER_KEY, "deployment/admin.html"), label="Offer a dataset's default panel set",
    description="Whether the default panel set stored in a dataset is offered when the dataset opens (the user always "
                "decides; nothing opens by itself). Off keeps the stored sets listed in Load Panel Set but never offers "
                "one. On by default."))


# -- reading the setting ------------------------------------------------------------------

def configured_mode(config) -> Optional[str]:
    """What the operator set for ``server.dataset_panel_sets.write`` (YAML, ``--allow-dataset-writes``, environment); None
    when nobody did (the value the package ships is the default, not a decision)."""
    from annzarro.server.policy import config_lookup
    found, raw = config_lookup(config, WRITE_YAML)
    return str(raw).strip().lower() if found and raw is not None else None


def effective_mode(config, user: Optional[str] = None) -> str:
    """The mode that applies for ``user`` on a running app (the admin's overlay included), else from the configuration."""
    from flask import current_app, has_app_context
    if has_app_context():
        from annzarro.server.policy import engine
        try:
            return str(engine(current_app._get_current_object()).resolve_all(user, [WRITE_KEY])[WRITE_KEY].value)
        except KeyError:
            pass
    return configured_mode(config) or _default_write(config)


def refusal(mode: str, is_admin: bool, logged_in: bool) -> Optional[Tuple[str, str]]:
    """``(reason, message)`` when saving is not enabled for this requester, else None.

    ``admins`` names nobody where login is off; it is refused at start, and here it counts as ``off``."""
    if mode == "off":
        return "policy_off", message("policy_off")
    if mode == "admins" and not (logged_in and is_admin):
        return "admins_only", message("admins_only")
    return None


# -- start --------------------------------------------------------------------------------------

def check_config(config) -> Optional[str]:
    """The error that stops the server from starting, or None: ``admins`` needs login."""
    mode = configured_mode(config)
    if mode is not None and mode not in MODES:
        return f"{WRITE_YAML}: {mode!r} is not one of {', '.join(MODES)}."
    if mode == "admins" and not _auth_enabled(config):
        return f"{WRITE_YAML}: admins needs login (auth.enabled). Use all or off."
    return None


def _auth_enabled(config) -> bool:
    if "auth_enabled" in config:
        return bool(config.get("auth_enabled"))
    return bool((config.get("auth") or {}).get("enabled"))


def startup_warning(config, host: Optional[str] = None, port: Optional[int] = None) -> Optional[str]:
    """The warning printed once at start when saving is on and login is off; None otherwise (the desktop app prints nothing: its server is its own window's, so someone who set ``all`` there knows)."""
    mode = configured_mode(config) or _default_write(config)
    if mode == "off" or is_desktop() or _auth_enabled(config):
        return None
    host = host or config.get("host") or (config.get("server") or {}).get("host") or "127.0.0.1"
    port = port or config.get("port") or (config.get("server") or {}).get("port")
    from annzarro.server.permissions import LOCAL_HOSTS, is_shared
    reachable = host not in LOCAL_HOSTS or bool(is_shared(config))
    where = f"http://{host}:{port}" if port else f"http://{host}"
    who = ("This server has no login and is reachable from other computers, so anyone who can reach "
           if reachable else "This server has no login, so anyone who can reach ")
    return (f"WARNING: saving panel sets into datasets is ON ({WRITE_YAML}: {mode}).\n"
            f"  {who}{where} can write panel sets into the\n"
            f"  datasets it serves, with this account's file permissions. If the site may be shared, turn this off\n"
            f"  (remove --allow-dataset-writes, or set {WRITE_YAML}: off) or turn on login.")


def announce(config, host: Optional[str] = None, port: Optional[int] = None) -> Optional[str]:
    """Print ``startup_warning`` to stderr and the log, once; returns it."""
    import logging
    import sys
    text = startup_warning(config, host, port)
    if text:
        print(text, file=sys.stderr, flush=True)
        logging.getLogger(__name__).warning(text.replace("\n", " "))
    return text
