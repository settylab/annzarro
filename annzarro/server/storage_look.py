"""A look at a dataset's disk before a request reads it, so that one that does not answer costs seconds and not a thread of the server.

``before_request``, ahead of every hook that follows the path. It is asked for the paths a request names, on every route that
reads a dataset or lists a folder (``access.gate("dataset")``, ``"listing"``), and on none that takes something away. A dataset on network storage has limits of its own
(``core/remote.py``).

Who may not read the dataset hears what they hear of one that is not there: whether its disk answers would tell that it is.
"""
import os
import stat
from functools import partial

from flask import current_app, g, jsonify, request

from annzarro.core.remote import is_remote_path

from . import access, confinement, disk_looks, path_display

#: The page asks again by itself after so many seconds, what reads and for a minute (static/js/utils/ask-again.js)
RETRY_AFTER_S = 3


WORDS = "The storage of this dataset does not answer. Try again in a moment."


def does_not_answer():
    """503 ``storage_silent``."""
    response = jsonify({"error": WORDS, "reason": "storage_silent"})
    response.status_code = 503
    response.headers.update({"Retry-After": str(RETRY_AFTER_S), "Cache-Control": "no-store"})
    return response


def _touch(path):
    """Ask the disk for ``path`` and one byte of it. What is wrong with it otherwise, the read itself says."""
    try:
        files = [path]
        if stat.S_ISDIR(os.stat(path).st_mode):
            files = [os.path.join(path, name) for name in ("zarr.json", ".zgroup", ".zarray")]
        for name in files:
            try:
                if stat.S_ISREG(os.stat(name).st_mode):
                    with open(name, "rb", buffering=0) as handle:
                        handle.read(1)
                    return
            except FileNotFoundError:
                continue
    except (OSError, ValueError):
        pass


def places(config, value, user):
    """The paths ``value`` of the request may mean, by its text alone."""
    base = os.path.expanduser(config.get("data_dir") or confinement.default_data_dir())
    if user:
        value = path_display.name_read(value)
        if value is None:
            return []
    text = os.path.expanduser(value)
    if os.path.isabs(text):
        return [text]
    named = path_display.candidates(user, value) if user else []
    return named or [os.path.join(base, os.path.normpath(value))] + ([] if confinement.is_confined(config) else [os.path.abspath(text)])


def look(config, path):
    """Ask for ``path``. One that is in no data folder by its text is asked where it lies first; nothing of it is opened unless it may be."""
    if confinement.is_confined(config) and not confinement.within(os.path.abspath(path), confinement.as_written(config)):
        if not disk_looks.ask("inside", path, partial(confinement.in_a_root, config, path)):
            return
    if not disk_looks.answered(("dataset", path)):
        disk_looks.ask("dataset", path, partial(_touch, path))


def before_request():
    if access.gate_of(current_app, request.endpoint) not in ("dataset", "remote", "listing"):
        return None
    config, segment = current_app.config, (request.view_args or {}).get("dataset_path")
    extra = request.args.get(access.URL_ENDPOINTS.get(request.endpoint) or access.FOLDER_ENDPOINTS.get(request.endpoint, ""))
    values = confinement.request_paths() + ([extra] if extra and not is_remote_path(extra) else [])
    if not values:
        return None
    if config.get("auth_enabled", False):
        from .core import is_logged_in, login_required_response
        if not is_logged_in():
            return login_required_response()        # no disk is asked for somebody unknown
    user = access.restricted_user()
    for value in values:
        if "\0" in value or "://" in value:
            continue        # no path: refused by its text
        for path in places(config, access.spelled(value), user):
            try:
                look(config, path)
            except disk_looks.Silent:
                if user and path not in g.get("names_not_known", ()) and not access.grants_of(user).names(path):
                    return access.not_found(value, segment=value == segment, endpoint=request.endpoint)
                return does_not_answer()
            except (OSError, ValueError):
                continue    # an answer, and not this look's to give
    return None


def install(app):
    app.before_request(before_request)
    app.register_error_handler(disk_looks.Silent, lambda _exc: access.not_now())
