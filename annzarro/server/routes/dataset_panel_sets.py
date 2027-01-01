"""``/api/v1/dataset/panel-sets``: the panel sets stored in a dataset (core/dataset_panel_sets.py).

All of them take the dataset in the query string (``?dataset_path=``), where the access gate and the confinement look
for it, and are gated ``dataset``.

=========================================================  =====================================================================
GET  ``/dataset/panel-sets``                               the listing, ``can_write`` and its refusal; ``with_default=1`` adds
                                                           ``default_set``, the default's sanitised document
GET  ``/dataset/panel-sets/load?key=``                     one set, sanitised
GET  ``/dataset/panel-sets/write-check``                   probe only: policy, permissions and the lock now (nothing written)
POST ``/dataset/panel-sets/save``                          ``{name, set, overwrite, default, confirm_unlocked}``
POST ``/dataset/panel-sets/delete``                        ``{key}``
POST ``/dataset/panel-sets/default``                       ``{key}`` or ``{key: null}``
=========================================================  =====================================================================

Reading works on every store AnnZarro can open, remote and read-only included. Writing needs the policy key
``dataset.panel_sets.write`` (server/dataset_sets_policy.py), the store to lie inside the server's roots on a confined
server, CSRF (every unsafe route), and, for an .h5ad file, no other program holding it. A key from the client is
matched against the keys the dataset lists, never joined into a path. Every write is audited (the admin log with login,
a WARNING with the client address and the dataset without).
"""
import logging
import os
from functools import wraps

from flask import current_app, jsonify, request

from ...core import dataset_panel_sets as ps
from ...core import cancel, h5ad_gate, remote, store_confine
from ...core.user_error import UserFacingError
from .. import access, atomic_store, confinement, permissions, request_body
from .. import dataset_sets_policy as policy_keys
from ..policy import requires

logger = logging.getLogger(__name__)

#: Longest request body of a save (a set is at most ``MAX_SET_BYTES``; the rest is the envelope).
MAX_BODY = 2 * ps.MAX_SET_BYTES

STATUS = {
    "policy_off": 403, "admins_only": 403, "outside_roots": 403, "remote": 403, "read_only": 403,
    "not_found": 404,
    "exists": 409, "in_use": 409, "confirm_needed": 409, "stale_write_flag": 409,
    "set_too_large": 413, "request_too_large": 413,
    "not_a_set": 422, "bad_name": 422, "too_many": 422, "total_too_large": 422, "newer_format": 422, "newer": 422,
    "listing_unreadable": 422, "unsupported_store": 422, "symlinked": 422, "needs_zarr3": 422, "too_large": 422,
    "unreadable": 422, "cannot_lock": 409,
    "no_space": 507,
    "gate_busy": 503, "busy": 503,
    "write_failed": 500,
}


def _error(reason, message, status=None, **extra):
    response = jsonify({"error": message, "reason": reason, **extra})
    response.status_code = status or STATUS.get(reason, 400)
    if response.status_code == 503:
        response.headers["Retry-After"] = "2"
    return response


def _from_exception(exc):
    extra = {}
    if exc.reason == "confirm_needed":
        extra["confirm"] = {"reason": "cannot_lock", "message": ps.REFUSALS["cannot_lock"]}
    if getattr(exc, "version", None):            # which one stands there now, to be asked about anew
        extra["version"] = exc.version
    return _error(exc.reason, exc.message, **extra)


def _state_dir():
    return str(h5ad_gate.state_root())


def _roots(config):
    """The directories a save may write into: the allowed roots on a confined server, no limit on a local one."""
    return confinement.allowed_roots(config) if confinement.is_confined(config) else None


def _policy_refusal():
    """``(reason, message)`` when saving is not enabled for this requester, else None."""
    user, is_admin = permissions.current_user()
    mode = policy_keys.effective_mode(current_app.config, user)
    return policy_keys.refusal(mode, is_admin, user is not None)


def _format_of(path):
    if remote.is_remote_path(path):
        return "remote"
    return "h5ad" if os.path.isfile(path) else "zarr"


def _path():
    return request.args.get("dataset_path") or None


def _missing_path():
    return _error("bad_request", "dataset_path is required", 400)


