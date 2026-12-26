"""The one state machine of an agent's connection, as data (contract 0.10.0, section 15).

One machine for one agent key of one user. The state is what the grant store and ``run/pages.json`` hold; nothing keeps a state of its own.
The three blocks are the contract's, word for word, and the only place where a transition of the server is defined: ``grants.move`` is their
one reader in the server, and every change of a row's state goes through it.

``TABLE``: in ``state``, ``event`` leads to ``next``, the user is told the word ``user`` and the agent ``agent`` (``-``: nothing now). ``x/y``
is x where the agent's page is open, after the event, else y. ``SAME``: events that change no state. ``FACTS``: what else an event moves.

Standard library only, and no import from this package, so that a test can read it alone.
"""
from __future__ import annotations

from typing import NamedTuple

STATES = ("none", "awaited", "pending", "attached", "detached", "paused", "ended")
#: the states of an agent the user allowed
ALLOWED = ("attached", "detached", "paused")

TABLE = """
# state      event            next               user            agent
none         paste            awaited            waiting         -
none         allow            none               state_moved     -
none         deny             none               -               -
none         pause            none               -               -
none         pause_all        none               -               -
none         resume           none               -               -
none         lock             none               locked          -
none         use_here         none               state_moved     -
none         page_closed      none               -               -
none         page_gone        none               -               -
none         page_seen        none               -               -
none         new_key          none               new_key_done    -
none         local_connect    pending            ask_allow       waiting
none         collect          none               -               invitation
none         request          none               -               unknown_agent
none         request_timeout  none               -               -
none         expire           none               -               -
none         replaced         none               -               -
none         restart          none               -               -
awaited      paste            awaited            waiting         -
awaited      allow            awaited            -               -
awaited      deny             ended              removed         -
awaited      pause            awaited            -               -
awaited      pause_all        ended              removed         -
awaited      resume           awaited            -               -
awaited      lock             ended              locked          -
awaited      use_here         awaited            -               -
awaited      page_closed      awaited            waiting         -
awaited      page_gone        ended              page_was_closed -
awaited      page_seen        awaited            waiting         -
awaited      new_key          ended              new_key_done    -
awaited      local_connect    awaited            -               waiting
awaited      collect          attached/detached  connected       allowed
awaited      request          awaited            -               not_allowed_yet
awaited      request_timeout  ended              no_agent_came   -
awaited      expire           awaited            -               -
awaited      replaced         awaited            -               -
awaited      restart          awaited            -               -
pending      paste            awaited            waiting         -
pending      allow            attached/detached  listed          -
pending      deny             ended              removed         -
pending      pause            pending            -               -
pending      pause_all        pending            -               -
pending      resume           pending            -               -
pending      lock             pending            locked          -
pending      use_here         pending            -               -
pending      page_closed      pending            -               -
pending      page_gone        pending            -               -
pending      page_seen        pending            ask_allow       -
pending      new_key          ended              new_key_done    -
pending      local_connect    pending            ask_allow       waiting
pending      collect          pending            -               waiting
pending      request          pending            -               not_allowed_yet
pending      request_timeout  ended              removed         -
pending      expire           pending            -               -
pending      replaced         pending            -               -
pending      restart          ended              locked          -
attached     paste            attached           waiting         -
attached     allow            attached           -               -
attached     deny             ended              removed         -
attached     pause            paused             paused          -
attached     pause_all        attached           paused          -
attached     resume           attached           -               -
attached     lock             detached           locked          -
attached     use_here         attached           listed          -
attached     page_closed      detached           closed_page     -
attached     page_gone        detached           closed_page     -
attached     page_seen        attached           listed          -
attached     new_key          ended              new_key_done    -
attached     local_connect    attached           -               already
attached     collect          attached           -               allowed
attached     request          attached           -               ok
attached     request_timeout  attached           -               -
attached     expire           ended              ended_note      -
attached     replaced         ended              ended_note      -
attached     restart          detached           -               -
detached     paste            detached           waiting         -
detached     allow            detached           -               -
detached     deny             ended              removed         -
detached     pause            paused             paused          -
detached     pause_all        detached           paused          -
detached     resume           detached           -               -
detached     lock             detached           locked          -
detached     use_here         attached           listed          -
detached     page_closed      detached           -               -
detached     page_gone        detached           -               -
detached     page_seen        attached           listed          -
detached     new_key          ended              new_key_done    -
detached     local_connect    detached           -               already
detached     collect          detached           -               allowed
detached     request          detached           -               ok_no_page
detached     request_timeout  detached           -               -
detached     expire           ended              ended_note      -
detached     replaced         ended              ended_note      -
detached     restart          detached           -               -
paused       paste            paused             waiting         -
paused       allow            paused             -               -
paused       deny             ended              removed         -
paused       pause            paused             paused          -
paused       pause_all        paused             paused          -
paused       resume           attached/detached  listed          -
paused       lock             paused             locked          -
paused       use_here         paused             listed          -
paused       page_closed      paused             -               -
paused       page_gone        paused             -               -
paused       page_seen        paused             paused          -
paused       new_key          ended              new_key_done    -
paused       local_connect    paused             -               paused
paused       collect          paused             -               allowed
paused       request          paused             -               paused
paused       request_timeout  paused             -               -
paused       expire           ended              ended_note      -
paused       replaced         ended              ended_note      -
paused       restart          paused             -               -
ended        paste            awaited            waiting         -
ended        allow            ended              state_moved     -
ended        deny             ended              -               -
ended        pause            ended              -               -
ended        pause_all        ended              -               -
ended        resume           ended              -               -
ended        lock             ended              locked          -
ended        use_here         ended              state_moved     -
ended        page_closed      ended              -               -
ended        page_gone        ended              -               -
ended        page_seen        ended              -               -
ended        new_key          ended              new_key_done    -
ended        local_connect    pending            ask_allow       waiting
ended        collect          ended              -               ended
ended        request          ended              -               ended
ended        request_timeout  ended              -               -
ended        expire           none               -               -
ended        replaced         ended              -               -
ended        restart          ended              -               -
"""

