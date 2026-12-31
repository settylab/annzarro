"""The store of agents' proposals and their states (M3 contract sections 4.2 to 4.4).

``<state_dir>/agent-proposals/index.json``  one row per proposal (``proposal_form.row``), 0600
``<state_dir>/agent-proposals/<id>.json``   its document (the canonical text), the check's findings and, for a stored set, the ``pairs`` of its
                                            withheld form (``told.make``), 0600

Every change of state is one locked step that reads the row again, so that of two pages the first decision wins and the other is told
the state it lost to. What the clock does (expiry, the end of a review, the age of documents and rows) is applied by whoever reads;
what ended an agent's access is applied by :func:`stop_ended` and, at the events that have one, by :func:`end_for_grant`.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from annzarro.server import atomic_store

from . import activity, datasets, forms, grants, levels, outside, proposal_form as form, store, table_filters, tokens, views
from .instance import state_dir
from annzarro.utils import private_files

DIR = "agent-proposals"
INDEX = "index.json"
EMPTY = {"version": 1, "proposals": {}}
MAX_PER_USER = 50
MAX_WAITING = 3                      # chosen: of one agent, all its datasets together; few enough for the user to read
USER_BYTES = 16 * 1024 * 1024        # chosen (contract 4.2)
DOCUMENT_KEEP_S = 24 * 3600
OPENING_S = 60                       # chosen: how long a page may take to say what became of a proposal it applies unasked
ROW_KEEP_S = 7 * 24 * 3600           # chosen (contract 4.2)

clock = grants.clock


class ProposalError(Exception):
    """A refusal with an ``error`` code, an HTTP status and further fields of the answer."""

    def __init__(self, code, http=400, **data):      # ``data`` may hold the proposal's own ``status``
        super().__init__(code)
        self.code, self.status, self.data = code, http, data


def root_dir(config) -> Path:
    return state_dir(config) / DIR


def _path(config) -> str:
    return str(root_dir(config) / INDEX)


def _load(config) -> dict:
    return atomic_store.read_json(_path(config), json.loads(json.dumps(EMPTY)), forms.PROPOSALS)


def _finish(row, status, why, now, applied=None):
    row.update(status=status, why=why, decided_ts=now, reviewing_until=None, applied=applied)


def sweep(data, now, dropped):
    """What time did to every row. ``dropped`` collects the ids whose document goes."""
    for pid, row in list(data["proposals"].items()):
        if row["status"] == form.PENDING and row["expires_ts"] <= now:
            _finish(row, "expired", form.WHY_EXPIRED, now)
        elif row["status"] == form.PENDING and row["reviewing_until"] is not None and row["reviewing_until"] <= now:
            row["reviewing_until"] = None
        if row["status"] == form.PENDING:
            continue
        if now - row["created_ts"] >= ROW_KEEP_S:
            del data["proposals"][pid]
            dropped.append(pid)
        elif row["bytes"] and now - row["created_ts"] >= DOCUMENT_KEEP_S:
            row["bytes"] = 0
            dropped.append(pid)


def _remove_documents(config, ids):
    for pid in ids:
        (root_dir(config) / f"{pid}.json").unlink(missing_ok=True)


def read(config) -> dict:
    """The store as it is now: when time changed anything, the change is written under the lock first. Creates nothing."""
    data = _load(config)
    probe = json.loads(json.dumps(data))
    sweep(probe, clock(), [])
    if probe == data:
        return data
    update(config, lambda current: None)
    return _load(config)


def update(config, mutate):
    """``mutate(data)`` under the store's lock, after :func:`sweep`. If it raises, nothing is written. No dataset's disk is asked while
    the lock is held (:mod:`.outside`)."""
    return outside.asked_outside(lambda: _update(config, mutate))


def _update(config, mutate):
    directory = root_dir(config)
    if not directory.exists():
        private_files.makedirs(directory)
        os.chmod(directory, 0o700)
    dropped = []

    def run(data):
        sweep(data, clock(), dropped)
        return mutate(data)
    result = atomic_store.update_json(_path(config), run, default=json.loads(json.dumps(EMPTY)), form=forms.PROPOSALS)
    _remove_documents(config, dropped)          # only after the rows that no longer name them are written
    return result


def stamp(config, user):
    """For the state's ``ETag``, the user's own rows: an expiry or a lapsed review must change it, so the clock is applied first."""
    return [row for row in read(config)["proposals"].values() if row["user"] == user]


def find(data, user, pid, grant=None) -> dict:
    """The user's own row (and the grant's, for an agent), or a 404: someone else's is as if it did not exist."""
    row = data["proposals"].get(pid) if isinstance(pid, str) else None
    if row is None or row["user"] != user or (grant is not None and row["grant"] != grant):
        raise ProposalError("not_found", 404)
    return row


