"""The agent's side of a proposal (M3 contract sections 3 and 4): ``propose_view``, ``get_proposal``, ``wait_for_decision`` and
``withdraw_proposal``. No tool accepts, declines, previews or reads a decision that is not about the caller's own proposal.

Each call checks the grant and spends the tool limit before anything is resolved, and asks for the dataset again.
"""
from __future__ import annotations

import secrets
import time

from annzarro.agent.describe import label
from annzarro.agent.wait import WAIT_MAX_S
from annzarro.core.dataset_panel_sets import PanelSetError

from . import activity, datasets, limits, may_now, page_text, proposal_form as form, proposals, renders, store, told, tools

POLL_S = 0.5
MAX_FINDINGS = 25
NEXT_UNWAITED = "AnnZarro is busy, so this answer did not wait. Call get_proposal in 10 seconds."

NEXT_BESIDE = "{n} proposals of yours wait for the user now, this one included. wait_for_decision waits for one of them: pass its id."
NEXT_CANNOT_WAIT = ("If you cannot wait, tell the user that it is in AnnZarro under Agents at the top, For you, and ask them to write to you when "
                    "they have decided: get_proposal then says what they chose.")
FULL_NEXT = ("Nothing was replaced. Wait for the user's decision on one of `waiting` with wait_for_decision, or take one back with "
             "withdraw_proposal, then propose again.")
#: ``failed`` of ``render_mismatch``: which check did not hold
RENDER_REQUEST, RENDER_DATASET, RENDER_UNFINISHED, RENDER_DOCUMENT, RENDER_IMAGES = "request", "dataset", "unfinished", "document", "images_off"


def _record(ctx, text, action, *, outcome="ok", **detail):
    activity.record(ctx.config, user=ctx.user, **activity.about(ctx.config, ctx.user, text, ctx.dataset, agent=ctx.grant["name"]),
                    action=action, grant=ctx.grant["id"], agent=ctx.grant["name"], via="agent", address=ctx.address,
                    detail={"dataset": datasets.audited(ctx.dataset or ""), **detail}, outcome=outcome)


def _refused_by_check(ctx, findings):
    _record(ctx, '"{agent}" made a proposal for {dataset} that did not pass the check.', "agent.proposal", outcome="refused")
    raise tools.ToolError("check_failed", data={"findings": findings[:MAX_FINDINGS]})


def _as_shown(ctx, document, **texts):
    """The proposal's document and texts as the user's page receives them (``page_text.as_shown``)."""
    return page_text.as_shown(ctx.user_name, document, lambda given, words: form.prepare(given, words["description"]), **texts)


def _render_failed(ctx, rid, sha256, description):
    """The word for the check of ``render`` that does not hold, or None (contract 4.1 step 6). The drawing's document is prepared as
    this proposal's was before the two hashes are compared, so they differ only if what was drawn differs."""
    try:
        drawing = renders.find(renders.read(ctx.config), ctx.user, rid, ctx.grant["id"])
    except renders.RenderError:
        return RENDER_REQUEST
    if drawing["dataset"] != ctx.dataset:
        return RENDER_DATASET
    if drawing["status"] not in ("done", "partial"):
        return RENDER_UNFINISHED
    try:
        drawn = form.digest(form.canonical(_as_shown(ctx, renders.document_of(ctx.config, rid), description=description).document))
    except (OSError, ValueError, PanelSetError, page_text.PathLeft):
        return RENDER_DOCUMENT
    if drawn != sha256:
        return RENDER_DOCUMENT
    if renders.may_draw(ctx.config, ctx.grant, ctx.dataset).answer == "no":
        return RENDER_IMAGES
    return None


def _set_document(ctx, real, wanted):
    """The document the agent's ``set`` names (the object itself, or the set the dataset stores under that name) and whether the dataset
    stored it (the caller did not write it: without Values its cell names are redacted by the check)."""
    source = tools.resolve_set(ctx.config, ctx.user_name, real, wanted)
    missing = datasets.missing_set(real, source)
    if missing is not None:
        raise tools.ToolError("set_not_found", data={"sets": missing})
    if isinstance(source, dict):
        return source, False
    from annzarro.headless.errors import InputError
    from annzarro.headless.sources import resolve_panel_set
    try:
        return resolve_panel_set(source, real).document, True
    except InputError:
        raise tools.ToolError("cannot_check") from None


