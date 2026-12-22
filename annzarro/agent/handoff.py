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
    Open the link in the default browser, on the person's running local AnnZarro (a server whose record is in their own
    state directory, process alive and theirs, data directory holding the dataset). With none, nothing is started:
    ``server`` is ``not_running`` and the note gives the address and the command. Only ``start`` (the person's word)
    starts one, for that one dataset: loopback, a free port the system chooses, no sign-in, a private folder under ``<state>/hand-off/`` holding one link
    to the dataset as its data directory, a stop after two hours without use. The link card is the consent.
    ``print_only`` decides the address and prints it: nothing is started, opened or probed.

``SET`` is anything ``--panel-set`` of ``annzarro export`` takes: a file, a name in the dataset, a share link or an
address. What goes into a link or a dataset is passed through ``clean_set``, which drops the places a set names (the
store's path and name, and every key of a view the page does not read), so a set written by an agent cannot leak a path into a link.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import socket
import stat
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
from annzarro.utils import private_files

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


def _tail(dataset: str, panel_set, data_dir: Optional[str], dataset_path: Optional[str] = None) -> str:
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
    tail = ("?" + urllib.parse.urlencode({"dataset_path": dataset_path if dataset_path is not None else _dataset_path(dataset, data_dir)})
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

#: Minutes without a request after which a hand-off server stops (a chosen value, not measured).
IDLE_STOP_MIN = 120
HAND_OFF = "hand-off"
WILDCARD = ("0.0.0.0", "::", "")


def _probe_host(host: str) -> str:
    return "127.0.0.1" if host in WILDCARD else host


def _healthy(host: str, port: int) -> bool:
    """Whether an AnnZarro answers its health probe on the loopback ``host:port``. Never enough to call it yours."""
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


def _real(dataset: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(dataset)))


def _folder(real: str) -> str:
    """The folder of the hand-off server of one dataset: ``<state>/hand-off/<id>``; its own state directory."""
    from annzarro.utils import paths
    return str(paths.user_state_dir() / HAND_OFF / hashlib.sha256(real.encode("utf-8", "surrogateescape")).hexdigest()[:16])


def _data_folder(folder: str) -> str:
    return os.path.join(folder, "data")


def _link_name(real: str) -> str:
    return os.path.basename(real.rstrip(os.sep)) or "dataset"


def _yours(state_dir: str) -> Optional[Dict[str, Any]]:
    """The server of yours that runs from ``state_dir``, or ``None``.

    Yours means: its record is in your own state directory (a file of yours), its process is alive and is yours, it is the
    process that listens on the recorded port, and it answers there. A health answer alone never counts: another user's
    AnnZarro, or any program, can give it. (With agents on and login off, the run file would be a stronger proof: open.)
    """
    from annzarro.utils import server_record
    record = server_record.read(state_dir)
    if record is None or not server_record.process_is_mine(record["pid"]):
        return None
    if server_record.listens_on(record["pid"], record["port"]) is False:
        return None
    if record["host"] not in LOOPBACK + WILDCARD or not _healthy(record["host"], record["port"]):
        return None
    return record


def _running(dataset: str, real: Optional[str]) -> Optional[Dict[str, Any]]:
    """``{"port", "data_dir", "dataset_path", "own"}`` of your running server that holds ``dataset``, else ``None``."""
    from annzarro.utils import paths
    if real is None:
        return None
    record = _yours(str(paths.user_state_dir()))
    if record is not None and _inside(dataset, record["data_dir"]):
        return {"port": record["port"], "data_dir": record["data_dir"], "dataset_path": None, "own": True}
    folder = _folder(real)
    record = _yours(folder)
    link = os.path.join(_data_folder(folder), _link_name(real))
    if (record is not None and os.path.realpath(record["data_dir"]) == os.path.realpath(_data_folder(folder))
            and os.path.islink(link) and os.path.realpath(link) == real):
        return {"port": record["port"], "data_dir": record["data_dir"], "dataset_path": _link_name(real), "own": False}
    return None


def _private_folder(path: str) -> None:
    """Create ``path`` (and its parents below ``hand-off``) as a folder of yours, mode 0700, or refuse."""
    private_files.makedirs(path)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or (hasattr(os, "getuid") and st.st_uid != os.getuid()):
        raise HandoffError(f"{path} is not a folder of yours; remove it or move your state directory (--state-dir).")
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)


def _child_environment(real: str) -> Dict[str, str]:
    """What the hand-off server runs with: none of your configuration, and the limits set where nothing can undo them.

    Environment values rank above every configuration file, so a site file or a user file cannot widen it. All other
    ``ANNZARRO_*`` variables are left out (a variable such as ``ANNZARRO_SERVER_DATASET_PANEL_SETS_WRITE`` would
    reach a server that has no sign-in), the one setting that writes is pinned ``off``, and the user configuration file is made unfindable.
    """
    keep = ("ANNZARRO_EXIT_WITH_PARENT", "ANNZARRO_HEADLESS")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_") or k in keep}
    folder = _folder(real)
    env.update({
        "ANNZARRO_SERVER_ARBITRARY_PATHS": "none",            # nothing but the data directory and the one allowed path
        "ANNZARRO_SERVER_ALLOWED_DIRS": real,                 # the dataset itself, not its folder
        "ANNZARRO_SERVER_IDLE_STOP_MIN": str(IDLE_STOP_MIN),
        "ANNZARRO_AGENT_CONNECTIONS": "false",
        "ANNZARRO_SERVER_CORS_ENABLED": "false",              # a site file's `cors_enabled: true` would open /api to every origin of a server with no sign-in
        "ANNZARRO_SERVER_DATASET_PANEL_SETS_WRITE": "off",    # no sign-in: nobody who reaches the port may write sets into the folder (L19)
        "XDG_CONFIG_HOME": os.path.join(folder, "no-user-config"),
    })
    return env


OPEN_PREFIX = "open-"
OPEN_KEEP_S = 600


def _redirect_file(url: str) -> str:
    """A file for the browser to open instead of the link (M2-CONTRACT 3h item 4, L21): ``<state>/hand-off/open-<16 hex>.html``, created
    exclusively with mode 0600 in a folder of yours, a fixed page that sends the browser on to ``url``. The link is then in no program's
    argument list (``ps`` shows the set to every user of the machine) and a link over the operating system's argument limit opens. Files
    older than ten minutes are removed here. Returns the file's ``file://`` address."""
    from html import escape
    from pathlib import Path
    from annzarro.utils import paths
    folder = os.path.join(str(paths.user_state_dir()), HAND_OFF)
    _private_folder(folder)
    for name in os.listdir(folder):
        old = os.path.join(folder, name)
        if name.startswith(OPEN_PREFIX) and name.endswith(".html"):
            try:
                if time.time() - os.lstat(old).st_mtime > OPEN_KEEP_S:
                    os.unlink(old)
            except OSError:
                pass
    target = escape(url, quote=True)
    page = ('<!doctype html><html><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f'<meta http-equiv="refresh" content="0; url={target}"><title>AnnZarro</title></head>'
            f'<body><p><a href="{target}">Open AnnZarro</a></p></body></html>')
    path = os.path.join(folder, f"{OPEN_PREFIX}{secrets.token_hex(8)}.html")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(page)
    return Path(path).as_uri()


def _start(dataset: str, port: int) -> Dict[str, Any]:
    """Start the one-dataset server of ``dataset`` (loopback, no sign-in, ends after ``IDLE_STOP_MIN``); its record."""
    real = _real(dataset)
    if "," in real:
        raise HandoffError("A dataset whose path holds a comma cannot be handed over by a started server; "
                           "start your own AnnZarro with that folder as its data directory.")
    folder, data = _folder(real), _data_folder(_folder(real))
    for path in (os.path.dirname(folder), folder, data):
        _private_folder(path)
    link = os.path.join(data, _link_name(real))
    if os.path.islink(link) and os.path.realpath(link) != real:
        os.unlink(link)
    if not os.path.lexists(link):
        os.symlink(real, link)
    command = [sys.executable, "-m", "annzarro.cli", "start", "--detach", "--no-browser", "--host", "127.0.0.1",
               "--port", str(port), "--data-dir", data, "--state-dir", folder, "--idle-stop", str(IDLE_STOP_MIN)]
    from annzarro.server.server import DETACH_WAIT_S
    limit = DETACH_WAIT_S + START_TIMEOUT_S             # the command waits so long for its server, and starts itself before that
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                env=_child_environment(real), cwd=folder, timeout=limit, check=False)
    except subprocess.TimeoutExpired:
        raise HandoffError(f"AnnZarro did not start within {limit:.0f} seconds.") from None
    if result.returncode != 0:
        raise HandoffError("AnnZarro could not be started: " + result.stderr.decode("utf-8", "replace").strip()[-300:])
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        found = _running(dataset, real)
        if found:
            return found
        time.sleep(0.5)
    raise HandoffError(f"AnnZarro was started on port {port} but did not answer within {START_TIMEOUT_S:.0f} seconds.")


