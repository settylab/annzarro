"""Hand a panel set to the person: ``panel-sets link``, ``save`` and ``open`` (design: agents, 1e).

``link``
    The address that opens ``SET`` on ``DATASET``: ``?dataset_path=...#view=z1....`` (with ``base``, the whole
    address). Opening it shows the link card; nothing happens until the person chooses **Open**.
``save``
    Store ``SET`` in the dataset (``uns/annzarro/panel_sets``) through ``dataset_panel_sets.save_set``: the same
    cleaning, limits and atomic write as **Save in dataset**. The person's own command acts as the owner of the file,
    so it does not consult ``dataset.panel_sets.write``, which says what a site lets its visitors do. A name that is
    taken is refused unless ``overwrite``.
``open``
    Open the link in the default browser, on the person's running local AnnZarro when its data directory holds the
    dataset, else on one it starts (loopback only, its own state directory, the dataset's folder as data directory).
    The link card is the consent. ``print_only`` decides the address and prints it: nothing is started or opened.

``SET`` is anything ``--panel-set`` of ``annzarro export`` takes: a file, a name in the dataset, a share link or an
address. What goes into a link or a dataset is passed through ``clean_set``, which drops the places a set names (the
store's path and name), so a set written by an agent cannot leak a path into a link.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

from annzarro.core import dataset_panel_sets, remote
from annzarro.headless import sources
from annzarro.headless.errors import ExportError, InputError
from annzarro.headless.recipe import encode_view_payload

__all__ = ["HandoffError", "link", "save", "open", "open_in_browser", "add_parsers"]

#: The longest link the page takes (``MAX_LINK_CHARS`` of ``static/js/utils/portable-link.js``).
MAX_LINK_CHARS = 1_000_000
LOOPBACK = ("127.0.0.1", "localhost", "::1")
HEALTH = "/api/v1/health"
START_TIMEOUT_S = 30.0


class HandoffError(InputError):
    """The hand-off cannot go ahead; the message says what to do. ``reason`` is a short code when a write refused."""

    def __init__(self, message: str, reason: Optional[str] = None):
        super().__init__(message)
        self.reason = reason


def _config(config_path: Optional[str]) -> Dict[str, Any]:
    from annzarro.cli import load_config
    return (load_config(config_path=config_path, env="production", exit_on_invalid=False).get("server") or {})


def _resolved(dataset, panel_set) -> Dict[str, Any]:
    if panel_set is None or (isinstance(panel_set, str) and not panel_set.strip()):
        raise HandoffError("Name the panel set: a file, a name stored in the dataset, or a share link.")
    try:
        return sources.resolve_panel_set(panel_set, str(dataset)).document
    except InputError as exc:
        raise HandoffError(str(exc)) from exc


def _dataset_path(dataset: str, data_dir: Optional[str]) -> str:
    """What ``dataset_path`` of a link says: the path inside the data directory when it is inside, else absolute."""
    if remote.is_remote_path(dataset):
        return dataset
    real = os.path.realpath(os.path.abspath(os.path.expanduser(dataset)))
    if data_dir:
        root = os.path.realpath(os.path.expanduser(data_dir))
        if real == root or real.startswith(root.rstrip(os.sep) + os.sep):
            return os.path.relpath(real, root)
    return real


def _tail(dataset: str, panel_set, data_dir: Optional[str]) -> str:
    document = _resolved(dataset, panel_set)
    try:
        cleaned = dataset_panel_sets.clean_set(document, "set")
    except dataset_panel_sets.PanelSetError as exc:
        raise HandoffError(exc.message, exc.reason) from exc
    if not isinstance(cleaned.get("view"), dict):
        raise HandoffError("This panel set has no view (it was saved before views existed), so it cannot be a link. "
                           "Open it in AnnZarro and save it again.")
    view = cleaned["view"]
    if cleaned.get("description") and not view.get("description"):
        # the link carries the words in the view, the only place it has for them (design D2a): the set's own text is the authoring form
        view = {**view, "description": cleaned["description"]}
    tail = ("?" + urllib.parse.urlencode({"dataset_path": _dataset_path(dataset, data_dir)})
            + "#view=" + encode_view_payload(view))
    if len(tail) > MAX_LINK_CHARS:
        raise HandoffError(f"The link would be {len(tail):,} characters; the page takes {MAX_LINK_CHARS:,}. "
                           "Give the person the panel set file, or save it in the dataset, instead.")
    return tail


def _join(base: Optional[str], tail: str) -> str:
    if not base:
        return tail
    parts = urllib.parse.urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or parts.fragment:
        raise HandoffError("--base must be an http:// or https:// address without a query or a #fragment, "
                           "for example https://annzarro.example.org/")
    return base.rstrip("/") + "/" + tail


def link(dataset, panel_set, *, base: Optional[str] = None, config_path: Optional[str] = None) -> str:
    """The link that opens ``panel_set`` on ``dataset``: ``?dataset_path=...#view=...``, or with ``base`` the whole address.

    Args:
        dataset: The dataset the set is for (its path inside the configured data directory goes into the link; with
            ``base`` it must be inside that directory).
        panel_set: A file, a name stored in the dataset, a share link or an address.
        base: The address of the server the person uses, e.g. ``https://annzarro.example.org/``.
        config_path: A configuration file, for the data directory the path is taken relative to.

    Raises:
        HandoffError: The set cannot be found or read, has no view, the link would be too long, or ``base`` is given
            and the dataset is outside the configured data directory.
    """
    data_dir = _config(config_path).get("data_dir")
    if base and not remote.is_remote_path(str(dataset)) and not _inside(str(dataset), data_dir):
        # a link for another server must not carry a path of this machine (user name, folder layout), and it would not open there
        raise HandoffError("With --base the dataset must be inside the data directory of the configuration (server.data_dir), "
                           "so that the link names it by a path the server can read: a path of this computer would be "
                           "published in the address and would not open on a remote server. Set the data directory with "
                           "--config, or leave out --base to get a link for your own AnnZarro.")
    return _join(base, _tail(str(dataset), panel_set, data_dir))


def save(dataset, panel_set, name: str, *, default: bool = False, overwrite: bool = False,
         state_dir: Optional[str] = None) -> Dict[str, Any]:
    """Store ``panel_set`` in ``dataset`` as ``name``; ``{"key", "created", "default", "bytes", "name"}``.

    Args:
        dataset: A local zarr directory or .h5ad file.
        panel_set: A file, a name stored in the dataset, a share link or an address.
        name: The name it is stored under (the set's own name is replaced by it).
        default: Make it the dataset's default set (offered when the dataset opens).
        overwrite: Replace a set of that name; otherwise a taken name is refused.
        state_dir: The server's state directory, so the write takes the same lock as a running server.

    Raises:
        HandoffError: ``reason`` ``exists`` for a taken name, or the code of any other refusal (``read_only``, ``in_use``, ...).
    """
    document = _resolved(dataset, panel_set)
    try:
        written = dataset_panel_sets.save_set(str(dataset), name, document, overwrite=overwrite,
                                              default=True if default else None, state_dir=state_dir)
    except dataset_panel_sets.PanelSetError as exc:
        raise HandoffError(exc.message, exc.reason) from exc
    return {**written, "name": name}


# ---- open ------------------------------------------------------------------------------------

def _probe_host(host: str) -> str:
    return "127.0.0.1" if host in ("", "0.0.0.0", "::") else host


def _healthy(host: str, port: int) -> bool:
    """Whether an AnnZarro answers its health probe on the loopback ``host:port``."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{_probe_host(host)}:{port}{HEALTH}", timeout=2) as response:
            return json.loads(response.read(4096).decode("utf-8", "replace")).get("status") == "ok"
    except (OSError, ValueError, urllib.error.URLError):
        return False


