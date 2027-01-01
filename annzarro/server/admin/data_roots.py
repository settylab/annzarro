"""
Admin interface: data directories
---------------------------------

An admin adds a directory the server may read from, in the browser, without
touching the operator's YAML or restarting. The directory is stored in the
overlay (``overlay.py``) and counts only while its real path lies inside an
entry of ``server.admin_data_roots``; ``confinement.allowed_roots`` merges the
active ones, so every dataset route, the listings and the folder picker see
a change in every worker on their next request.

Adding refuses, in this order: no parents configured (403
``admin_roots_disabled``), a path that is not absolute (400 ``not_absolute``),
outside every parent once ``..`` and symlinks are resolved (403
``outside_admin_parents``; decided before the disk says whether the path
exists), not a directory (400 ``not_a_directory``), already readable (409 ``already_allowed``). The path is stored as typed and
resolved again on every read. Nothing is ever created, linked or written
outside the overlay.
"""

import contextlib
import datetime
import logging
import os
import time

from flask import current_app, jsonify, request

from annzarro.utils.real_place import lasting

from .. import access, atomic_store, confinement, panel_sets, permissions, request_body
from ..routes import dataset_folders
from . import audit, overlay
from .guard import require_admin

logger = logging.getLogger(__name__)

#: Roots one overlay keeps; the file is read on every request.
MAX_ADMIN_ROOTS = 100
MAX_PATH_CHARS = 4096

STILL_READ = "Taken off the list. The server's configuration names this folder too, so it is still read: edit the YAML."
READ_BY_ABOVE = "Taken off the list. This folder lies in {}, which the server still reads, so it is still read."
READ_NOT_KNOWN = "Taken off the list. It is not known whether another data folder still gives it: a disk did not answer."


def _error(status, reason, message, **extra):
    return jsonify(dict(error=message, reason=reason, **extra)), status


def _refused(action, target, reason):
    try:
        audit.record(action, target, None, "refused:" + reason)
    except Exception:
        logger.exception("Could not write the audit record of a refused %s", action)


def _real(path):
    return os.path.realpath(os.path.expanduser(path))


def _followed(path):
    """:func:`_real` where something is given by the answer: ``OSError`` where there is none."""
    return confinement.told(os.path.expanduser(path))


def _entry(item):
    out = {"path": item["path"], "real": item["real"], "source": "admin", "active": item["active"]}
    if not item["active"]:
        out["inactive_reason"] = item["inactive_reason"]
    for key in ("added_by", "added_at"):
        if item.get(key):
            out[key] = item[key]
    return out


#: How long a root's store count is reused while its directory has not changed.
COUNT_CACHE_SECONDS = 60
_counts = {}
#: chosen: seconds the count of the saved panel sets waits for the disks of their datasets; the folder is off the list by then
COUNT_S = 1
#: chosen: seconds the list waits for the datasets of its folders to be counted, once it is known where the folders lie
STORES_S = 10


def _stamp(real):
    st = os.stat(real)
    return (st.st_ino, st.st_mtime_ns)


def _count_all(config, entries):
    """Fill ``stores`` and ``stores_capped`` of the active entries. One entry
    budget (``dataset_scan_max_entries``) covers the whole call, links leading
    out of a root are not followed, and a root's count is reused for
    ``COUNT_CACHE_SECONDS`` while its directory's stamp is unchanged."""
    from ...data.scan import DEFAULT_MAX_ENTRIES, count_stores_within
    limit = int(config.get("dataset_scan_max_entries") or DEFAULT_MAX_ENTRIES)
    left = limit
    now = time.monotonic()
    if len(_counts) > 4 * MAX_ADMIN_ROOTS:
        _counts.clear()
    for entry in entries:
        real = entry["real"]
        if not entry["active"] or not real or not os.path.isdir(real):
            continue
        try:
            stamp = _stamp(real)
        except OSError:
            continue
        key = (real, limit)
        hit = _counts.get(key)
        if hit and hit[0] == stamp and now - hit[1] < COUNT_CACHE_SECONDS:
            entry["stores"], entry["stores_capped"] = hit[2], hit[3]
            continue
        if left <= 0:
            entry["stores_capped"] = True       # no budget left for this one: no count
            continue
        count, capped, used = count_stores_within(real, left, within=real)
        left -= used
        entry["stores"], entry["stores_capped"] = count, capped
        _counts[key] = (stamp, now, count, capped)


