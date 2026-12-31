"""The shapes of a proposal (M3 contract section 3a) as pure functions: no Flask, no store. The server's routes and tools build their
answers through :func:`public` and take bodies only through the validators here, and the browser tests' mock imports the same
functions, so that the mock cannot drift from the server (M2-CONTRACT 3h item 2).

A **row** is what the store keeps of one proposal (``proposals.py``); :func:`row` makes one. ``document`` is kept beside it as the
canonical JSON text (:func:`canonical`), and ``sha256`` is :func:`digest` of exactly that text.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from annzarro.agent import layout_form
from annzarro.agent.check import panel_type_of
from annzarro.agent.describe import KEPT_CHARS, cut_paths, label, plain_label
from annzarro.agent.schema import drop_user_keys, panel_schema
from annzarro.core.dataset_panel_sets import clean_set

from . import grants, told, view_form
from .shape import PAGE_ID, SHA256, Shape

MODES = ("replace", "add")
PHASES = ("preview", "accepted", "discarded")
PENDING = "pending"
#: ``closed``: the user added it to another dataset or declined it there. The agent is not told which
ENDED = ("accepted", "declined", "closed", "expired", "superseded", "withdrawn")
DESCRIPTION_CHARS = panel_schema()["document"]["limits"]["descriptionChars"]      # the schema's: a set's description
DESCRIPTION_LINES = 20       # chosen (contract 4.1 step 3)
REASON_CHARS = 500
EXPIRES_S = 30 * 60
REVIEW_S = 30 * 60           # chosen (contract 4.3)

#: why a proposal ended, in AnnZarro's words
WHY_FILTER_UNSEEN = ("It waits for the user, whatever this agent may do without asking: it could change or take away a table's filter or search, or what "
                     "follows it, that this agent has not seen as it is now. `get_view` shows the view, where the user lets you see it.")
WHY_EXPIRED = "Nobody decided in time."
WHY_WITHDRAWN = "The agent withdrew it."
WHY_ACCESS = "The agent's access ended."

RENDER_ID = PAGE_ID          # the id ``render`` returns: a drawing id has a page id's form
_PROPOSE_KEYS = ("dataset", "set", "mode", "description", "reason", "render")


class FormError(Exception):
    """A tool argument that is not acceptable: ``code`` is the tool error, ``message`` a sentence of AnnZarro's."""

    def __init__(self, code, message):
        super().__init__(code)
        self.code, self.message = code, message


# ---- propose_view's arguments ----------------------------------------------------------------------------------------------------

def _text(args, name, limit, lines=None):
    """A free-text field of a proposal, cleaned by the character rule of ``describe.label`` with no cut: too long is an error,
    so that the user reads what the agent wrote, whole. ``lines`` keeps line feeds, at most that many lines. The field is a string of
    1 to ``limit`` characters (``_shape`` held it to the tool's declared bounds); what is left to refuse is a text that is only
    spaces and control characters, and one that is too long once cleaned of them."""
    value = args[name]
    keep = value.split("\n") if lines else [value]
    cleaned = "\n".join(plain_label(line, len(line) + 1) for line in keep).strip("\n")
    if not cleaned.strip():
        raise FormError("text_required", f"{name} is required: say what you propose and why.")
    if len(cleaned) > limit or (lines and cleaned.count("\n") >= lines):
        raise FormError("text_too_long", f"{name} is too long: at most {limit} characters" + (f" and {lines} lines." if lines else "."))
    return cleaned


def propose_args(args) -> dict:
    """``{"dataset", "set", "mode", "description", "reason", "render"}`` with the texts cleaned, or :class:`FormError`. The types, the
    mode and the render id were held by ``_shape``; the ``set`` is a document or a stored set's name, which that gate cannot say."""
    wanted = args.get("set")
    if not (isinstance(wanted, dict) or (isinstance(wanted, str) and wanted)):
        raise FormError("bad_arguments", "set must be a panel set document (an object) or the name of a set stored in the dataset.")
    return {"dataset": args.get("dataset"), "set": wanted, "mode": args["mode"],
            "description": _text(args, "description", DESCRIPTION_CHARS, DESCRIPTION_LINES),
            "reason": _text(args, "reason", REASON_CHARS), "render": args.get("render")}


# ---- the document ------------------------------------------------------------------------------------------------------------------

