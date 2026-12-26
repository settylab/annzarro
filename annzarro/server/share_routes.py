"""The addresses of share links (:mod:`share_links`): the page that opens one, and making, listing and ending them.

``/share`` is what a link leads to. The token stands behind the ``#`` and so reaches the server only in the body of the POST that the button
sends; where that would cross a network unprotected, the page has no button."""
from __future__ import annotations

import os
import time
from urllib.parse import urlsplit

from flask import current_app, has_request_context, jsonify, make_response, render_template, request

from annzarro.utils.loopback import is_loopback

from . import access, confinement, csrf, permissions, request_body, share_links, share_policy, share_rights, share_usage, transport
from .admin import audit
from .admin.guard import RateLimiter, _harden, with_csp

UNPROTECTED = "This link cannot be opened over an unprotected connection. Ask the person who sent it."
NOT_OPEN = "This link does not open a dataset. It may have ended or been used. Ask the person who sent it."
#: chosen: tries a minute to open a link, for each address (and worker)
TRIES = 20
MAX_FOR = 100
_FIELDS = {"for", "days", "first_only", "view"}
_REFUSED = {"may_not_share": (403, "Your account may not make share links. An administrator can allow it."),
            "too_many_links": (409, f"You have {share_links.MAX_LINKS} open links. End one first."),
            "leads_out": (409, "This dataset holds links to files outside of it, so it cannot be shared this way."),
            "too_large": (409, "This dataset has too many files to be looked through, so it cannot be shared this way."),
            "unreadable": (409, "The cells and genes of this dataset cannot be read, so it cannot be shared this way."),
            "busy": (503, "The dataset is still being read. Try again in a moment."),
            "bad_view": (400, "The view was not understood, or is too large. Share the dataset without it."),
            "view_has_path": (400, "The view holds the path of a folder, in a title, a text or a condition. Take it out, or share the dataset without "
                                   "the view."),
            "bad_days": (400, f"A link lasts 1 to {share_links.MAX_DAYS} days.")}


def _error(status, reason, message, **more):
    return jsonify({"error": message, "reason": reason, **more}), status


def _limiter() -> RateLimiter:
    return current_app.extensions.setdefault("annzarro_share_limiter", RateLimiter())


def _page(instead=None, login=None):
    config = current_app.config
    if instead is None and not share_links.protected(config):
        instead = UNPROTECTED
    page = render_template("share.html", app_name=config.get("app_name", "AnnZarro"), instead=instead, login=login)
    return _harden(with_csp(make_response(page)))


def over(login):
    """The page in place of the sign-in for a browser whose link does not open now, with a link to it (``login``); None: it never had one."""
    why = share_links.had_one(current_app.config)
    return why and _page(access.GUEST_OUT[why][0], login)


def _opened(link):
    response = make_response(jsonify({"dataset": os.path.basename(link["path"]), "ends": link["ends"]}))
    response.headers["Cache-Control"] = "no-store"
    return response


def _open():
    config = current_app.config
    # the page does not know whether somebody is signed in, so it sends no token; a browser always says where a POST comes from
    if not csrf.origin_ok() or not (request.headers.get("Origin") or request.headers.get("Sec-Fetch-Site")):
        return csrf.refuse()
    wait = _limiter().take(request.remote_addr, TRIES)
    if wait is not None:
        response = _error(429, "too_many_tries", "Too many tries. Wait a minute.")
        response[0].headers["Retry-After"] = str(wait)
        return response
    body = request_body.json_object()
    token = body.get("token")
    if not share_links.protected(config):
        if transport.exposed() and share_links.spend(config, token):
            audit.record("share.refused", detail={"reason": "unprotected"}, outcome="refused")
        return _error(403, "unprotected", UNPROTECTED)
    if permissions.current_user()[0] is not None and access.guest() is None:
        return _error(409, "signed_in", "You are signed in here. Open the link in a private window.")
    # asked at the press and not by the page: the cookie is SameSite=Strict, so a page reached from a mail or another site comes without it
    met, link = share_links.pressed(config, token)
    if met == "open_here":          # the cookie it has goes on
        return _opened(link)
    if met == "share_waits":
        return _error(409, met, access.GUEST_OUT[met][0])
    if met == "not_open":
        return _error(404, met, NOT_OPEN)
    if met == "another_open" and body.get("instead") is not True:
        return _error(409, "another_open", "This browser has another shared dataset open. Opening this one closes it; you may need a new link for it.")
    https = transport.site_https(request.environ, config)
    try:
        lid, cookie = share_links.open_with(config, token, https=https)
    except share_links.ShareError:
        return _error(404, "not_open", NOT_OPEN)
    audit.record("share.opened", target=lid)
    link = share_links.read(config)[lid]
    response = _opened(link)
    response.set_cookie(share_links.cookie_name(config), cookie, max_age=max(1, int(link["ends"] - share_links.clock())), httponly=True,
                        samesite="Strict", secure=https, path=request.script_root or "/")
    return response