def pending(config, user) -> list:
    """The user's pending rows, oldest first."""
    return sorted((r for r in read(config)["proposals"].values() if r["user"] == user and r["status"] == form.PENDING),
                  key=lambda r: (r["created_ts"], r["id"]))


def document_of(config, pid) -> tuple:
    """``(text, findings)`` of a proposal, or ``(None, [])`` once its document is gone."""
    held = atomic_store.read_json(str(root_dir(config) / f"{pid}.json"), None)
    return (held["document"], held["findings"]) if held else (None, [])


def _size(row) -> int:
    """What one proposal holds on disk: its document and its row in the index, results included."""
    return row["bytes"] + len(json.dumps(row, ensure_ascii=False).encode("utf-8"))


def _trim(ended, total, dropped) -> int:
    """Take the documents and results of the ``ended`` rows, oldest first, until ``total`` is within the budget; the new total."""
    for old in ended:
        if total <= USER_BYTES:
            break
        before = _size(old)
        if old["bytes"]:
            dropped.append(old["id"])
        old["bytes"], old["results"] = 0, {}
        total -= before - _size(old)
    return total


def _make_room(data, new, dropped):
    """The bounds of one user (contract 4.2): 50 rows and 16 MiB, documents and index rows together. The oldest ended go first."""
    mine = sorted((r for r in data["proposals"].values() if r["user"] == new["user"]), key=lambda r: r["created_ts"])
    ended = [r for r in mine if r["status"] != form.PENDING]
    while len(mine) >= MAX_PER_USER:
        if not ended:
            raise ProposalError("too_many_pending", 429)
        old = ended.pop(0)
        mine.remove(old)
        del data["proposals"][old["id"]]
        dropped.append(old["id"])
    if _trim(ended, sum(map(_size, mine)) + _size(new), dropped) > USER_BYTES:
        raise ProposalError("store_full", 429)


def create(config, row, text, findings) -> list:
    """Keep a new pending proposal beside those of its agent that wait already, whose ids are returned, oldest first. None is replaced:
    with ``MAX_WAITING`` of them nothing is kept (``proposals_waiting``)."""
    directory = root_dir(config)
    if not directory.exists():
        private_files.makedirs(directory)
        os.chmod(directory, 0o700)
    path = directory / f"{row['id']}.json"
    # on disk before any page can see the row; the index, read at every step, keeps only the panels' names as told
    withheld = row["withheld"] and dict(row["withheld"])
    atomic_store.write_json(str(path), {"document": text, "findings": findings, "pairs": withheld.pop("pairs") if withheld else None})
    dropped = []

    def add(data):
        dropped.clear()     # a step may run more than once (outside.py)
        mine = [r for r in data["proposals"].values() if r["user"] == row["user"] and r["grant"] == row["grant"] and r["status"] == form.PENDING]
        waiting = [r["id"] for r in sorted(mine, key=lambda r: (r["created_ts"], r["id"]))]
        if len(waiting) >= MAX_WAITING:
            raise ProposalError("proposals_waiting", 409, waiting=waiting)
        _make_room(data, row, dropped)
        data["proposals"][row["id"]] = {**row, "withheld": withheld}
        return waiting
    try:
        waiting = update(config, add)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    _remove_documents(config, dropped)
    return waiting