def open_in_browser(dataset, panel_set, *, print_only: bool = False, start: bool = False,
                    config_path: Optional[str] = None) -> Dict[str, Any]:
    """Open ``panel_set`` on ``dataset`` in the default browser; ``{"url", "server", "browser_opened", "note"}``.

    ``server`` is

    * ``running``: your own AnnZarro holds the dataset (see ``_yours``: its record is in your state directory, the process
      is alive and yours), or the one-dataset server an earlier ``start`` made and that still runs;
    * ``not_running``: none is, and ``start`` was not given. Nothing is started and no window opens; ``url`` is the
      address that would be used and ``note`` says how to go on;
    * ``started`` (only with ``start``): this call started one on ``127.0.0.1`` for this one dataset, with no sign-in,
      a private folder under ``<state>/hand-off/`` that holds one link to the dataset as its data directory, and a stop
      after ``IDLE_STOP_MIN`` minutes without use;
    * ``would_start`` (``print_only``): what ``start`` would do. Nothing is started, opened or probed.
    """
    dataset = str(dataset)
    server = _config(config_path)
    configured_port = int(server.get("port") or 8000)
    if remote.is_remote_path(dataset):
        raise HandoffError("A remote dataset cannot be opened from here: give the link (--base) of the server that holds it.")
    real = _real(dataset)
    found = _running(dataset, real)
    if found:
        state, port = "running", found["port"]
        path = found["dataset_path"] if found["dataset_path"] is not None else _dataset_path(dataset, found["data_dir"])
        note = ("Your running AnnZarro holds this dataset." if found["own"] else
                "The AnnZarro started earlier for this one dataset is still running. It has no sign-in: other users of this "
                f"machine can open it and see the dataset. It stops after {IDLE_STOP_MIN // 60} hours without use, or now with: "
                f"annzarro stop --state-dir {_folder(real)}")
    else:
        state = "would_start" if print_only else ("started" if start else "not_running")
        port, path = configured_port, _link_name(real)
        command = "annzarro panel-sets open DATASET SET --start"
        note = {"would_start": f"No AnnZarro of yours that holds this dataset is running. With --start one would be started on "
                               "127.0.0.1, on a free port chosen when it starts, for this one dataset, without sign-in.",
                "not_running": f"No AnnZarro of yours that holds this dataset is running, so nothing was opened. Start yours with "
                               f"this dataset in its data directory, or have one started for this one dataset (no sign-in, "
                               f"stops after {IDLE_STOP_MIN // 60} hours without use) with: {command}. The port in the address above is the configured one; a started server uses a free port chosen when it starts.",
                "started": ""}[state]
        if state == "started":
            began = _start(dataset, _pick_port("127.0.0.1", 0))   # a free port the system chooses, never the configured one (M2-CONTRACT 3h item 4)
            port = began["port"]
            note = (f"Started AnnZarro on 127.0.0.1:{port} for this one dataset. It has no sign-in: other users of this machine "
                    f"can open it and see the dataset. It stops after {IDLE_STOP_MIN // 60} hours without use, or now with: "
                    f"annzarro stop --state-dir {_folder(real)}")
    url = _join(f"http://127.0.0.1:{port}/", _tail(dataset, panel_set, None, dataset_path=path))
    opened = False
    if state in ("running", "started") and not print_only:
        import webbrowser
        page = _redirect_file(url)
        opened = bool(webbrowser.open(page))   # the file, not the link: no link in any argument list (L21)
        if not opened:  # the browser did not take it: it goes now, as the owner key's file does
            note += " The browser did not open the address: open the address above yourself."
            try:
                os.unlink(urllib.request.url2pathname(urllib.parse.urlsplit(page).path))
            except OSError:
                pass
    return {"url": url, "server": state, "browser_opened": opened, "note": note}


