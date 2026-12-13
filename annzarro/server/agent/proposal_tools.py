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

from . import activity, datasets, limits, proposal_form as form, proposals, renders, store, tools

POLL_S = 0.5
MAX_FINDINGS = 25
NEXT_AFTER_PROPOSE = "The user has been told. Call wait_for_decision. Nothing changes on the user's screen until they accept."
NEXT_UNWAITED = "AnnZarro is busy, so this answer did not wait. Call get_proposal in 10 seconds."

SENTENCES = {
    "being_reviewed": "The user is looking at your pending proposal.",
    "too_many_pending": "Too many proposals are waiting for the user. Wait until some are decided.",
    "store_full": "The store of proposals is full. Wait until some are decided.",
    "render_mismatch": "That drawing does not show this proposal. Draw the same set with render, then propose it.",
    "legacy_panels_refused": ("Use view.layout.panelConfigs; a flat view.panels list, or panelConfigs or panels without a view, is not "
                              "accepted in a proposal."),
}
BEING_REVIEWED_NEXT = ("The user is looking at your pending proposal. Wait for the decision with wait_for_decision, or withdraw it "
                       "first.")
#: ``failed`` of ``render_mismatch``: which check did not hold
RENDER_REQUEST, RENDER_DATASET, RENDER_UNFINISHED, RENDER_DOCUMENT, RENDER_IMAGES = "request", "dataset", "unfinished", "document", "images_off"


def _record(ctx, text, action, *, outcome="ok", **detail):
    activity.record(ctx.config, user=ctx.user, text=activity.phrase(text, agent=ctx.grant["name"], dataset=ctx.dataset or ""),
                    action=action, grant=ctx.grant["id"], agent=ctx.grant["name"], via="agent", address=ctx.address,
                    detail={"dataset": (ctx.dataset or "")[:100], **detail}, outcome=outcome, dataset=ctx.dataset)


def _refused_by_check(ctx, findings):
    _record(ctx, '"{agent}" made a proposal for {dataset} that did not pass the check.', "agent.proposal", outcome="refused")
    raise tools.ToolError("check_failed", "The panel set does not pass the check; `findings` says why.", data={"findings": findings[:MAX_FINDINGS]})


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
        drawn = form.digest(form.canonical(form.prepare(renders.document_of(ctx.config, rid), description)))
    except (OSError, ValueError, PanelSetError):
        return RENDER_DOCUMENT
    if drawn != sha256:
        return RENDER_DOCUMENT
    if renders.may_draw(ctx.config, ctx.grant, ctx.dataset).answer == "no":
        return RENDER_IMAGES
    return None


def _set_document(ctx, real, wanted):
    """The document the agent's ``set`` names: the object itself, or the set the dataset stores under that name."""
    source = tools.resolve_set(ctx.config, ctx.user_name, real, wanted)
    missing = datasets.missing_set(real, source)
    if missing is not None:
        raise tools.ToolError("set_not_found", tools.NO_SUCH_SET, data={"sets": missing})
    if isinstance(source, dict):
        return source
    from annzarro.headless.errors import InputError
    from annzarro.headless.sources import resolve_panel_set
    try:
        return resolve_panel_set(source, real).document
    except InputError:
        raise tools.ToolError("cannot_check", tools.CANNOT_CHECK) from None


def propose_view(ctx, args):
    tools._begin(ctx)
    real = tools._in_scope(ctx, args)
    try:
        wanted = form.propose_args(args)
    except form.FormError as error:
        raise tools.ToolError(error.code, error.message) from None
    document = _set_document(ctx, real, wanted["set"])
    from annzarro.agent.check import check_panel_set, finding
    from annzarro.headless.errors import InputError
    if form.names_panels_outside(document):
        raise tools.ToolError("legacy_panels_refused", SENTENCES["legacy_panels_refused"])
    try:
        prepared = form.prepare(document, wanted["description"])
    except PanelSetError:
        _refused_by_check(ctx, [finding("error", "not_a_set", "This is not a panel set: it needs a `view`.")])
    try:
        text = form.canonical(prepared)
    except ValueError:
        raise tools.ToolError("bad_arguments", "set holds a number that is not JSON.") from None
    try:
        checked = check_panel_set(real, prepared, values=datasets.values_allowed(ctx.config, ctx.grant, ctx.dataset)).as_dict()
    except InputError:
        raise tools.ToolError("cannot_check", tools.CANNOT_CHECK) from None
    errors = [f for f in checked["findings"] if f["level"] == "error"]
    if errors:
        _refused_by_check(ctx, errors)
    findings = checked["findings"]
    if wanted["mode"] == "add" and form.has_subset(prepared):
        findings = findings + [finding("note", "subset_ignored_in_add", "`add` does not change which cells are shown: `subset` is ignored.")]
    sha256 = form.digest(text)
    if wanted["render"] is not None:
        failed = _render_failed(ctx, wanted["render"], sha256, wanted["description"])
        if failed:
            raise tools.ToolError("render_mismatch", SENTENCES["render_mismatch"], data={"failed": failed})
    row, text = form.row(pid=secrets.token_hex(16), user=ctx.user, grant=ctx.grant["id"], agent=ctx.grant["name"], dataset=ctx.dataset,
                         mode=wanted["mode"], description=wanted["description"], reason=wanted["reason"], document=prepared,
                         findings=findings, now=proposals.clock(), render=wanted["render"])
    try:
        replaces = proposals.create(ctx.config, row, text, findings)
    except proposals.ProposalError as error:
        more = {"next": BEING_REVIEWED_NEXT} if error.code == "being_reviewed" else {}
        raise tools.ToolError(error.code, SENTENCES[error.code], data=more) from None
    _record(ctx, '"{agent}" proposed a change to {dataset}.', "agent.proposal", proposal=row["id"], sha256=row["sha256"],
            mode=row["mode"], description=label(row["description"], 100), panels=len(row["panels"]))
    return {"proposal": row["id"], "status": row["status"], "sha256": row["sha256"], "expires": form.iso(row["expires_ts"]),
            "findings": findings, "replaces": replaces, "next": NEXT_AFTER_PROPOSE}


