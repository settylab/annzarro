"""
Keep a shared server's file access inside its data directory
------------------------------------------------------------

Every dataset route takes a filesystem path from the request
(``?dataset_path=``, ``/datasets/<path>``, ``?dir=``, ``directories/list?path=``)
and hands it straight to a reader. On a laptop that is the point: the user
browses their own disk. On a shared server it means anyone who can log in --
or anyone at all, with login disabled -- can list any directory and open any
``.zarr``/``.h5ad`` the server process can read.

So when the server is *hosted* -- login enabled, or listening beyond
localhost -- every local path in a request must resolve (``realpath``, so
``..`` and symlinks are followed to where they really lead) inside one of the
allowed roots: ``data_dir`` plus any ``allowed_dirs`` from the configuration.
Anything else is refused with a 403 (after the login check, and without
naming the roots: absolute server paths stay in the server log).

Who may open a path OUTSIDE those roots is ``server.arbitrary_paths``
(``may_open_any_path``):

* ``admins`` (default): admins of a shared server with login, every such
  open logged with the admin's name; other users never. On a local
  single-user server (localhost, login disabled: a laptop, the desktop app)
  its one user, who owns the machine and its files anyway.
* ``local-only``: only that local single-user; on a shared server nobody, admins
  included.
* ``none``: nobody, local servers included (the lock-down setting).

Remote stores (a scheme in ``core.remote.REMOTE_SCHEMES``: ``s3://``,
``gs://``, ``gcs://``, ``http(s)://``) are not local paths and are left alone
here; they get their own allowlist elsewhere. Any other ``scheme://`` string
(``file://``, ``ftp://``) is checked like a local path, so it is refused.
"""

import logging
import os

from flask import current_app, g, has_request_context, jsonify, request

from ..core import store_confine
from ..core.remote import is_remote_path

from .permissions import is_shared
from annzarro.utils.paths import default_data_dir
from annzarro.utils.host_words import hw, webonly

logger = logging.getLogger(__name__)

#: What stands in for a name that a restricted user is never shown, in the data directory: the same for all of them.
NO_NAME = ".not-a-shown-name"

#: Query parameters that carry a dataset or directory path on every route.
PATH_ARGS = ("dataset_path", "dataset_id", "dir")

#: Endpoints whose ``path`` argument is a filesystem directory. Elsewhere
#: (``data/by_path``) ``path`` names an array INSIDE a dataset, not a file.
DIRECTORY_PATH_ENDPOINTS = ("list_directory",)

#: Endpoints whose ``path`` argument names a store, like ``dataset_path`` elsewhere
#: (a relative one is in the data directory).
STORE_PATH_ENDPOINTS = ("dataset_details", "dataset_info")


ARBITRARY_PATH_MODES = ("admins", "local-only", "none")
DEFAULT_ARBITRARY_PATHS = "admins"


def arbitrary_paths_mode(config):
    """``server.arbitrary_paths``, validated (``admins`` when unset)."""
    mode = str(config.get("arbitrary_paths") or DEFAULT_ARBITRARY_PATHS).strip().lower()
    if mode not in ARBITRARY_PATH_MODES:
        raise ValueError(f"server.arbitrary_paths must be one of {', '.join(ARBITRARY_PATH_MODES)}, "
                         f"not {config.get('arbitrary_paths')!r}")
    return mode


def follows_symlinks_outside(config):
    """``server.follow_symlinks_outside`` (true when unset): whether links in the data folders are followed wherever they point."""
    value = config.get("follow_symlinks_outside", True)
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "no", "off", "0")
    return bool(value)


def follows_h5ad_external_files(config):
    """``server.follow_h5ad_external_files`` (false when unset): whether an .h5ad that holds external links, virtual datasets or
    external storage is read, its links followed; off, such a file is refused before any data is read."""
    value = config.get("follow_h5ad_external_files", False)
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "on", "1")
    return bool(value)


