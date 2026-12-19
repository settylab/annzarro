"""The agent's side of the drawing lane: what the MCP tools ``render``, ``get_render``, ``wait_for_render`` and ``cancel_render`` do, and the
resource read the stdio bridge uses to fetch a figure (M2 contract section 5; amendment 3).

Plain functions over ``(config, user, grant, arguments)``; ``mcp.py`` (server-core) wraps them in the tool table, after its own checks
(grant allowed, not paused, rate limits). Each function here checks what is its own: the dataset is one of the grant's, the Images and Values
scopes, the document (tiers 0 to 2 of ``check_panel_set``: an error ends the call here, with the findings, and nothing is queued).
Everything an agent receives about a drawing is data cleaned at the page's upload; figures are references (``resource_link``-style
``uri``), check images (tile size at most) also travel inline in ``_inline`` for the transport to turn into image content.
"""
from __future__ import annotations

import base64
import time

from annzarro.agent.describe import label
from annzarro.agent.wait import WAIT_MAX_S

from . import activity, datasets, errors, grants, render_images, render_linkage, renders

POLL_S = 0.5
URI_PREFIX = "annzarro-render://"
#: ``tools.resolve_set`` (server-core) is the one place that turns an agent's ``set`` into a document; set here so this module needs no import cycle
resolve_set = None


class ToolRefusal(Exception):
    """An answer the agent is told as an error: a code and a short sentence of ours."""

    def __init__(self, code, message, status=400, extra=None):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra or {}


#: where a code means something else in a drawing than in the registry
NOT_ALLOWED_DATASET = "That dataset is not one of the datasets the user allowed."
DRAWINGS_USED = "This agent has used its drawings for this hour."


def sentence(code) -> str:
    """The sentence for a refusal's code, in the words of this host (the app never says "server")."""
    if code == "rate_limited":
        return DRAWINGS_USED
    return NOT_ALLOWED_DATASET if code == "not_in_scope" else errors.sentence(code)


def _refuse(error):
    extra = {"retry_after": error.retry_after} if error.retry_after is not None else {}
    if error.detail:
        extra.update(error.detail)
    return ToolRefusal(error.code, sentence(error.code), error.status, extra)


def render(config, user, user_name, grant, args) -> dict:
    """Queue a drawing. ``user`` is the user key, ``user_name`` the signed-in name (None for the owner)."""
    from annzarro.agent.check import check_panel_set
    from annzarro.agent.plotspec.answer import site_lines
    real = datasets.in_grant(config, user_name, grant, args.get("dataset"))
    if real is None:
        raise ToolRefusal("dataset_not_in_grant", sentence("dataset_not_in_grant"), 403)
    if resolve_set is None:
        raise ToolRefusal("not_available", sentence("not_available"), 503)
    document = resolve_set(config, user_name, real, args.get("set"))
    missing = datasets.missing_set(real, document)
    if missing is not None:
        raise ToolRefusal("set_not_found", sentence("set_not_found"), 404, {"sets": missing})
    given = next(d for d in grant["datasets"] if datasets.resolve(config, user_name, d) == real)
    try:
        checked = check_panel_set(real, document, values=datasets.values_allowed(config, grant, given), site=site_lines(config))
    except Exception:     # InputError: its message quotes names of the dataset's maker, so it is not passed on
        raise ToolRefusal("bad_set", sentence("bad_set")) from None
    answer = checked.as_dict()                                   # once: it is redacted each time it is made
    if not answer["ok"]:
        return {"status": "invalid", "findings": [f for f in answer["findings"] if f["level"] == "error"][:25]}
    try:
        made = renders.create(config, user, grant, dataset=given, document=checked.document, purpose=args.get("purpose", "figure"),
                              panels=args.get("panels"), formats=args.get("formats"), width=args.get("width"), height=args.get("height"),
                              scale=args.get("scale"), reason=args.get("reason"), shown=checked.shown, stored=checked.stored)
    except renders.RenderError as error:
        raise _refuse(error) from None
    activity.record(config, user=user, text=activity.phrase('"{agent}" asked to draw {n} plots of {dataset}.', agent=grant["name"],
                                                           dataset=given, n=str(len(made["panels"]))),
                    action="agent.render_request", grant=grant["id"], agent=grant["name"], via="agent", address=None, dataset=given,
                    detail={"request": made["id"], "sha256": made["sha256"], "panels": [label(p["id"]) for p in made["panels"]]})
    # without Values the panels come from a set the dataset stores: the request kept the ids and titles as the check shows them (redacted
    # before they are cut), and nothing else of the reply (its id, its time, the agent's own reason) is rewritten
    return {**renders.shown(config, made, agent=True), "next": NEXT_AFTER_RENDER}


