"""The page routes of the agent interface (M2-CONTRACT section 3): what the user's page calls, all behind ``page_guard``.

Every decision here is the user's: allow, deny, revoke, pause, scope, pairing. No token reaches these routes (the guard refuses a
bearer), and no route of the agent side (``/mcp``) calls them. A grant that is not the requester's is "not found".
"""
from __future__ import annotations

import json
import re

from annzarro.agent import wire
from flask import current_app, g, jsonify, request

from . import activity, datasets, every, grants, guard, guides, levels, owner, pages, pairing, proposals, quiet, renders, state as state_module, store, table_filters, told, tokens, view_form, views, outside
from .shape import PAGE_ID, Route, Shape
from annzarro.server import access, confinement
from annzarro.server.policy import agents as settings

BASE = wire.API
MAX_DATASETS = 50
MAX_DORMANT = 10000
MAX_DATASET_PATH = 1000

# ---- the bodies the page sends: one declared shape for each, the same description the page reads from the contract ------------------

#: The version of the state the user saw (``grants.version``), sent with what raises. Read leniently: anything but the one now is an old one.
SEEN = {"version": {}}
ALLOW_BODY = Shape({"datasets": {"type": "array", "maxItems": MAX_DATASETS, "items": {"type": "string"}},
                    "every": {"type": "boolean", "default": False}, "see_view": {"type": "boolean", "default": False}, "page": {"type": "string", "pattern": PAGE_ID}, **SEEN},
                   required=("datasets",), closed=False, about="the datasets the user ticked (at least one, but with ``every``: every dataset the user can open), whether the agent may see "
                                                                "the view, and the page they are in")
LEVEL_BODY = Shape({"level": {"type": "string", "enum": list(levels.LEVELS)}, "page": {"type": "string", "pattern": PAGE_ID},
                    "renew": {"type": "boolean", "default": False}, "images": {"type": "boolean", "default": False}, **SEEN},
                   required=("level", "page"), about="the level this page lets the agent have, or the page keeping it (renew), or giving back its own as it closes (renew, ask); images: the question the user "
                                                     "answered said that images are then drawn without asking")
SCOPE_ADD_BODY = Shape({"dataset": {"type": "string"}, "add": {"type": "boolean", "enum": [True]}, **SEEN}, required=("dataset", "add"),
                       about="add this dataset to an allowed grant")
SCOPE_ADD_SEVERAL_BODY = Shape({"datasets": {**ALLOW_BODY.properties["datasets"], "minItems": 1}, "add": {"type": "boolean", "enum": [True]}, **SEEN},
                               required=("datasets", "add"), about="add all of these datasets to an allowed grant, or none")
MARK = {"type": "string", "pattern": grants.MARK_PATTERN}
SCOPE_REMOVE_BODY = Shape({"mark": MARK, "remove": {"type": "boolean", "enum": [True]}, **SEEN}, required=("mark", "remove"),
                          about="take a dataset away from an allowed grant: the one its row has this mark for")
SCOPE_KEEP_OUT_BODY = Shape({"datasets": SCOPE_ADD_SEVERAL_BODY.properties["datasets"], "keep_out": {"type": "boolean", "enum": [True]}, **SEEN}, required=("datasets", "keep_out"),
                            about="keep datasets out of every dataset the user can open: all of these or none")
SCOPE_LET_BACK_BODY = Shape({"let_back": {"type": "array", "items": MARK, "minItems": 1, "maxItems": ALLOW_BODY.properties["datasets"]["maxItems"]}, **SEEN}, required=("let_back",),
                            about="datasets kept out, by their marks, are no longer: all of these or none")
SCOPE_EVERY_IMAGES_BODY = Shape({"every_images": {"type": "string", "enum": [*grants.IMAGE_SCOPES, grants.FOLLOW]}, **SEEN}, required=("every_images",),
                                about="Images of all that the agent has under every dataset the user can open")
EVERY_BODY = Shape({"every": {"type": "boolean"}, **SEEN}, required=("every",),
                   about="let the agent read every dataset the user can open, for 7 days from now, or no longer")
SCOPE_VIEW_BODY = Shape({"see_view": {}, **SEEN}, required=("see_view",), about="the row's tick after Allow")
SCOPE_SET_BODY = Shape({"dataset": {"type": "string"}, "images": {}, "values": {}, **SEEN}, required=("dataset",), closed=False,
                       about="what one dataset of a grant may hand out")
RESUME_BODY = Shape(SEEN, closed=False, about="end the pause of one agent")
PAUSE_ALL_BODY = Shape({"paused": {"type": "boolean", "default": True}, **SEEN}, closed=False, about="pause or resume every agent of the user")
MOST_NAMED = 20          # agents in one notice: more than a user may have
LATER_BODY = Shape({**{kind: {"type": "array", "items": {"type": "string"}, "maxItems": MOST_NAMED, "default": []} for kind in ("agents", "came")},
                    "new": {"type": "boolean", "default": False}},
                   about="no notice for 30 minutes: of what these agents ask, that these have connected, of any that waits to be allowed")