def _of_configuration(config):
    """(path, source) of the operator's roots, as they are written."""
    out = [(config.get("data_dir"), "data_dir")]
    extra = config.get("allowed_dirs") or []
    if isinstance(extra, str):
        extra = [extra]
    out += [(p, "config") for p in extra]
    return [(p, source) for p, source in out if p]


def _configured(config):
    """(path, real, source) of the operator's roots."""
    return [(p, _real(p), source) for p, source in _of_configuration(config)]


def effective_roots(config):
    """Every root the server reads from, each ``{path, real, source, active, ...}``."""
    roots = [{"path": p, "real": real, "source": source, "active": True}
             for p, real, source in _configured(config)]
    roots += [_entry(item) for item in overlay.resolve_roots(config)]
    return roots


def _parents(config):
    return [{"path": p, "ok": os.path.isdir(_real(p))} for p in config.get("admin_data_roots") or []]


def _server_state(config):
    """Real paths a data directory must not contain: the users file's
    directory (which holds the secret key and the admin state) and the saved
    panel sets."""
    from . import state_dir
    return [os.path.dirname(state_dir(config)), state_dir(config),
            _followed(panel_sets.directory(config))]


def _own_folders(config):
    """Real paths of the folders only AnnZarro writes: what lies in one is its own state, never a data directory. (The users
    file's directory and the state directory themselves may hold data folders of the operator's beside these.)"""
    from . import state_dir
    from ..core import _CACHE_FOLDERS, _STATE_FOLDERS
    from annzarro.utils import paths
    state = str(config.get("state_dir") or paths.user_state_dir())
    cache = str(config.get("cache_dir") or paths.cache_dir())
    return [_followed(p) for p in [state_dir(config), panel_sets.directory(config),
                               *(os.path.join(state, name) for name in _STATE_FOLDERS),
                               *(os.path.join(cache, name) for name in _CACHE_FOLDERS)]]


def _answering_roots(config, stands):
    """The real paths of the data folders whose disk answers, so that one that does not holds up nobody who looks in the others."""
    return [_real(one) for one in confinement.as_written(config) if stands(one)]


def _silent():
    return _error(503, "folder_silent", "The storage of this folder does not answer, so it cannot be listed now. Try again later.")


def _as_stored(config):
    """``(parents, roots)`` as they are written, where a folder does not answer: whether they count is not known now."""
    unknown = {"real": None, "active": None, "inactive_reason": "folder_silent"}
    return ([{"path": p, "ok": None} for p in config.get("admin_data_roots") or []],
            [{"path": p, "source": source, **unknown} for p, source in _of_configuration(config)]
            + [{**_entry({**one, "real": None, "active": False, "inactive_reason": None}), **unknown} for one in overlay.data_roots(config)])


@require_admin
def list_roots():
    """GET /api/v1/admin/data-roots: where the folders lie is asked with an end, and then what lies in them."""
    config = current_app.config
    known = access.in_time(lambda: (_parents(config), effective_roots(config)), "roots")
    parents, roots = known or _as_stored(config)
    if known:
        def counted():
            copy = [dict(root) for root in roots]
            _count_all(config, copy)
            return copy
        roots = access.in_time(counted, "stores", STORES_S) or roots
    from .. import confinement
    return jsonify(parents=parents, roots=roots, overlay=overlay.status(config),
                   follow_symlinks_outside=confinement.follows_symlinks_outside(config))


