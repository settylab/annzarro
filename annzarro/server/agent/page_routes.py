"""The page routes of the agent interface (M2-CONTRACT section 3): what the user's page calls, all behind ``page_guard``.

Every decision here is the user's: allow, deny, revoke, pause, scope, pairing. No token reaches these routes (the guard refuses a
bearer), and no route of the agent side (``/mcp``) calls them. A grant that is not the requester's is "not found".
"""
from __future__ import annotations

from annzarro.agent import wire
from flask import current_app, g, jsonify, request

from . import activity, datasets, grants, guard, levels, owner, pairing, proposals, state as state_module, store, tokens, views
from .shape import PAGE_ID, Route, Shape
from annzarro.server.policy import agents as settings

BASE = wire.API
MAX_DATASETS = 50
MAX_DORMANT = 10000
MAX_DATASET_PATH = 1000

# ---- the bodies the page sends: one declared shape for each, the same description the page reads from the contract ------------------

ALLOW_BODY = Shape({"datasets": {"type": "array", "minItems": 1, "maxItems": MAX_DATASETS, "items": {"type": "string"}},
                    "see_view": {"type": "boolean", "default": False}},
                   required=("datasets",), closed=False, about="the datasets the user ticked, and whether the agent may see the view")
LEVEL_BODY = Shape({"level": {"type": "string", "enum": list(levels.LEVELS)}, "page": {"type": "string", "pattern": PAGE_ID},
                    "renew": {"type": "boolean", "default": False}},
                   required=("level", "page"), about="the level this page lets the agent have, or the page keeping it (renew)")
SCOPE_ADD_BODY = Shape({"dataset": {"type": "string"}, "add": {"type": "boolean", "enum": [True]}}, required=("dataset", "add"),
                       about="add this dataset to an allowed grant")
SCOPE_VIEW_BODY = Shape({"see_view": {}}, required=("see_view",), about="the row's tick after Allow")
SCOPE_SET_BODY = Shape({"dataset": {"type": "string"}, "images": {}, "values": {}}, required=("dataset",), closed=False,
                       about="what one dataset of a grant may hand out")
PAUSE_ALL_BODY = Shape({"paused": {"type": "boolean", "default": True}}, closed=False, about="pause or resume every agent of the user")
VIEW_BODY = Shape({"page": {"type": "string", "pattern": PAGE_ID},
                   "dataset": {"type": "string", "minLength": 1, "maxLength": MAX_DATASET_PATH},
                   "view": {"type": "object"},
                   "panels": {"type": ["object", "null"], "default": None},
                   "dormant": {"type": "integer", "minimum": 0, "maximum": MAX_DORMANT, "default": 0}},
                  required=("page", "dataset", "view"),
                  about="the view the page has applied, the records of its panels, and how many parts of the kept filter the dataset lacks")


def _config():
    return current_app.config


def _user():
    return grants.user_key(g.agent_user)


def _error(error: grants.GrantError):
    return guard.refuse(error.code, error.status)


def _instance():
    return current_app.extensions["annzarro_agent"].instance


def _event(grant, text, action, **detail):
    activity.record(_config(), user=_user(), text=text, action=action, grant=grant["id"] if grant else None,
                    agent=grant["name"] if grant else None, via="web", address=request.remote_addr, detail=detail)


# ---- state, pairing --------------------------------------------------------------------------------------------------------

def _named(rows):
    """``(rows, {what a row calls a dataset: the name the dataset button shows})`` (``datasets.for_page``)."""
    return datasets.for_page(_config(), g.agent_user, rows)


def _records(rows):
    """:func:`_named` for activity records. A restricted user's hold the name already (``activity.about``)."""
    if not datasets.restricted(g.agent_user):
        return _named(rows)
    return rows, {row["dataset"]: row["dataset"] for row in rows if row.get("dataset")}


def _grant_reply(grant):
    data = store.read(_config())
    [row], _ = _named([grants.public(grant, data["paused"].get(_user(), False), data, config=_config())])
    return jsonify(row)


def _no_dataset(code, status, *names):
    """The refusal of a dataset that is not there for this user; where a name means two, it also says what to do."""
    namesake = any(datasets.has_namesake(_config(), g.agent_user, name) for name in names)
    return guard.refuse(code, status, **(datasets.NAMESAKE.for_page if namesake else {}))