def prepare(document, description) -> dict:
    """The document a proposal holds: cleaned as a pasted link is (``clean_set``), without the user's own keys, and with one
    description, the proposal's. No dataset and no store path is left in it. Raises ``PanelSetError`` for what is not a set."""
    made = drop_user_keys(clean_set(document))
    if isinstance(made.get("view"), dict):
        made.pop("panelConfigs", None)      # the pre-0.4 copy ``Save in dataset`` writes: the view's own is read (``check.normal_form``)
    view = made.get("view")
    if isinstance(view, dict) and "description" in view:
        made["view"] = {k: v for k, v in view.items() if k != "description"}
    made["description"] = description
    return made


def canonical(document) -> str:
    """The one text of a document: UTF-8, sorted keys, no insignificant space. ``ValueError`` for a number that is not JSON."""
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _layout(document) -> dict:
    view = document.get("view")
    layout = view.get("layout") if isinstance(view, dict) else None
    return layout if isinstance(layout, dict) else {}


def tiles_of(document) -> list:
    """The ids of the tiles the document's layout opens, in layout order."""
    return layout_form.tile_ids(_layout(document).get("hierarchy"))


def panels_of(document) -> list:
    """Every panel the document holds, ``[{"id", "type", "title"}]``: the open tiles in layout order, then the closed ones. The title is kept
    whole (``describe.KEPT_CHARS``) and shortened where it is told (:func:`public`)."""
    return [{"id": panel_id, "type": label(panel_type_of(panel_id) or _type_of_config(document, panel_id), 40), "title": plain_label(title or "", KEPT_CHARS)}
            for panel_id, title in told.panel_texts(document)]


def _type_of_config(document, panel_id) -> str:
    configs = _layout(document).get("panelConfigs")
    if not isinstance(configs, dict):
        configs = document.get("panelConfigs") if isinstance(document.get("panelConfigs"), dict) else {}
    config = configs.get(panel_id) if isinstance(configs.get(panel_id), dict) else {}
    return config.get("type") if isinstance(config.get("type"), str) else ""


def counted_by_layout(document) -> bool:
    """Whether every panel the set holds is listed by ``view.layout``, so that ``tiles`` and ``panels`` of the row count them. A set that
    also names panels elsewhere (``view.panels``, a top-level ``panels`` or ``panelConfigs``) may open more than either says."""
    view = document.get("view")
    if not isinstance(view, dict) or "panels" in view or "panels" in document or "panelConfigs" in document:
        return False
    return isinstance(_layout(document).get("panelConfigs"), dict)


def names_panels_outside(document) -> bool:
    """Whether the page would open panels of this set that no layout lists: a flat ``view.panels``, or ``panelConfigs`` or ``panels``
    at the top of a set without a ``view`` (with a view, the page reads the view's own)."""
    if not isinstance(document, dict):
        return False
    view = document.get("view")
    if isinstance(view, dict):
        return bool(view.get("panels"))
    return bool(document.get("panelConfigs") or document.get("panels"))


def has_subset(document) -> bool:
    """Whether the set has a ``subset`` key at all, ``null`` included: it says which cells to show (contract 8.4)."""
    return isinstance(document.get("view"), dict) and "subset" in document["view"]


def shown_ids(panels, shown) -> dict:
    """``{id: id as an agent without Values is told it}`` for the panels of a stored set (``shown``: ``told.redaction``): redacted before the id
    is cut. Two ids that read alike stay two (``~2``, ``~3``)."""
    from annzarro.agent.check import shown_panel
    out, seen = {}, {}
    for p in panels:
        name = label(shown_panel(p["id"], shown), 100)
        seen[name] = seen.get(name, 0) + 1
        out[p["id"]] = name if seen[name] == 1 else f"{name}~{seen[name]}"
    return out