@require_admin
def browse():
    """GET /api/v1/admin/data-roots/browse?path=: the directories of a candidate
    parent. Without ``path``, the allowed parents themselves."""
    config = current_app.config
    parents = overlay.parents(config)
    if not parents:
        return _error(403, "admin_roots_disabled", "Adding directories is off. Set server.admin_data_roots.")
    raw, stands = request.args.get("path") or "", confinement.answering()
    active = _answering_roots(config, stands)
    if not raw:
        return jsonify(path="", dirs=[
            {"name": p, "path": p, "is_root": _real(p) in active}
            for p in config.get("admin_data_roots") or [] if stands(os.path.expanduser(p)) and os.path.isdir(_real(p))], capped=False)
    if "\0" in raw or len(raw) > MAX_PATH_CHARS or not os.path.isabs(raw):
        return _error(400, "not_absolute", "Give an absolute path.")
    if not stands(raw):
        return _silent()
    real = _real(raw)
    if not confinement.is_inside(real, parents):
        return _error(403, "outside_admin_parents", "That directory is outside the allowed parents.")
    if not os.path.isdir(real):
        return _error(404, "not_found", "That is not a directory.")
    cap = int(config.get("dataset_folder_max_entries") or dataset_folders.DEFAULT_MAX_ENTRIES)
    dirs, capped = [], False
    try:
        names = sorted(n for n in os.listdir(real) if not n.startswith("."))
    except OSError:
        return _error(404, "not_found", "That directory cannot be read.")
    for name in names:
        full = os.path.join(real, name)
        if not stands(full):
            continue
        target = _real(full)
        # a link that leads out of every parent is not offered
        if not os.path.isdir(target) or not confinement.is_inside(target, parents):
            continue
        if len(dirs) >= cap:
            capped = True
            break
        dirs.append({"name": name, "path": full, "is_root": target in active})
    return jsonify(path=real, dirs=dirs, capped=capped)


@require_admin
def datasets():
    """GET /api/v1/admin/data-roots/datasets?root=&folder=&offset=&limit=: one
    page of a folder inside an effective root (the picker's folder listing)."""
    config = current_app.config
    root, stands = request.args.get("root") or "", confinement.answering()
    if root and "\0" not in root and not stands(root):
        return _silent()
    real_root = _real(root) if root and "\0" not in root else None
    if real_root is None or real_root not in _answering_roots(config, stands) or not confinement.in_a_root(config, root):
        return _error(403, "not_a_root", "That is not one of the data directories.")
    folder = request.args.get("folder") or ""
    if "\0" in folder:
        return _error(400, "bad_request", "Bad folder.")
    path = os.path.join(real_root, folder) if folder and not os.path.isabs(folder) else (folder or real_root)
    if not confinement.is_inside(path, [real_root]):
        return _error(403, "not_a_root", "That folder is outside the data directory.")
    try:
        offset = max(0, int(request.args.get("offset", 0)))
        limit = int(request.args["limit"]) if "limit" in request.args else None
    except ValueError:
        return _error(400, "bad_request", "offset and limit must be integers.")
    try:
        return jsonify(dataset_folders.list_folder(config, path, offset, limit))
    except FileNotFoundError:
        return _error(404, "not_found", "Folder not found.")


def _typed_path():
    body = request_body.json_value()
    path = body.get("path") if isinstance(body, dict) else None
    if not isinstance(path, str) or not path or "\0" in path or len(path) > MAX_PATH_CHARS:
        return None
    return path


class _Unseen(Exception):
    """The list names a data folder that was not looked at: somebody added it meanwhile."""


def _change(config, look, mutate):
    """``overlay.update`` with ``mutate(data, seen)``, where ``seen`` holds what ``look(path)`` said of each data folder on the list. They are looked at
    before the file is held and held against it by their texts; one that was added meanwhile is looked at too, and the change begun again."""
    seen = {}

    def held(data):
        roots = data.get("data_roots")
        for item in roots if isinstance(roots, list) else []:
            stored = item.get("path") if isinstance(item, dict) else None
            if isinstance(stored, str) and os.path.isabs(stored) and stored not in seen:
                raise _Unseen(stored)
        return mutate(data, seen)
    for _ in range(overlay.TRIES):
        for one in overlay.data_roots(config):
            if os.path.isabs(one["path"]) and one["path"] not in seen:
                seen[one["path"]] = look(one["path"])
        try:
            return overlay.update(config, held)
        except _Unseen:
            continue
    raise atomic_store.LockTimeout("the list of data folders is being changed")