VIEW_BODY = Shape({"page": {"type": "string", "pattern": PAGE_ID},
                   "dataset": {"type": "string", "minLength": 1, "maxLength": MAX_DATASET_PATH},
                   "view": {"type": "object"},
                   "panels": {"type": ["object", "null"], "default": None},
                   "dormant": {"type": "integer", "minimum": 0, "maximum": MAX_DORMANT, "default": 0},
                   "drawn": {"type": ["object", "null"], "default": None}},
                  required=("page", "dataset", "view"),
                  about="the view the page has applied, the records of its panels, how many parts of the kept filter the dataset lacks, and which "
                        "plots the user added from a drawing")


def _config():
    return current_app.config


def _user():
    return g.agent_key


def _asked(name="page"):
    """The page (or its ``load``) that a request says it is of, or None. It only says which page of this user is meant."""
    said = request.args.get(name, "")
    return said if re.fullmatch(PAGE_ID, said) else None


def read_row(gid, decided=None):
    """``(the store, its row gid)`` for an answer, from one read. Between a decision and its answer the row may leave the store (its agent
    collects a new request, which forgets the ones before): then the row is ``decided``, as the decision left it, or None without one. Every
    answer about one row asks here, once, and never looks it up again."""
    data = store.read(_config())
    return data, data["grants"].get(gid, decided)


def _now(gid, decided=None, page=None):
    """The grant as the page shows it, with ``dataset_names`` (:func:`_with_names`), or None where :func:`read_row` has none. Its version is
    never newer than what is said of it."""
    data, grant = read_row(gid, decided)
    if grant is None:
        return None
    [row], names = _with_names(_agents([grants.public(grant, data["paused"].get(_user(), False), data, _config(), page or _asked())], {grant["id"]: grant}))
    return {**row, "dataset_names": names}


def _error(error: grants.GrantError, gid=None):
    """The refusal; ``state_moved`` also gives the grant as it is now, so that the page shows it at once."""
    reply = guard.refuse(error.code, error.status)
    row = _now(gid, error.lowered) if error.code == grants.MOVED else None
    if row is not None:
        reply.set_data(json.dumps({"error": error.code, "dataset_names": row.pop("dataset_names"), "grant": row}))
    return reply


def _instance():
    return current_app.extensions["annzarro_agent"].instance


def _event(grant, text, action, about=None, **detail):
    """``about``: the dataset the sentence names (``activity.about``), so that the page can show its name in the place of the path."""
    activity.record(_config(), user=_user(), text=text, action=action, grant=grant["id"] if grant else None,
                    agent=grant["name"] if grant else None, via="web", address=request.remote_addr, detail=detail, dataset=about)


# ---- state, pairing --------------------------------------------------------------------------------------------------------

def _folders() -> list:
    """What the names of :func:`_names` are cut by: the folders the server may read, and those granted to a restricted user."""
    granted = access.grants_of(g.agent_user).active() if datasets.restricted(g.agent_user) else None
    return [confinement.allowed_roots(_config()), granted and [(grant["real"], grant["name"]) for grant in granted]]


def _names(rows) -> dict:
    """What the page calls each dataset of ``rows`` and of all the user's agents (``datasets.shown``): one name for one dataset in every answer."""
    agents = [{"datasets": [*grant["datasets"], *every.lately(grant)]} for grant in grants.user_grants(store.read(_config()), _user())]
    return datasets.shown(_config(), g.agent_user, list(dict.fromkeys(datasets.of_rows([*agents, *rows]))))


def _open_name(opened, names_of):
    """What the page calls the dataset it has open, told apart from the names of the rows (``names_of``), which stay as they are: the answer to a
    decision, which knows of no open dataset, says those too."""
    if not opened or datasets.resolve(_config(), g.agent_user, opened) is None:
        return None
    here = datasets.whole(_config(), g.agent_user, opened)
    name = said = datasets.shown(_config(), g.agent_user, list(dict.fromkeys([here, *names_of])))[here]
    others = {its for path, its in names_of.items() if not datasets.is_open(_config(), g.agent_user, path, opened)}
    n = 1
    while said in others:           # a restricted user's names are numbered: the rows' numbers were given without this one
        n += 1
        said = f"{name} ({n})"
    return said


def _named(rows, names_of=None):
    """``(rows, {what a row calls a dataset: the name the dataset button shows})`` (``datasets.for_page``)."""
    return datasets.for_page(g.agent_user, rows, _names(rows) if names_of is None else names_of)


