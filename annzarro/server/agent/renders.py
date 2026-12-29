"""The drawing queue and store of the agents' lane (design 0.10.0, amendment 3; amendment 4: only for signed-in or unlocked pages).

The server never draws. An agent's request waits here until one of the user's pages claims it, draws it in a stage frame
(static/js/stage, agents/stage-host.js) and uploads each plot. Everything below is a decision of the server, made under one lock:

``<state_dir>/agent-renders.json``   the requests (metadata, small): status, claim and lease, panels, counters
``<state_dir>/agent-renders/<id>/``  the cleaned document, its withheld form (``told.make``) and the images, 0700/0600, read through this module only

A request is ``queued`` until a page claims it; the status an agent or page is told adds what the server can tell from the clock and the
other stores: ``waiting_for_user`` (consent), ``waiting_for_browser`` (no page that shows the request is open, :func:`page_open`), and
``waiting_idle`` / ``drawing`` from the claim holder's own heartbeat. Limits are the table of amendment 3; each has a test that fails
without it (tests/server/test_agent_renders*.py).
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
from pathlib import Path
from typing import NamedTuple, Optional

from annzarro.agent.describe import KEPT_CHARS, cut_paths, label, plain_label
from annzarro.agent.schema import drop_user_keys
from annzarro.server import atomic_store
from . import datasets, forms, grants, outside, page_text, pages, render_images, set_conditions, told, tokens, view_form
from .instance import state_dir
from annzarro.utils import host_words, private_files

STORE_FILE = "agent-renders.json"
DIR = "agent-renders"
EMPTY = {"version": 1, "requests": {}, "hourly": {}, "cancels": {}, "handed": {}}

#: fixed limits (amendment 3)
MAX_PLOTS = 12
QUEUED_PER_AGENT = 1                 # waiting; one more is running
PER_USER_BYTES = 128 * 1024 * 1024
WAIT_S = 10 * 60                     # waiting for a browser, or for the user
HEARTBEAT_S = 10                     # how often the page that draws renews its claim (chosen)
LEASE_S = 35                         # a claim whose heartbeat is older than ``HEARTBEAT_S`` times three and a half has lapsed
PLOTS_PER_REQUEST_FACTOR = 3         # plots an hour = this times the requests an hour
REQUEST_FACTOR = 5                   # a request may take this many plot limits
UPLOAD_FACTOR = 4                    # a request may carry this many single-image limits
CANCELS_TO_PAUSE = 3
CANCELS_WINDOW_S = 3600              # the three Cancels are counted over this long (chosen, M2 contract 3h item 5)
HANDED_WINDOW_S = 3600
HANDED_FACTOR = 20                   # a grant's images handed out in an hour, in units of agent.render_max_mb (chosen, M2 contract 3h L11)
#: how long after creating a request a page of each kind may claim it (visible tab on the same dataset, any visible tab, a hidden tab)
CLAIM_AFTER_S = {"same": 0, "visible": 2, "hidden": 10}
GRACE_S = 15                         # slack on the per-plot time before the server ends a request

FINAL = ("done", "partial", "declined", "cancelled", "expired", "failed")
PURPOSES = ("check", "figure")
MAX_FORMATS = 4
MAX_SCALE = 8
#: how a page that draws says what it is doing (``heartbeat``'s ``phase``); any other word is ignored
PHASES = ("waiting_idle", "drawing")
#: the statuses of a request that has not ended, as ``shown`` tells them; the page's drawing lane claims the ``CLAIMABLE`` ones
ACTIVE = ("queued", "waiting_for_user", "waiting_for_browser") + PHASES
CLAIMABLE = ("queued", "waiting_for_browser")

clock = grants.clock


class RenderError(Exception):
    """A refusal with an ``error`` code, an HTTP status and, for a limit, the seconds to wait; for a dataset, why (``datasets.Refused``)."""

    def __init__(self, code, status=400, retry_after=None, detail=None, refused=None):
        super().__init__(code)
        self.code, self.status, self.retry_after, self.detail, self.refused = code, status, retry_after, detail, refused


# ---- may this grant draw this dataset? (M2 contract 3h item 5, invariant 8: a decision is checked where it is used) ----------------

class Verdict(NamedTuple):
    """``answer``: ``on`` (drawn and handed out without asking), ``ask`` (each drawing needs the user's click) or ``no``. ``code`` and
    ``why`` say why it is ``no``: ``not_in_scope`` (the dataset; ``refused`` says which way), ``paused``, ``not_allowed`` or
    ``images_off``. ``mark``: it is ``on`` by a level of the user (:func:`.levels.images_mark`), not by their choice of Always."""
    answer: str
    code: str = ""
    why: str = ""
    refused: Optional[datasets.Refused] = None
    mark: Optional[str] = None


def _refused(code, why, refused=None) -> Verdict:
    return Verdict("no", code, why, refused)


def _name(user):
    return user[5:] if user.startswith("user:") else None


def closed(config, req) -> Optional[datasets.Refused]:
    """Why the user may not see the drawing ``req`` themselves, or None: only their own reading of its dataset counts, not the agent's."""
    return datasets.refusal(config, _name(req["user"]), None, req["dataset"])


def _grant_says(config, data, grant) -> Optional[Verdict]:
    """Why the grant, as the store has it, lets nothing be drawn, or None where only the dataset is left to ask."""
    user = grant["user"]
    live = data["grants"].get(grant["id"])
    if live is None or live["user"] != user:
        return _refused("not_allowed", "The agent's access ran out.")
    if live["status"] == "revoked":
        return _refused("not_allowed", "The agent ended its session." if live.get("ended_by") == "session" else "The agent was revoked.")
    if live["status"] != "allowed":
        return _refused("not_allowed", "The agent was denied." if live["status"] == "denied" else "The agent is not allowed yet.")
    if not grants.live(live, grants.clock()) or not tokens.account_current(config, user, live.get("account")):
        return _refused("not_allowed", "The agent's access ran out.")
    if data["paused"].get(user):
        return _refused("paused", "The user paused all agents.")
    if live["paused"]:
        return _refused("paused", "The agent was paused.")
    return None


UNSETTLED = "What may be drawn kept changing while it was asked."


def may_draw(config, grant, dataset) -> Verdict:
    """The one question, asked of the live state at every step: claim, upload, get_render, resources/read (and so inline images) and the
    image route. ``grant`` needs only its ``id`` and ``user``; everything else is read again. ``dataset`` is the name the request holds.

    The dataset's disk can take long, and the user presses meanwhile: a yes is reckoned a second time, from the grant as it is then, with
    what the disk has said kept (:func:`.outside.ahead`)."""
    held, verdict = outside.settled(lambda: _as_it_stands(config, grant, dataset), _is_no)
    return verdict if held else _refused("not_in_scope", UNSETTLED, None)


def _is_no(verdict) -> bool:
    return verdict.answer == "no"


def _as_it_stands(config, grant, dataset) -> Verdict:
    """:func:`may_draw`, once."""
    from annzarro.server.policy import agents as settings
    from . import levels, store
    user = grant["user"]
    name = _name(user)
    data = store.read(config)
    said = _grant_says(config, data, grant)             # what needs no dataset's disk is asked first: a stop never comes to the disk
    if said is not None:
        return said
    live = data["grants"][grant["id"]]
    refused = datasets.refusal(config, name, None, dataset) or datasets.refusal(config, name, live, dataset, kept=True)
    if refused is not None:
        return _refused("not_in_scope", refused.ended, refused)
    scope, cap = grants.scope_of(config, name, live, dataset), settings.setting(config, "agent.images")
    mark = levels.images_mark(config, data, grant["id"], grants.clock())
    stands = grants.images_stand(scope, cap, mark)
    if stands == "off":
        return _refused("images_off", "Images were turned off for this dataset.")
    return Verdict("on", mark=mark) if stands == "level" else Verdict("on" if stands == "always" else "ask")


def may_go_on(config, req) -> Verdict:
    """:func:`may_draw` for a drawing that was asked for: the level under which it was made still counts, a later one does not."""
    verdict = may_draw(config, {"id": req["grant"], "user": req["user"]}, req["dataset"])
    return Verdict("ask") if verdict.mark and verdict.mark != req.get("mark") else verdict


def _verdict(config, req) -> Verdict:
    def reckon():
        verdict = may_go_on(config, req)
        if verdict.answer == "no":
            return verdict
        other = datasets.moved(config, _name(req["user"]), req)
        # that asked the disk too: what the grant says is read once more
        return may_go_on(config, req) if other is None else _refused("not_in_scope", other.ended, other)
    held, verdict = outside.settled(reckon, _is_no)
    return verdict if held else _refused("not_in_scope", UNSETTLED, None)


def _overtaken(req, verdict) -> bool:
    """Whether what is queued or under way may no longer go on as it is: the grant cannot draw, or it now needs a click that was not given."""
    if verdict.answer == "no":
        return True
    return verdict.answer == "ask" and not req.get("clicked") and (req["consent"] or req["status"] == "claimed")


def _overtake(config, req, verdict, now):
    """Apply :func:`_overtaken` to a queued or claimed request. ``no``: a queued one is declined, a claimed one stopped, each with the
    true reason (:data:`UNSETTLED` is meant as such a no). ``ask`` without a click: it waits for the user, and what was uploaded under ``on`` is dropped (the page draws it again)."""
    if verdict.answer == "no":
        if req["status"] == "claimed":
            _end(req, "cancelled", verdict.why, now)
            _discard_unuploaded(req)
        else:
            _end(req, "declined", verdict.why, now)
        return
    _wait_for_the_user(config, req, now, ASKED_AFTER_ALL)


def _wait_for_the_user(config, req, now, why):
    _forget_results(config, req)
    req.update(status="queued", consent=False, clicked=False, claim=None, current=None, waiting_ts=now, why=why)


ASKED_AFTER_ALL = "The user is asked before this drawing: what let you draw without asking has ended."
ASKED_AFTER_A_START = "The user is asked before this drawing: AnnZarro was started again since you asked for it."


def restarted(config) -> None:
    """A start: a drawing that was asked for before it, also one the user had pressed for or a page was drawing, waits for the user's press. Raises
    where that cannot be written down: no agent may work then."""
    def due(data):
        return [r for r in data["requests"].values() if r["status"] == "claimed" or r["status"] == "queued" and (r["consent"] or r.get("clicked"))]

    def run(data):
        for req in due(data):
            _wait_for_the_user(config, req, clock(), ASKED_AFTER_A_START)
    if due(read(config)):
        update(config, run)


def _forget_results(config, req):
    """What was uploaded for ``req`` goes: the files and the facts."""
    directory = root_dir(config) / req["id"]
    for result in req["results"].values():
        for image in (result.get("images") or {}).values():
            (directory / image["file"]).unlink(missing_ok=True)
    for kept in directory.glob("*.alone*"):        # the pictures alone (alone_path)
        kept.unlink(missing_ok=True)
    req.update(results={}, bytes=0)


# ---- settings ----------------------------------------------------------------------------------------------------------------

def limits(config) -> dict:
    from annzarro.server.policy import agents as settings
    plot_s = int(settings.setting(config, "agent.render_plot_s"))
    image = int(settings.setting(config, "agent.render_max_mb")) * 1024 * 1024
    per_hour = int(settings.setting(config, "agent.renders_per_hour"))
    return {"plot_s": plot_s, "request_s": plot_s * REQUEST_FACTOR, "image_bytes": image, "request_bytes": image * UPLOAD_FACTOR,
            "keep_s": int(settings.setting(config, "agent.render_keep_min")) * 60, "requests_per_hour": per_hour,
            "plots_per_hour": per_hour * PLOTS_PER_REQUEST_FACTOR, "images": settings.setting(config, "agent.images"),
            "values": bool(settings.setting(config, "agent.values"))}


# ---- the stores --------------------------------------------------------------------------------------------------------------

def _path(config) -> str:
    return str(state_dir(config) / STORE_FILE)


def root_dir(config) -> Path:
    return state_dir(config) / DIR


def stamp(config, user):
    """For the state's ``ETag``: the user's own rows."""
    return [row for row in _load(config)["requests"].values() if row["user"] == user]


def _filled(data):
    for key, value in EMPTY.items():
        data.setdefault(key, json.loads(json.dumps(value)))
    return data


def _load(config) -> dict:
    try:
        return _filled(atomic_store.read_json(_path(config), EMPTY, forms.DRAWINGS))
    except ValueError:
        return _filled({})


def read(config) -> dict:
    """The store as it is now, with what the clock did applied: when time changed anything (an expiry, a lapsed lease), the change is
    written under the lock first, so a reader never sees a request the clock has already ended."""
    data = _load(config)
    probe = json.loads(json.dumps(data))
    sweep(config, probe, clock(), [])
    if probe != data:
        update(config, lambda current: None)
        return _load(config)
    return data


def update(config, mutate):
    """``mutate(data)`` under the store's lock, after the clock-driven changes (expiry, lapsed leases, keeping) have been applied. No
    dataset's disk is asked while the lock is held (:mod:`.outside`)."""
    return outside.asked_outside(lambda: _update(config, mutate))


def _update(config, mutate):
    directory = state_dir(config)
    if not directory.exists():
        private_files.makedirs(directory)
    dropped, failed = [], []

    def run(data):
        _filled(data)
        sweep(config, data, clock(), dropped, failed)
        return mutate(data)
    try:
        out = atomic_store.update_json(_path(config), run, default=json.loads(json.dumps(EMPTY)), form=forms.DRAWINGS)
    finally:
        for rid in dropped:
            shutil.rmtree(root_dir(config) / rid, ignore_errors=True)
    for req in failed:          # kept in the store by now: the user's status line just goes, so Activity says why
        _say_failed(config, req)
    return out


def _say_failed(config, req):
    from . import activity
    said = activity.about(config, req["user"], 'The drawing of {dataset} for "{agent}" failed.', req["dataset"], agent=req["agent"])
    activity.record(config, user=req["user"], dataset=said["dataset"], text=f"{said['text']} {req['why']}", action="agent.render_failed", grant=req["grant"],
                    agent=req["agent"], address=None, detail={"request": req["id"], "sha256": req["sha256"], "panels": [p["id"] for p in req["panels"]]}, outcome="error")


def _pages_of(config, req) -> list:
    """The pages that show ``req`` and so can draw it: the agent's own for an agent with a key (``state._of_page``), else every page of the user."""
    from . import store
    grant = store.read(config)["grants"].get(req["grant"]) or {}
    return [grant["page"]] if grant.get("key") else pages.of_user(config, req["user"])


def page_open(config, req) -> bool:
    return any(pages.is_open(config, req["user"], page) for page in _pages_of(config, req))


# ---- the clock: expiry, lapsed leases, keeping -------------------------------------------------------------------------------

def _end(req, status, why, now, withheld=None):
    """``why`` in our own words, or the page's: then ``withheld`` is how an agent without Values is told it."""
    req["status"], req["why"], req["ended_ts"] = status, why, now
    if withheld is not None:
        req["why_withheld"] = withheld
    req["claim"] = None
    req["current"] = None


def _expiry_why(config, req, since) -> str:
    if not req["consent"]:
        return "The user did not answer in time."
    seen = any(pages.last_heard(config, req["user"], page) >= since for page in _pages_of(config, req))
    return "The drawing did not start in time." if seen else "No AnnZarro page that could draw it was open."


def sweep(config, data, now, dropped=None, failed=None):
    """Apply what time did to every request. Called under the lock before each change; ``dropped`` collects ids whose files go, ``failed`` the
    requests a page had and did not finish."""
    lim = limits(config)
    for rid, req in list(data["requests"].items()):
        status = req["status"]
        since = req.get("waiting_ts", req["created_ts"])
        if status == "queued" and now - since > WAIT_S:
            _end(req, "expired", _expiry_why(config, req, since), now)
        elif status == "claimed":
            claim = req["claim"]
            if now - claim["lease_ts"] > LEASE_S:
                if req.get("requeued", 0) < 1:
                    req.update(status="queued", claim=None, requeued=req.get("requeued", 0) + 1, current=None)
                else:
                    _end(req, "failed", "The page that was drawing went away or did not answer in time.", now)
            elif now - claim["started_ts"] > lim["request_s"]:
                _end(req, "failed", f"The request took longer than {lim['request_s']} seconds.", now)
            elif req.get("current") and now - claim["plot_ts"] > lim["plot_s"] + GRACE_S:
                _end(req, "failed", f"A plot took longer than {lim['plot_s']} seconds.", now)
            if req["status"] == "failed" and failed is not None:
                failed.append(req)
        elif status in FINAL and now - req.get("ended_ts", now) > lim["keep_s"]:
            del data["requests"][rid]
            if dropped is not None:
                dropped.append(rid)
    for name, window in (("hourly", 3600), ("handed", HANDED_WINDOW_S)):
        for key in list(data[name]):
            data[name][key] = [row for row in data[name][key] if now - row[0] < window]
            if not data[name][key]:
                del data[name][key]
    for key in list(data["cancels"]):
        kept = [t for t in data["cancels"][key] if now - t < CANCELS_WINDOW_S]
        if kept:
            data["cancels"][key] = kept
        else:
            del data["cancels"][key]


# ---- the document: its plots ---------------------------------------------------------------------------------------------------

def plots_of(document, shown=None) -> list:
    """The plots a document opens, in layout order: ``[{id, type, title}]`` (titles cleaned, they are data; shortened where they are told,
    :func:`titled`). ``shown`` (the check's
    input-side redaction of one value, for a set the dataset stores) adds ``_shown``: the id and the title as an agent without Values is
    told them, redacted BEFORE they are cut."""
    from annzarro.agent.check import panel_type_of, shown_panel
    from annzarro.agent.layout_form import tile_ids
    from annzarro.agent.schema import types_with
    view = document.get("view") if isinstance(document, dict) else None
    layout = view.get("layout") if isinstance(view, dict) else None
    configs = layout.get("panelConfigs") if isinstance(layout, dict) and isinstance(layout.get("panelConfigs"), dict) else {}
    plot_types = set(types_with("plot"))                      # the schema says which types are plots
    out = []
    for tile in tile_ids(layout.get("hierarchy") if isinstance(layout, dict) else None):
        kind = panel_type_of(tile)
        if kind in plot_types:
            config = configs.get(tile) if isinstance(configs.get(tile), dict) else {}
            title = config.get("title") or ""
            item = {"id": tile, "type": kind, "title": plain_label(title, KEPT_CHARS)}
            if shown is not None:
                whole_id = shown_panel(tile, shown)       # the one form of an id (check.shown_panel), as nodes and findings write it
                item["_shown"] = {"id": label(whole_id, 100), "id_whole": whole_id, "title": label(shown(title) if title != "" else title, 100)}
            out.append(item)
    return out


def not_drawn(document, chosen, shown=None) -> list:
    """The panels a document opens that are not among the plots ``chosen``: ``[{id, type}]``, a type the schema does not know as "". ``shown`` adds
    ``withheld``, the id as an agent without Values is told it."""
    from annzarro.agent.check import panel_type_of, shown_panel
    from annzarro.agent.layout_form import tile_ids
    from annzarro.agent.schema import panel_types
    layout = ((document.get("view") or {}).get("layout") or {}) if isinstance(document, dict) else {}
    drawn, known = {p["id"] for p in chosen}, set(panel_types())
    return [{"id": tile, "type": panel_type_of(tile) if panel_type_of(tile) in known else "",
             **({"withheld": label(shown_panel(tile, shown), 100)} if shown is not None else {})}
            for tile in dict.fromkeys(tile_ids(layout.get("hierarchy"))) if isinstance(tile, str) and tile not in drawn]


def told_not_drawn(req, choice) -> list:
    """The panels of ``req`` that are not drawn, as an answer that chose ``choice`` names them: by the type alone where the set's ids are not told."""
    key = {told.RAW: "id", told.WITHHELD: "withheld"}.get(choice)
    return [{**({"id": label(p[key], 100)} if key in p else {}), "type": p["type"]} for p in req.get("not_drawn") or []]


def titled(plot) -> dict:
    """``plot`` of a stored request with its title as it is told: the paths go before it is shortened (``describe.without_paths``)."""
    return {**plot, "title": label(plot["title"], 100)}


def select_panels(document, wanted, shown=None, values=False) -> list:
    """The plots the request is for: ``wanted`` (ids) or every plot the document opens. A refusal names nothing the document lacks. With
    ``shown`` and without ``values`` the ids are matched as the agent is told them (a right guess of a redacted id is a wrong one)."""
    plots = plots_of(document, shown)
    if wanted is None:
        chosen = plots
    else:
        if not isinstance(wanted, list) or not all(isinstance(w, str) for w in wanted):
            raise RenderError("bad_panels")
        by_id = {}
        for p in plots:
            for name in ((p["_shown"]["id"], p["_shown"]["id_whole"]) if shown is not None and not values else (p["id"],)):
                by_id.setdefault(name, []).append(p)
        others = {p["withheld" if shown is not None and not values else "id"] for p in not_drawn(document, plots, shown)}
        for w in wanted:
            if w not in by_id:
                raise RenderError("not_a_plot" if w in others or label(w, 100) in others else "unknown_panel")      # the whole id, as a plot's
        picked = {p["id"] for w in wanted for p in by_id[w]}
        chosen = [p for p in plots if p["id"] in picked]
    if not chosen:
        raise RenderError("no_plots")
    if len(chosen) > MAX_PLOTS:
        raise RenderError("too_many_plots", detail={"max": MAX_PLOTS})
    return chosen


def split_shown(chosen) -> tuple:
    """``(plots, told)``: the plots as the request keeps them and, for plots read with ``shown``, each one's handle, id and title as an agent
    without Values is told them (else None)."""
    if not any("_shown" in c for c in chosen):
        return chosen, None
    return ([{k: v for k, v in c.items() if k != "_shown"} for c in chosen],
            [{"handle": f"p{i}", "id": c["_shown"]["id"], "title": c["_shown"]["title"]} for i, c in enumerate(chosen)])


def document_hash(document) -> str:
    return hashlib.sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


# ---- the agent's side: make, read, cancel -------------------------------------------------------------------------------------

def create(config, user, grant, *, dataset, document, purpose, panels, formats, width, height, scale, reason, shown=None, stored=False, values=False):
    """Queue a drawing for ``grant`` (an allowed, unpaused grant that has ``dataset``; the caller has checked the document). Returns the
    request as the stored row. ``stored``: the set is one the dataset stores, and ``shown`` its redaction (``told.redaction``; None where it could not
    be made): the withheld form is made here, always, and each later answer chooses (``told.choose``). ``values``: Values are on for this call, so
    ``panels`` names the plots as the set does."""
    lim = limits(config)
    document = drop_user_keys(document)     # an agent's set cannot speak for the user (3h item 5): no consent, no autoUpdate
    if purpose not in PURPOSES:
        raise RenderError("bad_purpose")
    formats = ["png"] if formats is None else formats
    if not isinstance(formats, list) or not formats or len(formats) > MAX_FORMATS or any(f not in render_images.FORMATS for f in formats):
        raise RenderError("bad_formats")
    formats = list(dict.fromkeys(formats))
    scope = grants.scope_of(config, _name(user), grant, dataset)
    if "svg" in formats and not lim["values"]:
        raise RenderError("values_not_offered", 403)
    if "svg" in formats and not scope.get("values"):
        raise RenderError("values_scope_needed", 403)
    for name, value, top in (("width", width, render_images.MAX_SIDE), ("height", height, render_images.MAX_SIDE), ("scale", scale, MAX_SCALE)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= top):
            raise RenderError(f"bad_{name}")
    for side, name in ((width, "width"), (height, "height")):
        if side is not None and side * (scale or 1) > render_images.MAX_SIDE:
            raise RenderError(f"bad_{name}")          # the export refuses a side times its scale over the limit; so does the upload, after the browser did the work
    chosen, as_told = split_shown(select_panels(document, panels, shown, values))
    if lim["images"] == "off":
        raise RenderError("images_not_offered", 403)
    verdict = may_draw(config, grant, dataset)
    if verdict.answer == "no" and verdict.code != "images_off":
        raise RenderError(verdict.code, 403, refused=verdict.refused)
    rid = secrets.token_hex(8)

    def add(data):
        now = clock()
        mine = [r for r in data["requests"].values() if r["grant"] == grant["id"] and r["status"] in ("queued", "claimed")]
        if sum(1 for r in mine if r["status"] == "queued") >= QUEUED_PER_AGENT or len(mine) >= QUEUED_PER_AGENT + 1:
            running = any(r["status"] == "claimed" for r in mine)
            raise RenderError("too_many_requests" if running else "drawing_waits", 429, retry_after=15)      # when a place gets free is unknown
        rows = data["hourly"].setdefault(grant["id"], [])
        if len(rows) >= lim["requests_per_hour"] or sum(r[1] for r in rows) + len(chosen) > lim["plots_per_hour"]:
            raise RenderError("rate_limited", 429, retry_after=max(1, int(rows[0][0] + 3600 - now)) if rows else 60)
        rows.append([now, len(chosen)])
        data["requests"][rid] = {
            "id": rid, "user": user, "grant": grant["id"], "account": grant.get("account"), "agent": grant["name"], "dataset": dataset,
            "real": datasets.file_of(config, _name(user), dataset),
            "purpose": purpose, "withheld": {"panels": as_told} if as_told is not None else None, "stored": bool(stored),
            "filtered": told.has_condition(document), "panels": chosen, "not_drawn": not_drawn(document, chosen, shown), "formats": formats, "width": width, "height": height, "scale": scale,
            "reason": plain_label(reason or "", KEPT_CHARS), "sha256": document_hash(document),
            "set_name": plain_label(document.get("name") or "", KEPT_CHARS), "conditions": set_conditions.words(document, {p["id"] for p in chosen}),
            "status": "queued", "why": "", "consent": verdict.answer == "on", "clicked": False, "mark": verdict.mark, "created_ts": now, "claim": None, "current": None,
            "results": {}, "bytes": 0, "cancels_counted": False}
        if verdict.answer == "no":      # the user's own "off": declined at once, with no card
            _end(data["requests"][rid], "declined", "The user has turned drawings off for this dataset.", now)
        return dict(data["requests"][rid])
    directory = root_dir(config) / rid
    private_files.makedirs(directory)      # the document is on disk before the request can be seen or claimed
    os.chmod(root_dir(config), 0o700)
    _write(directory / "document.json", json.dumps(document, separators=(",", ":")).encode("utf-8"))
    if as_told is not None:
        _write(directory / "withheld.json", json.dumps(told.make(document, shown), separators=(",", ":")).encode("utf-8"))
    try:
        made = update(config, add)
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return made


def _write(path: Path, content: bytes):
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)


