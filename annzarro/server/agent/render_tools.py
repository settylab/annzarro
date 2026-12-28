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

from . import activity, datasets, errors, every, grants, may_now, page_text, render_images, render_linkage, renders, told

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


def _no_values(config, grant, dataset) -> ToolRefusal:
    code, words = datasets.values_refused(config, grant, dataset, datasets.told_as(config, renders._name(grant["user"]), grant, dataset)) or ("not_found", sentence("not_found"))
    return ToolRefusal(code, words, 403)


def render(config, user, user_name, grant, args) -> dict:
    """Queue a drawing. ``user`` is the user key, ``user_name`` the signed-in name (None for the owner)."""
    from annzarro.agent.check import check_panel_set, refusing
    from annzarro.agent.plotspec.answer import site_lines
    from annzarro.agent.schema import drop_user_keys
    from annzarro.headless.sources import resolve_panel_set
    given = datasets.named_in_grant(config, user_name, grant, args.get("dataset"))
    real = given and datasets.file_of(config, user_name, given)
    if real is None:
        refused = datasets.refusal(config, user_name, grant, args.get("dataset"))
        if refused in (None, datasets.NOT_GIVEN):
            raise ToolRefusal("dataset_not_in_grant", sentence("dataset_not_in_grant"), 403)
        raise _dataset_refused(refused)
    every.was_read(config, user, grant, given, args["dataset"])
    if resolve_set is None:
        raise ToolRefusal("not_available", sentence("not_available"), 503)
    document = resolve_set(config, user_name, real, args.get("set"))
    missing = datasets.missing_set(real, document)
    if missing is not None:
        raise ToolRefusal("set_not_found", sentence("set_not_found"), 404, {"sets": missing})
    values = datasets.values_allowed(config, grant, given)
    reason, cut, stored = args.get("reason") or "", [], False
    try:
        if datasets.restricted(user_name):      # the document itself is cut, so that what is checked, stored and told of is what is drawn
            source = resolve_panel_set(document, real)
            stored = source.kind == "dataset"      # the check is given the document in hand, so it is told whose text it is
            document, texts, cut = page_text.as_shown(user_name, source.document, lambda wanted, _: drop_user_keys(wanted), reason=reason)
            reason = texts["reason"]
        checked = check_panel_set(real, document, values=values, site=site_lines(config), stored=stored)
    except page_text.PathLeft as error:
        return {"status": "invalid", "findings": [page_text.left_finding(error, named=values or not stored)]}
    except Exception:     # InputError: its message quotes names of the dataset's maker, so it is not passed on
        raise ToolRefusal("bad_set", sentence("bad_set")) from None
    answer = checked.as_dict()                                   # once: it is redacted each time it is made
    refused = refusing(answer["findings"]) + [{**f, "level": "error"} for f in answer["findings"] if f["code"] == "cell_withheld"]      # no user's view to take it from; no names in an image
    if refused or not answer["ok"]:
        return {"status": "invalid", "findings": refused[:25]}
    try:
        made = renders.create(config, user, grant, dataset=given, document=checked.document, purpose=args.get("purpose", "figure"),
                              panels=args.get("panels"), formats=args.get("formats"), width=args.get("width"), height=args.get("height"),
                              scale=args.get("scale"), reason=reason, shown=told.redaction(checked), stored=checked.stored, values=values)
    except renders.RenderError as error:
        if error.code in ("values_not_offered", "values_scope_needed"):
            raise _no_values(config, grant, given) from None
        raise _refuse(error) from None
    said = activity.about(config, user, '"{agent}" asked to draw {n} of {dataset}.', given, agent=grant["name"], n=activity.plots(len(made["panels"])))
    activity.record(config, user=user, dataset=said["dataset"], text=" ".join([said["text"], *made["conditions"]]),
                    action="agent.render_request", grant=grant["id"], agent=grant["name"], via="agent", address=None,
                    detail={"request": made["id"], "sha256": made["sha256"], "panels": [label(p["id"]) for p in made["panels"]]})
    choice, values = told.choose(config, made)
    findings = [f for f in answer["findings"] if f["code"] in SAID_OF_A_DRAWING] + (page_text.cut_findings(cut, named=choice == told.RAW) if cut else [])
    return {**_shown(config, grant, made, choice, values), **({"findings": findings} if findings else {}), "next": " ".join([*may_now.drawing(made), NEXT_AFTER_RENDER])}


subset_not_applied = told.subset_not_applied