def _free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((_probe_host(host), port))
        except OSError:
            return False
    return True


def _pick_port(host: str, preferred: int) -> int:
    if preferred and _free(host, preferred):
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((_probe_host(host), 0))
        return sock.getsockname()[1]


def _inside(path: str, data_dir: Optional[str]) -> bool:
    if not data_dir or remote.is_remote_path(path):
        return False
    real = os.path.realpath(os.path.abspath(os.path.expanduser(path)))
    root = os.path.realpath(os.path.expanduser(data_dir))
    return real.startswith(root.rstrip(os.sep) + os.sep)


def _state_dir() -> str:
    from annzarro.utils import paths
    return str(paths.user_state_dir() / "hand-off")


def _start(dataset: str, port: int, config_path: Optional[str]) -> None:
    folder = os.path.dirname(os.path.realpath(os.path.abspath(os.path.expanduser(dataset))))
    command = [sys.executable, "-m", "annzarro.cli", "start", "--detach", "--no-browser", "--host", "127.0.0.1",
               "--port", str(port), "--data-dir", folder, "--state-dir", _state_dir()]
    if config_path:
        command += ["--config", os.path.abspath(os.path.expanduser(config_path))]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            timeout=START_TIMEOUT_S, check=False)
    if result.returncode != 0:
        raise HandoffError("AnnZarro could not be started: " + result.stderr.decode("utf-8", "replace").strip()[-300:])
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        if _healthy("127.0.0.1", port):
            return
        time.sleep(0.5)
    raise HandoffError(f"AnnZarro was started on port {port} but did not answer within {START_TIMEOUT_S:.0f} seconds.")


