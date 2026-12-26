"""The agent's side of a guide (design 0.10.0, F5): ``propose_guide`` and ``get_guide``. No tool starts, steps or ends one."""
from __future__ import annotations

import secrets

from annzarro.agent.describe import plain_label

from . import activity, datasets, guides, tools
from . import proposal_tools  # its tools are listed before these, whichever module is imported first
from .guide_controls import CONTROLS, PANEL

PANEL_ID = r"^[A-Za-z0-9_.:-]{0,100}$"


def _need_offered(ctx):
    if not guides.offered(ctx.config):
        raise tools.ToolError("guides_off")


def _clean(name, text, lines=1):
    """A text as the user reads it: no control character and no invisible one, line breaks kept up to ``lines``."""
    said = "\n".join(plain_label(line, len(line) + 1) for line in (text.split("\n") if lines > 1 else [text])).strip("\n")
    if not said.strip():
        raise tools.ToolError("bad_arguments", f"{name} holds an empty text.")
    return said


def steps_of(args) -> list:
    controls, texts, panels = args["controls"], args["texts"], args.get("panels") or [""] * len(args["controls"])
    if not len(controls) == len(texts) == len(panels):
        raise tools.ToolError("bad_arguments", "controls and texts (and panels, if given) must have one entry for each step.")
    steps = []
    for control, text, panel in zip(controls, texts, panels):
        if panel and CONTROLS[control].place != PANEL:
            raise tools.ToolError("bad_arguments", f"{control} is in no panel: leave its entry in panels empty.")
        steps.append({"control": control, "panel": panel or None, "text": _clean("texts", text, guides.TEXT_LINES)})
    return steps


def _told(ctx, row) -> dict:
    """A guide as its agent is told it: its dataset by the name the agent knows."""
    return {**guides.told(row), "dataset": tools._told(ctx, row["dataset"])}


def propose_guide(ctx, args):
    tools.need_page(ctx)
    _need_offered(ctx)
    real = tools._in_scope(ctx, args)
    title, steps = _clean("title", args["title"]), steps_of(args)
    now = guides.clock()
    row = {"id": secrets.token_hex(16), "user": ctx.user, "grant": ctx.grant["id"], "account": ctx.grant.get("account"), "agent": ctx.grant["name"],
           "dataset": ctx.dataset, "real": real, "title": title, "steps": steps, "status": guides.WAITING, "page": None, "why": None,
           "created_ts": now, "expires_ts": now + guides.EXPIRES_S, "decided_ts": None}
    try:
        replaces = guides.create(ctx.config, row)
    except guides.GuideError as error:
        raise tools.ToolError(error.code) from None
    ctx.take_back = lambda: guides.withdraw(ctx.config, ctx.user, ctx.grant["id"], row["id"])
    activity.record(ctx.config, user=ctx.user, **activity.about(ctx.config, ctx.user, '"{agent}" made a guide for {dataset}.', ctx.dataset, agent=ctx.grant["name"]),
                    action="agent.guide", grant=ctx.grant["id"], agent=ctx.grant["name"], via="agent", address=ctx.address,
                    detail={"dataset": datasets.audited(ctx.dataset), "guide": row["id"], "controls": args["controls"]})
    return {**_told(ctx, row), "replaces": replaces}


def get_guide(ctx, args):
    tools._need_allowed(ctx)
    try:
        row = guides.find(guides.current(ctx.config, ctx.user), ctx.user, args["guide"], ctx.grant["id"])
    except guides.GuideError as error:
        raise tools.ToolError(error.code, "No such guide.") from None
    proposal_tools._need_dataset(ctx, row)
    return _told(ctx, row)


_TOLD = {"guide": "The guide's id: pass it to `get_guide`.", "dataset": "The dataset it is for.",
         "status": "`waiting`, `running`, `done`, `ended`, `declined`, `expired`, `superseded` or `withdrawn`.", "created": "When it was made.",
         "expires": "When it lapses.", "why": "AnnZarro's words for how it ended, where the user did not end it.", "next": "What to call next."}
_STEPS = {"minItems": 1, "maxItems": guides.STEPS_MAX}

tools.register("propose_guide", propose_guide,
               f"Offer to show the user where to press: one to {guides.STEPS_MAX} steps, each a control from a fixed list and a text of yours. "
               "The user starts or declines it. AnnZarro then points at each control and names it itself; your text stands below as yours. "
               "AnnZarro and you press nothing: the user does.",
               {"dataset": tools.DATASET,
                "title": {"type": "string", "description": "What the guide is for. At most {maxLength} characters.", "minLength": 1, "maxLength": guides.TITLE_CHARS},
                "controls": {"type": "array", **_STEPS, "description": "The control of each step, in order: "
                             + "; ".join(f"{name} ({c.words})" for name, c in CONTROLS.items()) + ".",
                             "items": {"type": "string", "enum": list(CONTROLS)}},
                "texts": {"type": "array", **_STEPS, "description": "Your text for each step, for the user to read: at most "
                          f"{guides.TEXT_CHARS} characters in {guides.TEXT_LINES} lines. It is shown as plain text.",
                          "items": {"type": "string", "minLength": 1, "maxLength": guides.TEXT_CHARS, "maxLines": guides.TEXT_LINES}},
                "panels": {"type": "array", "maxItems": guides.STEPS_MAX, "description": "The id of each step's panel, or an empty text. Needed only where "
                           "more than one open panel has the control.", "items": {"type": "string", "pattern": PANEL_ID}}},
               ("dataset", "title", "controls", "texts"), budget="propose",
               returns={**_TOLD, "replaces": "The id of the waiting guide this one superseded, or null."},
               errors=("no_page", "not_in_scope", "guides_off", "guide_running"),
               answers="The new guide, waiting for the user.")
tools.register("get_guide", get_guide, "What became of a guide of this agent.",
               {"guide": {"type": "string", "description": "The id propose_guide returned.", "minLength": 1, "maxLength": tools.MAX_ID}}, ("guide",),
               budget="read", returns=_TOLD, errors=("not_in_scope", "not_found"),
               answers="Its `status`. It does not say which step the user is at, or whether they pressed anything.")