def own_places(config):
    """``(folders, files, shared)`` of the server's own, which no dataset read may reach (core/store_confine.py): the state, cache,
    panel-sets, admin-state and configuration folders; the users file, the key beside it, the log, the certificate and its key
    and every configuration file that was read. ``shared``: the panel-sets folder, which in the legacy layout lies in the data
    folder and may hold datasets beside the sets."""
    from ..utils import paths
    from ..utils.config_manager import ConfigManager
    from . import panel_sets
    from .admin import state_dir as admin_state_dir
    from .auth import resolve_user_file
    from .secret_key import secret_key_path

    def real(p):
        return os.path.abspath(os.path.expanduser(str(p)))

    folders = [paths.user_state_dir(), paths.cache_dir(), paths.panel_sets_dir(),
               config.get("state_dir"), config.get("cache_dir"), panel_sets.directory(config), admin_state_dir(config),
               os.path.dirname(paths.user_config_path()), os.path.dirname(ConfigManager.SYSTEM_CONFIG_PATH),
               os.path.join("~", ".annzarro")]      # the desktop app and the agent client keep files here wherever state_dir is
    user_file = resolve_user_file(config.get("user_file") or "users.json")
    files = [user_file, secret_key_path(user_file), config.get("log_file") or paths.default_log_file(),
             config.get("cert_file"), config.get("key_file"), *(config.get("config_files") or ())]
    return [real(f) for f in folders if f], [real(f) for f in files if f], [real(panel_sets.directory(config))]


def note_data_in_own_folders(config):
    """Say once at start when a data folder is, or lies inside, one of the server's own folders."""
    folders = {os.path.realpath(f) for f in own_places(config)[0]}
    for root in allowed_roots(config):
        if root in folders:
            logger.warning(f"The data directory {root} is AnnZarro's own folder: only the datasets in it (zarr stores, .h5ad "
                           "files) are served; a link into its other files is refused.")
            continue
        holder = next((f for f in folders if root.startswith(f.rstrip(os.sep) + os.sep)), None)
        if holder is not None:
            logger.warning(f"The data directory {root} lies inside AnnZarro's own folder {holder}: what is in it is served "
                           "as data; a link from it into the rest of that folder is refused.")


#: environment variables that change which files HDF5 opens for a name, or how (the file driver, a VOL connector, plugins)
_HDF5_ENVIRONMENT = ("HDF5_DRIVER", "HDF5_DRIVER_CONFIG", "HDF5_VOL_CONNECTOR", "HDF5_PLUGIN_PATH")


def note_hdf5_environment():
    """Say once at start when the environment changes how HDF5 opens files: the readers name the plain file driver, but a VOL
    connector or a plugin can still change which files a name leads to, and the own-files check does not look through them."""
    found = [name for name in _HDF5_ENVIRONMENT if os.environ.get(name)]
    if found:
        logger.warning("The environment sets %s: it changes how HDF5 opens files, and AnnZarro's check of which files an .h5ad "
                       "leads to does not look through that. Unset it unless you need it.", ", ".join(found))


def may_open_any_path(config):
    """Whether the current requester may open paths outside the allowed roots.

    Needs a request context for ``admins`` (the admin flag is read from the
    user store, not the cookie, so revoking admin takes effect at once).
    """
    mode = arbitrary_paths_mode(config)
    if mode == "none":
        return False
    if not is_hosted(config):
        return True
    if mode == "admins":
        from . import permissions
        return permissions.current_user()[1]
    return False


def is_confined(config):
    """Whether anyone at all is held to the allowed roots on this server."""
    return is_hosted(config) or arbitrary_paths_mode(config) == "none"


def is_hosted(config):
    """True when other people can reach this server: login on, or shared
    (explicit ``server.hosted``, else a network bind host)."""
    return bool(config.get("auth_enabled", False)) or is_shared(config)