def _with_names(rows) -> tuple:
    """``(rows, names)`` for an answer that brings agents' rows: :func:`_named`, with the names of the datasets of all the user's agents, as
    ``GET state`` gives them. The page shows both at once, and a dataset given now can lengthen the name of one in another row."""
    names_of = _names(rows)
    return _named(rows, names_of)[0], datasets.for_page(g.agent_user, [{"datasets": list(names_of)}], names_of)[1]


def _agents(rows, grant_of) -> list:
    """The agents' rows, each with the names its agent is told of its datasets (``agent_calls``). ``grant_of``: id -> the grant as it is kept."""
    def calls(grant):
        return {**every.called_so(grant), **datasets.names(_config(), g.agent_user, grant)}
    return [{**row, "agent_calls": calls(grant_of[row["id"]]) if row["id"] in grant_of else {}} for row in rows]


def _records(rows, names_of=None):
    """:func:`_named` for activity records. To a restricted user each sentence is told anew, by the name they are shown now: a line can be older
    than the restriction. Of a dataset that is not theirs any more it says the file's own name and no folder."""
    if not datasets.restricted(g.agent_user):
        return _named(rows, names_of)
    real = {kept: datasets.resolve(_config(), g.agent_user, kept) for kept in {row["dataset"] for row in rows if row.get("dataset")}}
    names = datasets.shown(_config(), g.agent_user, sorted({path for path in real.values() if path}))
    out = []
    for row in rows:
        if row.get("dataset"):
            kept, written = row["dataset"], row.get("dataset_text")
            name = names.get(real[kept])
            row = {key: value for key, value in row.items() if key not in ("dataset", "dataset_text")}
            said = activity.phrase("{name}", name=name or re.split(r"[\\/]", kept.rstrip("\\/"))[-1])
            before, cut, after = row["text"].partition(written) if written else (row["text"], "", "")
            if not cut:                 # a sentence that was cut within the dataset cannot be told anew
                before, after = "An older line about ", "."
            gone = "" if name else ", which you can no longer open" + ("," if after[:1] == " " else "")
            row["text"] = f"{before}{said}{gone}{after}"
            if name:
                row.update(dataset=name, dataset_text=said)
        out.append(row)
    return out, {name: name for name in names.values()}


def _open_ones(opened) -> list:
    """Which datasets of the user's agents, proposals, drawings and guides, as their rows keep them, are the one the asking page has open; and the
    ids of the agents that may read that one because they may read every dataset."""
    if not opened:
        return []
    asked = [*proposals.stamp(_config(), _user()), *guides.cards(_config(), _user()), *(r for r in renders.read(_config())["requests"].values() if r["user"] == _user())]
    kept = {d for grant in store.read(_config())["grants"].values() if grant["user"] == _user() for d in grant["datasets"]}
    ruled = [grant for grant in store.read(_config())["grants"].values() if grant["user"] == _user() and every.in_force(_config(), grant, grants.clock())]
    return sorted([*(d for d in kept | {row["dataset"] for row in asked} if datasets.is_open(_config(), g.agent_user, d, opened)),
                   *(grant["id"] for grant in ruled if datasets.named_in_grant(_config(), g.agent_user, grant, opened, kept=True) is not None)])


def _against_open(rows, ones) -> list:
    """The rows, each with ``is_open``: whether its dataset, or one of an agent's, is one of ``ones`` (:func:`_open_ones`). Asked of what the row
    keeps, before a restricted user's rows are renamed: the names of two sections may differ for one dataset."""
    return [{**row, "is_open": any(d in ones for d in ([row["id"], *row["datasets"]] if "datasets" in row else [row["dataset"]]))} for row in rows]


def get_state():
    token, page, load, opened = request.headers.get(owner.HEADER), _asked(), _asked("load"), request.args.get("open")
    if page and load:
        if load not in pages.loads(_config(), _user(), page):         # this first, then the load is noted
            levels.loaded_anew(_config(), _user(), page, load)
        pages.heard(_config(), _user(), page, load, opened if opened and len(opened) <= MAX_DATASET_PATH else None)
    grants.make_mark_keys(_config(), _user())
    ones = _open_ones(opened)
    tag = state_module.etag(_config(), _user(), _instance(), token, page, [opened, ones, _folders(), load])
    headers = {"ETag": tag, "Cache-Control": "no-store"}
    if request.headers.get("If-None-Match") == tag:
        reply = current_app.response_class(status=304)
    else:
        body = state_module.build(_config(), _user(), token, page, load)
        body["dataset_names"] = {}
        body["grants"] = _agents(body["grants"], store.read(_config())["grants"])
        for key in ("grants", "renders", "drawn", "proposals", "guides"):
            body[key] = _against_open(body[key], ones)
        sections = ("grants", "requests", "renders", "drawn", "proposals", "guides", "activity_tail")
        kept = sections[:-1] if datasets.restricted(g.agent_user) else sections         # a restricted user's records hold names, no paths
        names_of = _names([row for key in kept for row in body[key]])
        for key in sections:
            body[key], names = (_records if key == "activity_tail" else _named)(body[key], names_of)
            body["dataset_names"].update(names)
        body["open_name"] = _open_name(opened, names_of)
        reply = jsonify(body)
    reply.headers.update(headers)
    return reply