def get_state():
    token = request.headers.get(owner.HEADER)
    tag = state_module.etag(_config(), _user(), _instance(), token)
    headers = {"ETag": tag, "Cache-Control": "no-store"}
    if request.headers.get("If-None-Match") == tag:
        reply = current_app.response_class(status=304)
    else:
        body = state_module.build(_config(), _user(), _instance(), token)
        body["dataset_names"] = {}
        for key in ("grants", "renders", "drawn", "proposals", "activity_tail"):
            body[key], names = (_records if key == "activity_tail" else _named)(body[key])
            body["dataset_names"].update(names)
        reply = jsonify(body)
    reply.headers.update(headers)
    return reply


def make_pairing():
    ready = pairing.prepare(store.read(_config()))                     # the slow hash, outside the store lock
    account = tokens.account_of(_config(), _user())
    made = store.update(_config(), lambda data: pairing.make(data, _user(), grants.clock(), ready, account))
    activity.record(_config(), user=_user(), text="You made a pairing code.", action="agent.pairing_made", address=request.remote_addr)
    return jsonify({"code": made["code"], "expires": grants.iso(made["expires_ts"])})


def void_pairing():
    had = store.update(_config(), lambda data: pairing.void(data, _user()))
    if had:
        activity.record(_config(), user=_user(), text="You voided the pairing code.", action="agent.pairing_voided",
                        address=request.remote_addr)
    return jsonify({"voided": had})


# ---- the user's decisions on one grant -------------------------------------------------------------------------------------

def _decide(action, mutate, text, extra=None):
    """Run ``mutate(data)`` -> grant under the store's lock and record it. ``text`` is a format string over ``name``."""
    def run(data):
        grant = mutate(data)
        return dict(grant)
    try:
        grant = store.update(_config(), run)
    except grants.GrantError as error:
        return _error(error)
    _event(grant, activity.phrase(text, name=grant["name"]), f"agent.{action}", **(extra or {}))
    return _grant_reply(grant)


def _clean_datasets(raw):
    """The datasets the user ticked (a list ``ALLOW_BODY`` accepted), each one this user may give an agent; None when one is not. A
    restricted user's page sends the names it is shown; the grant keeps the path, which no later grant renames."""
    out = {}
    for text in raw:
        text = datasets.written(g.agent_user, text)
        real = datasets.resolve(_config(), g.agent_user, text)
        if real is None:
            return None
        out.setdefault(real, text)          # two spellings of one dataset are one
    return list(out.values())


def allow(gid):
    body = guard.body()
    bad = ALLOW_BODY.refusal(body)
    chosen = None if bad == "datasets" else _clean_datasets(body["datasets"])
    if chosen is None:
        return _no_dataset("bad_datasets", 400, *([] if bad == "datasets" else body["datasets"]))
    if bad is not None:
        return guard.refuse("bad_see_view", 400)
    see_view = ALLOW_BODY.clean(body)["see_view"]
    cap = settings.setting(_config(), "agent.images")
    called = datasets.names(_config(), g.agent_user, {"datasets": chosen})
    return _decide("allow", lambda data: grants.allow(data, _user(), gid, chosen, see_view, grants.clock(), images_cap=cap, called=called),
                   'You allowed "{name}".', {"datasets": len(chosen), "see_view": see_view})


def deny(gid):
    reply = _decide("deny", lambda data: grants.deny(data, _user(), gid, grants.clock()), 'You denied "{name}".')
    if reply.status_code == 200:
        proposals.end_for_grant(_config(), gid)
    _stop_drawings()
    return reply


def _stop_drawings():
    """After a decision that stops an agent or changes a scope: its drawings end or ask again now (render_routes.stop_drawings)."""
    from . import render_routes
    render_routes.stop_drawings(_config(), _user())


def revoke(gid):
    reply = _decide("revoke", lambda data: grants.revoke(data, _user(), gid), 'You revoked "{name}".')
    if reply.status_code == 200:
        proposals.end_for_grant(_config(), gid)
    views.drop(_config(), _user())
    _stop_drawings()
    levels.sweep(_config())
    return reply


def pause(gid):
    reply = _decide("pause", lambda data: grants.set_paused(data, _user(), gid, True), 'You paused "{name}".')
    _stop_drawings()
    levels.sweep(_config())
    return reply