def subset_not_applied(record) -> bool:
    """Whether the drawing shows other cells than the set asked for. The comparison is the shared one (``filter_intent.same_subset``: the
    server's own canonical form of what the set wrote), never a raw compare of the two."""
    from annzarro.agent.filter_intent import same_subset
    if not isinstance(record, dict) or not isinstance(record.get("requested"), dict):
        return False
    return not same_subset(record["requested"], record.get("applied"))


def _not_applied(got) -> bool:
    """The verdict made when the page's facts arrived (on the whole body); a record without one is judged from what it holds."""
    flag = got.get("subset_applied")
    return (flag is False) if flag is not None else subset_not_applied(got.get("subset"))


NOT_APPLIED = {"level": "warning", "code": "subset_not_applied",
               "message": "The drawing shows other cells than the set asked for: the filter was not applied to this dataset.",
               "hint": "Do not describe the image as filtered."}


NEXT_AFTER_RENDER = "Call wait_for_render or get_render with this id."
#: one sentence for the description of ``render`` (M2-CONTRACT 3e item 5)
CHECK_SIZE_NOTE = ("Check images are drawn at the size the layout gives each plot's tile in a 1440 by 900 window. A row with no saved height is as tall as the window "
                   "shows, so a set of several rows is taller than the window and scrolls, as it does for the user. In the browser a tile's header "
                   "and open controls take part of the tile, and a row too short for its open controls grows.")
NEXT_SCALED = "layout.png was taller than 8192 pixels and was scaled down as a whole; the plot images are at full size."
NEXT_NO_LAYOUT = ("This set has no layout the page could read, so each plot was drawn at 720 by 450 and layout.png sets them two to a row: "
                  "these are not the sizes of the user's window.")
NEXT_UNWAITED = "AnnZarro is busy, so this answer did not wait. Call get_render in 10 seconds."


def _need_may_draw(config, grant, req):
    """Nothing of a drawing is given to an agent that may not draw its dataset now (3h item 5)."""
    verdict = renders.may_draw(config, grant, req["dataset"])
    if verdict.answer == "no":
        if verdict.code == "unreadable":      # the agent learns what it learns of any dataset outside its grant, not that access was taken
            raise ToolRefusal("not_in_scope", sentence("not_in_scope"), 403)
        raise ToolRefusal(verdict.code, verdict.why, 403)


def _uri(rid, ref, fmt):
    return f"{URI_PREFIX}{rid}/{ref}.{render_images.EXT[fmt]}"


def _read_size(config, req, panel, fmt, image, held_back) -> int:
    """The size of the image an agent reads: the stored file, or (without Values) the file as ``read_resource`` hands it, without the page's recipe,
    measured now by the same function (a size kept at upload goes stale when the stripper changes)."""
    if not held_back:
        return image["bytes"]
    try:
        data = render_images.without_recipe(fmt, renders.image_path(config, req, panel, fmt)[0].read_bytes())
    except (renders.RenderError, OSError):
        return 0
    return len(data) if data is not None else 0


def _at_read(config, grant, req):
    try:
        return renders.at_read(config, grant, req)
    except renders.RenderError as error:
        raise _refuse(error) from None


def get_render(config, user, grant, rid) -> dict:
    try:
        renders.find(renders.read(config), user, rid, grant["id"])
        renders.stop_paused(config, user)
        req = renders.find(renders.read(config), user, rid, grant["id"])
    except renders.RenderError as error:
        raise _refuse(error) from None
    _need_may_draw(config, grant, req)
    req = _at_read(config, grant, req)
    out = renders.shown(config, req, agent=True)
    view = req.get("agent_view")
    held_back = renders.withheld(config, grant, req)      # without Values NOW (or since the request): no document, no subset, no recipe, no lines
    if req["status"] in ("done", "partial", "cancelled", "failed") or req["results"]:
        document = renders.document_of(config, rid) if req["status"] in ("done", "partial") and not held_back else None
        figures, inline = [], []
        say = renders.teller(req)      # the page's words, as told
        for i, p in enumerate(req["panels"]):
            got = req["results"].get(p["id"])
            if not got:
                continue
            told = view["panels"][i] if view else None
            ref = told["handle"] if told else p["id"]
            item = {**render_linkage.of_panel(req, p["id"], document, told, held_back), "title": told["title"] if told else p["title"], "ok": got["ok"],
                    "message": renders.sentence(say(got["message"])), "reason": renders.sentence(say(got["reason"])),
                    "notices": renders.fact(say(got["notices"])), "seconds": got["seconds"],
                    **({} if held_back else {"subset": got.get("subset")}),
                    **({"findings": [dict(NOT_APPLIED)]} if _not_applied(got) else {}),
                    "images": [{"format": f, "bytes": _read_size(config, req, p["id"], f, i, held_back), "uri": _uri(rid, ref, f)}
                               for f, i in (got.get("images") or {}).items() if not (held_back and f == "svg")]}
            item["coverage"] = renders.fact(say(item["coverage"]))
            figures.append(item)
            if req["purpose"] == "check":
                for f in (got.get("images") or {}):
                    if held_back and f == "svg":
                        continue
                    inline.append({"panel": item["panel"], "format": f, "mime": render_images.MIME[f], "uri": _uri(rid, ref, f)})
        out["results"] = figures
        if inline and req["purpose"] == "check":
            out["_inline"] = inline
        layout = req["results"].get("layout")
        if layout and layout.get("unplaced"):
            out["next"] = NEXT_NO_LAYOUT
        elif layout and layout.get("scaled"):
            out["next"] = NEXT_SCALED
        if layout and layout.get("images"):
            out["layout"] = {"uri": f"{URI_PREFIX}{rid}/layout.png"}
            inline.append({"panel": "layout", "format": "png", "mime": "image/png", "uri": out["layout"]["uri"]})
    return out