def make_pairing():
    if not guard.hosted_site():
        return guard.refuse("not_found", 404)           # nowhere else is a code taken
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

def _decide(gid, action, mutate, text, extra=None, then=None):
    """Run ``mutate(data)`` -> grant under the store's lock and record it. ``text`` is a format string over ``name``, or makes the
    record's words from the grant. ``then(grant)`` clears up after the decision (None: it was refused), before the answer asks a disk how the
    grant now is."""
    def run(data):
        grant = mutate(data)
        return dict(grant)
    try:
        grant = store.update(_config(), run)
    except grants.GrantError as error:
        grant = error.lowered
        if grant:          # its lowering part stands
            if action == "allow":
                action, text = "scope", 'You changed what "{name}" may receive.'
            _event(grant, activity.phrase(text, name=grant["name"]), f"agent.{action}", **(extra or {}), refused=error.code)
        if then:
            then(None)
        return _error(error, gid)
    if grants.is_request(grant):          # every page of the user reads the activity, and this was pasted in one of them
        if then:
            then(grant)
        return jsonify(_now(gid, grant))
    if action == "deny" and grant["status"] == "revoked":          # an Allow was there first
        action, text = "revoke", REVOKED
    _event(grant, text(grant) if callable(text) else activity.phrase(text, name=grant["name"]), f"agent.{action}", **(extra or {}))
    if then:
        then(grant)
    return jsonify(_now(gid, grant))


REVOKED = 'You revoked "{name}".'


def _clean_datasets(raw):
    """``(chosen, refused)`` of the datasets the user ticked (a list ``ALLOW_BODY`` accepted): those this user may give an agent, and the others as
    they were sent. A restricted user's page sends the names it is shown; the grant keeps the whole path, which no later grant renames."""
    out, refused = {}, []
    for text in raw:
        real = datasets.resolve(_config(), g.agent_user, text)
        if real is None:
            refused.append(text)
        else:
            out.setdefault(real, datasets.whole(_config(), g.agent_user, text))          # two spellings of one dataset are one
    return out, refused


def _bad_datasets(raw=(), refused=()):
    """The refusal of a list to allow. Of several datasets it names those that cannot be opened: the user goes on without them."""
    return guard.refuse("bad_datasets", 400, **({"refused": list(refused)} if refused and len(raw) > 1 else {}))


def allow(gid):
    body = guard.body()
    bad = ALLOW_BODY.refusal(body)
    if bad == "datasets":
        return _bad_datasets()
    chosen, refused = _clean_datasets(body["datasets"])
    if refused:
        return _bad_datasets(body["datasets"], refused)
    chosen = list(chosen.values())
    if not chosen and not body.get("every"):
        return _bad_datasets()
    if bad is not None:
        return guard.refuse(f"bad_{bad}", 400)
    page = body.get("page")
    asked = ALLOW_BODY.clean(body)
    see_view = asked["see_view"]
    if asked["every"] and not every.offered(_config(), _user()):
        return guard.refuse("every_not_offered", 403)
    cap = settings.setting(_config(), "agent.images")
    called = datasets.names(_config(), g.agent_user, {"datasets": chosen})
    reply = _decide(gid, "allow", lambda data: grants.allow(data, _user(), gid, chosen, see_view, grants.clock(), images_cap=cap, called=called,
                                                            seen=body.get("version"), page=page, rule=every.new(grants.clock()) if asked["every"] else None),
                   'You allowed "{name}".', {"datasets": len(chosen), "see_view": see_view, **({"every": True} if asked["every"] else {})})
    if reply.status_code == 200 and page:
        pages.pressed(_config(), _user(), page)
    if reply.status_code == 409 and not see_view:
        views.drop(_config(), _user())              # the tick may have been taken back: the view goes now
    return reply


def deny(gid):
    return _end(gid, "deny", lambda data: grants.deny(data, _user(), gid, grants.clock()), 'You denied "{name}".')


def _end(gid, action, mutate, text):
    def then(grant):
        if grant is not None:
            proposals.end_for_grant(_config(), gid)
        if grant is None or grant["status"] == "revoked":      # a denied agent never saw a view
            views.drop(_config(), _user())
        _stop_drawings()
        levels.sweep(_config())
    return _decide(gid, action, mutate, text, then=then)


