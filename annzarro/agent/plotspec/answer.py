"""What a plot shows, as a specification an agent can rebuild: ``annzarro panel-sets spec`` and the ``plot_spec`` tool are this function.

:func:`plot_spec` reads a panel set and the metadata of its dataset, runs tiers 0 to 2 of the check first (their findings come back in
``findings``: a specification of a broken set must say where it is broken), builds the specification
(:func:`annzarro.agent.plotspec.build.build`: rules and steps, no data read), optionally narrows it to one panel and what it is computed
from, and fits the answer to :data:`MAX_ANSWER_BYTES`.

**The numbers** (what the data decides: a range, a count) come from one call into ``annzarro.agent.plotspec.evaluate``, made only when
the caller asked for them *and* may learn values (``values``: ``agent.values`` and the grant's Values scope). Without either, the answer
holds the rules alone and no column is read. Where the evaluator is not part of this build, ``numbers.status`` is ``unavailable`` and the
answer is the specification without numbers; nothing else changes when it arrives (:func:`_evaluator`).
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import os
from typing import Any, Dict, Optional

from annzarro.agent.check import check_panel_set, panel_type_of
from annzarro.agent.describe import label
from annzarro.headless.errors import InputError

logger = logging.getLogger(__name__)

__all__ = ["plot_spec", "NoSuchPanel", "MAX_ANSWER_BYTES", "NUMBERS_BUDGET_S", "NUMBERS_STATUSES", "TEXT_CHARS"]

MAX_ANSWER_BYTES = 256 * 1024     # chosen (design 2): over it, the graph, the order and one line per panel are returned and `truncated` is true
NUMBERS_BUDGET_S = 10.0           # chosen (design 11.3, Q39): the seconds the numbers of one call may take, as ``describe``'s ``STATS_BUDGET_S``
TEXT_CHARS = 400                  # chosen: the longest text of a node (a column or gene name, a level) after it is cleaned
#: what ``numbers.status`` says: ``ok`` and ``partial`` come from the evaluator; the others are decided here
NUMBERS_STATUSES = ("ok", "partial", "not_allowed", "off", "busy", "unavailable")
_EVALUATOR = "annzarro.agent.plotspec.evaluate"


class NoSuchPanel(InputError):
    """``panel`` names no panel of the set."""


def plot_spec(dataset, panel_set=None, *, panel=None, numbers=True, values=True, name=None):
    """STUB (fail-first commit): an answer that holds nothing."""
    return {"spec": "annzarro.plot-spec", "version": "1.0", "nodes": {}, "graph": [], "order": [], "cycles": [], "rules": {},
            "findings": [], "numbers": {"status": "off"}, "truncated": False, "set": {}}
