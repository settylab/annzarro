"""``--app``: find the desktop app of this user (M3-CONTRACT 10.4).

The app's address changes with each start, so it writes ``~/.annzarro/agent-endpoint.json`` (server/agent/desktop.py):
``{"instance", "state_dir", "pid", "started"}``. The file holds no address and no secret; it names the state directory, and from there
everything is ``--local``'s: the run file's checks, the address dialled as written, the two-way proof. Whatever is wrong with the file,
or with there being a run file, is one sentence, and nothing is sent.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from annzarro.agent.bridge import local
from annzarro.utils import process

NOT_RUNNING = "The AnnZarro app is not running, or it was started by another user."


def _not_writable_by_others(directory: Path) -> None:
    """``~/.annzarro`` must be the user's and not writable by group or others (0755 is fine; the server's rule)."""
    st = directory.stat()
    if not hasattr(os, "getuid"):
        return local._closed_on_windows(directory, writing=True)
    if st.st_uid != os.getuid() or st.st_mode & 0o022:
        raise PermissionError(str(directory))


def read_endpoint(instance: Optional[str] = None) -> local.RunFile:
    """The run file of the running app, found through its endpoint file (``instance``: the id or a prefix, when the user named one)."""
    prefix = local.normalise_instance(instance) if instance else None
    path = Path.home() / ".annzarro" / "agent-endpoint.json"
    try:
        _not_writable_by_others(path.parent)
        local._private(path, False)
        data = json.loads(path.read_text(encoding="utf-8"))
        found, state = str(data["instance"]), data["state_dir"]
        ok = local._INSTANCE.match(found) and isinstance(state, str) and (prefix is None or found.startswith(prefix))
        runs = process.alive(data.get("pid"), data.get("started"))
    except (OSError, ValueError, KeyError, TypeError):
        raise local.LocalError(NOT_RUNNING) from None
    if not ok or not runs:
        raise local.LocalError(ok and local.elsewhere(data.get("host")) or NOT_RUNNING)
    try:
        return local.read_run_file(state, found)
    except local.NotClosed:
        raise
    except local.LocalError as error:
        if str(error).startswith(local.NOT_TRUSTED[:40]):
            raise                                    # the file is there: it names an address this command does not dial
        raise local.LocalError(NOT_RUNNING) from None


def state_dir_of(run: local.RunFile) -> str:
    return str(run.path.parent.parent)
