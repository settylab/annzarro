"""The shapes of a proposal (M3 contract section 3a) as pure functions: no Flask, no store. The server's routes and tools build their
answers through :func:`public` and take bodies only through the validators here, and the browser tests' mock imports the same
functions, so that the mock cannot drift from the server (M2-CONTRACT 3h item 2).

A **row** is what the store keeps of one proposal (``proposals.py``); :func:`row` makes one. ``document`` is kept beside it as the
canonical JSON text (:func:`canonical`), and ``sha256`` is :func:`digest` of exactly that text.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

from annzarro.agent import layout_form
from annzarro.agent.check import panel_type_of
from annzarro.agent.describe import label
from annzarro.agent.schema import drop_user_keys, panel_schema
from annzarro.core.dataset_panel_sets import clean_set

from . import told as told_text, view_form

MODES = ("replace", "add")
PHASES = ("preview", "accepted", "discarded")
PENDING = "pending"
ENDED = ("accepted", "declined", "expired", "superseded", "withdrawn")
DESCRIPTION_CHARS = panel_schema()["document"]["limits"]["descriptionChars"]      # the schema's: a set's description
DESCRIPTION_LINES = 20       # chosen (contract 4.1 step 3)
REASON_CHARS = 500
EXPIRES_S = 30 * 60
REVIEW_S = 30 * 60           # chosen (contract 4.3)

#: why a proposal ended, in AnnZarro's words
WHY_EXPIRED = "Nobody decided in time."
WHY_SUPERSEDED = "The agent proposed something newer."
WHY_WITHDRAWN = "The agent withdrew it."
WHY_ACCESS = "The agent's access ended."

_PAGE_ID = re.compile(r"^[0-9a-f]{16}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
RENDER_ID = r"^[0-9a-f]{16}$"          # the id ``render`` returns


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
    cleaned = "\n".join(label(line, len(line) + 1) for line in keep).strip("\n")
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
    """Every panel the document holds, ``[{"id", "type", "title"}]``: the open tiles in layout order, then the closed ones."""
    return [{"id": panel_id, "type": label(panel_type_of(panel_id) or _type_of_config(document, panel_id), 40), "title": label(title or "", 100)}
            for panel_id, title in told_text.panel_texts(document)]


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
    """``{id: id as the agent is told it}`` for the panels of a stored set proposed without Values (``shown``: ``CheckResult.shown``, the
    input-side redaction of one value): redacted before the id is cut. Two ids that read alike stay two (``~2``, ``~3``)."""
    from annzarro.agent.check import shown_panel
    out, seen = {}, {}
    for p in panels:
        told = label(shown_panel(p["id"], shown), 100)
        seen[told] = seen.get(told, 0) + 1
        out[p["id"]] = told if seen[told] == 1 else f"{told}~{seen[told]}"
    return out


def shown_titles(document, shown) -> dict:
    """``{whole title: title as the agent is told it}`` for every panel of a stored set proposed without Values (only the titles that change).
    The page applies the raw set and quotes a title whole, so the key is the whole title, not the one a row lists (cut at 100)."""
    return {raw: told for raw, told, is_title in told_text.of_document(document, shown)[0] if is_title}


def row(*, pid, user, grant, agent, dataset, mode, description, reason, document, findings, now, render=None, shown=None, stored=False) -> tuple:
    """``(row, text)`` of a new pending proposal: ``document`` is already prepared and checked. ``shown``: set for a stored set without
    Values; the row then keeps ``agent_view`` (the panel ids as the agent is told them) and the agent form tells only that. ``stored``: the set
    is one the dataset stores: a row asked WITH Values and read without them (``agent_view`` None) is told as one asked without, from the
    document and the dataset's names, at read time (:func:`told_view`)."""
    text = canonical(document)
    panels = panels_of(document)
    return {"id": pid, "user": user, "grant": grant, "agent": agent, "dataset": dataset, "mode": mode, "status": PENDING,
            "created_ts": now, "expires_ts": now + EXPIRES_S, "description": description, "reason": reason,
            "sha256": digest(text), "panels": panels, "tiles": len(tiles_of(document)),
            "counted": counted_by_layout(document),
            "has_subset": has_subset(document), "subset": view_form.subset_of(document["view"]["subset"]) if has_subset(document) else None,
            "warnings": sum(1 for f in findings if f.get("level") == "warning"),
            "render": render, "agent_view": {"panels": shown_ids(panels, shown), "titles": shown_titles(document, shown)} if shown is not None else None,
            "stored": bool(stored), "reviewing_until": None, "decided_ts": None, "applied": None, "why": None, "results": {},
            "bytes": len(text.encode("utf-8"))}, text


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