def configured_roots(config):
    """Real paths of ``data_dir`` and ``server.allowed_dirs``: the operator's roots."""
    roots = [config.get("data_dir") or default_data_dir()]
    extra = config.get("allowed_dirs") or []
    if isinstance(extra, str):
        extra = [extra]
    roots.extend(extra)
    return [os.path.realpath(os.path.expanduser(r)) for r in roots]


def allowed_roots(config):
    """Real paths of the directories a hosted server may read from: the
    configured roots plus the data directories an admin added in the browser
    (the overlay, checked against ``server.admin_data_roots`` on every call)."""
    roots = configured_roots(config)
    try:
        from .admin import overlay
        return roots + [r for r in overlay.active_data_roots(config) if r not in roots]
    except Exception:
        # fail closed: without the overlay the operator's roots still apply.
        # allowed_roots runs once per directory entry, so say it once per request
        if not has_request_context() or not g.get("_overlay_failure_logged"):
            logger.exception("Could not read the admin-added data directories; serving the configured ones only")
            if has_request_context():
                g._overlay_failure_logged = True
        return roots


def within(real, roots):
    """:func:`is_inside` for a path that is real already: the disk is not asked."""
    return any(real == root or real.startswith(root.rstrip(os.sep) + os.sep) for root in roots)


def is_inside(path, roots):
    """Whether ``path`` really resolves to one of ``roots`` or below it.

    Relative paths resolve against the working directory, exactly as the
    readers resolve them.
    """
    real = os.path.realpath(os.path.expanduser(path))
    for root in roots:
        if real == root or real.startswith(root.rstrip(os.sep) + os.sep):
            return True
    return False


def request_paths(remote=False):
    """Every path the current request names: the ``PATH_ARGS`` arguments, the
    ``/datasets/<path>`` segment and ``directories/list``'s ``path``.

    Shared with ``access.enforce``, which asks for the remote URLs too.
    """
    paths = [request.args.get(name) for name in PATH_ARGS]
    if request.endpoint in STORE_PATH_ENDPOINTS:
        paths.append(request.args.get("path"))
    if request.view_args:
        paths.append(request.view_args.get("dataset_path"))
    if request.endpoint in DIRECTORY_PATH_ENDPOINTS:
        directory = request.args.get("path")
        if directory:
            # list_directory resolves a relative path against data_dir
            data_dir = current_app.config.get("data_dir") or default_data_dir()
            if not os.path.isabs(directory) and not directory.startswith(data_dir):
                from . import access
                sent, directory = access.spelled(directory), os.path.join(data_dir, directory)
                access.remember_spelling(directory, sent)
            paths.append(directory)
    return [p for p in paths if p and (remote or not is_remote_path(p))]


def _requested_paths():
    """Every local filesystem path named by the current request."""
    return request_paths()