open = open_in_browser     # the name of the command; the builtin is not used in this module


# ---- command line ----------------------------------------------------------------------------

def add_parsers(sub, overrides=None) -> None:
    """Register ``link``, ``save`` and ``open`` on the ``panel-sets`` sub-parsers ``sub``."""
    def common(p):
        p.add_argument("dataset", metavar="DATASET", help="The dataset the panel set is for (a zarr store or an .h5ad file)")
        p.add_argument("panel_set", metavar="SET",
                       help="The panel set: a file, a name stored in the dataset, a share link or an address "
                            "(as --panel-set of `annzarro export`)")
        p.add_argument("--config", default=None, help="Configuration file (its data directory and port)")
        p.add_argument("--json", action="store_true", help="Print the result as JSON")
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
                       description="Open the link in the default browser on your running local AnnZarro, when its data "
                                   "directory holds DATASET. Without one, nothing is started: the address it would use and the "
                                   "command to go on are printed (exit 0). With --start, one is started for this one dataset "
                                   "(loopback, no sign-in, stops after 2 hours without use). The link card asks you to Open or "
                                   "Cancel. --print only prints the address.")
    common(p)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--print", dest="print_only", action="store_true",
                      help="Print the address that would be opened; start and open nothing")
    mode.add_argument("--start", action="store_true",
                      help="Start an AnnZarro for this one dataset when none of yours holds it (127.0.0.1, no sign-in, "
                           "stops after 2 hours without use). Only with the user's word")
    p.set_defaults(func=_open_command)


def _link_command(args) -> int:
    try:
        address = link(args.dataset, args.panel_set, base=args.base, config_path=args.config)
        print(json.dumps({"link": address}, ensure_ascii=False) if args.json else address)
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
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
        return 0
    print(f"Saved panel set {json.dumps(out['name'], ensure_ascii=False)} in {args.dataset} "
          f"(key {json.dumps(out['key'])}, {out['bytes']:,} bytes, {'created' if out['created'] else 'replaced'}"
          + (f", default {json.dumps(out['default'])}" if out["default"] else ", no default") + ").")
    return 0


def _open_command(args) -> int:
    try:
        out = open_in_browser(args.dataset, args.panel_set, print_only=args.print_only, start=args.start,
                              config_path=args.config)
    except ExportError as exc:
        print(f"annzarro panel-sets open: {exc}", file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"annzarro panel-sets open: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
        return 0
    print(out["url"])
    print(out["note"], file=sys.stderr)
    if out["server"] in ("running", "started") and not out["browser_opened"]:
        print("No browser could be opened; use the address above.", file=sys.stderr)
    return 0