def _stop_drawings():
    """After a decision that stops an agent or changes a scope: its drawings end or ask again now (render_routes.stop_drawings)."""
    from . import render_routes
    render_routes.stop_drawings(_config(), _user())


def revoke(gid):
    return _end(gid, "revoke", lambda data: grants.revoke(data, _user(), gid), REVOKED)


def pause(gid):
    def then(grant):
        _stop_drawings()
        levels.sweep(_config())
    return _decide(gid, "pause", lambda data: grants.set_paused(data, _user(), gid, True), 'You paused "{name}".', then=then)


def resume(gid):
    levels.sweep(_config())      # a pause ends a level; one not yet swept must not survive the end of the pause
    seen = guard.body().get("version")
    return _decide(gid, "resume", lambda data: grants.set_paused(data, _user(), gid, False, seen), 'You resumed "{name}".')


def level(gid):
    """The user's choice of a level for this page, or the page keeping it or giving it back (``renew``); contract section 8.1."""
    body = guard.body()
    if LEVEL_BODY.refusal(body) is not None:
        return guard.refuse("bad_level", 400)
    chosen, page, renew, images = (LEVEL_BODY.clean(body)[key] for key in ("level", "page", "renew", "images"))
    try:
        if renew and chosen != "ask":
            grant = levels.renew(_config(), _user(), gid, chosen, page)
        elif renew:
            grant = levels.give_back(_config(), _user(), gid, page)
            _stop_drawings()
        else:
            grant = levels.choose(_config(), _user(), gid, chosen, page, body.get("version"), request.remote_addr, images)
            _stop_drawings()
    except grants.GrantError as error:
        _stop_drawings()          # a refused choice may have lowered what another page holds
        return _error(error, gid)
    return jsonify(_now(gid, grant))


def _add_datasets(gid, body):
    """"Add this dataset" (contract section 9) and "Choose datasets...", which adds several: the one way an allowed grant gains datasets, each
    resolved under the user's own access. One change: all of them, or none and the names of those the user cannot open."""
    several = "datasets" in body
    if (SCOPE_ADD_SEVERAL_BODY if several else SCOPE_ADD_BODY).refusal(body) is not None:
        return guard.refuse("bad_scope", 400)
    chosen, refused = _clean_datasets(body["datasets"] if several else [body["dataset"]])
    if refused:
        return guard.refuse("not_found", 404, **({"refused": refused} if several else {}))
    cap = settings.setting(_config(), "agent.images")

    known = [every.identity(_config(), real) for real in chosen]

    def run(data):
        grant = grants.owned(data, _user(), gid)
        have = {datasets.file_of(_config(), g.agent_user, dataset) for dataset in grant["datasets"]}
        new = [dataset for real, dataset in chosen.items() if real not in have]
        if grant["status"] == "allowed" and not new:
            grants.decided(grant)
            return dict(grant), new
        told = datasets.names(_config(), g.agent_user, {**grant, "datasets": [*grant["datasets"], *new]})
        called = {dataset: told[dataset] for dataset in new}
        grants.add_datasets(data, _user(), gid, new, images_cap=cap, most=MAX_DATASETS, called=called, seen=body.get("version"))
        for one in known if grant.get("every") else ():
            every.let_in(grant["every"], one)
        return dict(grant), new
    try:
        with outside.ahead():            # what ``run`` will ask of the disk, asked now: its lock is then taken once, not for each question
            _ask_ahead(gid, chosen)
            grant, new = store.update(_config(), run)
    except grants.GrantError as error:
        return _error(error, gid)
    if len(new) == 1:
        line = activity.about(_config(), _user(), 'You let "{name}" work with {dataset}.', new[0], name=grant["name"])
        _event(grant, line["text"], "agent.scope_add", about=line["dataset"], dataset=datasets.audited(new[0]))
    elif new:
        _event(grant, activity.phrase('You let "{name}" work with {n} more datasets.', name=grant["name"], n=str(len(new))), "agent.scope_add",
               datasets=[datasets.audited(dataset) for dataset in new])
    return jsonify(_now(gid, grant))


def _ask_ahead(gid, chosen):
    """The looks of :func:`_add_datasets` at the agent's datasets and the new ones, on the store as it is now."""
    try:
        grant = grants.owned(store.read(_config()), _user(), gid)
    except grants.GrantError:
        return                  # the step refuses it
    have = {datasets.file_of(_config(), g.agent_user, dataset) for dataset in grant["datasets"]}
    new = [dataset for real, dataset in chosen.items() if real not in have]
    if not new:
        return                  # the step names nothing then
    datasets.names(_config(), g.agent_user, {**grant, "datasets": [*grant["datasets"], *new]})


