"""The page's routes for agents that connect by a request code, and for its own coming and going (contract 0.10.0: 3.3, 6.3, 6.5, 6.7).

``POST prompt`` gives the connect string, ``POST requests`` takes the code the agent printed (that is the Allow), ``POST grants/<id>/page``
is Use here and Move here, ``POST pages/<page>/bye`` the goodbye of a page that closes, ``POST new-key`` the New key button. All behind ``page_guard``; which user a page is of
is proven by its request, and the page id only says which of that user's pages is meant."""
from __future__ import annotations

from flask import current_app, g, jsonify, request

from annzarro.agent import fingerprint, wire
from annzarro.server.policy import agents as settings

from . import activity, datasets, every, grants, guard, identity, key_change, key_grants, levels, page_routes, pages, store, tokens
from .shape import PAGE_ID, Route, Shape

BASE = wire.API

PAGE = {"type": "string", "pattern": PAGE_ID}
REQUEST_BODY = Shape({"request": {"type": "string", "maxLength": 200}, "page": PAGE, "replaces": {"type": ["string", "null"], "default": None},
                      **page_routes.ALLOW_BODY.properties},
                     required=("request", "page", "datasets"), closed=False,
                     about="the code the user's agent printed, the page it was pasted in, and what Allow takes")
PAGE_BODY = Shape({"page": PAGE, **page_routes.SEEN}, required=("page",), closed=False, about="the page the agent belongs to from now on")
BYE_BODY = Shape({"load": PAGE, "count": {"type": "integer", "minimum": 1, "default": 1}}, required=("load",), closed=False,
                 about="which load of the page closes, and for the how many-th time (it can come back by Back)")


def _now():
    return grants.clock()


def _door():
    """``(fingerprint, port)`` of AnnZarro's key and its entrance (0: none in this process), or None where its key is gone since the start, which would
    have left agents off."""
    from . import entrance
    found = current_app.extensions.get(entrance.EXTENSION)
    try:
        return identity.read(page_routes._config()).fingerprint, found.port if found else 0
    except identity.IdentityError:
        return None


def prompt():
    """The connect string of a prompt, with the user's newest invitation. Asked anew at every Copy."""
    door, config, user = _door(), page_routes._config(), page_routes._user()
    if door is None:
        return guard.refuse("no_key", 503)
    account = tokens.account_of(config, user)
    found = store.update(config, lambda data: dict(key_grants.invitation(data, user, account, _now())))
    reply = jsonify({"connect": fingerprint.connect_string(door[0], found["invite"], door[1]), "expires": grants.iso(found["ends_ts"]),
                     "server_key": door[0], "port": door[1]})
    reply.headers["Cache-Control"] = "no-store"
    return reply


def _code(text):
    """The pasted text as a request code, or the name of what is wrong with it."""
    try:
        code = fingerprint.read(text)
    except fingerprint.NotCopiedRight:
        return None, "copied_wrongly"
    except ValueError:
        try:
            fingerprint.read_connect_string(text)
        except fingerprint.NotCopiedRight:
            return None, "copied_wrongly"
        except ValueError:
            pass
        return None, "not_a_request_code"
    return (code, None) if code.startswith(wire.AGENT_KEY_PREFIX) else (None, "not_a_request_code")


def _still(row, page):
    """The pasted request as it is now. Where its agent has collected it meanwhile it is a grant, which the next state shows; the answer is the
    request the user decided on."""
    data, now = page_routes.read_row(row["id"], row)
    return jsonify(key_grants.shown(data, now if grants.is_request(now) else row, page))