def row(*, pid, user, grant, agent, dataset, mode, description, reason, document, findings, now, render=None, shown=None, stored=False) -> tuple:
    """``(row, text)`` of a new pending proposal: ``document`` is already prepared and checked. ``stored``: the set is one the
    dataset stores, and ``shown`` its redaction (``told.redaction``): the row then holds its withheld form, whether or not Values are on (``panels``,
    the ids as told, and ``pairs``, which ``proposals.create`` keeps beside the document), and each later answer chooses (``told.choose``)."""
    text = canonical(document)
    panels = panels_of(document)
    withheld = None
    if shown is not None:
        ids = shown_ids(panels, shown)
        withheld = {"panels": ids, "pairs": told.make(document, shown, ids)["pairs"]}
    return {"id": pid, "user": user, "grant": grant, "agent": agent, "dataset": dataset, "mode": mode, "status": PENDING,
            "created_ts": now, "expires_ts": now + EXPIRES_S, "description": description, "reason": reason,
            "sha256": digest(text), "panels": panels, "tiles": len(tiles_of(document)),
            "counted": counted_by_layout(document),
            "has_subset": has_subset(document), "subset": view_form.subset_of(document["view"]["subset"]) if has_subset(document) else None,
            "warnings": sum(1 for f in findings if f.get("level") == "warning"),
            "render": render, "withheld": withheld, "stored": bool(stored), 
            # a set that does not say which cells, or only adds plots, shows the cells of the open view, and that can have a filter
            "filtered": mode == "add" or not has_subset(document) or told.has_condition(document), "reviewing_until": None, "decided_ts": None, "applied": None, "why": None, "results": {},
            "bytes": len(text.encode("utf-8")) + (len(json.dumps(withheld["pairs"])) if withheld else 0)}, text


# ---- what a result may hold of a proposal -----------------------------------------------------------------------------------------

def _leaves(conditions, found):
    """``{(column, operator): [values named]}`` of every condition, however nested."""
    for c in conditions or []:
        if "col" in c or "op" in c:
            found.setdefault((c.get("col"), c.get("op")), []).extend(c.get("values", [c.get("value")]))
        _leaves(c.get("any"), found)
        _leaves(c.get("all"), found)
    return found


def _named(conditions, allowed):
    out = []
    for c in conditions:
        group = next((k for k in ("any", "all") if k in c), None)
        if group:
            members = _named(c[group], allowed)
            if members:
                out.append({group: members})
            continue
        key = (c.get("col"), c.get("op"))
        if key not in allowed:
            continue
        made = {k: v for k, v in c.items() if k != "values_total"}
        if "values" in made:
            made["values"] = [v for v in made["values"] if v in allowed[key]]
        elif "value" in made and made["value"] not in allowed[key]:
            continue
        out.append(made)
    return out


def _own_spec(spec, document_spec):
    """``spec`` cut to the conditions the proposal's own document names, so that nothing of the user's filter reaches the agent."""
    if spec is None:
        return None
    asked = document_spec or {}
    out = {k: v for k, v in spec.items() if k in ("n", "seed", "balance") and k in asked and v == asked[k]}
    if "where" in spec:
        out["where"] = _named(spec["where"], _leaves((document_spec or {}).get("where"), {}))
    return out


def own_result(record, upload, pairs=None) -> dict:
    """``{"panels", "subset"}`` of a result as it is kept: the panels of the proposal's document and no other, and of the subset
    only what the document itself asked for (none at all for a document without a ``subset`` key). For a stored set also ``withheld``: the same
    panels told with ``pairs`` (the row's own where it still holds them) BEFORE they are cleaned and cut; None where there are none."""
    subset, ids = upload["subset"], {p["id"] for p in record["panels"]}
    wrote = None if upload["panels"] is None else {k: cut_paths(v) for k, v in upload["panels"].items() if k in ids}
    out = {"panels": view_form.panel_records(wrote)}
    if record.get("withheld"):
        pairs = record["withheld"].get("pairs") if pairs is None else pairs
        say = None if pairs is None or wrote is None else told.teller(pairs)
        out["withheld"] = None if say is None else view_form.panel_records({k: told.record(v, say) for k, v in wrote.items()})
    if subset is not None and record["has_subset"]:
        subset = {**subset, "requested": _own_spec(subset["requested"], record["subset"]),
                  "applied": _own_spec(subset["applied"], record["subset"])}
    else:
        subset = None
    return {**out, "subset": subset}


# ---- the page's bodies -------------------------------------------------------------------------------------------------------------

