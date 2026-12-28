"""The one registry of the codes a tool answers with: ``code -> Error(status, sentence, meaning)``.

``status`` is the HTTP status the answer travels with (None: 200 with ``isError``); ``sentence`` is the words an agent is told when a
raise site has none of its own (the raise sites that quote a value or a time pass their sentence); ``meaning`` is the line of the reference
page. A tool lists the codes it refuses with in its entry (``tools.Tool.errors``); ``test_tool_declared.py`` fails for a code that is raised
and not here, and for one a tool lists and this table lacks.
"""
from __future__ import annotations

from typing import NamedTuple, Optional

from annzarro.utils.host_words import words


class Error(NamedTuple):
    status: Optional[int]
    sentence: str
    meaning: str


NO_SUCH_SET = "The dataset stores no such panel set; `sets` lists the ones it has."
CANNOT_READ = "The dataset cannot be read."
CANNOT_CHECK = "The panel set or the dataset cannot be read."

ERRORS = {code: Error(*row) for code, row in {
    "unauthorized": (401, "This tool needs a paired session (Mcp-Session-Id) or a token.",
                     "no paired session or token, or one that has ended. Answered as HTTP 401, not as a tool result"),
    "not_allowed": (None, "The user has not allowed this agent yet. They do that in the Agents panel of AnnZarro.",
                    "the user has not pressed **Allow** yet"),
    "paused": (None, "The user has paused this agent. Wait; do not retry in a loop.",
               "the user paused this agent, or all agents. Wait; do not retry in a loop"),
    "no_page": (None, "This agent's page is closed. Tell the user to open AnnZarro and press Use here beside this agent's name in Agents. "
                      "Calls that need no page still work.",
                "the page this agent belongs to is closed. The user presses **Use here** beside its name in **Agents**"),
    "rights_changed": (None, "What this agent may do changed while AnnZarro worked on the answer, so it was not given. Call again.",
                       "the user changed what the agent may do, or a right of the user ended, while the tool worked. Nothing of the answer is given; the next call "
                       "is answered by what holds then"),
    "rate_limited": (429, "Too many calls. Wait for the seconds `Retry-After` names, then call again.",
                     "a call limit (below). HTTP 429 with `Retry-After`"),
    "bad_arguments": (None, "An argument is missing, unknown or of the wrong type.", "an argument is missing, unknown or of the wrong type"),
    "unknown_tool": (None, "No such tool.", "no tool of that name"),
    "failed": (None, "The tool failed.", "the tool failed; the message names the kind of error and nothing of the dataset"),
    "name_required": (None, "name must say what the agent is, for the user to see.", "`name` is empty"),
    "name_refused": (None, "That name reads as AnnZarro's own or claims an office, such as administrator. Call again with another name; the code still works.",
                     "`name` reads as AnnZarro's or claims an office; an agent has a name of its own. The code still works"),
    "session_required": (None, "This request carries no Mcp-Session-Id. Send initialize first and keep its Mcp-Session-Id header.",
                         "the request carried no `Mcp-Session-Id`; call `initialize` first"),
    "already_paired": (None, "This session is already paired.", "this session is paired"),
    "invalid_code": (None, "The code is not valid.", "the code is wrong, used or older than ten minutes"),
    "too_many_agents": (None, "The code is not valid.", "the user has as many agents as are allowed"),
    "not_in_scope": (None, "That dataset is not one this agent was given. whoami lists the datasets it may use.",
                     "the dataset is not one this agent was given, or it cannot be used now: the message says which (or, for `get_view`, the user did not let it see the view)"),
    "dataset_not_in_grant": (None, "That dataset is not one of the datasets the user allowed.", "the dataset is not one this agent was given"),
    "cannot_read": (None, CANNOT_READ, "the dataset cannot be read"),
    "cannot_check": (None, CANNOT_CHECK, "the panel set or the dataset cannot be read"),
    "unknown_panel_type": (None, "There is no panel type of that name; `panel_types` lists them.",
                           "no panel type of that name; `panel_types` lists them"),
    "set_not_found": (None, NO_SUCH_SET, "the dataset stores no set of that name; `sets` lists the ones it has"),
    "source_refused": (None, "Only the name of a set stored in the dataset, or the document itself, is accepted.",
                       "`set` is an address or a path; only a document or the name of a stored set is accepted"),
    "bad_set": (None, CANNOT_CHECK, "the panel set or the dataset cannot be read"),
    "not_available": (None, "Drawing is not available.", "drawing is not available here"),
    "not_found": (None, "not found", "no such drawing, proposal or guide of this agent"),
    "datasets_not_ready": (503, "AnnZarro is still looking for the datasets of the user. Ask again in a few seconds.", "AnnZarro is still looking for the datasets"),
    "needs_consent": (None, "The user no longer lets you receive these images without asking. Ask for the drawing again.",
                      "the images were drawn without the user's press, and what let that be has ended"),
    "images_off": (None, "Images were turned off for this dataset.", "the user turned drawings of this dataset off"),
    "images_not_offered": (None, "{ThisActor} does not let agents receive drawings.", "this installation does not let agents receive drawings"),
    "values_not_offered": (None, "This AnnZarro does not offer Values (exact coordinates and the numbers of plots) to agents. The user cannot switch them "
                                 "on; the administrator of this AnnZarro can (setting agent.values). Do not ask the user to tick anything. PNG drawings "
                                 "and the rules of plots still work.",
                           "SVG needs Values (exact coordinates and the numbers of plots), which this installation does not offer to agents"),
    "values_scope_needed": (None, 'This needs Values for {dataset}. The user can tick them: Agents, Connected agents, the row of "{agent}", the line of '
                                  '{dataset}, the box Values.',
                            "SVG needs Values (exact coordinates and the numbers of plots), which the user has not given"),
    "too_many_requests": (429, "This agent has a drawing running and one waiting. Wait for one to finish.", "one drawing is running and one is waiting"),
    "drawing_waits": (429, "This agent has a drawing that has not begun: get_render says what it waits for. Wait for it, or take it back with cancel_render.",
                      "an earlier drawing has not begun, for example since the user has not pressed **Draw**"),
    "too_many_plots": (None, "A request may draw at most 12 plots.", "more than 12 plots"),
    "no_plots": (None, "The set opens no plot to draw.", "the set opens no plot"),
    "unknown_panel": (None, "A panel named in `panels` is not a plot of the set.", "`panels` names something that is not a plot of the set"),
    "not_a_plot": (None, "A panel named in `panels` is no plot: only plots are drawn.", "`panels` names a panel of the set that is no plot, such as a table"),
    "no_such_panel": (None, "`panel` is not a panel of the set.", "`panel` names a panel the set does not have"),
    "bad_panels": (None, "bad panels", "`panels` is not a list of panel ids"),
    "bad_purpose": (None, "bad purpose", "`purpose` is not `figure` or `check`"),
    "bad_formats": (None, "bad formats", "`formats` holds something else than the formats offered"),
    "bad_width": (None, "bad width", "`width` is out of range"),
    "bad_height": (None, "bad height", "`height` is out of range"),
    "bad_scale": (None, "bad scale", "`scale` is out of range"),
    "text_required": (None, "A text is required: say what you propose and why.", "`description` or `reason` is empty"),
    "text_too_long": (None, "A text is too long.", "`description` or `reason` is too long"),
    "check_failed": (None, "The panel set does not pass the check; `findings` says why.", "the set has errors; `findings` lists them and nothing is kept"),
    "legacy_panels_refused": (None, "Use view.layout.panelConfigs; a flat view.panels list, or panelConfigs or panels without a view, is not "
                                    "accepted in a proposal.", "write panels under `view.layout`"),
    "render_mismatch": (None, "That drawing does not show this proposal. Draw the same set with render, then propose it.",
                        "the drawing named by `render` does not show this set; `failed` says which way"),
    "proposals_waiting": (None, "As many proposals of yours wait for the user as may wait at a time.",
                          "as many proposals of this agent wait as may; `waiting` lists them, oldest first, and nothing is replaced"),
    "too_many_pending": (None, "Too many proposals are waiting for the user. Wait until some are decided.", "too many proposals wait for the user"),
    "guides_off": (None, "Guides are switched off here. Tell the user in words where to press.", "guides are switched off (`agent.guides`)"),
    "guide_running": (None, "The user is following a guide of yours. Wait until it has ended.", "the user is following a guide of this agent"),
    "store_full": (None, "The store of proposals is full. Wait until some are decided.", "the store of proposals is full"),
}.items()}

#: Codes any tool but ``pair`` can answer (``pair`` needs no grant)
COMMON = ("unauthorized", "not_allowed", "paused", "rights_changed", "rate_limited", "bad_arguments", "unknown_tool", "datasets_not_ready", "failed")


def sentence(code, **names) -> str:
    """The registry's words for ``code``, in the words of this host (the app never says "server"); ``names`` fill what the sentence quotes."""
    return ERRORS[code].sentence.format(**words(), **names)


def status_of(code):
    return ERRORS[code].status if code in ERRORS else None