def paste():
    body, config, user = guard.body(), page_routes._config(), page_routes._user()
    bad = REQUEST_BODY.refusal(body)
    code, wrong = _code(body.get("request")) if bad != "request" else (None, "not_a_request_code")
    if wrong:
        return guard.refuse(wrong, 400)
    if bad == "datasets":
        return page_routes._bad_datasets()
    if bad is not None:
        return guard.refuse(f"bad_{bad}", 400)
    chosen, refused = page_routes._clean_datasets(body["datasets"])
    if refused:
        return page_routes._bad_datasets(body["datasets"], refused)
    chosen = list(chosen.values())
    asked = REQUEST_BODY.clean(body)
    if not chosen and not asked["every"]:
        return page_routes._bad_datasets()
    if asked["every"] and not every.offered(config, user):
        return guard.refuse("every_not_offered", 403)
    given = grants.given(chosen, asked["see_view"], settings.setting(config, "agent.images"),
                         datasets.names(config, g.agent_user, {"datasets": chosen}), every.new(_now()) if asked["every"] else None)
    account, page = tokens.account_of(config, user), asked["page"]
    try:
        row = store.update(config, lambda data: dict(key_grants.paste(data, user, account, code, page, given, body.get("version"),
                                                                      asked["replaces"], _now())))
    except grants.GrantError as error:
        more = {"version": key_grants.paste_version(store.read(config), user, code)} if error.code == grants.MOVED else {}
        return guard.refuse(error.code, error.status, **more)
    pages.pressed(config, user, page)
    return _still(row, page)


def use_here(gid):
    body, config, user = guard.body(), page_routes._config(), page_routes._user()
    if PAGE_BODY.refusal(body) is not None:
        return guard.refuse("bad_page", 400)
    page = body["page"]
    try:
        grant = store.update(config, lambda data: dict(key_grants.use_here(data, user, gid, page, body.get("version"), _now())))
    except grants.GrantError as error:
        return page_routes._error(error, gid)
    pages.pressed(config, user, page)
    if grants.is_request(grant):
        return _still(grant, page)
    activity.record(config, user=user, text=activity.phrase('You moved "{name}" to this page.', name=grant["name"]), action="agent.page",
                    grant=gid, agent=grant["name"], via="web", address=request.remote_addr)
    levels.sweep(config)          # a level of the page before ends with the move
    page_routes._stop_drawings()
    return jsonify(page_routes._now(gid, grant, page))


def goodbye(page):
    body = guard.body()
    if BYE_BODY.refusal(body) is not None:
        return guard.refuse("bad_load", 400)
    said = BYE_BODY.clean(body)
    if not pages.goodbye(page_routes._config(), page_routes._user(), page, said["load"], said["count"]):
        return guard.refuse("not_found", 404)
    levels.sweep(page_routes._config())          # what this page let its agents do ends with it, also if it comes back
    return jsonify({"bye": True})


def make_new_key(config, instance, presser):
    """New key, for the page without sign-in and for administrators (:mod:`.admin_routes`)."""
    try:
        changed = key_change.now(config, instance)
    except identity.IdentityError as error:
        return guard.refuse("new_key_unfinished", 503, message=str(error))        # what was done holds; asked again it is completed
    key_change.tell(config, changed, presser, request.remote_addr)
    return jsonify({"server_key": changed.fingerprint, "ended": len(changed.ended), "locked": presser == grants.OWNER})


def new_key():
    if current_app.config.get("auth_enabled", False):
        return guard.refuse("admin_only", 403)          # it ends the agents of every user
    return make_new_key(page_routes._config(), page_routes._instance(), page_routes._user())


ROUTES = (
    Route("prompt", "POST", "prompt", prompt),
    Route("request_paste", "POST", "requests", paste, REQUEST_BODY),
    Route("grant_page", "POST", "grants/<gid>/page", use_here, PAGE_BODY),
    Route("page_bye", "POST", "pages/<page>/bye", goodbye, BYE_BODY),
    Route("new_key", "POST", "new-key", new_key),
)


def add_to(bp):
    for route in ROUTES:
        bp.add_url_rule(f"{BASE}/{route.path}", route.endpoint, guard.page_guard(route.view, visitors=route.endpoint != "new_key"),
                        methods=[route.method])