def open_in_browser(dataset, panel_set, *, print_only: bool = False, config_path: Optional[str] = None) -> Dict[str, Any]:
    """Open ``panel_set`` on ``dataset`` in the default browser; ``{"url", "server", "browser_opened", "note"}``.

    ``server`` is ``running`` (the person's own AnnZarro, whose data directory holds the dataset), ``started`` (one
    this call started, on loopback, with the dataset's folder as data directory and a state directory of its own,
    ``<state>/hand-off``; stop it with ``annzarro stop --state-dir`` of that folder) or, with ``print_only``,
    ``would_start``. ``print_only`` starts and opens nothing.
    """
    dataset = str(dataset)
    server = _config(config_path)
    host, configured_port, data_dir = server.get("host") or "127.0.0.1", int(server.get("port") or 8000), server.get("data_dir")
    running = host in LOOPBACK + ("0.0.0.0", "::", "") and _inside(dataset, data_dir) and _healthy(host, configured_port)
    if running:
        state, port, root = "running", configured_port, data_dir
        shown_host = _probe_host(host)
    else:
        state, port = ("would_start" if print_only else "started"), _pick_port("127.0.0.1", configured_port)
        root = os.path.dirname(os.path.realpath(os.path.abspath(os.path.expanduser(dataset)))) if not remote.is_remote_path(dataset) else None
        shown_host = "127.0.0.1"
    if root is None:
        raise HandoffError("A remote dataset cannot be opened from here: give the link (--base) of the server that holds it.")
    url = _join(f"http://{shown_host}:{port}/", _tail(dataset, panel_set, root))
    note = {"running": "Your running AnnZarro holds this dataset.",
            "would_start": f"No AnnZarro that holds this dataset is running: one would be started on 127.0.0.1:{port}, "
                           "with the dataset's folder as its data directory.",
            "started": f"Started AnnZarro on 127.0.0.1:{port} with the dataset's folder as its data directory; "
                       f"stop it with: annzarro stop --state-dir {_state_dir()}"}[state]
    if state == "started":
        _start(dataset, port, config_path)
    opened = False
    if not print_only:
        import webbrowser
        opened = bool(webbrowser.open(url))
    return {"url": url, "server": state, "browser_opened": opened, "note": note}


