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

from . import activity, datasets, errors, grants, page_text, render_images, render_linkage, renders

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
DRAWINGS_USED = "This agent has used its drawings for this hour."


def sentence(code) -> str:
    """The sentence for a refusal's code, in the words of this host (the app never says "server")."""
    if code == "rate_limited":
        return DRAWINGS_USED
    return errors.sentence(code)


def _dataset_refused(refused) -> ToolRefusal:
    """The refusal of a dataset, in the words of ``datasets.refusal``."""
    return ToolRefusal("not_in_scope", refused.sentence, 403, refused.for_agent)


def _refuse(error):
    if error.refused is not None:
        return _dataset_refused(error.refused)
    extra = {"retry_after": error.retry_after} if error.retry_after is not None else {}
    if error.detail:
        extra.update(error.detail)
    return ToolRefusal(error.code, sentence(error.code), error.status, extra)


def render(config, user, user_name, grant, args) -> dict:
    """Queue a drawing. ``user`` is the user key, ``user_name`` the signed-in name (None for the owner)."""
    from annzarro.agent.check import check_panel_set
    from annzarro.agent.schema import drop_user_keys
    from annzarro.headless.sources import resolve_panel_set
    real = datasets.in_grant(config, user_name, grant, args.get("dataset"))
    if real is None:
        refused = datasets.refusal(config, user_name, grant, args.get("dataset"))
        if refused in (None, datasets.NOT_GIVEN):
            raise ToolRefusal("dataset_not_in_grant", sentence("dataset_not_in_grant"), 403)
        raise _dataset_refused(refused)
    if resolve_set is None:
        raise ToolRefusal("not_available", sentence("not_available"), 503)
    document = resolve_set(config, user_name, real, args.get("set"))
    missing = datasets.missing_set(real, document)
    if missing is not None:
        raise ToolRefusal("set_not_found", sentence("set_not_found"), 404, {"sets": missing})
    given = next(d for d in grant["datasets"] if datasets.resolve(config, user_name, d) == real)
    reason, cut = args.get("reason") or "", []
    try:
        if datasets.restricted(user_name):      # cut before the check, so that what is checked is what is drawn
            source = resolve_panel_set(document, real).document
            document, texts, cut = page_text.as_shown(user_name, source, lambda wanted, _: drop_user_keys(wanted), reason=reason)
            reason = texts["reason"]
        checked = check_panel_set(real, document, values=datasets.values_allowed(config, grant, given))
    except page_text.PathLeft as error:
        return {"status": "invalid", "findings": [page_text.left_finding(error)]}
    except Exception:     # InputError: its message quotes names of the dataset's maker, so it is not passed on
        raise ToolRefusal("bad_set", sentence("bad_set")) from None
    if not checked.as_dict()["ok"]:
        return {"status": "invalid", "findings": [f for f in checked.as_dict()["findings"] if f["level"] == "error"][:25]}
    try:
        made = renders.create(config, user, grant, dataset=given, document=checked.document, purpose=args.get("purpose", "figure"),
                              panels=args.get("panels"), formats=args.get("formats"), width=args.get("width"), height=args.get("height"),
                              scale=args.get("scale"), reason=reason)
    except renders.RenderError as error:
        raise _refuse(error) from None
    activity.record(config, user=user, **activity.about(config, user, '"{agent}" asked to draw {n} plots of {dataset}.', given, agent=grant["name"],
                                                        n=str(len(made["panels"]))),
                    action="agent.render_request", grant=grant["id"], agent=grant["name"], via="agent", address=None,
                    detail={"request": made["id"], "sha256": made["sha256"], "panels": [label(p["id"]) for p in made["panels"]]})
    return {**renders.shown(config, made), **({"findings": page_text.cut_findings(cut)} if cut else {}), "next": NEXT_AFTER_RENDER}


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
        if verdict.refused is not None:
            raise _dataset_refused(verdict.refused)
        raise ToolRefusal(verdict.code, verdict.why, 403)


def get_render(config, user, grant, rid) -> dict:
    try:
        renders.find(renders.read(config), user, rid, grant["id"])
        renders.stop_paused(config, user)
        req = renders.find(renders.read(config), user, rid, grant["id"])
    except renders.RenderError as error:
        raise _refuse(error) from None
    _need_may_draw(config, grant, req)
    out = renders.shown(config, req)
    if req["status"] in ("done", "partial", "cancelled", "failed") or req["results"]:
        document = renders.document_of(config, rid) if req["status"] in ("done", "partial") else None
        figures, inline = [], []
        for p in req["panels"]:
            got = req["results"].get(p["id"])
            if not got:
                continue
            item = {**render_linkage.of_panel(req, p["id"], document), "title": p["title"], "ok": got["ok"], "message": got["message"],
                    "reason": got["reason"], "notices": got["notices"], "seconds": got["seconds"], "subset": got.get("subset"),
                    **({"findings": [dict(NOT_APPLIED)]} if _not_applied(got) else {}),
                    "images": [{"format": f, "bytes": i["bytes"], "uri": f"{URI_PREFIX}{rid}/{p['id']}.{render_images.EXT[f]}"}
                               for f, i in (got.get("images") or {}).items()]}
            figures.append(item)
            if req["purpose"] == "check":
                for f in (got.get("images") or {}):
                    inline.append({"panel": p["id"], "format": f, "mime": render_images.MIME[f], "uri": f"{URI_PREFIX}{rid}/{p['id']}.{render_images.EXT[f]}"})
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
        req = renders.find(renders.read(config), user, rid, grant["id"])
        refused = renders.may_draw(config, grant, req["dataset"]).refused
        if refused is not None:
            renders.stop_paused(config, user)          # it ends with its dataset, and the agent is told why
            raise _dataset_refused(refused)
        req = renders.cancel_by_agent(config, user, grant["id"], rid)
    except renders.RenderError as error:
        raise _refuse(error) from None
    return renders.shown(config, req)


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
        path, mime = renders.image_path(config, req, panel, fmt)
        data = path.read_bytes()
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