def forget_user(config, user, which=None) -> None:
    """Remove the rows and documents of ``user``, or those ``which(row)`` picks: the account they were made for is gone. Creates
    nothing, and writes nothing when there is none."""
    def mine(data):
        return [pid for pid, row in data["proposals"].items() if row["user"] == user and (which is None or which(row))]
    if not os.path.exists(_path(config)) or not mine(_load(config)):
        return

    def run(data):
        gone = mine(data)
        for pid in gone:
            del data["proposals"][pid]
        return gone
    _remove_documents(config, update(config, run))


# ---- access that ended ------------------------------------------------------------------------------------------------------------

def _name(user):
    return user[5:] if user.startswith("user:") else None


def _lost(config, row):
    """``"grant"`` when the row's grant may no longer propose, why its agent may not use the dataset (``datasets.Refused``), or None. A
    pause is neither: a pending card is the user's to decide."""
    grant = store.read(config)["grants"].get(row["grant"])
    if (grant is None or grant["user"] != row["user"] or grant["status"] != "allowed" or not grants.live(grant, grants.clock())
            or not tokens.account_current(config, row["user"], grant.get("account"))):
        return "grant"
    name = _name(row["user"])
    return datasets.refusal(config, name, grant, row["dataset"], kept=True) or datasets.moved(config, name, row)


def _end_lost(row, lost) -> None:
    _finish(row, "withdrawn", form.WHY_ACCESS if lost == "grant" else lost.ended, clock())


def _record_lost(config, row, lost) -> None:
    """The user's record of a proposal that ended with its dataset: no decision of theirs tells them of it. The end of a grant has its own."""
    if lost != "grant":
        activity.record(config, user=row["user"], **activity.about(config, row["user"], lost.record, row["dataset"], agent=row["agent"]),
                        action="agent.proposal_ended", grant=row["grant"], agent=row["agent"],
                        detail={"proposal": row["id"], "dataset": datasets.audited(row["dataset"]), "why": lost.ended})


def _withdraw_where(config, lost_of) -> None:
    """Withdraw each pending proposal for which ``lost_of(row)`` gives a reason (as :func:`_lost`)."""
    def asked(row):
        try:
            return lost_of(row)
        except OSError:             # a disk that does not say withdraws nothing, and keeps nobody else's row from being asked
            return None

    def due(data):
        return [(r, lost) for r, lost in ((r, asked(r)) for r in data["proposals"].values() if r["status"] == form.PENDING) if lost]

    def run(data):
        ended = due(data)
        for row, lost in ended:
            _end_lost(row, lost)
        return [(dict(row), lost) for row, lost in ended]
    with outside.ahead():       # every row's questions with no lock held, and the step takes its lock once
        ended = update(config, run) if due(read(config)) else []
    for row, lost in ended:
        _record_lost(config, row, lost)


def end_for_grant(config, gid) -> None:
    """The pending proposals of grant ``gid`` are withdrawn: Revoke, Deny, ``DELETE /mcp``, the administrator's revoke."""
    _withdraw_where(config, lambda row: "grant" if row["grant"] == gid else None)


def stop_ended(config, user) -> None:
    """Withdraw the user's pending proposals whose agent's access ended without an event of its own (expiry, a dataset taken away, a name
    that came to mean two)."""
    _withdraw_where(config, lambda row: _lost(config, row) if row["user"] == user else None)


# ---- decisions --------------------------------------------------------------------------------------------------------------------

OPEN_CHANGED = "The open dataset changed, so nothing was done. Choose again on the card."
OPENING = "A page is opening this proposal just now, so nothing was done. Try again in a minute."


def _opened_by(row):
    """The page that is applying ``row`` unasked now, or None."""
    mark = row.get("opening")
    return mark["page"] if mark and mark["until"] > clock() else None


def _need_undecided(row) -> None:
    if row["status"] != form.PENDING:
        raise ProposalError("not_pending", 409, status=row["status"])
    if _opened_by(row):
        raise ProposalError("not_pending", 409, status=form.PENDING, next=OPENING)
    row.pop("opening", None)


def _on_its_dataset(config, row, opened) -> bool:
    """Whether what a page has open, or reports of, is the dataset of the proposal."""
    return datasets.is_open(config, _name(row["user"]), row["dataset"], opened)