#: the dataset the page has open (accept, decline), or had when it read what it reports (result). Optional in the form only: without it nothing is accepted
#: or kept, and a no is not told from an "add here"
OPENED = {"type": ["string", "null"], "maxLength": 1000, "default": None}
ACCEPT_BODY = Shape({"sha256": {"type": "string", "pattern": SHA256}, "page": {"type": "string", "pattern": PAGE_ID},
                    "auto": {"type": "boolean", "default": False}, "filters": {"type": ["object", "null"], "default": None},
                    "names_compared": {"type": "boolean", "default": False}, "dataset": OPENED, "here": {"type": "boolean", "default": False}},
                    required=("sha256", "page"), about="the digest of the document the page compared, this page's id, whether it was applied unasked, the filter and search of each table of the page where it was, whether the page looked that no name of a group changes, and whether the user pressed for the open dataset instead of the proposal's own")
DECLINE_BODY = Shape({"dataset": OPENED}, about="the dataset the page has open; nothing else travels")
RESULT_BODY = Shape({"sha256": {"type": "string", "pattern": SHA256}, "page": {"type": "string", "pattern": PAGE_ID},
                     "phase": {"type": "string", "enum": list(PHASES)}, "panels": {"type": ["object", "null"], "default": None},
                     "subset": {"type": ["object", "null"], "default": None}, "dataset": OPENED},
                    required=("sha256", "page", "phase"), closed=False, about="what the page showed of the proposal: its phase, the records of its panels, the subset")


def accept_body(body):
    """The body with its defaults, or None. ``here`` is a press of the user's: what is applied unasked is never added to another dataset."""
    made = None if ACCEPT_BODY.refusal(body) is not None else ACCEPT_BODY.clean(body)
    return None if made and made["here"] and made["auto"] else made


def decline_body(body):
    """``{"dataset"}``, or None for anything else."""
    return None if DECLINE_BODY.refusal(body) is not None else DECLINE_BODY.clean(body)


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2 ** 53 else None


def result_body(body):
    """The page's result (contract 3a), or None: ``{"sha256", "page", "phase", "panels", "subset"}``. The subset is in its normal form; the panels'
    records are as the page wrote them, and :func:`own_result` makes what is kept of them."""
    if RESULT_BODY.refusal(body) is not None:
        return None
    panels, subset = (RESULT_BODY.clean(body)[key] for key in ("panels", "subset"))
    if subset is not None:
        subset = {"requested": view_form.subset_of(subset.get("requested")), "applied": view_form.subset_of(subset.get("applied")),
                  "n": _count(subset.get("n")), "n_total": _count(subset.get("n_total"))}
    return {"sha256": body["sha256"], "page": body["page"], "phase": body["phase"], "panels": view_form.known_panels(panels),
            "subset": subset, "dataset": RESULT_BODY.clean(body)["dataset"]}


# ---- what is told ------------------------------------------------------------------------------------------------------------------

def iso(when):
    return None if when is None else datetime.fromtimestamp(when, timezone.utc).isoformat()


def reviewing(record, now) -> bool:
    return record["status"] == PENDING and (record["reviewing_until"] or 0) > now


NEXT = {
    "pending": "Call wait_for_decision. The user has not accepted it yet. It waits for the user in AnnZarro: Agents at the top, "
               "For you.",
    "reviewing": "The user is looking at it. Call wait_for_decision.",
    "accepted": "The user's page has shown it; it may have changed since.",
    "declined": "The user declined. Do not propose the same again unless they ask.",
    "closed": "The user closed this proposal while its dataset was not open. Do not propose the same again unless they ask.",
    "expired": "Nobody decided in time. Ask the user before you propose it again.",
    "superseded": "A newer proposal of yours replaced it.",
    "withdrawn": "It was withdrawn.",
}
#: In place of "accepted" until the page has reported its plots since then. It is also what stands where the page was closed, or the change taken back, before that.
NOT_REPORTED = ("Applied in the user's page, which has not reported it as drawn: it may still load, may have failed, or may have been undone. "
                "Do not say that the user sees it. Call get_proposal in 10 seconds, at most three times; if it still says "
                "this, tell the user that it was applied and that the page has not reported it.")
NOT_DRAWN = "Applied, but the user's page reported that not every plot was drawn: see `result`. Do not say that the user sees it."
#: Where the states are held back (``told.shown_or_failed``): the same whatever a plot did that did not fail.
NOT_TOLD = "Applied, and the user's page reported no error. Whether each plot is drawn is not told to you: do not say that the user sees it."
DRAWN = ("ready", "nodata", "empty")         # as told, of a plot that stands: also with its own words for why it holds nothing