def resume(gid):
    levels.sweep(_config())      # a pause ends a level; one not yet swept must not survive the end of the pause
    return _decide("resume", lambda data: grants.set_paused(data, _user(), gid, False), 'You resumed "{name}".')


def level(gid):
    """The user's choice of a level for this page, or the page keeping it (``renew``); contract section 8.1."""
    body = guard.body()
    if LEVEL_BODY.refusal(body) is not None:
        return guard.refuse("bad_level", 400)
    chosen, page, renew = (LEVEL_BODY.clean(body)[key] for key in ("level", "page", "renew"))
    try:
        grant = levels.choose(_config(), _user(), gid, chosen, page, renew, request.remote_addr)
    except grants.GrantError as error:
        return _error(error)
    return _grant_reply(grant)


def _add_dataset(gid, body):
    """"Add this dataset" (contract section 9): the one way an allowed grant gains a dataset, resolved under the user's own access."""
    if SCOPE_ADD_BODY.refusal(body) is not None:
        return guard.refuse("bad_scope", 400)
    dataset = datasets.written(g.agent_user, body["dataset"])
    real = datasets.resolve(_config(), g.agent_user, dataset)
    if real is None:
        return _no_dataset("not_found", 404, body["dataset"])
    cap = settings.setting(_config(), "agent.images")
    called = datasets.names(_config(), g.agent_user, {"datasets": [dataset]})[dataset]

    def run(data):
        grant = grants.owned(data, _user(), gid)
        have = datasets.in_grant(_config(), g.agent_user, grant, dataset) is not None
        if grant["status"] == "allowed" and have:
            return dict(grant), False
        return dict(grants.add_dataset(data, _user(), gid, dataset, images_cap=cap, most=MAX_DATASETS, called=called)), True
    try:
        grant, added = store.update(_config(), run)
    except grants.GrantError as error:
        return _error(error)
    if added:
        _event(grant, activity.about(_config(), _user(), 'You let "{name}" work with {dataset}.', dataset, name=grant["name"])["text"],
               "agent.scope_add", dataset=dataset[:100])
    return _grant_reply(grant)


def scope(gid):
    body = guard.body()
    if "add" in body:
        return _add_dataset(gid, body)
    if "dataset" not in body and "see_view" in body:        # the row's tick after Allow: ``{"see_view"}`` alone
        if SCOPE_VIEW_BODY.refusal(body) is not None:
            return guard.refuse("bad_scope", 400)
        reply = _decide("scope", lambda data: grants.set_see_view(data, _user(), gid, body["see_view"]),
                        'You changed what "{name}" may receive.', {"see_view": body["see_view"]})
        if reply.status_code == 200 and body["see_view"] is False:
            views.drop(_config(), _user())          # the tick is cleared: the view goes now
        return reply
    if SCOPE_SET_BODY.refusal(body) is not None:
        return guard.refuse("bad_dataset", 400)
    dataset = body["dataset"]
    images, values = body.get("images"), body.get("values")
    if images is None and values is None:
        return guard.refuse("nothing_to_set", 400)
    cap, values_on = settings.setting(_config(), "agent.images"), settings.setting(_config(), "agent.values")

    def run(data):
        entry = datasets.named_in_grant(_config(), g.agent_user, grants.owned(data, _user(), gid), dataset) or dataset
        return grants.set_scope(data, _user(), gid, entry, images, values, images_cap=cap, values_on=values_on)
    reply = _decide("scope", run,
                    'You changed what "{name}" may receive.', {"dataset": dataset[:100], "images": images, "values": values})
    if reply.status_code == 404 and reply.get_json()["error"] == "dataset_not_in_grant":
        return _no_dataset("dataset_not_in_grant", 404, dataset)
    _stop_drawings()
    return reply


# ---- all agents ------------------------------------------------------------------------------------------------------------

def pause_all():
    body = guard.body()
    if PAUSE_ALL_BODY.refusal(body) is not None:
        return guard.refuse("bad_paused", 400)
    paused = PAUSE_ALL_BODY.clean(body)["paused"]
    if not paused:
        levels.sweep(_config())      # as in ``resume``
    store.update(_config(), lambda data: data["paused"].__setitem__(_user(), paused))
    if paused:
        views.drop(_config(), _user())       # a paused agent has no view to look at, and none is kept for later
        _stop_drawings()
        levels.sweep(_config())
    activity.record(_config(), user=_user(), text="You paused all agents." if paused else "You resumed all agents.",
                    action="agent.pause_all" if paused else "agent.resume_all", address=request.remote_addr)
    return jsonify({"paused": paused})