def accept(config, user, pid, sha256, page, auto=False, filters=None, opened=None, here=False, names_compared=False) -> dict:
    """One locked step: pending and not being opened by a page, the same document, the grant and the dataset still the agent's, that dataset the one the page has open
    (``opened``), and, unasked, the level. ``here``: the user adds it to the open dataset, which is another one; the row is then ``closed``, as by a
    Decline there (:func:`decline`). Unasked, the row stays pending until ``page`` says what became of it (:func:`opened`). ``names_compared``: the page looked whether it changes a name
    given by hand; one that does not say so (an older page still open) gets a no. Returns the row, with what it changes of the tables' ``filters`` the page has (:mod:`.table_filters`; none for a
    press); ``ProposalError`` otherwise."""
    text = document_of(config, pid)[0]
    document = json.loads(text) if text else {}

    def unseen(row):
        """The tables whose filter the agent has not seen, or None. A page that does not say what it has gets a no."""
        if row["mode"] == "add":
            return None
        if filters is None:
            return []
        seen = views.seen(config, user, page, row["grant"], lambda kept: _on_its_dataset(config, row, kept))
        return table_filters.unseen(filters, table_filters.changes(filters, document), seen) or None

    def run(data):
        row = find(data, user, pid)
        _need_undecided(row)
        if sha256 != row["sha256"]:
            raise ProposalError("hash_mismatch", 409)
        lost = _lost(config, row)
        grant = store.read(config)["grants"].get(row["grant"]) if auto and not lost else None
        if auto and not lost and grant is None:          # gone between the two reads
            lost = "grant"
        if lost:
            _end_lost(row, lost)
            return dict(row), lost
        if not opened or _on_its_dataset(config, row, opened) == here:
            raise ProposalError("other_dataset", 409, next=OPEN_CHANGED)
        if here:
            _finish(row, "closed", None, clock())
            return dict(row), None
        if auto:
            may, why = levels.may_apply(config, grant, dict(row), page)
            if not may:
                raise ProposalError("level", 403, why=why)
            if not names_compared:
                raise ProposalError("level", 403, why="names_not_compared")
            tables = unseen(row)
            if tables is not None:                        # only the user takes away a filter its agent does not know
                row.update(why=form.WHY_FILTER_UNSEEN, unseen_filters=tables)
                return dict(row), "filter_unseen"
            until = clock() + OPENING_S
            row.update(opening={"page": page, "until": until}, expires_ts=max(row["expires_ts"], until))
            return dict(row), None
        _finish(row, "accepted", None, clock(), applied="by_user")
        return dict(row), None
    with outside.ahead():       # what the step asks of this row, asked anew for this accept with no lock held
        asked = read(config)["proposals"].get(pid)
        if asked is not None and asked["user"] == user:
            _lost(config, asked)
            if opened:
                _on_its_dataset(config, asked, opened)
        row, lost = update(config, run)
    if lost == "grant":
        raise ProposalError("not_pending", 409, status="withdrawn")
    if lost == "filter_unseen":
        raise ProposalError("level", 403, why=lost)
    if lost:
        _record_lost(config, row, lost)
        raise ProposalError("not_in_scope", 409, **lost.for_page)
    if not here and not auto:
        _knows_its_filters(config, user, page, row)
    return {**row, "filters": table_filters.changes(filters, document) if auto and filters is not None and row["mode"] != "add" else []}


def _knows_its_filters(config, user, page, row) -> None:
    """The set of ``row`` is on ``page``: its agent has seen the filters it holds."""
    text = document_of(config, row["id"])[0]
    views.handed(config, user, page, row["grant"], table_filters.of_document(json.loads(text)) if text else {})


