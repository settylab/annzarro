"""AnnZarro gets another key (contract 0.10.0, 5.4 and 5.5).

**Announced** (:func:`announce`): a next key is made now and takes over in 8 days. Agents learn it inside connections they already trust
(``hello``, and a header on every answer), so nobody connects again. From its day on every reader goes by it (``identity.standing``);
:func:`settle` writes that down, for whichever process sees it first.

**At once** (:func:`now`): for files that somebody may have copied. The order is fixed, because several files change: the run secret, so that
the copied one opens nothing more; the owner's pages, every agent and every invitation; then the key. Stopped in between, the first part
holds, and done again it is completed. All of it is under the run file's lock, so two of them follow each other.

**Lock order:** the run file's lock first, then any other. No code takes the run file's lock while it holds another.
"""
from __future__ import annotations

import logging
import os
import secrets
import shutil
import stat
from typing import NamedTuple

from annzarro.agent import next_key
from annzarro.server import atomic_store

from . import identity, owner

logger = logging.getLogger(__name__)


class Changed(NamedTuple):
    fingerprint: str
    ended: list             # the rows of the store that ended


#: every way in which a file of AnnZarro's own may refuse
FAILURES = (identity.IdentityError, OSError, ValueError, atomic_store.LockTimeout)


# ---- a next key ---------------------------------------------------------------------------------------------------------------------

def announce(config, instance):
    """``(fingerprint, from)`` of the next key: the one that is announced already, else a new one. Raises ``identity.IdentityError``."""
    settle(config, instance)

    def step(folder):
        with _held(folder):
            record = _record(folder)
            now = identity.standing(record, identity.clock())
            if now.next:
                return now.next
            name = identity._new_key(folder)
            identity._frame(folder, name, instance)
            identity.know(config, name)
            coming = (name, int(identity.clock()) + identity.ANNOUNCED_S)          # whole seconds: written down it is never later, and so never too far ahead
            identity.write_record(folder, now.current, record["made"], coming, now.issuers)
            return coming
    return identity._in_folder(config, step, make=False)


def announced(config):
    """The ``NextKey`` that agents are told, or None."""
    try:
        found = identity.next_public(config, identity.look(config))
    except FAILURES:
        return None
    return found and next_key.NextKey(*found)


def follow(config, instance) -> None:
    """For who answers requests: :func:`settle` where the clock has brought something. Otherwise one look at a file."""
    try:
        due = identity.due(config)
    except FAILURES:
        return
    if due:
        settle_or_say(config, instance)


def settle_or_say(config, instance) -> None:
    """Readers go by the clock, so nothing waits for what could not be written."""
    try:
        settle(config, instance)
    except FAILURES as error:
        logger.warning("Agents: the change of AnnZarro's key could not be written down: %s", error)


def settle(config, instance) -> None:
    """Write down what the clock has brought: an announced key whose day has come is the current one, and an issuer whose time is over goes.
    The key before it is deleted, since nothing signs with it any more, and not served again if it is put back. Then the run file names the
    current key. A folder that holds a key this start does not serve is left alone (``identity.IdentityError``)."""
    def step(folder):
        with _held(folder):
            record = _record(folder)
            now = identity.standing(record, identity.clock())
            identity._see_that_it_is_known(config, now.current)
            if now != _as_written(record):
                identity._frame(folder, now.current, instance)
                if now.current != record["current"]:
                    identity.forget(config, record["current"])      # before the record: stopped in between, it is done again
                made = record["made"] if now.current == record["current"] else record["next"]["from"]
                identity.write_record(folder, now.current, made, now.next, now.issuers)
            _sweep(folder, now)
    identity._in_folder(config, step, make=False)
    _name_in_run_file(config, instance)


def _held(folder):
    return atomic_store.locked(str(folder / identity.RECORD_FILE))


def _record(folder):
    record = identity._record(folder)
    if record is None:
        raise identity._no_key(folder)
    return record


def _as_written(record):
    """The record as if no time had passed."""
    return identity.standing(record, 0)


def _sweep(folder, now) -> None:
    """Delete what no longer serves: the private keys but the current and the next, and the certificates but these and the issuers'."""
    used = {now.current, *(now.next[:1] if now.next else ())}
    framed = used | {name for name, _ in now.issuers}
    for name in os.listdir(folder):
        stem, kind = os.path.splitext(name)
        if not name.startswith(".") and (kind == ".key" and stem not in used or kind == ".crt" and stem not in framed):
            try:
                os.unlink(folder / name)
            except OSError as error:
                logger.warning("Agents: %s could not be removed: %s", folder / name, type(error).__name__)