def resolve_relative_dataset_paths():
    """``before_request`` hook: a relative ``dataset_path`` names a dataset in
    the data directory.

    A share link written by hand or by another tool (``?dataset_path=
    bm_aging_showcase.zarr``) named a path relative to the server's working
    directory, so it opened nothing (500 from /data/info). A relative path now
    means ``data_dir`` / path, before confinement checks it.

    The result is spelled exactly as the dataset listing spells that entry
    (``os.path.join(data_dir, name)``, NOT an absolute or resolved path): the
    dropdown, ``_locateStore`` and saved sets compare it with the listing's
    ``path``, and a data directory given as a relative path (``../data``) or
    an entry that is a symlink must not turn it into a second, absolute
    identity. Where the server is confined, a relative path ALWAYS means the
    data directory (never the working directory), and ``..`` out of it is
    refused by ``enforce`` like any path outside the allowed roots. Elsewhere
    a name that exists in the data directory is read from there, and any
    other keeps its old meaning (relative to the working directory).
    """
    data_dir = current_app.config.get("data_dir")
    if not data_dir:
        return None
    confined = is_confined(current_app.config)
    base = os.path.expanduser(data_dir)
    args = _names_read(base)
    for name in ("dataset_path", "dataset_id") + (("path",) if request.endpoint in STORE_PATH_ENDPOINTS else ()):
        value = (args or request.args).get(name)
        if not value or is_remote_path(value) or os.path.isabs(os.path.expanduser(value)):
            continue
        if "://" in value:
            continue   # file:// and other schemes are not names in the data dir: enforce refuses them
        candidate = os.path.join(base, os.path.normpath(value))
        granted = _display_spelling(value)
        if granted:
            candidate = granted     # what a restricted user was shown (path_display.py)
        elif _is_unclear(value, candidate):
            g.setdefault("unclear_names", set()).add(candidate)     # access.enforce answers as for a dataset that is not there
        if confined or os.path.exists(candidate):
            if args is None:
                args = request.args.copy()
            args[name] = candidate
            from . import access
            access.remember_spelling(candidate, access.spelled(value))
    # a restricted user's folder arguments are what they were shown too (path_display.py): folder listing, search
    for name in ("folder", "dir") + (("path",) if request.endpoint in DIRECTORY_PATH_ENDPOINTS else ()):
        value = (args or request.args).get(name)
        granted = _display_spelling(value) if value and not os.path.isabs(value) else None
        if granted:
            if args is None:
                args = request.args.copy()
            args[name] = granted
            from . import access
            access.remember_spelling(granted, value)
    if args is not None:
        from werkzeug.datastructures import ImmutableMultiDict
        request.args = ImmutableMultiDict(args)
    return None


def _names_read(base):
    """Read every local path and name of a restricted user's request as text (``path_display.name_read``), before any is looked for.

    One they are never shown becomes ``NO_NAME``, whatever it was, and ``access.enforce`` answers as for a dataset that is
    not there. Returns the arguments to use instead of the request's, or None where nothing changed.
    """
    from . import access, path_display
    url = access.URL_ENDPOINTS.get(request.endpoint)
    names = PATH_ARGS + ("folder",) + ((url,) if url else ())
    if request.endpoint in STORE_PATH_ENDPOINTS + DIRECTORY_PATH_ENDPOINTS:
        names += ("path",)
    segment = (request.view_args or {}).get("dataset_path")
    # who asks is read only where something is named: a reply that depends on it (a static file's does not) is kept by no shared cache
    if not (segment or any(request.args.get(name) for name in names)) or not access.restricted_user():
        return None

    def read(name, value):
        cleaned = path_display.name_read(value)
        if name == url and cleaned is not None and not os.path.isabs(cleaned):
            cleaned = None              # an address is whole: the route would look for it from the server's working directory
        if cleaned is None:
            cleaned = os.path.join(base, NO_NAME)
            g.setdefault("unclear_names", set()).add(cleaned)
        elif name == "dir" and not os.path.isabs(cleaned) and not _display_spelling(cleaned):
            cleaned = os.path.join(base, cleaned)       # in the data directory, as every other name
        if cleaned != value:
            access.remember_spelling(cleaned, access.spelled(value))
        return cleaned

    args = None
    for name in names:
        value = request.args.get(name)
        if value and not is_remote_path(value):
            cleaned = read(name, value)
            if cleaned != value:
                args = args or request.args.copy()
                args[name] = cleaned
    if segment and not is_remote_path(segment):
        cleaned = read("dataset_path", access.spelled(segment))
        if os.path.join(base, cleaned) != segment:
            request.view_args["dataset_path"] = os.path.join(base, cleaned)
            access.remember_spelling(request.view_args["dataset_path"], access.spelled(segment))
    return args


def _display_spelling(value):
    """The granted path a restricted requester's display spelling ``value`` names, else None."""
    from . import access, path_display
    user = access.restricted_user()
    return path_display.resolve(user, value) if user else None