def opened(config, user, pid, upload):
    """What ``page`` says of a proposal it was allowed to apply unasked. On screen: the row is ``accepted``, also where its agent lost its access,
    the user declined it in another page or the time ran out meanwhile. Not opened: it waits for the user again. Returns the row, or None where the page applies nothing of the kind."""
    def run(data):
        row = find(data, user, pid)
        mark = row.get("opening")
        if not mark or mark["page"] != upload["page"] or upload["sha256"] != row["sha256"] or upload["phase"] == "preview":
            return None
        if upload["phase"] == "accepted":
            if not _on_its_dataset(config, row, upload["dataset"]):
                return None
            _finish(row, "accepted", None, clock(), applied="unasked")
        del row["opening"]
        return dict(row)
    row = update(config, run)
    if row and row["status"] == "accepted":
        _knows_its_filters(config, user, upload["page"], row)
    return row


def decline(config, user, pid, opened=None) -> dict:
    """``declined`` with the proposal's own dataset open. With another (or none, or none named) the row is ``closed``, as by "Add to this dataset":
    what became of it there is not the agent's to know, and a plain no would tell the two apart. The user's no counts at once, also while a page is
    opening the proposal: where it is on screen all the same, ``opened`` says so."""
    def run(data):
        row = find(data, user, pid)
        if row["status"] != form.PENDING:
            raise ProposalError("not_pending", 409, status=row["status"])
        _finish(row, "declined" if _on_its_dataset(config, row, opened) else "closed", None, clock())
        return dict(row)
    return update(config, run)


def withdraw(config, user, gid, pid) -> dict:
    """The agent's own withdrawal; a proposal that is no longer pending, or that a page is opening, is returned as it is."""
    def run(data):
        row = find(data, user, pid, gid)
        if row["status"] == form.PENDING and not _opened_by(row):
            row.pop("opening", None)
            _finish(row, "withdrawn", form.WHY_WITHDRAWN, clock())
        return dict(row)
    return update(config, run)


def result(config, user, pid, upload) -> bool:
    """Keep what the page says of the proposal (``upload``: ``proposal_form.result_body``). False when it has ended: the page has
    nothing to repair. False too when it was read on another dataset than the proposal's (``upload["dataset"]``), and when what the page
    reports does not fit the user's budget: the review mark is set all the same then.

    The pairs are used as they were stored, also where the user was restricted since (a drawing's are not: ``renders._withheld_now``). That is safe
    only because such a page shows nothing of the proposal: the reply cuts the document, its hash is then another one, and the page refuses it
    (``proposal-check.js``). Whoever lets a page take it anyway has to bring the pairs to what that page is given."""
    dropped = []
    now_kept = find(read(config), user, pid)
    held = atomic_store.read_json(str(root_dir(config) / f"{pid}.json"), None) if now_kept.get("withheld") else None
    pairs = (held or {}).get("pairs")
    cut = form.own_result(now_kept, upload, pairs)      # before the lock: cutting paths looks at the disk, and nothing of it changes under it

    def run(data):
        dropped.clear()     # a step may run more than once (outside.py)
        row = find(data, user, pid)
        if upload["sha256"] != row["sha256"]:
            raise ProposalError("hash_mismatch", 409)
        phase, now = upload["phase"], clock()
        if not _on_its_dataset(config, row, upload["dataset"]):
            if phase != "discarded":
                return False                # what a page shows of another dataset is not this agent's to read
        if row["status"] != ("accepted" if phase == "accepted" else form.PENDING):
            return False
        if phase == "preview":
            row["reviewing_until"] = now + form.REVIEW_S
            row["expires_ts"] = max(row["expires_ts"], row["reviewing_until"])
        elif phase == "discarded":
            row["reviewing_until"] = None
        kept_of = cut if _on_its_dataset(config, row, upload["dataset"]) else form.own_result(row, {**upload, "panels": None, "subset": None}, pairs)
        row["results"][phase] = {"at": now, **kept_of}
        mine = sorted((r for r in data["proposals"].values() if r["user"] == user), key=lambda r: r["created_ts"])
        ended = [r for r in mine if r["status"] != form.PENDING and r["id"] != pid]
        if _trim(ended, sum(map(_size, mine)), dropped) > USER_BYTES:
            row["results"][phase] = {"at": now, "panels": None, "subset": None}
            return False
        return True
    kept = update(config, run)
    _remove_documents(config, dropped)
    return kept