def _take_away(gid, body):
    """"Take away": of a dataset given by name and of one the agent has under the rule. The dataset may be gone, or no longer the user's to open."""
    if SCOPE_REMOVE_BODY.refusal(body) is not None:
        return guard.refuse("bad_scope", 400)
    config, lost = _config(), {}

    def run(data):          # the row's own path, found under the store's lock: neither its name nor what the user may open now decides which it is
        grant = grants.owned(data, _user(), gid)
        path = next((path for path, its in grants.marks(grant, [*grant["datasets"], *every.lists(grant)["used"]]).items() if its == body["mark"]), None)
        if path is None:
            raise grants.GrantError("dataset_not_in_grant", 404)
        lost.update(about=datasets.said(config, g.agent_user, path), dataset=datasets.audited(path), path=path)
        return grants.take_away(data, _user(), gid, *_losing({datasets.real_of(config, path): path})(data, gid)[0])
    with outside.ahead():
        _ask_names(gid)
        return _decide(gid, "scope_remove", run,
                       lambda grant: activity.about(config, _user(), 'You took {dataset} away from "{name}".', lost.pop("path"), name=grant["name"])["text"], lost,
                       then=lambda grant: _took_away())


def _ask_names(gid):
    """What a step that takes datasets away from the grant asks of the disk, asked with no lock held (:mod:`.outside`)."""
    grant = store.read(_config())["grants"].get(gid)
    if grant is not None and grant["user"] == _user():
        datasets.names(_config(), g.agent_user, grant)
        for entry in grant["datasets"]:
            datasets.real_of(_config(), entry)


def _losing(chosen):
    """For ``{real path: how the page calls it}``: a function of the store and a grant's id that gives each as ``grants.take_away`` takes it."""
    config = _config()
    known = {real: every.identity(config, real) for real in chosen}

    def rows(data, gid):
        grant = grants.owned(data, _user(), gid)
        told = datasets.names(config, g.agent_user, grant)
        have = {entry: datasets.real_of(config, entry) for entry in grant["datasets"]}
        return [([entry for entry, its in have.items() if entry == dataset or its == real], known[real], dataset, told)
                for real, dataset in chosen.items()]
    return rows


def _took_away():
    views.drop(_config(), _user())                  # it may be a view of this dataset; the page sends its view again where one may still be seen
    _stop_drawings()


def _keep_out(gid, body):
    """Datasets kept out of the rule, before it is set or while it holds."""
    refused = SCOPE_KEEP_OUT_BODY.refusal(body)
    if refused is not None:
        return _bad_datasets() if refused == "datasets" else guard.refuse("bad_scope", 400)
    raw = body["datasets"]
    if not every.offered(_config(), _user()):
        return guard.refuse("every_not_offered", 403)
    chosen, refused = _clean_datasets(raw)
    if refused:
        return _bad_datasets(raw, refused)
    with outside.ahead():
        lost = _losing(chosen)
        _ask_names(gid)
        return _decide(gid, "every_keep_out", lambda data: grants.keep_out(data, _user(), gid, lost(data, gid)),
                       'You keep some datasets out of what "{name}" may read.', {"datasets": len(chosen)},
                       then=lambda grant: grant is not None and _took_away())


def _let_back(gid, body):
    if SCOPE_LET_BACK_BODY.refusal(body) is not None:
        return guard.refuse("bad_scope", 400)
    return _decide(gid, "every_let_back", lambda data: grants.let_back(data, _user(), gid, body["let_back"], body.get("version")),
                   'You no longer keep some datasets out of what "{name}" may read.', {"datasets": len(set(body["let_back"]))})


def _every_images(gid, body):
    if SCOPE_EVERY_IMAGES_BODY.refusal(body) is not None:
        return guard.refuse("bad_scope", 400)
    images, cap = body["every_images"], settings.setting(_config(), "agent.images")

    def run(data):
        widens = images == grants.FOLLOW and grants.follow_widens(_config(), data, grants.owned(data, _user(), gid), None)
        return grants.set_every_images(data, _user(), gid, images, images_cap=cap, seen=body.get("version"), widens=widens)
    reply = _decide(gid, "scope", run, 'You changed what "{name}" may receive.', {"every_images": images})
    _stop_drawings()
    return reply


def get_lists(gid):
    """The datasets of one agent that the state only counts: those it used under the rule and those the user keeps out."""
    try:
        grant = grants.owned(store.read(_config()), _user(), gid)
    except grants.GrantError as error:
        return _error(error, gid)
    told = every.lists(grant)
    names = _names([{"datasets": [*told["used"], *told["out"]]}])
    marks = grants.marks(grant, names)
    if datasets.restricted(g.agent_user):          # their page learns no path
        told = {key: [names[path] for path in paths] for key, paths in told.items()}
        marks = {names[path]: its for path, its in marks.items()}
        names = {name: name for name in names.values()}
    return jsonify({**told, "dataset_names": names, "marks": marks})