def _is_unclear(value, candidate):
    """Whether a restricted requester may have been shown ``value`` for another dataset than ``candidate`` of the data directory."""
    from . import access, path_display
    user = access.restricted_user()
    return bool(user) and path_display.unclear(user, value, candidate)


def enforce():
    """``before_request`` hook: refuse local paths outside the allowed roots."""
    config = current_app.config
    if not is_confined(config):
        return None
    paths = _requested_paths()
    if not paths:
        return None
    # Login comes first. This hook runs before the views' login check, so
    # without this an anonymous client was told which paths exist outside
    # the data directory (403 vs 401), and the 403 named the server's roots.
    if config.get("auth_enabled", False):
        from .core import is_logged_in, login_required_response
        from . import access
        if not is_logged_in() and access.guest() is None:
            return login_required_response()
    roots = allowed_roots(config)
    outside = [path for path in paths if not is_inside(path, roots)]
    if outside:
        # A restricted user is told nothing about where the roots are: the
        # same 404 as a store they may not read (access.py)
        from . import access
        unavailable = access.unavailable_reply()
        if unavailable is not None:
            return unavailable
        if access.is_restricted_requester():
            if access.gate_of(current_app, request.endpoint) not in access.PATH_KINDS:
                return None     # the route reads no path: a refusal here would tell a folder of the server's from another
            logger.warning(f"Refused path outside the data directory: {outside[0]!r} ({request.path})")
            return access.refusal(outside[0])
    if outside and may_open_any_path(config):
        if is_hosted(config):
            from . import permissions
            logger.info(f"Admin {permissions.current_user()[0]!r} opened a path outside the "
                        f"data directory: {outside[0]!r} ({request.path})")
        return None
    if outside:
        from . import access
        # The roots, and the path as it was read, go to the log for the administrator,
        # never to the client: absolute server paths are nobody else's business.
        logger.warning(f"Refused path outside the data directory: {outside[0]!r} "
                       f"({request.path}); allowed roots: {', '.join(roots)}")
        path = access.spelled(outside[0])
        return jsonify({
            "error": (f"'{path}' is outside {hw('dataFolder')}, "
                      f"so it cannot be opened here. Open a dataset "
                      f"from the dataset list{webonly(', or ask an administrator to add its directory to server.allowed_dirs')}."),
            "reason": "outside_data_dir",
            "path": path,
        }), 403
    return None


def listable(config, path, is_link=None):
    """Whether a directory listing may show ``path``.

    A hosted server refuses to open a link whose target is outside every
    allowed root, so listing it only offers a dataset that fails with 403
    when clicked. Local single-user mode lists everything.
    """
    if (os.path.islink(path) if is_link is None else is_link) and store_confine.leads_to_own(path):    # only a link can lead there
        return False
    if not is_confined(config):
        return True
    if is_inside(path, allowed_roots(config)):
        return True
    return has_request_context() and may_open_any_path(config)


def warn_about_escaping_links(config):
    """Name datasets in data_dir that a hosted server will refuse.

    ``ln -s /elsewhere/x.zarr data/`` is the documented way to add a dataset.
    In hosted mode a link whose target is outside every allowed root is
    refused, so say so at startup rather than at the first 403.
    """
    if not (is_confined(config) or not follows_symlinks_outside(config)):
        return
    data_dir = config.get("data_dir") or default_data_dir()
    roots = allowed_roots(config)
    try:
        entries = os.listdir(data_dir)
    except OSError:
        return
    escaping = []
    for entry in sorted(entries):
        full = os.path.join(data_dir, entry)
        if os.path.islink(full) and not is_inside(full, roots):
            escaping.append(f"{entry} -> {os.path.realpath(full)}")
    if escaping:
        logger.warning(
            "These links in the data directory point outside it and will be refused "
            "while the server is shared; add their targets' directories to "
            "server.allowed_dirs to serve them: " + "; ".join(escaping)
        )