def unwaited_render(config, user, grant, rid, first=None) -> dict:
    """What a wait answers when AnnZarro has no room for another waiting thread: the status ``get_render`` gives, at once, with the pause to take
    (M2-CONTRACT 3d). ``first`` is an answer the caller already read."""
    return {**(first if first is not None else get_render(config, user, grant, rid)), "next": NEXT_UNWAITED}


def wait_for_render(config, user, grant, rid, clock=time.monotonic, sleep=time.sleep, first=None, gone=None) -> dict:
    """Up to ``WAIT_MAX_S``: returns when the request is over or its status changes, else the status it has. ``first`` is the status the caller has
    already read to decide whether to wait at all (a finished request needs no waiting thread), so it is not read twice. ``gone`` says
    whether the caller has left: the wait then ends, and with it the slot."""
    end = clock() + WAIT_MAX_S
    first = first if first is not None else get_render(config, user, grant, rid)
    last = (first["status"], first["done"])
    while first["status"] not in renders.FINAL and clock() < end and not (gone and gone()):
        sleep(POLL_S)
        now = get_render(config, user, grant, rid)
        if (now["status"], now["done"]) != last:
            return now
        first = now
    return first


def cancel_render(config, user, grant, rid) -> dict:
    try:
        req = renders.cancel_by_agent(config, user, grant["id"], rid)
        req = renders.at_read(config, grant, req)
    except renders.RenderError as error:
        raise _refuse(error) from None
    return renders.shown(config, req, agent=True)


def _of_handle(req, panel):
    """The plot a URI names. A stored set drawn without Values is read by the opaque handle (``p0``, ``p1``..) and only by it: its raw ids are
    not told, so naming one finds nothing, whether it is right or wrong."""
    view = req.get("agent_view")
    if view is None or panel == "layout":
        return panel
    for told, held in zip(view["panels"], req["panels"]):
        if told["handle"] == panel:
            return held["id"]
    raise renders.RenderError("not_found", 404)


def read_resource(config, user, grant, uri):
    """``(mime, bytes)`` of ``annzarro-render://<id>/<panel>.<ext>`` when it is a drawing of this grant (for the stdio bridge's fetch)."""
    if not isinstance(uri, str) or not uri.startswith(URI_PREFIX) or len(uri) > 200:
        raise ToolRefusal("not_found", "No such drawing.", 404)
    rid, _, tail = uri[len(URI_PREFIX):].partition("/")
    panel, _, ext = tail.rpartition(".")
    fmt = next((f for f, e in render_images.EXT.items() if e == ext), None)
    try:
        req = renders.find(renders.read(config), user, rid, grant["id"])
        _need_may_draw(config, grant, req)
        if fmt is None:
            raise renders.RenderError("not_found", 404)
        req = renders.at_read(config, grant, req)
        if fmt == "svg" and renders.withheld(config, grant, req):      # an SVG keeps the page's own text (titles, labels): no Values, no SVG
            raise renders.RenderError("not_found", 404)
        panel = _of_handle(req, panel)
        path, mime = renders.image_path(config, req, panel, fmt)
        data = path.read_bytes()
        if renders.withheld(config, grant, req):      # a stored set without Values (then or now): the page's recipe holds the set's own ids and values
            data = render_images.without_recipe(fmt, data)
            if data is None:
                raise renders.RenderError("not_found", 404)
        renders.hand_out(config, grant["id"], len(data))
    except renders.RenderError as error:
        raise _refuse(error) from None
    except OSError:
        raise ToolRefusal("not_found", "No such drawing.", 404) from None
    return mime, data


def inline_image(config, user, grant, item):
    """The base64 of an ``_inline`` entry, for the transport."""
    mime, data = read_resource(config, user, grant, item["uri"])
    return {"mimeType": mime, "data": base64.b64encode(data).decode("ascii")}