def _read_failure(exc, path):
    """The reply for an exception of a read: a store that is not AnnData, a missing path, a remote that refuses."""
    from ...core import dataset_info
    from . import data_routes
    from ...core.zarr_reader import ZarrFormatError
    if isinstance(exc, ps.PanelSetError):
        return _from_exception(exc)
    from ...core.h5ad_write_flag import StaleWriteFlagError
    if isinstance(exc, StaleWriteFlagError):
        return _error("stale_write_flag", str(exc), 422)
    if isinstance(exc, atomic_store.LockTimeout):
        return _error("busy", "This dataset is busy; try again in a moment.")
    if isinstance(exc, dataset_info.InfoError):
        return _error("unreadable", str(exc))
    if isinstance(exc, (PermissionError, ImportError, FileNotFoundError, TimeoutError, ZarrFormatError)):
        return data_routes._reader_error_response(exc, path)
    if data_routes.remote.find_deadline_exceeded(exc) is not None:
        return data_routes._reader_error_response(exc, path)
    logger.error(f"Error reading the panel sets of {path}: {exc}")
    return _error("unreadable", "Failed to read the dataset's panel sets", 500)


def _exists_first(view):
    """A dataset that is not there answers as one the requester may not open does (404 ``not_found``), before the
    policy is looked at: the policy's refusal must not tell the two apart (tests/server/test_data_access_matrix.py)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        path = _path()
        if path and not remote.is_remote_path(path) and not os.path.exists(path):
            return access.not_found(path)
        return view(*args, **kwargs)
    return wrapped


def _audit(action, path, detail):
    """Record a write: the admin log with login on, a WARNING (client address and dataset) without."""
    user, _ = permissions.current_user()
    if permissions.auth_enabled():
        logger.info(f"{user!r} {action}: {path} {detail}")
        try:
            from ..admin import audit
            audit.record(action, target=path, detail=detail)
        except Exception as exc:                      # an audit that cannot be written must not undo the save
            logger.error(f"Could not write the audit record of {action} on {path}: {exc}")
    else:
        logger.warning(f"{action}: {path} {detail} (client {request.remote_addr}, no login)")


def register_dataset_panel_sets_routes(app_, api_version):
    base = f"/api/{api_version}/dataset/panel-sets"
    if policy_keys.is_desktop():
        register_write_flag_routes(app_, api_version)

    def listing_reply(path):
        config = current_app.config
        if remote.is_remote_path(path):
            remote.check_remote_access(path)
        elif not os.path.exists(path):
            raise FileNotFoundError(path)
        with ps.read_lock(path, _state_dir()):
            cancel.checkpoint("panel-sets")        # the lock may have been a long wait; the ``with`` releases it
            listing = ps.read_listing(path)
            out = {**listing, "format": _format_of(path)}
            refusal = _policy_refusal()
            if refusal is None:
                ok, reason, message = ps.can_write(path, _roots(config))
                refusal = None if ok else (reason, message)
            out["can_write"] = refusal is None
            out["refusal"] = {"reason": refusal[0], "message": refusal[1]} if refusal else None
            if request.args.get("with_default") in ("1", "true", "yes") and listing.get("default"):
                cancel.checkpoint("panel-sets")    # between the listing and the default set
                try:
                    out["default_set"] = ps.read_set(path, listing["default"])
                except ps.PanelSetError:
                    out["default_set"] = None
        return out

    @app_.route(base, methods=["GET"])
    @access.gate("dataset")
    def dataset_panel_sets_list():
        path = _path()
        if not path:
            return _missing_path()
        try:
            response = jsonify({"name": os.path.basename(path.rstrip("/").rstrip(os.sep)) or path, **listing_reply(path)})
        except Exception as exc:
            return _read_failure(exc, path)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app_.route(f"{base}/load", methods=["GET"])
    @access.gate("dataset")
    def dataset_panel_sets_load():
        path = _path()
        if not path:
            return _missing_path()
        try:
            if remote.is_remote_path(path):
                remote.check_remote_access(path)
            elif not os.path.exists(path):
                raise FileNotFoundError(path)
            with ps.read_lock(path, _state_dir()):
                cancel.checkpoint("panel-sets")
                got = ps.read_set(path, request.args.get("key"))
        except Exception as exc:
            return _read_failure(exc, path)
        response = jsonify(got)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app_.route(f"{base}/write-check", methods=["GET"])
    @access.gate("dataset")
    @_exists_first
    def dataset_panel_sets_write_check():
        path = _path()
        if not path:
            return _missing_path()
        fmt = _format_of(path)
        body = {"can_write": False, "refusal": None, "format": fmt, "lock": "not_applicable" if fmt != "h5ad" else "unknown",
                "confirm": None, "holders": None, "stale_write_flag": False}
        refusal = _policy_refusal()
        if refusal is None:
            try:
                if fmt != "remote" and not os.path.exists(path):
                    raise FileNotFoundError(path)
                ok, reason, message = ps.can_write(path, _roots(current_app.config))
                refusal = None if ok else (reason, message)
                if ok and fmt == "h5ad":
                    from ...core import h5ad_panel_sets
                    info = h5ad_panel_sets.lock_info(path, _state_dir())
                    body.update(lock=info["lock"], holders=info["holders"], stale_write_flag=info["stale_write_flag"])
                    if info["lock"] == "in_use":
                        refusal = ("in_use", ps.REFUSALS["in_use"])
                    elif info["stale_write_flag"]:
                        refusal = ("stale_write_flag", ps.REFUSALS["stale_write_flag"])
                    elif info["lock"] == "undetectable":
                        body["confirm"] = {"reason": "cannot_lock", "message": ps.REFUSALS["cannot_lock"]}
            except Exception as exc:
                return _read_failure(exc, path)
        body["can_write"] = refusal is None
        body["refusal"] = {"reason": refusal[0], "message": refusal[1]} if refusal else None
        response = jsonify(body)
        response.headers["Cache-Control"] = "no-store"
        return response

    def write(action, run, detail_of):
        """The common path of the three writes: policy, body, the write under the lock, the audit."""
        path = _path()
        if not path:
            return _missing_path()
        refusal = _policy_refusal()
        if refusal is not None:                      # before the lock is looked at: a confirmation never widens who may write
            return _error(refusal[0], refusal[1])
        if (request.content_length or 0) > MAX_BODY:
            return _error("request_too_large", "That request is too large.")
        body = request_body.json_value()
        if not isinstance(body, dict):
            return _error("bad_request", "The request body must be a JSON object.", 400)
        try:
            result = run(path, body)
        except ps.PanelSetError as exc:
            return _from_exception(exc)
        except atomic_store.LockTimeout:
            return _error("busy", "This dataset is busy; try again in a moment.")
        except RecursionError:                       # the body was read; the set in it, sent as a text or written out, is too deep
            raise request_body.NestedTooDeeply(request_body.TOO_DEEP) from None
        except ValueError as exc:
            if isinstance(exc, UserFacingError):          # our own sentence about the request
                return _error("bad_request", str(exc), 400)
            logger.error(f"Saving into {path}: could not read the request: {exc}")
            return _error("bad_request", "The request could not be read.", 400)
        except Exception as exc:
            from ...core.zarr_reader import ZarrFormatError
            if isinstance(exc, (PermissionError, FileNotFoundError, ZarrFormatError)):
                from . import data_routes
                return data_routes._reader_error_response(exc, path)
            from ...core import dataset_info
            if isinstance(exc, dataset_info.InfoError):
                return _error("unreadable", str(exc))
            logger.error(f"Saving into {path} failed: {exc}", exc_info=True)
            return _error("write_failed", "The dataset could not be written")
        confirmed = body.get("confirm_unlocked") is True
        _audit(action, path, {**detail_of(body, result), **({"confirmed_without_lock": True} if confirmed and _format_of(path) == "h5ad" else {})})
        response = jsonify(result)
        response.headers["Cache-Control"] = "no-store"
        return response

    def kw(body):
        return {"state_dir": _state_dir(), "roots": _roots(current_app.config), "confirm_unlocked": body.get("confirm_unlocked") is True}

    @app_.route(f"{base}/save", methods=["POST"])
    @access.gate("dataset")
    @_exists_first
    @requires(policy_keys.WRITE_KEY)
    def dataset_panel_sets_save():
        def run(path, body):
            name, document = body.get("name"), body.get("set")
            default = body.get("default")
            if not isinstance(name, str) or not name.strip():
                raise ps.PanelSetError("bad_name", "A panel set needs a name with letters or digits.")
            if default not in (True, False, None):
                raise UserFacingError("default is true, false or null")
            overwrite = body.get("overwrite", False)
            if not (isinstance(overwrite, bool) or ps.is_version(overwrite)):
                raise UserFacingError("overwrite is true, false or the version of the set to replace")
            if not isinstance(document, (dict, str)):
                raise ps.PanelSetError("not_a_set", "Not a panel set.")
            out = ps.save_set(path, name, document, overwrite=overwrite, default=default, **kw(body))
            return {"status": "saved", **out}
        return write("dataset_panel_set.save", run,
                     lambda body, result: {"key": result["key"], "created": result["created"], "default": result["default"] == result["key"]})

    @app_.route(f"{base}/delete", methods=["POST"])
    @access.gate("dataset")
    @_exists_first
    @requires(policy_keys.WRITE_KEY)
    def dataset_panel_sets_delete():
        def run(path, body):
            if not isinstance(body.get("key"), str):
                raise ps.PanelSetError("not_found", ps._REQUEST_ERRORS["not_found"])
            if not (body.get("version") is None or ps.is_version(body["version"])):
                raise UserFacingError("version is the version of the set to delete")
            return {"status": "deleted", **ps.delete_set(path, body["key"], version=body.get("version"), **kw(body))}
        return write("dataset_panel_set.delete", run, lambda body, result: {"key": result["key"]})

    @app_.route(f"{base}/default", methods=["POST"])
    @access.gate("dataset")
    @_exists_first
    @requires(policy_keys.WRITE_KEY)
    def dataset_panel_sets_default():
        def run(path, body):
            if "key" not in body or not (body["key"] is None or isinstance(body["key"], str)):
                raise UserFacingError("key is a set's key, or null to clear the default")
            return {"status": "default", **ps.set_default(path, body["key"], **kw(body))}
        return write("dataset_panel_set.default", run, lambda body, result: {"key": result["default"]})


# ---- the desktop app's "Clear stale flag" (core/h5ad_write_flag.py) -----------------------------------------------------------

FLAG_STATUS = {"in_use": 409, "undetectable": 409, "not_flagged": 409, "bad_checksum": 409, "changed_since": 409, "not_cleared": 409,
               "no_record": 404, "gate_busy": 503, "unsupported_store": 422}


def register_write_flag_routes(app_, api_version):
    """The two routes that clear a stale "open for writing" mark of an .h5ad file and put it back, and the one that reads its state.

    Registered ONLY for the desktop app's own server (``ANNZARRO_ELECTRON_MODE=1``): on every other server they do not exist (404),
    whatever the configuration, because clearing the mark under a writer that is in fact alive hands every reader a file in mid-change,
    and a shared server cannot know. They make a file readable again and store nothing, so ``dataset.panel_sets.write`` does not
    matter. The dataset is named in the query, where the access gate looks; the body says ``{"confirm": true}``.
    """
    from ...core import h5ad_panel_sets, h5ad_write_flag
    base = f"/api/{api_version}/dataset/write-flag"

    def local_file(path):
        if not path:
            return _missing_path()
        if remote.is_remote_path(path) or not os.path.isfile(path) or not path.lower().endswith(".h5ad"):
            return _error("unsupported_store", "Only an .h5ad file has such a mark.")
        if not store_confine.permitted(path):          # server.follow_symlinks_outside off: only a file in the data folders
            return _error("access_denied", "This file is outside the data folders.", 403)
        return None

    def refused(exc):
        extra = getattr(exc, "extra", {}) or {}
        body = {"reason": exc.reason, "message": exc.message, "error": exc.message}
        if extra.get("holders"):
            body["holders"] = extra["holders"]
        response = jsonify(body)
        response.status_code = FLAG_STATUS.get(exc.reason, 409)
        if response.status_code == 503:
            response.headers["Retry-After"] = "2"
        return response

    @app_.route(base, methods=["GET"])
    @access.gate("dataset")
    @_exists_first
    def dataset_write_flag_state():
        path = _path()
        bad = local_file(path)
        if bad is not None:
            return bad
        info = h5ad_panel_sets.lock_info(path, _state_dir())
        sb = h5ad_write_flag.read_superblock(path)
        response = jsonify({"flagged": bool(sb and sb["marked"]), "checksum_ok": bool(sb and sb["checksum_ok"]), "lock": info["lock"],
                            "holders": info["holders"]})
        response.headers["Cache-Control"] = "no-store"
        return response

    def act(action, run, doing):
        path = _path()
        bad = local_file(path)
        if bad is not None:
            return bad
        body = request_body.json_value()
        if not isinstance(body, dict) or body.get("confirm") is not True:
            return _error("confirm_required", "This changes the file; the request must carry confirm: true.", 400)
        try:
            result = run(path)
        except ps.PanelSetError as exc:
            return refused(exc)
        except atomic_store.LockTimeout:
            return _error("busy", "This dataset is busy; try again in a moment.")
        _audit(action, path, doing(result))
        response = jsonify({k: v for k, v in result.items() if k in ("status", "reads", "error") and v is not None})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app_.route(f"{base}/clear", methods=["POST"])
    @access.gate("dataset")
    @_exists_first
    def dataset_write_flag_clear():
        return act("dataset_write_flag.clear", lambda p: h5ad_write_flag.clear_write_flag(p, _state_dir()),
                   lambda r: {"reads": r["reads"], "old": r["old"], "new": r["new"]})

    @app_.route(f"{base}/restore", methods=["POST"])
    @access.gate("dataset")
    @_exists_first
    def dataset_write_flag_restore():
        return act("dataset_write_flag.restore", lambda p: h5ad_write_flag.restore_write_flag(p, _state_dir()),
                   lambda r: {"old": r["old"]})
