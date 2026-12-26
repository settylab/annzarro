"""The page routes of the drawing lane (M2 contract section 3; amendment 3, "Surface added"), all behind ``page_guard``.

``POST renders/<id>/consent | decline | claim | heartbeat | done | cancel``, ``PUT renders/<id>/panels/<panel>``, ``GET renders/<id>`` and
``GET renders/<id>/panels/<panel>/<format>``. They also feed ``GET state`` (``renders`` and ``drawn``) and keep its ETag honest.

The holder of a claim proves it with the token ``claim`` gave, in the header ``X-AnnZarro-Claim``; a session alone cannot upload, renew or finish.
Requests of another user are "not found". Nothing here reads a bearer token (the guard refuses one) and nothing returns an image to anyone
but the user the drawing was made for.
"""
from __future__ import annotations

from annzarro.agent import wire
from annzarro.agent.describe import label
from flask import current_app, g, jsonify, request, send_file

from annzarro.server import atomic_store
from . import activity, grants, guard, render_linkage, renders, state as state_module, store
from .shape import Route, Shape
from annzarro.server.policy import agents as settings

BASE = wire.API + "/renders"
CLAIM_HEADER = "X-AnnZarro-Claim"
MAX_BODY = 64 * 1024                   # a body that is not an upload
DRAWN_SHOWN = 12

CONSENT_BODY = Shape({"always": {"type": "boolean", "default": False}, "version": {}}, closed=False,
                     about="Draw, and whether to let this agent draw this dataset unasked (then with the version of its grant the user saw)")
CLAIM_BODY = Shape({"kind": {"type": "string", "enum": list(renders.CLAIM_AFTER_S)}}, required=("kind",), closed=False,
                   about="how this page ranks for the request: a visible tab on the same dataset, any visible tab, a hidden tab")
# the heartbeat is read leniently: a phase that is none of PHASES, and a current plot that is not one of the request's, change nothing
HEARTBEAT_BODY = Shape({"phase": {}, "current": {}}, closed=False, about="the phase the page is in and the plot it is drawing now")
IMAGE_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"}


def _config():
    return current_app.config


def _user():
    return g.agent_key


def _body(limit=MAX_BODY):
    if request.content_length is not None and request.content_length > limit:
        raise renders.RenderError("body_too_large", 413)
    return guard.body()


def _grant(data, req):
    return data["grants"].get(req["grant"])


def stop_drawings(config, user):
    """End or re-ask what the user's decision just stopped. Called by the routes that stop an agent (Pause, Pause all, Revoke, Deny, the end
    of a session) or change a scope, after their own write, so the agent hears at once. A lock that is not given in time is not an error
    here: the grants write has committed, and the next heartbeat or poll does it."""
    try:
        renders.stop_paused(config, user)
    except atomic_store.LockTimeout:
        pass


def _stop_paused():
    renders.stop_paused(_config(), _user())


def _answer(call):
    """Run a route body; a ``RenderError`` is the answer ``{"error": code}`` with its status (and ``Retry-After``)."""
    try:
        return call()
    except renders.RenderError as error:
        reply = guard.refuse(error.code, error.status, **(error.refused.for_page if error.refused else {}))
        if error.retry_after is not None:
            reply.headers["Retry-After"] = str(error.retry_after)
        return reply


def _event(req, text, action, **detail):
    activity.record(_config(), user=_user(), **activity.about(_config(), _user(), text, req["dataset"], agent=req["agent"], n=str(len(req["panels"]))),
                    action=action, grant=req["grant"], agent=req["agent"], via="web", address=request.remote_addr,
                    detail={"request": req["id"], "sha256": req["sha256"], "panels": [p["id"] for p in req["panels"]], **detail})


def _shown(req):
    return renders.shown(_config(), req)


# ---- the user's decisions ---------------------------------------------------------------------------------------------------------

def consent(rid):
    def run():
        body = _body()
        if CONSENT_BODY.refusal(body) is not None:
            raise renders.RenderError("bad_always")
        always = CONSENT_BODY.clean(body)["always"]
        req, applied = renders.consent(_config(), _user(), rid, always, settings.setting(_config(), "agent.images"), body.get("version"))
        _event(req, 'You let "{agent}" draw {n} plots of {dataset} and receive the images.', "agent.render_consent", always=applied)
        return jsonify({"request": _shown(req), "always": applied})
    return _answer(run)


