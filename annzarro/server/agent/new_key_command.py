"""``annzarro agent new-key [--now]``: what it does in the state directory, whether or not AnnZarro runs, and what it says."""
from __future__ import annotations

from datetime import datetime

from . import grants, identity, instance, key_change

NOT_HERE = "No AnnZarro with agent connections has run with the state directory {folder}, so there is no key to change."
ANNOUNCED = ("AnnZarro's next key is {key}. It takes over on {day}. Agents that connect before then learn it by themselves, and no agent has to be "
             "connected again.")
REPLACED = ("AnnZarro has a new key: {key}. {ended} The pages that were open are locked; `annzarro agent unlock` gives a key for one. Every agent has to "
            "be connected again. Make a new backup of {folder} if you keep one: an older one holds the old key.")


class Refused(Exception):
    pass


def run(config, at_once) -> str:
    folder = instance.state_dir(config)
    if instance._read(folder / instance.FILE_NAME) is None:
        raise Refused(NOT_HERE.format(folder=folder))
    name = instance.instance_id(config)
    try:
        if not at_once:
            key, begins = key_change.announce(config, name)
            return ANNOUNCED.format(key=key, day=datetime.fromtimestamp(begins).astimezone().strftime("%Y-%m-%d at %H:%M"))
        changed = key_change.now(config, name)
    except identity.IdentityError as error:
        raise Refused(str(error)) from None
    except (OSError, ValueError, key_change.atomic_store.LockTimeout) as error:
        raise Refused(f"The key was not changed: {error}") from None
    key_change.tell(config, changed, grants.OWNER, via="command")
    count = len(changed.ended)
    ended = "No agent was connected." if not count else f"{count} agent{'' if count == 1 else 's'} or request{'' if count == 1 else 's'} ended."
    return REPLACED.format(key=changed.fingerprint, ended=ended, folder=folder)