@require_admin
def add_root():
    """POST /api/v1/admin/data-roots {path}"""
    config = current_app.config
    path = _typed_path()
    if path is None:
        return _error(400, "bad_request", "A path is required.")
    parents = overlay.parents(config)
    if not parents:
        _refused("data_roots.add", path, "admin_roots_disabled")
        return _error(403, "admin_roots_disabled", "Adding directories is off. Set server.admin_data_roots.")
    if not os.path.isabs(path):
        _refused("data_roots.add", path, "not_absolute")
        return _error(400, "not_absolute", "Give an absolute path." + access.blank_note(path))
    try:
        real, state, own = _followed(path), [_followed(place) for place in _server_state(config)], _own_folders(config)
    except OSError:
        _refused("data_roots.add", path, "not_known")
        return _error(503, "not_known", "Where that directory lies is not known now. Try again in a moment.")
    if not confinement.within(real, parents):
        _refused("data_roots.add", path, "outside_admin_parents")
        return _error(403, "outside_admin_parents",
                      "That directory is outside the parents this server allows (server.admin_data_roots).")
    if not os.path.isdir(real):
        _refused("data_roots.add", path, "not_a_directory")
        return _error(400, "not_a_directory", "That is not a directory on the server." + access.blank_note(path))
    username, _ = permissions.current_user()
    added_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    configured = confinement.configured_roots(config)

    def look(stored):
        """The real path of a data folder that counts, else None."""
        held = _real(stored)
        return held if os.path.isdir(held) and confinement.is_inside(held, parents) else None

    def mutate(data, seen):
        roots = data.setdefault("data_roots", [])
        stored = [item.get("path") for item in roots if isinstance(item, dict)]
        if confinement.within(real, configured + [seen[one] for one in stored if isinstance(one, str) and seen.get(one)]):
            return "already_allowed"
        if real in parents:
            return "is_a_parent"
        if any(confinement.within(place, [real]) for place in state) or confinement.within(real, own):
            return "contains_server_state"
        if len(roots) >= MAX_ADMIN_ROOTS:
            return "too_many"
        roots.append({"path": path, "added_by": username, "added_at": added_at})
        return None

    try:
        problem = _change(config, look, mutate)
    except ValueError:
        logger.exception("The overlay could not be updated")
        return _error(503, "overlay_unreadable", "The admin state file cannot be read; see the server log.")
    if problem == "already_allowed":
        _refused("data_roots.add", path, "already_allowed")
        return _error(409, "already_allowed", "The server already reads from that directory.")
    if problem in ("is_a_parent", "contains_server_state"):
        _refused("data_roots.add", path, problem)
        return _error(403, problem, "Choose a directory below an allowed parent that holds no server state "
                                    "(the users file's directory, the admin state, saved panel sets)."
                      if problem == "contains_server_state" else
                      "That is an allowed parent itself; add a directory below it.")
    if problem == "too_many":
        _refused("data_roots.add", path, "too_many")
        return _error(409, "too_many", f"At most {MAX_ADMIN_ROOTS} directories can be added.")
    audit.record("data_roots.add", path, {"real": real})
    item = next(r for r in overlay.resolve_roots(config) if r["path"] == path)
    entry = _entry(item)
    _count_all(config, [entry])
    return jsonify(entry), 201


def _panel_sets_under(config, roots):
    """How many saved panel sets name a dataset inside one of ``roots``."""
    from .. import session_quota
    sessions = panel_sets.directory(config)
    count = 0
    for stored in session_quota.entries(sessions):
        dataset = stored.data.get("dataset")
        if isinstance(dataset, str) and os.path.isabs(dataset) and "\0" not in dataset \
                and confinement.is_inside(dataset, roots):
            count += 1
    return count


def _take_off(config, paths):
    """The data folders on the list that are stored as one of ``paths``, taken off: their paths. No folder is looked at."""
    gone = []

    def mutate(data):
        roots, gone[:] = data.get("data_roots"), []
        if isinstance(roots, list):
            stored = [item.get("path") if isinstance(item, dict) else None for item in roots]
            gone[:] = [one for one in stored if isinstance(one, str) and one in paths]
            roots[:] = [item for item, one in zip(roots, stored) if not (isinstance(one, str) and one in paths)]
    overlay.update(config, mutate)
    return gone


def _read_by(config, real):
    """The folder of the configuration or of the list, as it is written there, that still gives ``real``; "" where there is none, None where the
    disks do not tell it within ``COUNT_S``."""
    def look():
        none = ""
        for stored in [one for one, _ in _of_configuration(config)] + [one["path"] for one in overlay.data_roots(config)]:
            try:
                place = _followed(stored)
            except ValueError:
                continue
            except OSError as exc:
                none = none if lasting(exc) else None
                continue
            if confinement.within(real, [place]) and confinement.within(place, confinement.allowed_roots(config)):
                return stored
        return none
    with contextlib.suppress(OSError):
        return access.in_time(look, "places", COUNT_S)
    return None