def own_result(record, upload) -> dict:
    """``{"panels", "subset"}`` of a result as it is kept: the panels of the proposal's document and no other, and of the subset
    only what the document itself asked for (none at all for a document without a ``subset`` key)."""
    panels, subset = upload["panels"], upload["subset"]
    if panels is not None:
        ids = {p["id"] for p in record["panels"]}
        panels = {k: v for k, v in panels.items() if k in ids}
    if subset is not None and record["has_subset"]:
        subset = {**subset, "requested": _own_spec(subset["requested"], record["subset"]),
                  "applied": _own_spec(subset["applied"], record["subset"])}
    else:
        subset = None
    return {"panels": panels, "subset": subset}


# ---- the page's bodies -------------------------------------------------------------------------------------------------------------

def _page_and_hash(body):
    return (isinstance(body, dict) and isinstance(body.get("sha256"), str) and bool(_SHA.match(body["sha256"]))
            and isinstance(body.get("page"), str) and bool(_PAGE_ID.match(body["page"])))


def accept_body(body):
    """``{"sha256", "page", "auto"}``, or None."""
    if not _page_and_hash(body) or set(body) - {"sha256", "page", "auto"} or not isinstance(body.get("auto", False), bool):
        return None
    return {"sha256": body["sha256"], "page": body["page"], "auto": body.get("auto", False)}


def decline_body(body):
    """``{}``: nothing travels from the user to the agent. None for anything else."""
    return {} if body == {} else None


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2 ** 53 else None


def result_body(body):
    """The page's result in its normal form (contract 3a), or None: ``{"sha256", "page", "phase", "panels", "subset"}``. Unknown keys
    are dropped at every depth and every string is a label."""
    if not _page_and_hash(body) or body.get("phase") not in PHASES:
        return None
    panels, subset = body.get("panels"), body.get("subset")
    if not (panels is None or isinstance(panels, dict)) or not (subset is None or isinstance(subset, dict)):
        return None
    if subset is not None:
        subset = {"requested": view_form.subset_of(subset.get("requested")), "applied": view_form.subset_of(subset.get("applied")),
                  "n": _count(subset.get("n")), "n_total": _count(subset.get("n_total"))}
    return {"sha256": body["sha256"], "page": body["page"], "phase": body["phase"], "panels": view_form.panel_records(panels, raw=True),
            "subset": subset}


# ---- what is told ------------------------------------------------------------------------------------------------------------------

def iso(when):
    return None if when is None else datetime.fromtimestamp(when, timezone.utc).isoformat()


def reviewing(record, now) -> bool:
    return record["status"] == PENDING and (record["reviewing_until"] or 0) > now


NEXT = {
    "pending": "Call wait_for_decision. Nothing changes on the user's screen until they accept.",
    "reviewing": "The user is looking at it. Call wait_for_decision.",
    "accepted": "The user's page shows it now.",
    "declined": "The user declined. Do not propose the same again unless they ask.",
    "expired": "Nobody decided in time. Ask the user before you propose it again.",
    "superseded": "A newer proposal of yours replaced it.",
    "withdrawn": "It was withdrawn.",
}


WITHHELD = {"panels": {}, "titles": {}, "withheld": True}      # a view that could not be made: only the states of the panels are told