open = open_in_browser     # the name of the command; the builtin is not used in this module


# ---- command line ----------------------------------------------------------------------------

def add_parsers(sub, overrides=None) -> None:
    """Register ``link``, ``save`` and ``open`` on the ``panel-sets`` sub-parsers ``sub``."""
    def common(p):
        p.add_argument("dataset", help="The dataset the panel set is for (a zarr store or an .h5ad file)")
        p.add_argument("panel_set", metavar="SET",
                       help="The panel set: a file, a name stored in the dataset, a share link or an address "
                            "(as --panel-set of `annzarro export`)")
        p.add_argument("--config", default=None, help="Configuration file (its data directory and port)")
    p = sub.add_parser("link", help="Print the link that opens a panel set on a dataset",
                       description="Print ?dataset_path=...#view=... for SET on DATASET (the person opens it and decides on "
                                   "the link card). With --base, the whole address.")
    common(p)
    p.add_argument("--base", default=None, metavar="URL", help="The server's address, e.g. https://annzarro.example.org/")
    p.set_defaults(func=_link_command)
    p = sub.add_parser("save", help="Store a panel set in the dataset itself",
                       description="Store SET in DATASET (uns/annzarro/panel_sets) as Save in dataset does: same cleaning, "
                                   "limits and atomic write. You are acting as the owner of the file, so the server "
                                   "setting dataset.panel_sets.write does not apply. Refuses a name that exists unless "
                                   "--overwrite.")
    common(p)
    p.add_argument("--name", required=True, help="The name to store it under")
    p.add_argument("--default", action="store_true", help="Make it the dataset's default set (offered when it opens)")
    p.add_argument("--overwrite", action="store_true", help="Replace a set of that name")
    p.add_argument("--state-dir", default=None, metavar="DIR",
                   help="The server's state directory (server.state_dir), so the write takes the same lock as the server")
    p.set_defaults(func=_save_command)
    p = sub.add_parser("open", help="Open a panel set on a dataset in the default browser",
                       description="Use your running local AnnZarro if its data directory holds DATASET, else start one "
                                   "(loopback only), and open the link in the default browser. The link card asks you to "
                                   "Open or Cancel. --print only prints the address.")
    common(p)
    p.add_argument("--print", dest="print_only", action="store_true",
                   help="Print the address that would be opened; start and open nothing")
    p.set_defaults(func=_open_command)


def _link_command(args) -> int:
    try:
        print(link(args.dataset, args.panel_set, base=args.base, config_path=args.config))
    except ExportError as exc:
        print(f"annzarro panel-sets link: {exc}", file=sys.stderr)
        return 2
    return 0


def _save_command(args) -> int:
    try:
        out = save(args.dataset, args.panel_set, args.name, default=args.default, overwrite=args.overwrite,
                   state_dir=args.state_dir)
    except HandoffError as exc:
        hint = " Use --overwrite to replace it." if exc.reason == "exists" else ""
        print(f"annzarro panel-sets save: {exc}{hint}", file=sys.stderr)
        return 2
    print(f"Saved panel set {json.dumps(out['name'], ensure_ascii=False)} in {args.dataset} "
          f"(key {json.dumps(out['key'])}, {out['bytes']:,} bytes, {'created' if out['created'] else 'replaced'}"
          + (f", default {json.dumps(out['default'])}" if out["default"] else ", no default") + ").")
    return 0


def _open_command(args) -> int:
    try:
        out = open_in_browser(args.dataset, args.panel_set, print_only=args.print_only, config_path=args.config)
    except ExportError as exc:
        print(f"annzarro panel-sets open: {exc}", file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"annzarro panel-sets open: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(out["url"])
    print(out["note"], file=sys.stderr)
    if not args.print_only and not out["browser_opened"]:
        print("No browser could be opened; use the address above.", file=sys.stderr)
    return 0