def _same_folder(config, path, seconds):
    """``(real, configured, listed)``, asked for ``seconds``: the real path, and for each folder on the list and each of the configuration
    ``{stored: is it the folder path names}``. None where that is not known by then."""
    said = {"real": None}
    listed = {one["path"]: None for one in overlay.data_roots(config) if os.path.isabs(one["path"])}
    configured = {stored: None for stored, _ in _of_configuration(config)}

    def look():
        for folders in (configured, listed):
            said["real"] = access.compare(_followed, path, folders)
    with contextlib.suppress(OSError):
        access.in_time(look, "places", seconds)
    return said["real"], dict(configured), dict(listed)


@require_admin
def remove_root():
    """DELETE /api/v1/admin/data-roots {path}: what is listed as ``path`` goes first, whatever its disk does; then the same folder by its other names."""
    config = current_app.config
    path = _typed_path()
    if path is None:
        return _error(400, "bad_request", "A path is required.")
    by_text, failed = path in [stored for stored, _ in _of_configuration(config)], set()
    try:
        gone = _take_off(config, {path})
        real, configured, others = (None, {}, {}) if by_text and not gone else _same_folder(config, path, COUNT_S if gone else None)
        still_read = by_text or any(configured.values())
        if still_read and not gone:
            _refused("data_roots.remove", path, "from_config")
            return _error(409, "from_config", "That directory comes from the server's configuration; edit the YAML.")
        same = {stored for stored, is_it in others.items() if is_it}
        try:
            gone += _take_off(config, same) if same else []
        except (ValueError, OSError, atomic_store.LockTimeout):
            if not gone:
                raise
            logger.exception("Other names of a data directory that was taken off stay on the list")
            failed = same
    except ValueError:
        logger.exception("The overlay could not be updated")
        return _error(503, "overlay_unreadable", "The admin state file cannot be read; see the server log.")
    # also one that was added meanwhile and was not looked at
    not_known = [one["path"] for one in overlay.data_roots(config) if os.path.isabs(one["path"]) and others.get(one["path"]) is None]
    not_known += sorted(failed - set(not_known))
    if not gone and not_known:
        _refused("data_roots.remove", path, "not_known")
        return _error(503, "not_known", "Whether an admin added that directory is not known now. Name it as it is listed.")
    if not gone:
        _refused("data_roots.remove", path, "unknown_root")
        return _error(404, "unknown_root", "That is not a directory an admin added." + access.blank_note(path))
    if not still_read:
        not_known += [stored for stored, is_it in configured.items() if is_it is None and stored not in not_known]
    message = STILL_READ if still_read else None
    if not still_read:
        above = _read_by(config, real) if real else None
        still_read = bool(above)
        message = READ_BY_ABOVE.format(above) if above else READ_NOT_KNOWN if above is None else None
    affected = None
    with contextlib.suppress(OSError):
        affected = access.in_time(lambda: _panel_sets_under(config, sorted({_real(one) for one in gone if os.path.isabs(one)})), "panel sets", COUNT_S)
    audit.record("data_roots.remove", path, {"real": real, "panel_sets_affected": affected, **({"still_read": True} if still_read else {})})   # None where a disk does not answer
    if not_known:       # another name of the same folder may be among them
        logger.warning("Whether these data directories are the one that was taken off is not known now, so they stay: %s", not_known)
    return jsonify(removed=path, panel_sets_affected=affected, **({"not_known": not_known} if not_known else {}),
                   **({"still_read": True} if still_read else {}), **({"message": message} if message else {}))


def register(blueprint):
    """Add this section's routes to the admin blueprint."""
    blueprint.add_url_rule("/api/v1/admin/data-roots", "data_roots", list_roots)
    blueprint.add_url_rule("/api/v1/admin/data-roots/browse", "data_roots_browse", browse)
    blueprint.add_url_rule("/api/v1/admin/data-roots/datasets", "data_roots_datasets", datasets)
    blueprint.add_url_rule("/api/v1/admin/data-roots", "data_roots_add", add_root, methods=["POST"])
    blueprint.add_url_rule("/api/v1/admin/data-roots", "data_roots_remove", remove_root, methods=["DELETE"])