def decline(rid):
    def run():
        req = renders.decline(_config(), _user(), rid)
        _event(req, 'You declined a drawing for "{agent}".', "agent.render_declined")
        return jsonify({"request": _shown(req)})
    return _answer(run)


def cancel(rid):
    def run():
        req, paused = renders.cancel_by_user(_config(), _user(), rid)
        _event(req, 'You cancelled a drawing for "{agent}".', "agent.render_cancelled", paused=paused)
        if paused:
            activity.record(_config(), user=_user(), text=activity.phrase('"{agent}" is paused: you cancelled its last 3 drawings.', agent=req["agent"]),
                            action="agent.pause", grant=req["grant"], agent=req["agent"], via="web", address=request.remote_addr,
                            detail={"reason": "three_cancels"})
        return jsonify({"request": _shown(req), "paused": paused})
    return _answer(run)


# ---- the page that draws -----------------------------------------------------------------------------------------------------------

def claim(rid):
    def run():
        body = _body()
        renders.find(renders.read(_config()), _user(), rid)      # someone else's is not found, whatever the body says
        _stop_paused()
        if CLAIM_BODY.refusal(body) is not None:
            raise renders.RenderError("bad_kind")
        return jsonify(renders.claim(_config(), _user(), rid, body["kind"]))
    return _answer(run)


def heartbeat(rid):
    def run():
        body = _body()
        _stop_paused()
        req = renders.heartbeat(_config(), _user(), rid, request.headers.get(CLAIM_HEADER), body.get("phase"), body.get("current"))
        return jsonify({"request": _shown(req), "stop": req["status"] != "claimed"})
    return _answer(run)


def put_panel(rid, panel):
    def run():
        _stop_paused()
        limit = renders.limits(_config())["request_bytes"] * 4 // 3 + 65536
        data = store.read(_config())
        found = renders.find(renders.read(_config()), _user(), rid)
        grant = _grant(data, found)
        if grant is None or grant["status"] != "allowed":
            raise renders.RenderError("not_allowed", 403)
        req = renders.put_panel(_config(), _user(), rid, request.headers.get(CLAIM_HEADER), panel, _body(limit), grant,
                                renders.limits(_config())["values"])
        if req["status"] != "claimed" and panel not in req["results"]:
            raise renders.RenderError("paused", 409)      # the stop came while the upload was being read; nothing of it was kept
        return jsonify({"request": _shown(req)})
    return _answer(run)


def done(rid):
    def run():
        _stop_paused()
        req = renders.done(_config(), _user(), rid, request.headers.get(CLAIM_HEADER))
        sizes = {p: {f: i["bytes"] for f, i in (r.get("images") or {}).items()} for p, r in req["results"].items()}
        good = sum(1 for r in req["results"].values() if r["ok"])
        if req["status"] not in ("done", "partial", "failed"):      # stopped before the end: nothing was finished, so nothing is said to be drawn
            _event(req, 'Drawing for "{agent}" stopped: you paused it.' if "paused" in req["why"] else 'Drawing for "{agent}" stopped before it was finished.',
                   "agent.render_stopped", status=req["status"])
        else:
            _event(req, 'AnnZarro drew {n} plots of {dataset} for "{agent}" (images sent).', "agent.render_done", bytes=req["bytes"], sizes=sizes,
                   drawn=good, status=req["status"])
        return jsonify({"request": _shown(req)})
    return _answer(run)


# ---- reading ------------------------------------------------------------------------------------------------------------------------

def _need_readable(req):
    """The user's own reading is stopped by one thing only: a dataset that is closed to them (not by a stopped grant or Images off)."""
    refused = renders.closed(_config(), req)
    if refused is not None:
        raise renders.RenderError("not_in_scope", 403, refused=refused)


