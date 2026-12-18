"""The desktop app's part of the agent interface (M3-CONTRACT 10), added only where agents are on **and** the server is the app's
(``reach.desktop()``): on every other server none of this exists.

``GET <root>/agent/lane``
    The lane-host document: a page with no interface that runs M2's drawing lane, which the app loads in a window nobody sees. Behind
    ``page_guard``, framed by nobody, and it calls nobody but this server.

``~/.annzarro/agent-endpoint.json``
    The app's address changes with each start, so it says where to look: ``{"instance", "state_dir", "pid", "started"}``. It holds no
    address and no secret; the run file of that state directory is the only source of an address (amendment 4). ``annzarro agent
    connect --app`` reads it (agent/bridge/app.py).
"""
from __future__ import annotations

import atexit
import json
import logging
import os
import socket
from datetime import datetime, timezone
from pathlib import Path

from flask import make_response, render_template

from annzarro.server.policy import csp
from annzarro.utils import process
from . import guard, owner
from .instance import state_dir
from annzarro.utils import private_files

logger = logging.getLogger(__name__)

ROUTE = "/agent/lane"
ENDPOINT_FILE = "agent-endpoint.json"


def _lane():
    # the page's import map, as on the app page (static_versions.py), admitted by its hash: a stage frame this document fills with
    # `srcdoc` inherits this policy, and its own copy of the map must run
    from annzarro.server import static_versions
    import_map = static_versions.import_map_text()
    response = make_response(render_template("agent_lane.html", import_map=import_map))
    policy = csp.stage_policy(static_versions.csp_hash(import_map) if import_map else None)
    response.headers["Content-Security-Policy"] = f"{policy}; frame-ancestors 'none'"
    response.headers["Cache-Control"] = "no-store"
    return response


def add_to(bp, config, instance) -> None:
    bp.add_url_rule(ROUTE, "lane", guard.page_guard(_lane), methods=["GET"])
    problem = write_endpoint(instance, str(state_dir(config).resolve()))
    if problem:
        logger.warning("Agents: %s was not written: %s.", ENDPOINT_FILE, problem)
    else:
        stop_cleanly(instance)


def endpoint_path() -> Path:
    return Path.home() / ".annzarro" / ENDPOINT_FILE


def _directory_problem(directory: Path):
    """Why the file may not be written into ``directory``. It is created 0700 when absent; permissions are never changed. 0755 is fine:
    the file holds no secret and is 0600 itself."""
    private_files.makedirs(directory)
    if not hasattr(os, "getuid"):
        return None          # Windows has no such modes
    st = directory.stat()
    if st.st_uid != os.getuid():
        return f"{directory} is owned by another user"
    if st.st_mode & 0o022:
        return f"{directory} can be written by group or others (mode {st.st_mode & 0o777:04o})"
    return None


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_endpoint(instance: str, state: str):
    """Write the endpoint file, created exclusively, mode 0600. A file of a stopped server (or of this instance) is replaced; one of
    another running server is left alone (chosen: the first one running is the one ``--app`` reaches). Returns None, or the problem."""
    path = endpoint_path()
    record = {"instance": instance, "state_dir": state, "pid": os.getpid(), "started": datetime.now(timezone.utc).isoformat(),
              "machine": process.machine_id(), "host": socket.gethostname()}
    try:
        problem = _directory_problem(path.parent)
        if problem:
            return problem
        if os.path.lexists(path):
            held = _read(path)
            if held.get("instance") != instance and held.get("pid") != os.getpid() and process.alive(held.get("pid"), held.get("started")):
                return f"it names another running AnnZarro (process {held.get('pid')})"
            os.unlink(path)
        descriptor = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
    except OSError as error:
        return str(error)
    return None


def remove_endpoint(instance: str, path: Path = None) -> None:
    """A clean stop: the file goes when it still names this instance."""
    path = path or endpoint_path()
    if _read(path).get("instance") == instance:
        try:
            os.unlink(path)
        except OSError:
            pass


def stop_cleanly(instance: str) -> None:
    """Remove the file at exit. The app stops its server with SIGTERM, which is made an ordinary exit."""
    atexit.register(remove_endpoint, instance, endpoint_path())
    process.exit_on_sigterm()