def propose_view(ctx, args):
    tools.need_page(ctx)
    real = tools._in_scope(ctx, args)
    try:
        wanted = form.propose_args(args)
    except form.FormError as error:
        raise tools.ToolError(error.code, error.message) from None
    document, stored = _set_document(ctx, real, wanted["set"])
    from annzarro.agent.check import check_panel_set, finding, refusing
    from annzarro.agent.plotspec.answer import site_lines
    from annzarro.headless.errors import InputError
    if form.names_panels_outside(document):
        raise tools.ToolError("legacy_panels_refused")
    values = datasets.values_allowed(ctx.config, ctx.grant, ctx.dataset)
    try:
        prepared, texts, cut = _as_shown(ctx, document, description=wanted["description"], reason=wanted["reason"])
        text = form.canonical(prepared)
    except PanelSetError:
        _refused_by_check(ctx, [finding("error", "not_a_set", "This is not a panel set: it needs a `view`.")])
    except page_text.PathLeft as error:
        _refused_by_check(ctx, [page_text.left_finding(error, named=values or not stored)])
    except ValueError:
        raise tools.ToolError("bad_arguments", "set holds a number that is not JSON.") from None
    for name, said in texts.items():
        if not said.strip():
            raise tools.ToolError("text_required", f"{name} holds nothing but a path, which this user is not shown. Say what you propose and why.")
    try:
        result = check_panel_set(real, prepared, values=values, site=site_lines(ctx.config), stored=stored)
        checked = result.as_dict()
    except InputError:
        raise tools.ToolError("cannot_check") from None
    errors = refusing(checked["findings"])
    if errors:
        _refused_by_check(ctx, errors)
    findings = checked["findings"] + page_text.cut_findings(cut, named=values or not stored)
    if wanted["mode"] == "add" and form.has_subset(prepared):
        findings = findings + [finding("note", "subset_ignored_in_add", "`add` does not change which cells are shown: `subset` is ignored.")]
    sha256 = form.digest(text)
    if wanted["render"] is not None:
        failed = _render_failed(ctx, wanted["render"], sha256, texts["description"])
        if failed:
            raise tools.ToolError("render_mismatch", data={"failed": failed})
    row, text = form.row(pid=secrets.token_hex(16), user=ctx.user, grant=ctx.grant["id"], agent=ctx.grant["name"], dataset=ctx.dataset,
                         mode=wanted["mode"], description=texts["description"], reason=texts["reason"], document=prepared,
                         findings=findings, now=proposals.clock(), render=wanted["render"], shown=told.redaction(result), stored=stored)
    row["account"], row["real"] = ctx.grant.get("account"), real
    proposals.stop_ended(ctx.config, ctx.user)          # what has lost its dataset takes no place
    try:
        waiting = proposals.create(ctx.config, row, text, findings)
    except proposals.ProposalError as error:
        more = {**error.data, "next": FULL_NEXT} if error.code == "proposals_waiting" else {}
        raise tools.ToolError(error.code, data=more) from None
    ctx.take_back = lambda: proposals.withdraw(ctx.config, ctx.user, ctx.grant["id"], row["id"])
    _record(ctx, '"{agent}" proposed a change to {dataset}.', "agent.proposal", proposal=row["id"], sha256=row["sha256"],
            mode=row["mode"], description=label(row["description"], 100), panels=len(row["panels"]))
    said, waits = may_now.proposing(ctx.config, ctx.grant, row)
    return {"proposal": row["id"], "status": row["status"], "sha256": row["sha256"], "expires": form.iso(row["expires_ts"]),
            "findings": findings, "waiting": waiting,
            "next": " ".join([said, *([NEXT_BESIDE.format(n=len(waiting) + 1)] if waiting else []), NEXT_CANNOT_WAIT if waits else may_now.LATER])}


# ---- reading, waiting, withdrawing ----------------------------------------------------------------------------------------------

def _pid(args):
    return args["proposal"]          # a string of 1 to ``tools.MAX_ID`` characters: ``_shape`` refused anything else