def alone_path(stored: Path) -> Path:
    """Where the picture alone of a stored image is kept (render_tools): beside it. The name holds the image's time, so one drawn anew has its own, and
    the version of the cutting, so an AnnZarro that cuts otherwise uses none an older one kept."""
    return stored.with_name(f"{stored.name}.{stored.stat().st_mtime_ns}.{render_images.CUT}.alone")


def keep_alone(path: Path, content: bytes):
    """Written whole or not at all, for another worker may read it now; without room it is made again at the next reading."""
    made = path.with_name(f"{path.name}.{secrets.token_hex(4)}")
    with contextlib.suppress(OSError):
        _write(made, content)
        os.replace(made, path)
    with contextlib.suppress(OSError):
        made.unlink(missing_ok=True)


def document_of(config, rid):
    return json.loads((root_dir(config) / rid / "document.json").read_text("utf-8"))


def withheld_of(config, rid) -> dict:
    """The withheld form stored beside the document (``told.make``), or an empty one where there is none."""
    try:
        return json.loads((root_dir(config) / rid / "withheld.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _withheld_now(config, req) -> dict:
    """:func:`withheld_of` the drawing ``req``, for its document as the user's page gets it now (``page_text.withheld_as_shown``)."""
    held = withheld_of(config, req["id"])
    return page_text.withheld_as_shown(_name(req["user"]), document_of(config, req["id"]), held) if held else held


def find(data, user, rid, grant=None):
    """The user's own request (and the grant's, for an agent), or a 404: someone else's is as if it did not exist."""
    req = data["requests"].get(rid) if isinstance(rid, str) else None
    if req is None or req["user"] != user or (grant is not None and req["grant"] != grant):
        raise RenderError("not_found", 404)
    return req


#: what a plot's facts are where nothing the page wrote may be told
_NO_FACTS = {"message": "", "reason": "", "why": "", "coverage": None, "notices": None, "drawn": None, "browser": "", "annzarro": ""}


def told_facts(got, choice) -> dict:
    """The page's facts of one plot (a stored result) for an answer that chose ``choice``."""
    if choice == told.RAW:
        return got
    held = got.get("withheld") if choice == told.WITHHELD else None
    return {**got, **(held if held is not None else {**_NO_FACTS, "state": got["state"] if got["state"] in told.WORDS else ""})}


def told_panels(req, choice):
    """Each plot of ``req`` as it is named in an answer that chose ``choice``: its handle, id and title; None where the set's own are told."""
    if choice == told.RAW:
        return None
    return req["withheld"]["panels"] if choice == told.WITHHELD else [{"handle": f"p{i}", "id": f"p{i}", "title": ""} for i in range(len(req["panels"]))]


def _told_why(req, choice) -> str:
    if choice == told.RAW:
        return req["why"]
    # an earlier version kept no second form: how its drawing failed may be the page's sentence
    unknown = "withheld" not in req and req["status"] in ("partial", "failed")
    why = req.get("why_withheld", "" if unknown else req["why"])
    return f"{why} {told.NO_FORM}".strip() if choice == told.NOTHING else why


#: what a request that has not ended waits for, as ``status_why`` tells it where the request has no reason of its own. No digits: an answer without
#: the numbers of a filter would lose them
WAITS_FOR = {"waiting_for_user": "It waits for the user to press Draw in AnnZarro: Agents at the top, For you.",
             "waiting_for_browser": "No AnnZarro page that could draw it is open. Ask the user to open AnnZarro.",
             "queued": "It waits for the user's AnnZarro page to take it, after any drawing before it. A tab in the background may take a minute or longer.",
             "waiting_idle": "A page of the user has it and draws at the next quiet moment: soon, also while the user works, but not while data is loading."}


def shown(config, req, choice=told.RAW) -> dict:
    """The request as pages and agents are told it. The status adds what the clock and the other stores say. ``choice``: for an agent, what
    ``told.choose`` said for this answer; the user's own pages are told the set's ids and titles."""
    status = req["status"]
    if status == "queued":
        if not req["consent"]:
            status = "waiting_for_user"
        elif not page_open(config, req):
            status = "waiting_for_browser"
    elif status == "claimed":
        status = req["claim"].get("phase", "waiting_idle")
        status = "drawing" if status == "drawing" else "waiting_idle"
    results = {k: v for k, v in req["results"].items() if k != "layout"}      # the composed layout is not a plot
    ok = sum(1 for r in results.values() if r["ok"])
    names = told_panels(req, choice)
    panels = []
    for i, p in enumerate(req["panels"]):
        got = results.get(p["id"])
        panels.append({**titled(p), **(names[i] if names else {}), "state": told_facts(got, choice)["state"] if got else "", "ok": got["ok"] if got else None})
    current = req.get("current")
    if names and current:
        seen = next((n for p, n in zip(req["panels"], names) if p["id"] == current.get("panel")), {"id": "", "title": ""})
        current = {**current, "panel": seen["id"], "title": seen["title"]}
    current, reason = titled(current) if current else current, label(req["reason"], 200)
    waits = "" if req["why"] else WAITS_FOR.get(status, "")
    return {"id": req["id"], "grant": req["grant"], "agent": grants.shown(req["agent"]), "dataset": req["dataset"], "status": status, "status_why": f"{waits} {_told_why(req, choice)}".strip(),
            # `why` is what the agent wrote as its reason (the page frames it as the agent's words); `status_why` is ours
            "why": reason, "purpose": req["purpose"], "reason": reason, "panels": panels, "done": len(results), "ok": ok, "total": len(req["panels"]),
            "current": current, "created": grants.iso(req["created_ts"]), "formats": req["formats"]}


def cancel_by_agent(config, user, gid, rid):
    def run(data):
        req = find(data, user, rid, gid)
        if req["status"] in FINAL:
            return dict(req)
        _end(req, "cancelled", "The agent cancelled it.", clock())
        _discard_unuploaded(req)
        return dict(req)
    return update(config, run)


def _discard_unuploaded(req):
    req["cancelled_mid_run"] = True


# ---- the page's side ------------------------------------------------------------------------------------------------------------

def consent(config, user, rid):
    """The user pressed Draw: this one drawing, and no right beyond it. It needs no version: what overrules it ends the request."""
    from . import store

    def run(data):
        req = find(data, user, rid)
        live = store.read(config)["grants"].get(req["grant"])
        if live is None or live["status"] != "allowed" or not grants.live(live, grants.clock()):
            raise RenderError("grant_ended", 409)      # nothing is drawn for a grant that ended, and no record says the user let it
        if req["status"] != "queued":
            raise RenderError("not_waiting", 409)
        verdict = _verdict(config, req)
        if verdict.answer == "no":
            raise RenderError(verdict.code, 409, refused=verdict.refused)
        req["consent"] = req["clicked"] = True
        req["why"] = ""
        return dict(req)
    return update(config, run)


def decline(config, user, rid):
    """The user's No, also to a drawing a page has in hand: it ends, and what was uploaded of it goes, so the agent reads nothing more of it."""
    def run(data):
        req = find(data, user, rid)
        if req["status"] not in ("queued", "claimed"):
            raise RenderError("not_waiting", 409)
        _end(req, "cancelled" if req["status"] == "claimed" else "declined", "The user declined.", clock())
        _forget_results(config, req)
        return dict(req)
    return update(config, run)


def _claimable(config, req) -> bool:
    """Whether ``req`` may stand at the head of the user's queue: it is queued, its grant may draw, and any click it needs was given. A
    second guard beside :func:`stop_paused`: one missed event cannot block the lane."""
    if req["status"] != "queued" or not (req["consent"] or req.get("clicked")):
        return False
    verdict = _verdict(config, req)
    return verdict.answer == "on" or (verdict.answer == "ask" and bool(req.get("clicked")))


def behind(config, data, req) -> bool:
    """Whether ``req`` could be drawn now but for another drawing of the user, also one that this page is not shown: one page has it, or it was
    asked for before."""
    return _claimable(config, req) and any(
        r is not req and r["user"] == req["user"] and (r["status"] == "claimed" or (
            r["created_ts"] < req["created_ts"] and _claimable(config, r) and page_open(config, r))) for r in data["requests"].values())


def _ends_at_claim(config, req, code, why):
    """The request ends here, with ``why``: no page gets its document."""
    def stop(data):
        now = find(data, req["user"], req["id"])
        if now["status"] == "claimed":
            _end(now, "failed", why, clock())
    update(config, stop)
    raise RenderError(code, 409) from None


def _no_cell_names(config, req):
    """Without Values no page draws the names of cells for an agent. The check asks it when the agent does; asked again here, for Values may have been taken
    away since. The words are the check's, and it names the plots as an agent without Values is told them: for that alone the names of the cells are read, which
    takes seconds in a large dataset."""
    from annzarro.agent.check import DatasetFacts, check_panel_set

    def told_of(facts):
        checked = check_panel_set(req["real"], document, facts=facts, values=False, stored=req["stored"])
        return [f for f in checked.as_dict()["findings"] if f["code"] in ("cell_named", "cell_withheld")]
    try:
        document, facts = document_of(config, req["id"]), DatasetFacts.read(req["real"])
        found = told_of(facts.without_names()) and told_of(facts)
    except Exception:       # a dataset or set that cannot be read: nothing can be said of its names
        _ends_at_claim(config, req, "bad_set", "The set could not be checked against the dataset.")
    if found:
        plots = list(dict.fromkeys(f["panel"] for f in found if f["panel"]))
        named = f" Plots: {', '.join(plots[:5])}{f' and {len(plots) - 5} more' if len(plots) > 5 else ''}." if plots else ""
        _ends_at_claim(config, req, "cell_named", found[0]["message"] + named)


def _claimed_document(config, req, choice):
    """The document as the user's page receives it now: the titles are chosen first (:func:`_drawn_document`) and the paths are cut last,
    since one queued before its user was restricted may still name a path. Where that cannot be left out, the request ends here."""
    try:
        return page_text.as_shown(_name(req["user"]), _drawn_document(config, req, choice), lambda document, _: drop_user_keys(document)).document
    except (page_text.PathLeft, ValueError):          # ValueError: a number that is not JSON, which no page could read
        _ends_at_claim(config, req, "path_left", page_text.SET_LEFT)


def asks(config, req, load, verdict=None) -> bool:
    """Whether the page's ``load`` draws ``req`` only when the user pressed for it. What a level lets through is for the one load that the
    level was given in; every other page asks. The desktop app's own window, which draws for its page, names none."""
    from . import levels
    if not req["consent"]:
        return True
    if req.get("clicked") or (load is None and host_words.is_desktop()):
        return False
    return not levels.holds(config, req["grant"], load) and bool((verdict or _verdict(config, req)).mark)


def claim(config, user, rid, kind, load=None):
    """A page takes the request: one claim, a lease. ``kind``: ``same`` (visible, same dataset), ``visible`` or ``hidden``."""
    if kind not in CLAIM_AFTER_S:
        raise RenderError("bad_kind")

    def run(data):
        now = clock()
        req = find(data, user, rid)
        verdict = _verdict(config, req)
        if verdict.code in ("paused", "not_allowed"):
            raise RenderError("paused", 403)
        if req["status"] != "queued":
            raise RenderError("not_waiting", 409)
        if verdict.answer == "no":
            raise RenderError(verdict.code, 403, refused=verdict.refused)
        if not (req.get("clicked") or (req["consent"] and verdict.answer == "on")):
            raise RenderError("needs_consent", 409)      # a claim is never consent
        if asks(config, req, load, verdict):
            raise RenderError("needs_consent", 409)
        if any(r["user"] == user and r["status"] == "claimed" for r in data["requests"].values()):
            raise RenderError("busy", 409)
        # one whose page is closed holds up no other page's; the one asked for has the page that asks
        first = min((r for r in data["requests"].values() if r["user"] == user and _claimable(config, r) and (r is req or page_open(config, r))),
                    key=lambda r: r["created_ts"])
        if first["id"] != rid:
            raise RenderError("not_your_turn", 409)
        wait = CLAIM_AFTER_S[kind] - (now - req["created_ts"])
        if wait > 0:
            raise RenderError("too_early", 409, retry_after=max(1, int(wait + 0.999)))
        token = secrets.token_urlsafe(24)
        req["status"] = "claimed"
        req["claim"] = {"hash": hashlib.sha256(token.encode()).hexdigest(), "lease_ts": now, "started_ts": now, "plot_ts": now,
                        "phase": "waiting_idle"}
        req["current"] = None
        return dict(req), token
    req, token = update(config, run)
    held, now = withheld_of(config, rid), _withheld_now(config, req)
    if now != held:          # the form that belongs to the document this page is given, whoever its user is when it uploads
        _write(root_dir(config) / rid / "withheld.json", json.dumps(now, separators=(",", ":")).encode("utf-8"))
    may = told.choose(config, req)          # asked once: the titles in the document and the names of cells go by one answer
    if not may.values:
        _no_cell_names(config, req)
    document = _claimed_document(config, req, may.choice)
    lim = limits(config)
    return {"claim": token, "request": shown(config, req), "dataset": req["dataset"], "document": document,
            "purpose": req["purpose"], "formats": req["formats"], "width": req["width"], "height": req["height"], "scale": req["scale"],
            "panels": [titled(p) for p in req["panels"]], "limits": {"plot_s": lim["plot_s"], "request_s": lim["request_s"], "image_bytes": lim["image_bytes"]},
            "name_cells": may.values, "for": req["agent"], "pressed": bool(req.get("clicked"))}


def _drawn_document(config, req, choice):
    """The document the page draws. ``choice`` is asked as the page takes the request: without Values the titles of EVERY panel are drawn as the
    agent is told them (a plot's, and a table's, a grouping's or a signature's that a plot quotes); the stored document keeps its own text."""
    document, titles = document_of(config, req["id"]), {}
    if choice != told.RAW:
        titles = _withheld_now(config, req).get("titles") if choice == told.WITHHELD else None
        if titles is None:
            titles = {panel: told.NO_TITLE for panel, title in told.panel_texts(document) if title}
    if not titles or not isinstance(document, dict):
        return document
    view, layout = document.get("view"), None
    layout = view.get("layout") if isinstance(view, dict) else None
    for configs in (layout.get("panelConfigs") if isinstance(layout, dict) else None, document.get("panelConfigs")):
        for tile, title in titles.items():
            config = configs.get(tile) if isinstance(configs, dict) else None
            if isinstance(config, dict):
                if "title" in config:
                    config["title"] = title
                elif isinstance(config.get("config"), dict) and "title" in config["config"]:       # the pre-0.4 form
                    config["config"]["title"] = title
    return document


def _holder(req, token):
    claim = req.get("claim")
    if req["status"] != "claimed" or not claim or not isinstance(token, str):
        raise RenderError("not_claimed", 409, detail={"status": req["status"]})
    if not secrets.compare_digest(claim["hash"], hashlib.sha256(token.encode()).hexdigest()):
        raise RenderError("not_claim_holder", 403)
    return claim


def heartbeat(config, user, rid, token, phase=None, current=None):
    """The lease renews. ``phase``: ``waiting_idle`` or ``drawing``; ``current``: ``{panel, index}`` of the plot under way. The answer
    carries the request's status, so a page whose request was cancelled by the agent stops."""
    def run(data):
        req = find(data, user, rid)
        if req["status"] != "claimed":
            return dict(req)
        claim = _holder(req, token)
        now = clock()
        claim["lease_ts"] = now
        if phase in PHASES:
            claim["phase"] = phase
        if isinstance(current, dict) and current.get("panel") in {p["id"] for p in req["panels"]}:
            if (req.get("current") or {}).get("panel") != current["panel"]:
                claim["plot_ts"] = now
            panels = {p["id"]: p for p in req["panels"]}      # the title and the type are the server's own reading of the document, never the page's
            held = panels[current["panel"]]
            req["current"] = {"panel": current["panel"], "title": held["title"], "type": held["type"], "index": _index(current.get("index"))}
        elif phase == "waiting_idle":
            req["current"] = None
        if claim["phase"] == "waiting_idle":
            claim["plot_ts"] = now          # the plot's own time counts from when it is drawn; the request's goes on
        return dict(req)
    return update(config, run)


def stop_paused(config, user):
    """Bring every queued and claimed request of ``user`` to what :func:`may_draw` says now: called by each route that stops a grant or
    changes a scope, and before each step of the page and the agent (expiry has no event of its own). A stopped grant's requests end at
    once; Resume starts nothing. It is not a Cancel and is not counted as one."""
    def waiting(data):
        return [r for r in data["requests"].values() if r["user"] == user and r["status"] in ("queued", "claimed")]

    def by_the_grant(data):
        kept = store.read(config)
        said = ((r, _grant_says(config, kept, {"id": r["grant"], "user": r["user"]})) for r in waiting(data))
        return [(r, v) for r, v in said if v is not None]

    def by_the_dataset(data):
        due = []
        for req in waiting(data):
            try:
                verdict = _verdict(config, req)
            except OSError:         # a disk that does not say ends nothing, and keeps nobody else's row from being asked
                continue
            if _overtaken(req, verdict):
                due.append((req, verdict))
        return due

    def apply(found):
        def run(data):
            for req, verdict in found(data):
                _overtake(config, req, verdict, clock())
        if found(read(config)):     # a poll of the state writes nothing when nothing is due: the state's stamp (its ETag, its 304) must not move
            update(config, run)

    from . import store
    apply(by_the_grant)             # the stop first: it waits for no disk, whatever another row's dataset does
    with outside.ahead():           # every row's questions with no lock held, and the step takes its lock once
        apply(by_the_dataset)


def put_panel(config, user, rid, token, panel, body, grant, values_allowed):
    """One plot's result: its facts and, when it was drawn, its images. Once per plot, from the claim holder only."""
    lim = limits(config)
    if not isinstance(body, dict):
        raise RenderError("bad_body")
    ok = body.get("ok") is True
    images = body.get("images") if ok else {}
    if ok and (not isinstance(images, dict) or not images):
        raise RenderError("no_images")
    held = {}
    total = 0
    for fmt, raw in (images or {}).items():
        data = _decode(fmt, raw, lim["image_bytes"])
        total += len(data)
        held[fmt] = data
    req = find(read(config), user, rid)
    with datasets.telling(config, _name(user), {"datasets": [req["dataset"]]}):
        cleaned = {
            "subset_applied": _subset_applied(body.get("subset")),
            "unplaced": int(_num(body.get("unplaced"))) if panel == "layout" else 0,
            "cut": int(_num(body.get("cut"))) if panel == "layout" else 0,
            "scaled": bool(body.get("scaled") is True and panel == "layout"),
            "ok": ok, "seconds": _num(body.get("seconds")), "subset": _small(body.get("subset"), "subset"), **_facts(body)}
        # the paths go first, then it is told whole, then cleaned and shortened: a name that a cut divides is no longer found
        pairs = _withheld_now(config, req).get("pairs")
        said = cut_paths({k: body.get(k) for k in ("state", *_NO_FACTS)})
        cleaned["withheld"] = None if pairs is None else _facts(told.record(said, told.teller(pairs)))

    def run(data):
        now = clock()
        req = find(data, user, rid)
        claim = _holder(req, token)
        verdict = _verdict(config, req)
        if _overtaken(req, verdict):
            # a Pause, Revoke or scope change that came while the body was being read: the plot is not kept. (The grants and the renders are two
            # files, so this narrows the window to the time between this read and the write below; it cannot close it.)
            _overtake(config, req, verdict, now)
            return dict(req)
        if panel not in {p["id"] for p in req["panels"]} and not (panel == "layout" and req["purpose"] == "check"):
            raise RenderError("unknown_panel", 404)
        if panel in req["results"]:
            raise RenderError("already_uploaded", 409)
        wanted = set(req["formats"]) | ({"png"} if panel == "layout" else set())
        scope = grants.scope_of(config, _name(user), grant, req["dataset"])
        for fmt, content in held.items():
            if fmt not in wanted:
                raise RenderError("format_not_requested", 400)
            if fmt == "svg" and not (values_allowed and scope.get("values")):
                raise RenderError("values_scope_needed", 403)
        if req["bytes"] + total > lim["request_bytes"]:
            raise RenderError("request_too_large", 413)
        claim["lease_ts"] = now
        files = {}
        directory = root_dir(config) / rid
        record = cleaned
        try:
            for fmt, content in held.items():
                name = f"{panel}.{render_images.EXT[fmt]}"
                _write(directory / name, content)
                files[fmt] = {"file": name, "bytes": len(content)}
            req["bytes"] += total
        except OSError:
            # the failure is the server's: this plot ends as failed, so it is neither drawn again nor holds the drawing slot (3h item 5)
            for written in [f["file"] for f in files.values()] + [name]:
                try:
                    (directory / written).unlink(missing_ok=True)
                except OSError:
                    pass
            files = {}
            ours = {"state": "failed", "reason": "AnnZarro could not store this drawing."}
            record = {**cleaned, "ok": False, **ours, "withheld": {**(cleaned["withheld"] or _NO_FACTS), **ours}}
        req["results"][panel] = {**record, "images": files, "at": now}
        _make_room(config, data, user, rid)
        return dict(req)
    return update(config, run)


def _facts(body) -> dict:
    """What a page says of a plot, cleaned and cut: none of it is trusted (design invariant 5)."""
    words = {k: label(body.get(k) or "", limit) for k, limit in (("state", 40), ("message", view_form.MAX_SENTENCE), ("reason", view_form.MAX_SENTENCE),
                                                                ("why", 200), ("browser", 80), ("annzarro", 40))}
    return {**words, "coverage": _small(body.get("coverage"), "coverage"), "notices": _small(body.get("notices")), "drawn": _small(body.get("drawn"), "drawn")}


def _index(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 10000 else 0      # the page's number is not trusted to be one


def _subset_applied(raw):
    """Whether the filter the page applied is the one the set asked for, judged on the whole body the page sent (the stored fact is cut to 50 items a
    list, so a filter of 60 values cannot be judged from it). ``None`` when the page reported no filter; a body that cannot be compared is "not applied"."""
    from annzarro.agent.filter_intent import same_subset
    if not isinstance(raw, dict) or not isinstance(raw.get("requested"), dict):
        return None
    try:
        return bool(same_subset(raw["requested"], raw.get("applied")))
    except Exception:
        return False


def _num(value):
    return round(float(value), 2) if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1e6 else 0


FACT_TEXT, FACT_LIST, FACT_KEYS_MAX, FACT_DEPTH, FACT_BYTES = 100, 50, 40, 5, 8192


def _walk(value, depth):
    """JSON no deeper than ``FACT_DEPTH``: every string cleaned and cut at 100 characters (names and labels come from a dataset), lists and objects
    capped, anything else (a number that is not finite, an object of another kind) dropped."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if value == value and value not in (float("inf"), float("-inf")) else None
    if isinstance(value, str):
        return label(value, FACT_TEXT)
    if depth >= FACT_DEPTH:
        return None
    if isinstance(value, list):
        return [_walk(v, depth + 1) for v in value[:FACT_LIST]]
    if isinstance(value, dict):
        return {label(k, 40): _walk(v, depth + 1) for k, v in list(value.items())[:FACT_KEYS_MAX]}
    return None


def _small(value, kind=None):
    """A fact the page reports (coverage, notices, drawn, subset): only the keys of its kind, every string cleaned and cut, depth and size limited
    (8 KB, or the fact is dropped). It reaches an agent, so none of it is trusted (design invariant 5)."""
    if value is None:
        return None
    if kind in view_form.FACT_KEYS:
        if not isinstance(value, dict):
            return None
        value = {k: v for k, v in value.items() if k in view_form.FACT_KEYS[kind]}
    cleaned = _walk(value, 0)
    return cleaned if len(json.dumps(cleaned)) <= FACT_BYTES else None


_B64 = re.compile(r"^data:[a-z/+.-]+;base64,", re.I)


def _decode(fmt, raw, cap):
    if fmt not in render_images.FORMATS or not isinstance(raw, str):
        raise RenderError("bad_image")
    if len(raw) > cap * 4 // 3 + 1024:
        raise RenderError("image_too_large", 413)
    try:
        if fmt == "svg" and not _B64.match(raw):
            data = raw.encode("utf-8")
        else:
            data = base64.b64decode(_B64.sub("", raw, count=1), validate=True)
    except (ValueError, UnicodeEncodeError):
        raise RenderError("bad_image") from None
    if len(data) > cap:
        raise RenderError("image_too_large", 413)
    found = render_images.sniff(data)
    if found is None or found[0] != fmt:
        raise RenderError("not_that_image")                 # the bytes decide, not the name or the type a page claimed
    if min(found[1], found[2]) < 1:
        raise RenderError("bad_image")
    if max(found[1], found[2]) > render_images.MAX_SIDE:
        raise RenderError("image_too_large_side", 413)
    return data


def _make_room(config, data, user, keep_id):
    """Delete the user's oldest finished results while they hold more than 128 MiB."""
    mine = sorted((r for r in data["requests"].values() if r["user"] == user), key=lambda r: r["created_ts"])
    total = sum(r["bytes"] for r in mine)
    for req in mine:
        if total <= PER_USER_BYTES:
            break
        if req["id"] == keep_id or req["status"] not in FINAL:
            continue
        total -= req["bytes"]
        shutil.rmtree(root_dir(config) / req["id"], ignore_errors=True)
        del data["requests"][req["id"]]


def done(config, user, rid, token):
    def run(data):
        now = clock()
        req = find(data, user, rid)
        _holder(req, token)
        verdict = _verdict(config, req)
        if _overtaken(req, verdict):
            _overtake(config, req, verdict, now)      # a stop before the end is a stop, not a result
            return dict(req)
        if any(p["id"] not in req["results"] for p in req["panels"]):
            for p in req["panels"]:
                req["results"].setdefault(p["id"], {**_NO_FACTS, "ok": False, "state": "", "reason": "Not drawn.", "seconds": 0, "subset": None,
                                                    "images": {}, "at": now, "withheld": {}})
        good = sum(1 for k, r in req["results"].items() if r["ok"] and k != "layout")
        wanted = len(req["panels"])
        failed = next((r for k, r in req["results"].items() if not r["ok"] and k != "layout"), None) if good != wanted else None
        why, withheld = ("", "") if failed is None else (f["reason"] or f["message"] for f in (failed, told_facts(failed, told.WITHHELD)))
        req["by"] = "press" if req.get("clicked") else "level" if verdict.mark else "always"
        _end(req, "done" if good == wanted else "partial" if good else "failed", why, now, withheld)
        data["cancels"].pop(req["grant"], None)
        return dict(req)
    return update(config, run)


def cancel_by_user(config, user, rid):
    """The user's Cancel. Returns ``(request, paused)``: ``paused`` is True when this was the third in a row for the agent."""
    def run(data):
        req = find(data, user, rid)
        if req["status"] in FINAL:
            return dict(req), False
        now = clock()
        _end(req, "cancelled", "The user cancelled it.", now)
        times = data["cancels"].setdefault(req["grant"], [])
        times.append(now)                  # sweep has already dropped those older than the window
        return dict(req), len(times) >= CANCELS_TO_PAUSE
    req, pause = update(config, run)
    if pause:
        from . import store

        def stop(data):
            grants.set_paused(data, user, req["grant"], True)
        try:
            store.update(config, stop)
        except grants.GrantError:
            return req, False
        update(config, lambda data: data["cancels"].pop(req["grant"], None))
        stop_paused(config, user)          # what the paused agent still has queued ends with it
        from . import levels
        levels.sweep(config)               # and so does a level it was given (invariant 8)
    return req, pause


def end_user(config, user, why, *, forget=False, which=None) -> None:
    """End every drawing of ``user`` that is queued or under way, for ``why``; with ``forget`` (the account is gone) remove every
    request, its document and images. ``which(request)`` limits it to some of them. Writes nothing when there is none."""
    def mine(data):
        return [r for r in data["requests"].values() if r["user"] == user and (which is None or which(r))]
    if os.path.exists(_path(config)) and mine(_load(config)):
        def run(data):
            found = mine(data)
            for req in found:
                if forget:
                    del data["requests"][req["id"]]
                elif req["status"] in ("queued", "claimed"):
                    _end(req, "cancelled", why, clock())
                    _discard_unuploaded(req)
            return [r["id"] for r in found] if forget else []
        for rid in update(config, run):
            shutil.rmtree(root_dir(config) / rid, ignore_errors=True)


# ---- reading results ------------------------------------------------------------------------------------------------------------

def hand_out(config, gid, size) -> None:
    """Count ``size`` bytes of images given to grant ``gid`` (``resources/read`` and inline check images together); a 429 over the hour's
    cap. The check and the count are one locked step."""
    cap = HANDED_FACTOR * limits(config)["image_bytes"]

    def run(data):
        now = clock()
        rows = data["handed"].setdefault(gid, [])
        if sum(r[1] for r in rows) + size > cap:
            raise RenderError("rate_limited", 429, retry_after=max(1, int(rows[0][0] + HANDED_WINDOW_S - now)) if rows else 60)
        rows.append([now, size])
    update(config, run)


def image_path(config, req, panel, fmt) -> tuple:
    """``(path, mime)`` of a stored image of ``req``, or a 404. The name comes from the store, never from the request."""
    got = (req["results"].get(panel) or {}).get("images", {}).get(fmt)
    if not got:
        raise RenderError("not_found", 404)
    return root_dir(config) / req["id"] / got["file"], render_images.MIME[fmt]