def _make():
    config, (user, _) = current_app.config, permissions.current_user()
    body, path = request_body.json_object(), request.args.get("dataset_path")
    if set(body) - _FIELDS or not isinstance(body.get("for", ""), str) or len(body.get("for", "")) > MAX_FOR \
            or not isinstance(body.get("first_only", True), bool):
        return _error(400, "bad_request", "The request was not understood.")
    if path and "://" not in path and not os.path.exists(path):
        return access.not_found(path)           # before the account's right: a dataset that is not theirs reads the same
    if not share_links.may_share(config, user):
        return _error(*_named("may_not_share"))
    if not path or not confinement.is_inside(path, confinement.allowed_roots(config)):
        return _error(400, "not_shareable", "Only a dataset in the data folders can be shared this way.")
    only_here = is_loopback(urlsplit("//" + request.host).hostname or "", names=True)
    if not (only_here or transport.site_https(request.environ, config) or share_policy.plain_http(config)):
        return _error(403, "unprotected", "A share link needs HTTPS: anybody on the way could read it. An administrator can set up HTTPS, or allow it "
                                          "without (server.share_links_http).")
    from .routes import data_routes
    try:
        data_routes.get_reader(path)
    except Exception as exc:
        return data_routes._reader_error_response(exc, path)
    try:
        lid, token = share_links.make(config, user, os.path.realpath(path), body.get("for", "").strip(), body.get("days", share_links.DAYS),
                                      body.get("first_only", True), body.get("view"))
    except share_links.ShareError as exc:
        return _error(*_named(exc.code))
    audit.record("share.made", target=lid, detail={"dataset": os.path.realpath(path)})
    return _harden(jsonify({"id": lid, "token": token, "ends": share_links.read(config)[lid]["ends"], "only_here": only_here}))


def _view():
    """The view that came with the link of the guest who asks; nobody else has one."""
    from . import share_view
    who = access.guest()
    if who is None:
        return _error(404, "not_found", "Not found")
    return _harden(jsonify({"view": share_view.read(current_app.config, who[len(share_links.PREFIX):])}))


def _named(code):
    status, message = _REFUSED[code]
    return status, code, message


def _links():
    """The requester's own links (``mine``: of this account, not of a removed one of the same name); an administrator's list has everybody's."""
    from .agent.tokens import same_account
    config, (user, is_admin) = current_app.config, permissions.current_user()
    now, rows, usage = share_links.clock(), [], share_usage.of(config)
    for lid, link in share_links.read(config).items():
        mine = link["owner"] == user and same_account(config, "user:" + user, link["account"])
        if not mine and not is_admin:
            continue
        browsers = sorted(link["browsers"].values(), key=lambda b: b["last"])
        state = link["state"] if link["state"] != "open" or now < link["ends"] else share_links.ENDED
        rows.append({"id": lid, "owner": link["owner"], "mine": mine, "for": link["for"], "dataset": access.shown_name(link["path"]), "made": link["made"],
                     "ends": link["ends"], "state": state, "why": link.get("why"), "first_only": link["first_only"], "opened": len(browsers),
                     "last": time.strftime("%Y-%m-%d", time.localtime(browsers[-1]["last"])) if browsers else None,          # the day and no more
                     "usage": usage(lid)})
    return _harden(jsonify({"may_share": share_links.may_share(config, user), "links": sorted(rows, key=lambda r: -r["made"])}))


def _end(lid):
    user, is_admin = permissions.current_user()
    if not share_links.end(current_app.config, lid, owner=None if is_admin else user):
        return _error(404, "not_found", "There is no such open link.")
    audit.record("share.ended", target=lid)
    return jsonify({"ok": True})


def _go_on(lid):
    user, is_admin = permissions.current_user()
    try:
        if not share_links.go_on(current_app.config, lid, owner=None if is_admin else user):
            return _error(404, "not_found", "There is no such waiting link.")
    except share_links.ShareError as exc:
        return _error(*_named(exc.code))
    audit.record("share.went_on", target=lid)
    return jsonify({"ok": True})


def _end_all():
    if not permissions.current_user()[1]:
        return _error(403, "admin_only", "Only an administrator can end all links.")
    owners = share_links.end_all(current_app.config)
    ended = sum(owners.values())
    audit.record("share.ended_all", detail={"links": ended, "owners": owners})
    return jsonify({"ended": ended, "owners": owners})


def at_start(app) -> None:
    """The configuration may be another than at the last start: links whose owners may not have them now wait, also where sign-in is off."""
    try:
        share_rights.look(app.config, always=True)
    except Exception:       # noqa: BLE001  (they open for nobody meanwhile, and the first request asks again)
        app.logger.exception("Share links whose owners lost the right could not be put on hold")


def _left(config, root) -> None:
    """A read led out of the dataset at ``root``. Where its share links cannot be put on hold, a guest's read fails and everybody else's goes on."""
    try:
        share_links.left(config, root)
    except Exception:       # noqa: BLE001  (whatever kept it from being written)
        if not has_request_context() or access.guest() is not None:
            raise
        current_app.logger.exception("A share link's dataset leads out of itself, but the link could not be put on hold")


def add_to(app, api_version) -> None:
    """Called after the sign-in wrapper: the page and the opening are for people without an account; the others ask for a sign-in here."""
    from .core import require_auth
    from annzarro.core import store_confine
    api, config = f"/api/{api_version}/share", app.config
    store_confine.on_leave(lambda root: _left(config, root))
    app.add_url_rule("/share", "share_page", access.gate("public", guest=True)(_page), methods=["GET"])
    app.add_url_rule(f"{api}/open", "share_open", csrf.exempt(access.gate("public", guest=True)(_open)), methods=["POST"])
    app.add_url_rule(f"{api}/view", "share_view", access.gate("public", guest=True)(_view), methods=["GET"])
    for route, name, view, kind, method in ((f"{api}/links", "share_make", _make, "dataset", "POST"), (f"{api}/links", "share_list", _links, "public", "GET"),
                                            (f"{api}/links/<lid>/end", "share_end", _end, "public", "POST"),
                                            (f"{api}/links/<lid>/go-on", "share_go_on", _go_on, "public", "POST"),
                                            (f"{api}/end-all", "share_end_all", _end_all, "public", "POST")):
        app.add_url_rule(route, name, access.gate(kind)(require_auth(view)), methods=[method])