def _own(ctx, pid):
    try:
        return proposals.find(proposals.read(ctx.config), ctx.user, pid, ctx.grant["id"])
    except proposals.ProposalError as error:
        raise tools.ToolError(error.code, "No such proposal.") from None


def _need_dataset(ctx, row) -> None:
    refused = datasets.refusal(ctx.config, ctx.user_name, ctx.grant, row["dataset"], kept=True)
    if refused is not None:
        raise tools.dataset_refused(refused)
    ctx.about.add(row["dataset"])


def _told(ctx, pid) -> dict:
    """The agent form, with the grant, the pause and the dataset read again now (the wait asks this at every look)."""
    data = store.read(ctx.config)
    grant = data["grants"].get(ctx.grant["id"])
    ctx.grant = dict(grant) if grant is not None else dict(ctx.grant, status="revoked")
    ctx.user_paused = bool(data["paused"].get(ctx.user, False))
    tools._need_allowed(ctx)
    proposals.stop_ended(ctx.config, ctx.user)
    row = _own(ctx, pid)
    _need_dataset(ctx, row)
    # decided at the hand-out (contract 4.3): a panel's state is always told, the rest only where its images or its view would be
    may = renders.may_draw(ctx.config, ctx.grant, row["dataset"])
    detail = bool(ctx.grant["see_view"]) or may.answer == "on" and not may.mark          # for a level the user was asked of images alone
    choice, values = told.choose(ctx.config, row)
    return {**form.public(row, "agent", now=proposals.clock(), detail=detail, choice=choice, values=values),
            "dataset": datasets.told_as(ctx.config, ctx.user_name, ctx.grant, row["dataset"])}


def get_proposal(ctx, args):
    tools._need_allowed(ctx)
    return _told(ctx, _pid(args))


def _moved(answer):
    return answer["status"], answer["reviewing"], answer["result"], answer["why"]


def wait_for_decision(ctx, args, clock=time.monotonic, sleep=time.sleep):
    """Up to ``WAIT_MAX_S``, until the status, the review mark or the result changes. A proposal that has ended is answered at once; a
    wait with no room answers at once with what ``get_proposal`` says (M2-CONTRACT 3d)."""
    tools._need_allowed(ctx)
    pid = _pid(args)
    first = _told(ctx, pid)
    if first["status"] != form.PENDING:
        return first
    try:
        taken = limits.begin_wait(ctx.config, ctx.grant["id"], ctx.user)
    except limits.Unavailable:
        taken = "busy"
    if taken == "own":
        raise tools.already_waiting(taken)
    if taken == "busy":
        return {**first, "next": NEXT_UNWAITED}
    try:
        end = clock() + WAIT_MAX_S
        now = first
        while clock() < end and not (ctx.gone and ctx.gone()):
            sleep(POLL_S)
            now = _told(ctx, pid)
            if _moved(now) != _moved(first):
                break
        return now
    finally:
        limits.end_wait(ctx.config, ctx.grant["id"], taken)


def withdraw_proposal(ctx, args):
    if ctx.grant is None or ctx.grant["status"] != "allowed":      # a paused agent may take back what it proposed
        raise tools.ToolError("not_allowed", "The user has not allowed this agent.")
    pid = _pid(args)
    proposals.stop_ended(ctx.config, ctx.user)
    found = _own(ctx, pid)
    ctx.dataset, before = found["dataset"], found["status"]
    _need_dataset(ctx, found)
    row = proposals.withdraw(ctx.config, ctx.user, ctx.grant["id"], pid)
    if before == form.PENDING and row["status"] == "withdrawn":
        _record(ctx, '"{agent}" withdrew a proposal for {dataset}.', "agent.proposal_withdraw", proposal=pid)
    return {"proposal": pid, "status": row["status"]}


PROPOSAL = {"type": "string", "description": "The id propose_view returned.", "minLength": 1, "maxLength": tools.MAX_ID,
            "on": {k: ("bad_arguments", "proposal must be the id propose_view returned.") for k in ("minLength", "maxLength")}}