def _not_applied(got) -> bool:
    """The verdict made when the page's facts arrived (on the whole body); a record without one is judged from what it holds."""
    flag = got.get("subset_applied")
    return (flag is False) if flag is not None else subset_not_applied(got.get("subset"))


NOT_APPLIED = {"level": "warning", "code": "subset_not_applied",
               "message": "The drawing shows other cells than the set asked for: the filter was not applied to this dataset.",
               "hint": "Do not describe the image as filtered."}


#: the warnings of the check that a queued drawing's answer repeats: the picture would be drawn, and read as something it is not
SAID_OF_A_DRAWING = ("few_values", "key_ignored")
NEXT_AFTER_RENDER = "Call wait_for_render or get_render with this id."
#: one sentence for the description of ``render`` (M2-CONTRACT 3e item 5)
CHECK_SIZE_NOTE = ("Check images are drawn at the size the layout gives each plot's tile in a 1440 by 900 window. A row with no saved height is as tall as the window "
                   "shows, so a set of several rows is taller than the window and scrolls, as it does for the user. In the browser a tile's header "
                   "and open controls take part of the tile, and a row too short for its open controls grows.")
NEXT_LAYOUT_FIRST = "Look at layout.png first: it shows the whole set in one picture. The other images are its plots, one by one."
NEXT_SCALED = "layout.png was taller than 8192 pixels and was scaled down as a whole; the plot images are at full size."
NEXT_NO_LAYOUT = ("This set has no layout the page could read, so each plot was drawn at 720 by 450 and layout.png sets them two to a row: "
                  "these are not the sizes of the user's window.")
NEXT_CUT = "A legend longer than its plot's tile is cut in layout.png, at the line that says so; the plot's own image has all of it."
NOT_DRAWN = "These open panels are in none of the images: only plots are drawn, and only those asked for."
NOT_DRAWN_LAYOUT = " layout.png has a frame with the panel's kind at the place of each."
NEXT_UNWAITED = "AnnZarro is busy, so this answer did not wait. Call get_render in 10 seconds."


def _shown(config, grant, req, choice, values) -> dict:
    """A drawing as its agent is told it: its dataset by the name the agent knows."""
    out = renders.shown(config, req, choice=choice)
    if not values and (told.filtered(req) or any(told.left_out(got) for ref, got in req["results"].items() if ref != "layout")):
        out["status_why"] = told.without_numbers(out["status_why"], "why")
    others = renders.told_not_drawn(req, choice)
    if others:
        out["not_drawn"] = {"panels": others, "why": NOT_DRAWN + (NOT_DRAWN_LAYOUT if req["purpose"] == "check" else "")}
    return {**out, "dataset": datasets.told_as(config, renders._name(req["user"]), grant, req["dataset"])}


def _need_may_draw(config, grant, req):
    """Nothing of a drawing is given to an agent that may not draw its dataset now (3h item 5), nor images that were drawn without the user's
    press once what let that be has ended."""
    verdict = renders.may_go_on(config, req)
    if verdict.answer == "ask" and not req.get("clicked") and any(got.get("images") for got in req["results"].values()):
        raise ToolRefusal("needs_consent", sentence("needs_consent"), 403)
    if verdict.answer == "no":
        if verdict.refused is not None:
            raise _dataset_refused(verdict.refused)
        raise ToolRefusal(verdict.code, verdict.why, 403)


def _uri(rid, ref, fmt):
    return f"{URI_PREFIX}{rid}/{ref}.{render_images.EXT[fmt]}"


def _handed(choice, fmt) -> bool:
    """Whether an image of ``fmt`` is given in an answer that chose ``choice``: an SVG keeps the page's own text (titles, labels), so it needs Values;
    of a record with no withheld form only a PNG is."""
    return choice == told.RAW or (fmt != "svg" if choice == told.WITHHELD else fmt == "png")


def _alone(config, req, panel, fmt, size=False) -> tuple:
    """``(mime, bytes)`` of the picture alone, or its size. Made at the first reading and kept beside the stored image, for a large SVG takes seconds."""
    stored, mime = renders.image_path(config, req, panel, fmt)
    kept = renders.alone_path(stored)
    try:
        return mime, kept.stat().st_size if size else kept.read_bytes()
    except FileNotFoundError:
        data = render_images.without_recipe(fmt, stored.read_bytes())
    if data is None:
        raise renders.RenderError("not_found", 404)
    renders.keep_alone(kept, data)
    return mime, len(data) if size else data


