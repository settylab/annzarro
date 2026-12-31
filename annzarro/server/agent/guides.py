"""Guides (design 0.10.0, F5): an agent names one to five controls and writes a text for each; the user starts the guide, and the page points
at each control in turn. Nothing here or in the page presses anything.

``<state_dir>/agent-guides/index.json``  one row per guide, 0600. Every change of state is one locked step on the row as it is then.

A row is ``waiting`` until the user decides, ``running`` in the one page that started it, and then one of :data:`ENDED`. Whoever reads the
rows applies the clock and the agent's access first (:func:`current`), so a guide of an agent that was paused, revoked or lost the dataset
is in no answer: the page ends a guide that its state no longer holds."""
from __future__ import annotations

import json
import os
from pathlib import Path

from annzarro.server import atomic_store
from annzarro.server.policy import agents as settings
from annzarro.utils import private_files

from . import datasets, forms, grants, outside, proposals, store
from .instance import state_dir
from .proposal_form import OPENED, iso
from .shape import PAGE_ID, Shape

DIR = "agent-guides"
EMPTY = {"version": 1, "guides": {}}
WAITING, RUNNING = "waiting", "running"
ENDED = ("done", "ended", "declined", "expired", "superseded", "withdrawn")
STATUSES = (WAITING, RUNNING, *ENDED)
STEPS_MAX = 5
TEXT_CHARS, TEXT_LINES, TITLE_CHARS = 300, 4, 80          # chosen
EXPIRES_S = 30 * 60          # chosen: to decide, and again from the start of the guide
KEEP_S = 24 * 3600          # chosen
KEEP_PER_USER = 50          # chosen

WHY = {"expired": "Its time ran out.", "superseded": "The agent made a newer guide.", "withdrawn": "The agent's access ended or was paused."}
NEXT = {
    WAITING: "The user has been asked. Call get_guide in 10 seconds. AnnZarro points at nothing until they start it.",
    RUNNING: "The user started it and has not ended it. It is hidden while AnnZarro asks them something else. Call get_guide in 10 seconds.",
    "done": "The user went through every step. That does not say that they pressed anything.",
    "ended": "The user ended it before the last step.",
    "declined": "The user declined. Do not make the same guide again unless they ask.",
    "expired": "Ask the user before you make it again.",
    "superseded": "A newer guide of yours replaced it.",
    "withdrawn": "It was withdrawn.",
}

clock = grants.clock

NOT_OPEN = "Another dataset is open now. Choose again how to start the guide."
START_BODY = Shape({"page": {"type": "string", "pattern": PAGE_ID}, "dataset": OPENED, "here": {"type": "boolean", "default": False}}, required=("page",),
                   about="the page that shows the guide, the dataset it has open (without it no guide starts), and whether the user pressed Start here")
DECLINE_BODY = Shape({}, about="nothing travels from the user to the agent")
END_BODY = Shape({"page": {"type": "string", "pattern": PAGE_ID}, "done": {"type": "boolean"}}, required=("page", "done"),
                 about="the page that showed the guide, and whether the user came to its last step")


class GuideError(Exception):
    """A refusal with an ``error`` code, an HTTP status and further fields of the answer."""

    def __init__(self, code, http=400, **data):
        super().__init__(code)
        self.code, self.status, self.data = code, http, data


def offered(config) -> bool:
    return settings.setting(config, "agent.guides") is True


def root_dir(config) -> Path:
    return state_dir(config) / DIR


def _path(config) -> str:
    return str(root_dir(config) / "index.json")


def _load(config) -> dict:
    return atomic_store.read_json(_path(config), json.loads(json.dumps(EMPTY)), forms.GUIDES)


def _finish(row, status, now, why=None) -> None:
    """A guide is over: what the agent wrote goes with it, for nothing reads it any more."""
    row.update(status=status, why=why or WHY.get(status), decided_ts=now, title="", steps=[])


def _withdrawn(config, row) -> "str | None":
    """Why the agent may not have this guide shown now, or None: guides are off, the grant or the dataset is not its own any more, another file
    lies at the dataset's place, or somebody paused it. The stores are asked first, then the dataset."""
    data = store.read(config)
    grant = data["grants"].get(row["grant"])
    if not offered(config) or grant is None or grant["paused"] or data["paused"].get(row["user"], False):
        return WHY["withdrawn"]
    lost = proposals._lost(config, row)
    if lost:
        return WHY["withdrawn"] if lost == "grant" else lost.ended
    return None


def _sweep(config, data, now, user) -> None:
    """The clock for every row; the agents' access for the rows of ``user``, whose page or agent asks."""
    for gid, row in list(data["guides"].items()):
        if row["status"] in (WAITING, RUNNING):
            if row["expires_ts"] <= now:
                _finish(row, "expired", now)
            elif row["user"] == user:
                try:
                    why = _withdrawn(config, row)
                except OSError:         # a disk that does not say withdraws nothing, and keeps nobody else's row from being asked
                    continue
                if why:
                    _finish(row, "withdrawn", now, why)
        elif now - row["created_ts"] >= KEEP_S:
            del data["guides"][gid]


def update(config, user, mutate):
    """``mutate(data)`` under the store's lock, after the clock and every agent's access were applied. If it raises, nothing is written."""
    return outside.asked_outside(lambda: _update(config, user, mutate))