def told_view(record, shown=None, document=None):
    """The view an agent is told of ``record``: its own ``agent_view`` (asked without Values), or, for a stored set asked with Values and read
    without them, the one :func:`row` would have made at the start, rebuilt from ``shown`` (``told.shown_of``) and ``document`` (the set, as a
    dict). None: the agent is told the words as the page wrote them (Values are on). ``shown`` None for a row that is to be hidden: :data:`WITHHELD`."""
    if record.get("agent_view"):
        return record["agent_view"]
    if shown is None or not isinstance(document, dict):
        return WITHHELD
    return {"panels": shown_ids(record["panels"], shown), "titles": shown_titles(document, shown),
            "texts": told_text.of_document(document, shown)[0]}


def _latest_result(record, detail, view=None):
    """The newest result of any phase. ``detail``: whether the agent may also have the message, coverage and notices of a panel; its
    state it always has (contract 4.3, decided at the hand-out). ``view``: the view told (:func:`told_view`); with one the page's own words are
    told BEFORE they are cleaned and cut (the record keeps them as written), and the subset is left out."""
    if not record["results"]:
        return None
    if view is None:
        view = record.get("agent_view") or None
    phase, got = max(record["results"].items(), key=lambda item: item[1]["at"])
    panels, subset = got["panels"], got["subset"]
    if panels is not None and not detail:
        panels = {k: ({"state": v["state"]} if isinstance(v, dict) and "state" in v else {}) for k, v in panels.items()}
    if view and view.get("withheld"):
        panels = None if panels is None else {k: {"state": v["state"]} if isinstance(v, dict) and "state" in v else {} for k, v in panels.items()}
    elif view:
        say = told_text.replacer([(raw, told, False) for raw, told in view["panels"].items()]
                                 + [(raw, told, True) for raw, told in (view.get("titles") or {}).items()]
                                 + [tuple(t) for t in view.get("texts") or []])
        if panels is not None and say is not None:
            panels = {k: say(v) for k, v in panels.items()}      # the page's own words (message, notices) name the set's raw ids and titles
    panels = view_form.cleaned(panels)         # after the telling: a record kept as written is cleaned and cut now (300 / 100)
    if view:       # a stored set without Values: the panels are named as told at the start, and the filter's conditions (typed text) are left out
        names = view["panels"]
        panels = None if panels is None else {names.get(k, "<panel>"): v for k, v in panels.items()}
        subset = None if subset is None else {k: v for k, v in subset.items() if k in ("n", "n_total")}
    return {"phase": phase, "at": iso(got["at"]), "panels": panels, "subset": subset}


def public(record, form, *, now, document=None, findings=None, detail=False, view=None) -> dict:
    """One row as it is told. ``form``: ``card`` (``state.proposals``), ``page`` (``GET proposals/<id>``, with ``document`` text and
    ``findings``) or ``agent`` (``get_proposal``; ``detail`` as in :func:`_latest_result`). The agent form never holds the document."""
    if form == "agent":
        looked = reviewing(record, now)
        return {"proposal": record["id"], "dataset": record["dataset"], "mode": record["mode"], "status": record["status"],
                "created": iso(record["created_ts"]), "expires": iso(record["expires_ts"]), "sha256": record["sha256"],
                "reviewing": looked, "decided": iso(record["decided_ts"]), "applied": record["applied"], "why": record["why"],
                "result": _latest_result(record, detail, view), "next": NEXT["reviewing" if looked else record["status"]]}
    out = {"id": record["id"], "grant": record["grant"], "agent": record["agent"], "dataset": record["dataset"], "mode": record["mode"],
           "status": record["status"], "created": iso(record["created_ts"]), "expires": iso(record["expires_ts"]),
           "description": record["description"], "reason": record["reason"], "sha256": record["sha256"],
           "panels": [dict(p) for p in record["panels"]], "warnings": record["warnings"], "render": record["render"],
           "reviewing": reviewing(record, now)}
    if form == "page":
        out.update(document=document, findings=list(findings or []), why=record["why"])
    return out