def set_every(gid):
    body = guard.body()
    if EVERY_BODY.refusal(body) is not None:
        return guard.refuse("bad_every", 400)
    on = body["every"]
    if on and not every.offered(_config(), _user()):
        return guard.refuse("every_not_offered", 403)
    reply = _decide(gid, "every", lambda data: grants.set_every(data, _user(), gid, on, grants.clock(), body.get("version")),
                    'You let "{name}" read every dataset you can open, for 7 days.' if on else '"{name}" reads only the datasets you name.', {"every": on})
    if not on:
        views.drop(_config(), _user())
        _stop_drawings()
    return reply


def get_every():
    """How many datasets the rule would reach for this user, for the words beside the tick."""
    if not every.offered(_config(), _user()):
        return guard.refuse("every_not_offered", 403)
    try:
        found = every.found(_config(), g.agent_user)
    except every.Busy:
        return guard.refuse("datasets_not_ready", 503)
    return jsonify({"count": len(found.datasets), "complete": found.complete, "left_out": found.left_out})


def scope(gid):
    body = guard.body()
    if "remove" in body:
        return _take_away(gid, body)
    if "keep_out" in body:
        return _keep_out(gid, body)
    if "let_back" in body:
        return _let_back(gid, body)
    if "add" in body:
        return _add_datasets(gid, body)
    if "every_images" in body:
        return _every_images(gid, body)
    if "dataset" not in body and "see_view" in body:        # the row's tick after Allow: ``{"see_view"}`` alone
        if SCOPE_VIEW_BODY.refusal(body) is not None:
            return guard.refuse("bad_scope", 400)
        reply = _decide(gid, "scope", lambda data: grants.set_see_view(data, _user(), gid, body["see_view"], body.get("version")),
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
        grant = grants.owned(data, _user(), gid)          # a row of the page sends its own entry, also where another one leads to the same file
        entry = dataset if dataset in grant["datasets"] else datasets.named_in_grant(_config(), g.agent_user, grant, dataset, kept=True) or dataset
        widens = images == grants.FOLLOW and entry in grant["datasets"] and grants.follow_widens(_config(), data, grant, entry)
        return grants.set_scope(data, _user(), gid, entry, images, values, images_cap=cap, values_on=values_on, seen=body.get("version"), widens=widens)
    reply = _decide(gid, "scope", run,
                    'You changed what "{name}" may receive.', {"dataset": datasets.audited(dataset), "images": images, "values": values})
    if reply.status_code == 404 and reply.get_json()["error"] == "dataset_not_in_grant":
        return guard.refuse("dataset_not_in_grant", 404)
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
    try:
        store.update(_config(), lambda data: grants.set_all_paused(data, _user(), paused, body.get("version")))
    except grants.GrantError as error:
        reply = jsonify({"error": error.code, **_all_now()})
        reply.status_code = error.status
        return reply
    if paused:
        views.drop(_config(), _user())       # a paused agent has no view to look at, and none is kept for later
        _stop_drawings()
        levels.sweep(_config())
    activity.record(_config(), user=_user(), text="You paused all agents." if paused else "You resumed all agents.",
                    action="agent.pause_all" if paused else "agent.resume_all", address=request.remote_addr)
    return jsonify(_all_now())


def _all_now():
    data = store.read(_config())
    rows, names = _with_names(_agents(grants.listed(_config(), data, _user(), page=_asked()), data["grants"]))
    return {"paused": bool(data["paused"].get(_user(), False)), "version": grants.user_version(data, _user()), "grants": rows, "dataset_names": names}


def _revoke_every(whose):
    """Every agent and request of the users ``whose(data)`` is revoked, in one step against any other decision; ``[(user, grant id)]``."""
    from . import render_routes

    def run(data):
        ended, users = [], whose(data)
        for user in users:
            grants.user_decided(data, user)
        for grant in [g for g in data["grants"].values() if g["user"] in users and g["status"] in ("awaited", "pending", "allowed")]:
            grants.revoke(data, grant["user"], grant["id"])
            if not grants.is_request(grant):
                ended.append((grant["user"], grant["id"]))
        return ended, users
    ended, users = store.update(_config(), run)
    for _, gid in ended:
        proposals.end_for_grant(_config(), gid)
    for user in users:
        views.drop(_config(), user)
        render_routes.stop_drawings(_config(), user)
    levels.sweep(_config())
    return ended


def revoke_all():
    user = _user()
    ended = [gid for _, gid in _revoke_every(lambda data: {user})]
    activity.record(_config(), user=user, text=f"You revoked all agents ({len(ended)}).", action="agent.revoke_all",
                    address=request.remote_addr, detail={"grants": ended})
    return jsonify({"revoked": len(ended)})


def revoke_visitors():
    """The owner's stop for the agents that visitors have here (``agent.visitors``), which no other stop of theirs reaches but a new key."""
    if _user() != grants.OWNER:
        return guard.refuse("owner_only", 403)          # with sign-in there are none, and an administrator has the page of all agents
    ended = _revoke_every(grants.visitors_with_agents)
    for user, gid in ended:
        activity.record(_config(), user=user, text="The owner of this AnnZarro revoked your agent.", action="agent.owner_revoke", grant=gid,
                        address=request.remote_addr, actor=grants.OWNER)
    activity.record(_config(), user=grants.OWNER, text=f"You revoked all agents of visitors ({len(ended)}).", action="agent.revoke_visitors",
                    address=request.remote_addr, detail={"grants": [gid for _, gid in ended]})
    return jsonify({"revoked": len(ended)})


# ---- the view and the activity ---------------------------------------------------------------------------------------------

def view_upload(body):
    """``PUT view``'s body as the server takes it (M2-CONTRACT 3h item 2), or None: ``{"page", "dataset", "view", "panels",
    "dormant", "drawn"}``. ``VIEW_BODY`` says what it holds; nothing else of the page's state (above all the user's filter intent) is taken. A pure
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
    if not any(datasets.in_grant(_config(), g.agent_user, x, upload["dataset"], kept=True) for x in seeing):
        views.drop_page(_config(), _user(), upload["page"])
        return guard.refuse("no_view_grant", 409)
    dataset = datasets.whole(_config(), g.agent_user, upload["dataset"])
    with datasets.telling(_config(), g.agent_user, {"datasets": [dataset]}):          # what is kept is told to agents
        view, panels = views.normal(upload["view"], upload["panels"])
    said = pages.said_of(_config(), _user(), upload["page"])
    late = said is not None and not datasets.is_open(_config(), g.agent_user, dataset, said.get("open"))      # sent before the page went elsewhere
    if not views.put(_config(), _user(), upload["page"], dataset, view, panels, upload["dormant"], told.has_condition(upload["view"]),
                     view_form.added_plots(upload["drawn"]), table_filters.of_document({"view": upload["view"]}), late):
        return guard.refuse("view_too_large", 413)
    return jsonify({"kept": True})


def later():
    body = guard.body()
    if LATER_BODY.refusal(body) is not None:
        return guard.refuse("bad_later", 400)
    store.update(_config(), lambda data: quiet.later(data, _user(), grants.clock(), **LATER_BODY.clean(body)))
    return jsonify({"quiet": True})


def end_later():
    store.update(_config(), lambda data: quiet.end(data, _user()))
    return jsonify({"quiet": False})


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
    Route("grant_resume", "POST", "grants/<gid>/resume", resume, RESUME_BODY),
    Route("grant_scope", "POST", "grants/<gid>/scope", scope, forms={"add": SCOPE_ADD_BODY, "add_several": SCOPE_ADD_SEVERAL_BODY, "remove": SCOPE_REMOVE_BODY, "keep_out": SCOPE_KEEP_OUT_BODY, "let_back": SCOPE_LET_BACK_BODY, "every_images": SCOPE_EVERY_IMAGES_BODY, "see_view": SCOPE_VIEW_BODY, "images": SCOPE_SET_BODY}),
    Route("grant_every", "POST", "grants/<gid>/every", set_every, EVERY_BODY),
    Route("every", "GET", "every", get_every),
    Route("grant_lists", "GET", "grants/<gid>/every", get_lists),
    Route("grant_level", "POST", "grants/<gid>/level", level, LEVEL_BODY),
    Route("pause_all", "POST", "pause-all", pause_all, PAUSE_ALL_BODY),
    Route("revoke_all", "POST", "revoke-all", revoke_all),
    Route("revoke_visitors", "POST", "revoke-visitors", revoke_visitors),
    Route("later", "POST", "later", later, LATER_BODY),
    Route("later_end", "DELETE", "later", end_later),
    Route("view_put", "PUT", "view", put_view, VIEW_BODY),
    Route("activity", "GET", "activity", get_activity),
)


#: no visitor's: a visitor's agent connects by a request code alone, and reads the datasets named for it alone; what ends all visitors' agents is the owner's
OWNERS = ("pairing_make", "pairing_void", "grant_every", "grant_lists", "every", "revoke_visitors")


def add_to(bp):
    for route in ROUTES:
        bp.add_url_rule(f"{BASE}/{route.path}", route.endpoint, guard.page_guard(route.view, visitors=route.endpoint not in OWNERS),
                        methods=[route.method])