def _update(config, user, mutate):
    directory = root_dir(config)
    if not directory.exists():
        private_files.makedirs(directory)
        os.chmod(directory, 0o700)

    def run(data):
        _sweep(config, data, clock(), user)
        return mutate(data)
    return atomic_store.update_json(_path(config), run, default=json.loads(json.dumps(EMPTY)), form=forms.GUIDES)


def current(config, user) -> dict:
    """The rows as they are now; what the clock or an agent's access changed is written first. Creates nothing."""
    data = _load(config)
    probe = json.loads(json.dumps(data))
    with outside.ahead():       # every row's questions with no lock held, and the step takes its lock once
        _sweep(config, probe, clock(), user)
        if probe == data:
            return data
        update(config, user, lambda now: None)
    return _load(config)


def find(data, user, gid, grant=None) -> dict:
    """The user's own row (and the grant's, for an agent), or a 404: someone else's is as if it did not exist."""
    row = data["guides"].get(gid) if isinstance(gid, str) else None
    if row is None or row["user"] != user or (grant is not None and row["grant"] != grant):
        raise GuideError("not_found", 404)
    return row


def create(config, row) -> "str | None":
    """Keep a new guide. A waiting one of the same agent is superseded (its id is returned); one the user is following is not."""
    def add(data):
        now, replaced = clock(), None
        mine = [r for r in data["guides"].values() if r["user"] == row["user"]]
        for r in (r for r in mine if r["grant"] == row["grant"]):
            if r["status"] == RUNNING:
                raise GuideError("guide_running", 409)
            if r["status"] == WAITING:
                _finish(r, "superseded", now)
                replaced = r["id"]
        for old in sorted((r for r in mine if r["status"] in ENDED), key=lambda r: r["created_ts"])[:max(0, len(mine) + 1 - KEEP_PER_USER)]:
            del data["guides"][old["id"]]
        data["guides"][row["id"]] = row
        return replaced
    return update(config, row["user"], add)


def withdraw(config, user, grant, gid) -> None:
    """End a guide whose agent was not told that it was made."""
    def run(data):
        row = data["guides"].get(gid)
        if row is not None and row["grant"] == grant and row["status"] == WAITING:
            _finish(row, "withdrawn", clock(), NOT_TOLD)
    update(config, user, run)


NOT_TOLD = "What its agent may do changed while it was made."


def _waiting(data, user, gid) -> dict:
    row = find(data, user, gid)
    if row["status"] != WAITING:
        raise GuideError("not_waiting", 409, status=row["status"])
    return row


def start(config, user, gid, page, opened, here=False) -> dict:
    """The user started the guide in ``page``, which has the dataset ``opened``: the guide's own, or nothing starts, unless they pressed Start
    here (``here``). The agent is not told which. One guide at a time in one page."""
    def run(data):
        row = _waiting(data, user, gid)
        if not (here and opened) and not datasets.is_open(config, proposals._name(user), row["dataset"], opened):
            raise GuideError("other_dataset", 409, next=NOT_OPEN)
        if any(r["status"] == RUNNING and r["user"] == user and r["page"] == page for r in data["guides"].values()):
            raise GuideError("one_at_a_time", 409)
        row.update(status=RUNNING, page=page, expires_ts=clock() + EXPIRES_S)
        return dict(row)
    return update(config, user, run)


def decline(config, user, gid) -> dict:
    def run(data):
        row = _waiting(data, user, gid)
        _finish(row, "declined", clock())
        return dict(row)
    return update(config, user, run)


def end(config, user, gid, page, done) -> dict:
    """The page that runs the guide closed it. A guide that is over already stays as it is."""
    def run(data):
        row = find(data, user, gid)
        if row["status"] == RUNNING and row["page"] == page:
            _finish(row, "done" if done else "ended", clock())
        return dict(row)
    return update(config, user, run)


def forget_user(config, user, which=None) -> None:
    """Remove the rows of ``user``, or those ``which(row)`` picks: the account they were made for is gone. Creates nothing."""
    def gone(data):
        return [gid for gid, row in data["guides"].items() if row["user"] == user and (which is None or which(row))]
    if not os.path.exists(_path(config)) or not gone(_load(config)):
        return

    def run(data):
        for gid in gone(data):
            del data["guides"][gid]
    update(config, user, run)


def cards(config, user) -> list:
    """``state.guides``: what waits for the user and what a page of theirs shows, oldest first."""
    if not offered(config):
        return []
    rows = [r for r in current(config, user)["guides"].values() if r["user"] == user and r["status"] in (WAITING, RUNNING)]
    return [{"id": r["id"], "grant": r["grant"], "agent": grants.shown(r["agent"]), "dataset": r["dataset"], "title": r["title"], "steps": r["steps"],
             "status": r["status"], "page": r["page"], "created": iso(r["created_ts"]), "expires": iso(r["expires_ts"])}
            for r in sorted(rows, key=lambda r: (r["created_ts"], r["id"]))]


def told(row) -> dict:
    """What the agent hears of its own guide: its state, and not which step the user is at."""
    return {"guide": row["id"], "dataset": row["dataset"], "status": row["status"], "created": iso(row["created_ts"]),
            "expires": iso(row["expires_ts"]), "why": row["why"], "next": NEXT[row["status"]]}
