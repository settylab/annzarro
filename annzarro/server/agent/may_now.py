"""What an agent is told of what it may do without the user's press, made anew at each call: a change holds from its next call on, and nothing
is sent to it before. It says nothing of the user's tabs, nor whether they are there, nor what they chose for which dataset beyond ``scopes``."""
from __future__ import annotations

from . import grants, levels, store

ASKS = "The user has been told. Call wait_for_decision. Nothing changes on the user's screen until they accept."
STILL = "Names, colors in use and the cells shown still ask"
ARRIVES = {
    "add": f"For now the user lets you add panels without asking: they may arrive, closed, in Current panels. {STILL}, and so does a proposal their page cannot "
           "show now. Call wait_for_decision.",
    "replace": f"For now the user lets you change their view without asking: this may replace what they see, as one step they can undo. {STILL}, and so does a "
               "proposal their page cannot show now. A later replacement takes the place of this one: send one finished set, or use mode add. Call wait_for_decision."}
WAITS = {
    "mode": "The user lets you add panels without asking, not replace their view: this proposal waits for them. Call wait_for_decision.",
    "subset": "This set changes the cells shown, which always waits for the user. Call wait_for_decision.",
    "too_many_panels": f"More than {levels.MAX_UNASKED_PANELS} panels always wait for the user. Call wait_for_decision."}

#: last in the answer where nobody may be asked: "tell the user to decide" would send them to a card that is not there
LATER = "If you cannot wait, get_proposal says later what became of it."

PROPOSALS = {
    "ask": "Each proposal waits for the user.",
    "add": "For now you may add panels without asking: use propose_view with mode add. A replacement waits for the user.",
    "change": "For now you may add panels and replace the user's view without asking. A later replacement takes the place of the last one, so send one "
              "finished set, or add."}
NEVER = "Each proposal waits for the user: this AnnZarro lets no agent act without asking."
NO_IMAGES = "This AnnZarro sends no images to agents."
IMAGES_LET = "For now images are drawn and sent without asking, unless the user chose otherwise for a dataset: render says which holds for each drawing."
IMAGES_ASK = "Before each drawing the user is asked, except where scopes says on (no question) or off (no drawing): render says which holds for each drawing."

DRAWN_ALWAYS = "The user lets you receive images of this dataset without asking."
DRAWN_FOR_NOW = "For now the user lets you receive images without asking. If that ends before the drawing does, it waits for them."
DRAWN_ASKED = "The user is asked before this drawing is made and sent."


def proposing(config, grant, proposal) -> tuple:
    """For the answer to a proposal just made (a store row): what becomes of it, and whether that is sure to wait for the user."""
    why = levels.outlook(config, grant, proposal)
    return (ARRIVES[proposal["mode"]], False) if why is None else (WAITS.get(why, ASKS), True)


def drawing(req) -> list:
    """For the answer to a drawing just asked for: one sentence, or none where it was declined at once."""
    if req["status"] != "queued":
        return []
    return [DRAWN_ASKED if not req["consent"] else DRAWN_FOR_NOW if req["mark"] else DRAWN_ALWAYS]


def whole(config, grant) -> str:
    """For ``whoami``: proposals, then images."""
    of, cap = levels.of(config, grant), levels.settings.setting(config, "agent.images")
    lets = cap == "on" and levels.images_mark(config, store.read(config), grant["id"], grants.clock())
    return " ".join((NEVER if of["max_level"] == "ask" else PROPOSALS[of["level"]], NO_IMAGES if cap == "off" else IMAGES_LET if lets else IMAGES_ASK))