_PROPOSAL_ERRORS = ("not_found", "not_in_scope")
_PROPOSED = {
    "proposal": "The proposal's id.", "dataset": "The dataset it is for.", "mode": "`replace` or `add`.",
    "status": "`pending`, `accepted`, `declined`, `closed`, `expired`, `superseded` or `withdrawn`.", "created": "When it was made.",
    "expires": "When it lapses if nobody decides.", "sha256": "The hash of the document the user sees.",
    "reviewing": "Whether the user is looking at it now.", "decided": "When the user decided, if they did.",
    "applied": "What the page applied, once it did.", "why": "AnnZarro's words for how it ended, or why it waits for the user.",
    "result": "What the page reported of the panels and the filter, as far as this agent may be told.",
    "next": "What to call next."}
TEXT = {"type": "string", "minLength": 1, "on": {"minLength": ("text_required", "{key} is required: say what you propose and why.")}}

tools.register("propose_view", propose_view,
               "Propose a panel set to the user, who decides, unless they let you act without asking: whoami and the answer say what holds now. `replace` opens it in "
               "place of the view; `add` puts its panels, closed, into Current panels. Leave `subset` out of the set unless changing "
               "the cells shown is the point. To show a picture with it, draw the same set with render (purpose check) first and pass its id.",
               {"dataset": tools.DATASET, "set": tools.SET,
                "mode": {"type": "string", "enum": list(form.MODES), "on": {"enum": ("bad_arguments", 'mode must be "replace" or "add".')}},
                "description": {**TEXT, "description": "What it shows, for the user to read. At most {maxLength} characters, {maxLines} lines.",
                                "maxLength": form.DESCRIPTION_CHARS, "maxLines": form.DESCRIPTION_LINES,
                                "on": {**TEXT["on"], "maxLength": ("text_too_long", "{key} is too long: at most {maxLength} characters and {maxLines} lines."),
                                       "maxLines": ("text_too_long", "{key} is too long: at most {maxLength} characters and {maxLines} lines.")}},
                "reason": {**TEXT, "description": "Why you propose it. At most {maxLength} characters.", "maxLength": form.REASON_CHARS,
                           "on": {**TEXT["on"], "maxLength": ("text_too_long", "{key} is too long: at most {maxLength} characters.")}},
                "render": {"type": "string", "description": "The id of your own finished drawing of this same set.", "pattern": form.RENDER_ID,
                           "on": {"pattern": ("bad_arguments", "render must be the id the render tool returned.")}}},
               ("dataset", "set", "mode", "description", "reason"), budget="propose",
               returns={"proposal": "The new proposal's id: pass it to `wait_for_decision`.", "status": "`pending`.",
                        "sha256": "The hash of the document the user will see.", "expires": "When it lapses if nobody decides.",
                        "findings": "The check's warnings and notes (errors refuse the proposal).",
                        "waiting": "The ids of your other proposals that wait for the user, oldest first.", "next": "What to call next."},
               errors=("no_page", "not_in_scope", "set_not_found", "source_refused", "cannot_check", "text_required", "text_too_long", "check_failed",
                       "legacy_panels_refused", "render_mismatch", "proposals_waiting", "too_many_pending", "store_full"),
               answers="The new proposal, pending. `findings` holds warnings and notes; `waiting` names the others that wait. It replaces none.")
tools.register("get_proposal", get_proposal, "What became of a proposal of this agent: pending, accepted, declined or ended, and what "
               "the user's page reported of it.", {"proposal": PROPOSAL}, ("proposal",), budget="read", returns=_PROPOSED, errors=_PROPOSAL_ERRORS,
               answers="`status` (pending, accepted, declined, closed, expired, superseded or withdrawn), whether the user is looking, and what the page reported.")
tools.register("wait_for_decision", wait_for_decision, f"Wait up to {WAIT_MAX_S} seconds for the user to look at or decide a proposal. Answers at "
               "once when AnnZarro is busy; then call get_proposal after the pause it names.", {"proposal": PROPOSAL}, ("proposal",),
               budget="wait", returns=_PROPOSED, errors=_PROPOSAL_ERRORS,
               answers=f"What `get_proposal` answers, after waiting up to {WAIT_MAX_S} seconds for a change.")
tools.register("withdraw_proposal", withdraw_proposal, "Take back a pending proposal of this agent.", {"proposal": PROPOSAL}, ("proposal",),
               budget="read", returns={"proposal": "The proposal's id.", "status": "Its state now."}, errors=_PROPOSAL_ERRORS,
               answers="The proposal and its state now.")