def _image(config, req, panel, fmt, choice, size=False) -> tuple:
    """``(mime, bytes)`` of a stored image as an agent gets it: the picture alone, whatever it may read. The recipe the page put in it tells of the page."""
    if not _handed(choice, fmt):
        raise renders.RenderError("not_found", 404)
    return _alone(config, req, panel, fmt, size)


def _read_size(config, req, panel, fmt, choice) -> int:
    """The size of the image an agent reads: the stored file is longer by what the page wrote beside the picture."""
    try:
        return _image(config, req, panel, fmt, choice, size=True)[1]
    except (renders.RenderError, OSError):
        return 0


def get_render(config, user, grant, rid) -> dict:
    try:
        renders.find(renders.read(config), user, rid, grant["id"])
        renders.stop_paused(config, user)
        req = renders.find(renders.read(config), user, rid, grant["id"])
    except renders.RenderError as error:
        raise _refuse(error) from None
    _need_may_draw(config, grant, req)
    choice, values = told.choose(config, req)          # once for the whole answer
    out, filtered = _shown(config, grant, req, choice, values), told.filtered(req)
    names = renders.told_panels(req, choice)
    if req["status"] in ("done", "partial", "cancelled", "failed") or req["results"]:
        document = renders.document_of(config, rid) if req["status"] in ("done", "partial") and choice == told.RAW else None
        figures, inline = [], []
        for i, p in enumerate(req["panels"]):
            stored = req["results"].get(p["id"])
            if not stored:
                continue
            got, name = renders.told_facts(stored, choice), names[i] if names else None
            if not values and (filtered or told.left_out(got)):
                facts = told.without_numbers({k: got.get(k) for k in ("message", "reason", "why", "coverage", "notices")})
                got = {**got, **facts, "subset_applied": not _not_applied(got),
                       "subset": got.get("subset") and ({"applied": not _not_applied(got)} if filtered else got["subset"])}
            ref = name["handle"] if name else p["id"]
            images = {f: image for f, image in (got.get("images") or {}).items() if _handed(choice, f) and (values or f != "svg")}
            item = {**render_linkage.of_panel(req, p["id"], got, document, name, agent=True), "title": (name or renders.titled(p))["title"], "ok": got["ok"],
                    "message": got["message"], "reason": got["reason"], "notices": got["notices"], "seconds": got["seconds"],
                    **({"subset": got.get("subset")} if choice == told.RAW else {}),
                    **({"findings": [dict(NOT_APPLIED)]} if _not_applied(got) else {}),
                    "images": [{"format": f, "bytes": _read_size(config, req, p["id"], f, choice), "uri": _uri(rid, ref, f)}
                               for f in images]}
            figures.append(item)
            if req["purpose"] == "check":      # attached by the handle: it is read again, and Values may be off by then
                inline += [{"panel": item["panel"], "format": f, "mime": render_images.MIME[f], "uri": _uri(rid, f"p{i}", f)} for f in images]
        layout, following = req["results"].get("layout") or {}, []
        if layout.get("images"):          # the whole set comes first: before the plots in the answer, and among the pictures
            out["layout"] = {"uri": f"{URI_PREFIX}{rid}/layout.png"}
            inline.insert(0, {"panel": "layout", "format": "png", "mime": "image/png", "uri": out["layout"]["uri"]})
            following.append(NEXT_LAYOUT_FIRST)
        out["results"] = figures
        if inline and req["purpose"] == "check":
            out["_inline"] = inline
        if layout.get("unplaced"):
            following.append(NEXT_NO_LAYOUT)
        elif layout.get("scaled"):
            following.append(NEXT_SCALED)
        if layout.get("cut"):
            following.append(NEXT_CUT)
        if following:
            out["next"] = " ".join(following)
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
    return _shown(config, grant, req, *told.choose(config, req))


def _named(req, panel, choice):
    """The plot a URI names: by its handle (``p0``, ``p1``..) always; by its id only where the set's own ids are told, else naming one finds
    nothing, whether it is right or wrong."""
    handles = {f"p{i}": p["id"] for i, p in enumerate(req["panels"])}
    if panel in handles:
        return handles[panel]
    if panel != "layout" and choice != told.RAW:
        raise renders.RenderError("not_found", 404)
    return panel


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
        choice, values = told.choose(config, req)
        if fmt == "svg" and choice == told.RAW and not values:
            raise _no_values(config, grant, req["dataset"])          # the agent's own set, drawn while it had Values
        mime, data = _image(config, req, _named(req, panel, choice), fmt, choice)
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