def get_one(rid):
    def run():
        req = renders.find(renders.read(_config()), _user(), rid)
        _need_readable(req)
        one = request.args.get("panel")          # "Copy Python": the whole file of one plot, made when the user presses (never in the state)
        config = _config()
        document = renders.document_of(config, rid) if req["status"] in ("done", "partial") and one is None else None
        detail = []
        for p in req["panels"]:
            got = req["results"].get(p["id"]) or {}
            if not got.get("ok") or one not in (None, p["id"]):
                continue
            linked = render_linkage.of_panel(req, p["id"], got, document)
            if one is not None:
                linked["python"] = render_linkage.whole_file(config, req, p["id"], got)
            detail.append(linked)
        return jsonify({**_shown(req), "panels_detail": detail})
    return _answer(run)


def get_image(rid, panel, fmt):
    def run():
        req = renders.find(renders.read(_config()), _user(), rid)
        _need_readable(req)
        path, mime = renders.image_path(_config(), req, panel, fmt)
        reply = send_file(str(path), mimetype=mime, conditional=False, as_attachment=request.args.get("download") == "1",
                          download_name=f"{panel}.{fmt}")
        reply.headers.update(IMAGE_HEADERS)
        return reply
    return _answer(run)


# ---- GET state ------------------------------------------------------------------------------------------------------------------------

def _renders_for(config, user):
    renders.stop_paused(config, user)      # the state a page polls shows a paused agent's drawing as ended at once
    data = renders.read(config)
    mine = sorted((r for r in data["requests"].values() if r["user"] == user), key=lambda r: r["created_ts"])
    # the "always" tick is offered only where the site lets a user choose "on" (agent.images "on"; under "ask" every drawing asks)
    always = settings.setting(config, "agent.images") == "on"
    return [{**renders.shown(config, r), "consent_needed": r["status"] == "queued" and not r["consent"], "always_offered": always} for r in mine]


def _drawn_for(config, user):
    data = renders.read(config)
    root = request.script_root or ""
    done = sorted((r for r in data["requests"].values() if r["user"] == user and r["status"] in ("done", "partial", "cancelled", "failed")
                   and any(x["ok"] for x in r["results"].values())
                   and renders.closed(config, r) is None),
                  key=lambda r: -r["ended_ts"])[:DRAWN_SHOWN]
    out = []
    for r in done:
        panels = []
        for p in r["panels"]:
            got = r["results"].get(p["id"])
            if not got or not got["ok"]:
                continue
            urls = {f: f"{root}{BASE}/{r['id']}/panels/{p['id']}/{f}" for f in got["images"]}
            linked = render_linkage.of_panel(r, p["id"], got)
            linked.pop("python", None)          # the state holds no file: the page asks for one plot's when the user presses (get_one)
            panels.append({**renders.titled(p), **linked, "urls": urls})
        first = next((x for x in panels if "png" in x["urls"] or x["urls"]), None)
        out.append({"id": r["id"], "grant": r["grant"], "agent": r["agent"], "at": grants.iso(r["ended_ts"]), "description": label(r["reason"], 200) or label(r["set_name"]),
                    "dataset": r["dataset"], "status": r["status"],
                    "thumb_url": (first["urls"].get("png") or next(iter(first["urls"].values()))) if first else None, "panels": panels})
    return out


ROUTES = (
    Route("render_consent", "POST", "<rid>/consent", consent, CONSENT_BODY),
    Route("render_decline", "POST", "<rid>/decline", decline),
    Route("render_claim", "POST", "<rid>/claim", claim, CLAIM_BODY),
    Route("render_heartbeat", "POST", "<rid>/heartbeat", heartbeat, HEARTBEAT_BODY),
    Route("render_done", "POST", "<rid>/done", done),
    Route("render_cancel", "POST", "<rid>/cancel", cancel),
    Route("render_put_panel", "PUT", "<rid>/panels/<panel>", put_panel),
    Route("render_get", "GET", "<rid>", get_one),
    Route("render_image", "GET", "<rid>/panels/<panel>/<fmt>", get_image),
)


def add_to(bp):
    page = guard.page_guard(visitors=True)
    for route in ROUTES:
        bp.add_url_rule(f"{BASE}/{route.path}", route.endpoint, page(route.view), methods=[route.method])

    state_module.PROVIDERS["renders"] = _renders_for
    state_module.PROVIDERS["drawn"] = _drawn_for
    if renders.stamp not in state_module.STAMPS:
        state_module.STAMPS.append(renders.stamp)