SAME = """
# event              user            agent
paste_old            state_moved     -
paste_dead           waiting         -
paste_came           paste_came      -
paste_refused        paste_refused   -
allow_old            state_moved     -
resume_old           state_moved     -
resume_all           listed          -
resume_all_old       state_moved     -
use_here_old         state_moved     -
while_locked         locked          -
unlock               listed          -
new_prompt           -               -
invitation_ends      -               -
prompts_end          -               -
"""

FACTS = """
# fact      event            value
open        page_seen        yes
open        use_here         yes
open        paste            yes
open        allow            yes
open        page_closed      no
open        page_gone        no
open        new_key          no
open        lock             no
open        restart          no
all         pause_all        on
all         resume_all       off
locked      lock             on
# the next two lines hold for the owner only: an account and a visitor have no `locked`
locked      restart          on
locked      new_key          on
locked      unlock           off
invite      invitation_ends  gone
invite      prompts_end      gone
invite      lock             gone
invite      new_key          gone
prompts     new_prompt       some
prompts     prompts_end      none
prompts     lock             none
prompts     new_key          none
"""


class Step(NamedTuple):
    """What an event does: the state it leads to, and the words for the two sides (None: told nothing)."""
    state: str
    user: str | None
    agent: str | None


def _rows(text) -> list:
    return [line.split() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def _word(text):
    return None if text == "-" else text


_STEPS = {(state, event): (after.split("/"), _word(user), _word(agent)) for state, event, after, user, agent in _rows(TABLE)}
_SAME = {event: (_word(user), _word(agent)) for event, user, agent in _rows(SAME)}
EVENTS = tuple(dict.fromkeys(event for _, event in _STEPS))
#: ``{event: {fact: value}}``
MOVES = {}
for _fact, _event, _value in _rows(FACTS):
    MOVES.setdefault(_event, {})[_fact] = _value


def step(state: str, event: str, page_open: bool) -> Step:
    """``event`` in ``state``. ``page_open``: whether the agent's page is open, the event's own effect on that included."""
    if event in _SAME:
        return Step(state, *_SAME[event])
    after, user, agent = _STEPS[state, event]
    return Step(after[0] if page_open else after[-1], user, agent)