def revoke_all():
    def run(data):
        now = grants.clock()
        ended = []
        for grant in grants.user_grants(data, _user(), now):
            if grant["status"] in ("pending", "allowed"):
                grants.revoke(data, _user(), grant["id"])
                ended.append(grant["id"])
        return ended
    ended = store.update(_config(), run)
    for gid in ended:
        proposals.end_for_grant(_config(), gid)
    views.drop(_config(), _user())
    _stop_drawings()
    levels.sweep(_config())
    activity.record(_config(), user=_user(), text=f"You revoked all agents ({len(ended)}).", action="agent.revoke_all",
                    address=request.remote_addr, detail={"grants": ended})
    return jsonify({"revoked": len(ended)})


# ---- the view and the activity ---------------------------------------------------------------------------------------------

def view_upload(body):
    """``PUT view``'s body as the server takes it (M2-CONTRACT 3h item 2), or None: ``{"page", "dataset", "view", "panels",
    "dormant"}``. ``VIEW_BODY`` says what it holds; nothing else of the page's state (above all the user's filter intent) is taken. A pure
    function: the page's test mock accepts a body through it and nothing else."""
    return None if VIEW_BODY.refusal(body) is not None else VIEW_BODY.clean(body)


def put_view():
    upload = view_upload(guard.body())
    if upload is None:
        return guard.refuse("bad_view", 400)
    data = store.read(_config())
    now = grants.clock()
    seeing = [x for x in grants.user_grants(data, _user(), now) if x["status"] == "allowed" and x["see_view"] and grants.live(x, now)
              and not x["paused"] and not data["paused"].get(_user())]
    # a view is kept only for a dataset some grant with the tick holds; a page that moved elsewhere loses its own view, no other's
    if not any(datasets.in_grant(_config(), g.agent_user, x, upload["dataset"]) for x in seeing):
        views.drop_page(_config(), _user(), upload["page"])
        return _no_dataset("no_view_grant", 409, upload["dataset"])
    view, panels = views.normal(upload["view"], upload["panels"])
    if not views.put(_config(), _user(), upload["page"], upload["dataset"], view, panels, upload["dormant"]):
        return guard.refuse("view_too_large", 413)
    return jsonify({"kept": True})


def get_activity():
    before = request.args.get("before")
    try:
        cursor = int(before) if before else None
    except ValueError:
        return guard.refuse("bad_before", 400)
    rows, more = activity.of(_config(), _user(), grant=request.args.get("agent") or None, before=cursor)
    rows, names = _records(rows)
    reply = jsonify({"records": rows, "before": more, "dataset_names": names})
    reply.headers["Cache-Control"] = "no-store"
    return reply


ROUTES = (
    Route("state", "GET", "state", get_state),
    Route("pairing_make", "POST", "pairing", make_pairing),
    Route("pairing_void", "DELETE", "pairing", void_pairing),
    Route("grant_allow", "POST", "grants/<gid>/allow", allow, ALLOW_BODY),
    Route("grant_deny", "POST", "grants/<gid>/deny", deny),
    Route("grant_revoke", "POST", "grants/<gid>/revoke", revoke),
    Route("grant_pause", "POST", "grants/<gid>/pause", pause),
    Route("grant_resume", "POST", "grants/<gid>/resume", resume),
    Route("grant_scope", "POST", "grants/<gid>/scope", scope, forms={"add": SCOPE_ADD_BODY, "see_view": SCOPE_VIEW_BODY, "images": SCOPE_SET_BODY}),
    Route("grant_level", "POST", "grants/<gid>/level", level, LEVEL_BODY),
    Route("pause_all", "POST", "pause-all", pause_all, PAUSE_ALL_BODY),
    Route("revoke_all", "POST", "revoke-all", revoke_all),
    Route("view_put", "PUT", "view", put_view, VIEW_BODY),
    Route("activity", "GET", "activity", get_activity),
)


def add_to(bp):
    page = guard.page_guard
    for route in ROUTES:
        bp.add_url_rule(f"{BASE}/{route.path}", route.endpoint, page(route.view), methods=[route.method])