# ---- the run file -------------------------------------------------------------------------------------------------------------------

def _name_in_run_file(config, instance) -> None:
    """The run file names the current key, where it names one."""
    path = owner.run_file(config, instance)
    if not path.exists():
        return
    with atomic_store.locked(str(path)):
        _rewrite(config, instance, {})


def _rewrite(config, instance, change) -> None:
    """Under its lock. The key is read here, so that of several writers the last one writes the newest."""
    run = owner.read_run(config, instance)
    if run is None:
        return
    new = {**run, **change}
    if "server_key" in run:
        new["server_key"] = identity.look(config).current if not change else run["server_key"]
    if new != run:
        atomic_store.write_json(str(owner.run_file(config, instance)), new, mode=0o600)


# ---- a new key at once ----------------------------------------------------------------------------------------------------------------

def now(config, instance) -> Changed:
    """A new key, and nothing that was given under the old one is left. Raises ``identity.IdentityError`` with the sentence."""
    problem = owner.prepare_run_dir(config)
    if problem:
        raise identity.IdentityError(problem)
    from . import levels
    try:
        with atomic_store.locked(str(owner.run_file(config, instance))):
            _rewrite(config, instance, {"secret": secrets.token_hex(32)})       # first: who holds the old one makes no key after this
            ended = levels.new_key(config)
            name = _replace(config, instance)
            ended += levels.new_key(config)         # what a signed-in user pasted in between was for the key before
            _rewrite(config, instance, {})
    except atomic_store.LockTimeout:
        raise identity.IdentityError(owner.Problem("another program holds AnnZarro's files", advice="Try again")) from None
    except (OSError, ValueError) as error:
        logger.warning("Agents: the new key could not be completed: %s", error)
        raise identity.IdentityError(owner.Problem("AnnZarro could not write its files", advice="AnnZarro's log says why. Then ask for the new "
                                                                                               "key again")) from None
    logger.warning("Agents: AnnZarro has a new key, %s. Every agent has to be connected again.", name)
    return Changed(name, ended)


def tell(config, changed, presser, address=None, via="web") -> None:
    """Clear what the ended agents left, and record the change for the one who asked and for every user who had an agent. The change itself
    is done: nothing here may make it look undone."""
    from . import activity, proposals, render_routes, views
    of_user = {}
    for row in changed.ended:
        of_user.setdefault(row["user"], row)
    try:
        views.drop_all(config)
        for row in changed.ended:
            proposals.end_for_grant(config, row["id"])
        for user in of_user:
            render_routes.stop_drawings(config, user)
        for user in {presser, *of_user}:
            row = of_user.get(user) if user != presser else None
            activity.record(config, user=user, text="AnnZarro has a new key. Every agent has to be connected again.", action="agent.new_key",
                            grant=row and row["id"], via=via, address=address, actor=presser.removeprefix("user:"),
                            detail={"server_key": changed.fingerprint})
    except FAILURES as error:
        logger.warning("Agents: the new key is in use, but not all of it could be recorded: %s", error)


def _replace(config, instance) -> str:
    """A new key is the current one, with no issuer beside it. This works where a start refuses the folder, whatever is wrong with it."""
    folder = identity.directory(config)
    if not _usable(folder):
        _put_aside(folder)

    def step(folder):
        with _held(folder):
            identity._remove_unfinished(folder)
            name = identity._new_key(folder)
            identity._frame(folder, name, instance)
            identity.know(config, name)                 # before the record: no worker may meet a key it does not know
            identity._make_current(folder, name)
            identity.know(config, name, only=True)      # the old one is not served again, whoever puts it back
            _sweep(folder, identity.standing(_record(folder), identity.clock()))
            return name
    return identity._in_folder(config, step, make=True)


def _usable(folder) -> bool:
    """Whether the folder and all in it are the user's own files, closed to others. A missing folder is."""
    try:
        if not identity._there(folder, stat.S_ISDIR):
            return True
        for name in os.listdir(folder):
            identity._there(folder / name)
        return True
    except (identity.IdentityError, OSError):
        return False


def _put_aside(folder) -> None:
    """Out of the way, and deleted where that is allowed: no key in it is used again."""
    if folder.is_symlink() or not folder.is_dir():
        os.unlink(folder)               # the link, not what it points to
        return
    aside = folder.with_name(f"{folder.name}.old-{secrets.token_hex(4)}")
    os.rename(folder, aside)
    shutil.rmtree(aside, ignore_errors=True)
    if aside.exists():
        logger.warning("Agents: the folder of the old key could not be deleted and is %s now. Nothing uses it.", aside)