def _latest_result(record, detail, choice, values):
    """The newest result of any phase. ``detail``: whether the agent may also have the message, coverage and notices of a panel; its
    state it always has (contract 4.3, decided at the hand-out). ``choice``: what ``told.choose`` said for this answer. Without Values the panels
    are named as they are told, and of the filter only the counts are given (its conditions are typed text). ``values`` (the same): else of a
    set with a condition, and of a panel that leaves something out, no number of the page's is given, and of the filter only whether it was
    applied; where nobody pressed, only whether the panel is shown (``told.shown_or_failed``)."""
    if not record["results"]:
        return None
    phase, got = max(record["results"].items(), key=lambda item: item[1]["at"])
    panels, subset, more = got["panels"], got["subset"], {}
    if choice != told.RAW:
        subset = None if subset is None else {k: v for k, v in subset.items() if k in ("n", "n_total")}
        if panels is not None and choice == told.WITHHELD and got.get("withheld") is not None:
            panels = {record["withheld"]["panels"][k]: v for k, v in got["withheld"].items()}
        elif panels is not None:       # nothing the page wrote may be told: a handle and a state of our own words
            more = {"note": told.NO_FORM}
            handles = {p["id"]: f"p{i}" for i, p in enumerate(record["panels"])}
            panels = {handles[k]: {"state": v["state"]} if isinstance(v, dict) and v.get("state") in told.WORDS else {} for k, v in panels.items() if k in handles}
    if not values:
        if told.filtered(record):
            subset = got["subset"] and {"applied": not told.subset_not_applied(got["subset"])}
        less = told.shown_or_failed if record["applied"] == "unasked" else told.without_numbers
        panels = panels and {k: less({k: v})[k] if v and (told.filtered(record) or told.left_out(v)) else v for k, v in panels.items()}
    if panels is not None and not detail:
        panels = {k: ({"state": v["state"]} if isinstance(v, dict) and "state" in v else {}) for k, v in panels.items()}
    return {"phase": phase, "at": iso(got["at"]), "panels": panels, "subset": subset, **more}


def _after_accepted(result) -> str:
    """What the agent may say of an accepted proposal: by ``result`` as the agent is told it, never by what the page wrote: this sentence would else
    give away the states that are held back."""
    panels = result["panels"] if result and result["phase"] == "accepted" else None          # a preview's result is of before
    states = {(panel or {}).get("state") for panel in (panels or {}).values()}
    if states - {None, told.HELD_BACK, *DRAWN}:
        return NOT_DRAWN
    if not states or None in states:
        return NOT_REPORTED
    return NOT_TOLD if told.HELD_BACK in states else NEXT["accepted"]


def public(record, form, *, now, document=None, findings=None, detail=False, choice=None, values=False) -> dict:
    """One row as it is told. ``form``: ``card`` (``state.proposals``), ``page`` (``GET proposals/<id>``, with ``document`` text and
    ``findings``) or ``agent`` (``get_proposal``; ``detail`` and ``choice`` as in :func:`_latest_result`; without
    a choice, as while Values are off; ``values`` likewise). The agent form never holds the document."""
    if form == "agent":
        looked = reviewing(record, now)
        result = _latest_result(record, detail, choice or told.strictest(record), values)
        following = NEXT["reviewing" if looked else record["status"]] if record["status"] != "accepted" else _after_accepted(result)
        return {"proposal": record["id"], "dataset": record["dataset"], "mode": record["mode"], "status": record["status"],
                "created": iso(record["created_ts"]), "expires": iso(record["expires_ts"]), "sha256": record["sha256"],
                "reviewing": looked, "decided": iso(record["decided_ts"]), "applied": record["applied"], "why": record["why"],
                "result": result, "next": following}
    out = {"id": record["id"], "grant": record["grant"], "agent": grants.shown(record["agent"]), "dataset": record["dataset"], "mode": record["mode"],
           "status": record["status"], "created": iso(record["created_ts"]), "expires": iso(record["expires_ts"]),
           "description": record["description"], "reason": record["reason"], "sha256": record["sha256"],
           "panels": [{**p, "title": label(p["title"], 100)} for p in record["panels"]], "warnings": record["warnings"], "render": record["render"],
           "reviewing": reviewing(record, now), "unseen_filters": record.get("unseen_filters")}
    if form == "page":
        out.update(document=document, findings=list(findings or []), why=record["why"])
    return out