# ---- reading, waiting, withdrawing ----------------------------------------------------------------------------------------------

def _pid(args):
    tools._only(args, ("proposal",))
    pid = args.get("proposal")
    if not isinstance(pid, str) or not pid or len(pid) > 64:
        raise tools.ToolError("bad_arguments", "proposal must be the id propose_view returned.")
    return pid


def _own(ctx, pid):
    try:
        return proposals.find(proposals.read(ctx.config), ctx.user, pid, ctx.grant["id"])
    except proposals.ProposalError as error:
        raise tools.ToolError(error.code, "No such proposal.") from None


def _need_dataset(ctx, row) -> None:
    if datasets.named_in_grant(ctx.config, ctx.user_name, ctx.grant, row["dataset"]) is None:
        raise tools.ToolError("not_in_scope", "That dataset is no longer one this agent may use.")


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
    detail = bool(ctx.grant["see_view"]) or renders.may_draw(ctx.config, ctx.grant, row["dataset"]).answer == "on"
    return form.public(row, "agent", now=proposals.clock(), detail=detail)


def get_proposal(ctx, args):
    tools._begin(ctx)
    return _told(ctx, _pid(args))


def _moved(answer):
    return answer["status"], answer["reviewing"], answer["result"]


def wait_for_decision(ctx, args, clock=time.monotonic, sleep=time.sleep):
    """Up to 25 seconds, until the status, the review mark or the result changes. A proposal that has ended is answered at once; a
    wait with no room answers at once with what ``get_proposal`` says (M2-CONTRACT 3d)."""
    tools._begin(ctx)
    pid = _pid(args)
    first = _told(ctx, pid)
    if first["status"] != form.PENDING:
        return first
    try:
        taken = limits.begin_wait(ctx.config, ctx.grant["id"], ctx.user)
    except limits.Unavailable:
        taken = "busy"
    if taken == "own":
        raise tools.ToolError("rate_limited", "This agent is already waiting. One wait at a time.", 429)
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
    tools._spend(ctx)
    pid = _pid(args)
    found = _own(ctx, pid)
    ctx.dataset, before = found["dataset"], found["status"]
    _need_dataset(ctx, found)
    row = proposals.withdraw(ctx.config, ctx.user, ctx.grant["id"], pid)
    if before == form.PENDING and row["status"] == "withdrawn":
        _record(ctx, '"{agent}" withdrew a proposal for {dataset}.', "agent.proposal_withdraw", proposal=pid)
    return {"proposal": pid, "status": row["status"]}


PROPOSAL = {"type": "string", "description": "The id propose_view returned."}

tools.register("propose_view", propose_view,
               "Propose a panel set to the user, who decides. Nothing changes on their screen until they accept. `replace` opens it in "
               "place of the view; `add` puts its panels, closed, into Current panels. Leave `subset` out of the set unless changing "
               "the cells shown is the point. To show a picture with it, draw the same set with render (purpose check) first and pass its id.",
               {"dataset": tools.DATASET, "set": {"description": "A panel set document (object) or the name of a stored set."},
                "mode": {"type": "string", "enum": list(form.MODES)},
                "description": {"type": "string", "description": "What it shows, for the user to read. At most 2000 characters, 20 lines."},
                "reason": {"type": "string", "description": "Why you propose it. At most 500 characters."},
                "render": {"type": "string", "description": "The id of your own finished drawing of this same set."}},
               ("dataset", "set", "mode", "description", "reason"))
tools.register("get_proposal", get_proposal, "What became of a proposal of this agent: pending, accepted, declined or ended, and what "
               "the user's page reported of it.", {"proposal": PROPOSAL}, ("proposal",))
tools.register("wait_for_decision", wait_for_decision, "Wait up to 25 seconds for the user to look at or decide a proposal. Answers at "
               "once when AnnZarro is busy; then call get_proposal after the pause it names.", {"proposal": PROPOSAL}, ("proposal",))
tools.register("withdraw_proposal", withdraw_proposal, "Take back a pending proposal of this agent.", {"proposal": PROPOSAL}, ("proposal",))
