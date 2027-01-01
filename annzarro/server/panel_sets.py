"""
Where panel sets are kept
-------------------------

Panel sets are JSON files in one directory. :func:`directory` is the only place that decides
which; every route and admin page asks it.

1. ``server.panel_sets_dir`` set by the operator: that directory. When ``<data_dir>/sessions``
   also holds panel sets, the start-up log warns and points at ``annzarro panel-sets migrate``.
2. Not set, ``<data_dir>/sessions`` holds ``*.json`` and ``<state_dir>/panel-sets`` is absent or
   empty: **legacy mode**. The install keeps using ``<data_dir>/sessions`` until the operator
   copies the sets with ``annzarro panel-sets migrate``. Nothing moves by itself.
3. Otherwise ``<state_dir>/panel-sets``, created 0700 on the first save.

Once the new directory holds a file, rule 3 applies and rule 2 no longer can.

The data directory is looked at only where rule 2 may apply. Where one of the two folders gives no
answer, or an error, it is not known which rule holds: :func:`directory` raises :class:`NotKnown`,
and nothing is listed or saved, for a set saved in the wrong one would hide those of the other.
"""

import contextlib
import logging
import os
import shutil
from dataclasses import dataclass, replace
from functools import partial
from typing import List, Optional

from annzarro.server import disk_looks, session_store
from annzarro.utils import paths
from annzarro.utils import private_files
from annzarro.utils.real_place import lasting

logger = logging.getLogger(__name__)

LEGACY_NAME = "sessions"
EXPLICIT, LEGACY, STATE, UNKNOWN = "explicit", "legacy", "state", "unknown"


class NotKnown(session_store.Unsure):
    """Whether a folder holds panel sets is not known now, so neither is the folder they are kept in."""


@dataclass(frozen=True)
class Location:
    path: str
    mode: str                 # EXPLICIT, LEGACY or STATE; UNKNOWN only from resolve()
    new_path: str             # where the sets go once copied (state mode and the target of migrate)
    legacy_path: str          # <data_dir>/sessions
    note: Optional[str] = None


def legacy_dir(config) -> str:
    """``<data_dir>/sessions``, where panel sets lived before they had a directory of their own."""
    data_dir = config.get("data_dir") or paths.default_data_dir()
    return os.path.join(os.path.expanduser(str(data_dir)), LEGACY_NAME)


def holds_sets(directory: str) -> bool:
    """Whether ``directory`` holds at least one ``*.json`` file; :class:`NotKnown` where its disk does not say."""
    try:
        return disk_looks.ask("sets", directory, partial(_holds_sets, directory))
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as error:
        if lasting(error):          # such as a folder this account may not read
            return False
        raise NotKnown(error.errno, "it cannot be told whether the folder holds panel sets", directory) from error


def _holds_sets(directory):
    with os.scandir(directory) as it:
        return any(e.name.endswith(".json") and e.is_file() for e in it)


def _explicit(config) -> bool:
    """Whether the operator named ``panel_sets_dir`` (a derived default does not count)."""
    if not config.get("panel_sets_dir"):
        return False
    origin = (config.get("config_origins") or {}).get("server.panel_sets_dir")
    if origin is not None:
        return not str(origin).startswith("derived:")
    state = config.get("state_dir")
    return not state or os.path.abspath(os.path.expanduser(str(config["panel_sets_dir"]))) != \
        os.path.abspath(os.path.join(os.path.expanduser(str(state)), "panel-sets"))


def _new_dir(config) -> str:
    if config.get("panel_sets_dir"):
        return os.path.abspath(os.path.expanduser(str(config["panel_sets_dir"])))
    state = config.get("state_dir")
    if state:
        return os.path.join(os.path.abspath(os.path.expanduser(str(state))), "panel-sets")
    return str(paths.panel_sets_dir())


def resolve(config) -> Location:
    """The panel-sets directory for ``config`` (the flat server configuration), and why: for a report, so it says what is not known."""
    legacy, new = legacy_dir(config), _new_dir(config)
    try:
        location = _where(config)
        if location.mode == EXPLICIT and holds_sets(legacy) and os.path.realpath(legacy) != os.path.realpath(new):
            return replace(location, note=f"panel sets also exist in {legacy}; they are not used. "
                                          "Run `annzarro panel-sets migrate` to copy them to " + new)
        return location
    except NotKnown as error:
        return Location(new, EXPLICIT if _explicit(config) else UNKNOWN, new, legacy,
                        f"whether {error.filename} holds panel sets is not known now: its storage does not answer or gives an error")


def _where(config) -> Location:
    legacy, new = legacy_dir(config), _new_dir(config)
    if _explicit(config):
        return Location(new, EXPLICIT, new, legacy)
    if not holds_sets(new) and holds_sets(legacy):
        return Location(legacy, LEGACY, new, legacy,
                        f"panel sets are read from and saved to {legacy} (legacy location); "
                        f"run `annzarro panel-sets migrate` to copy them to {new}")
    return Location(new, STATE, new, legacy)


def directory(config) -> str:
    """The directory panel sets are read from and saved to; raises :class:`NotKnown`."""
    return _where(config).path


def is_legacy(config) -> bool:
    return _where(config).mode == LEGACY


def top_level_skip(config) -> tuple:
    """Folder names a listing of the data directory's top level leaves out: ``sessions`` while it
    holds panel-set files, whether they are still in use (legacy) or a copy left after
    ``annzarro panel-sets migrate``, or while nobody can say. Empty, or without ``*.json``, it lists like any folder."""
    try:
        return (LEGACY_NAME,) if holds_sets(legacy_dir(config)) else ()
    except NotKnown:
        return (LEGACY_NAME,)


def state_folders_in(config, folder, names=None) -> tuple:
    """Names in ``folder`` that are the state, panel-sets or cache directory, for a listing to
    leave out when one of them lies inside a data root and is not hidden by its name. ``names``: what the
    caller has listed of ``folder`` already, so that it is not listed again."""
    wanted = {os.path.realpath(p) for p in (
        config.get("state_dir") or paths.user_state_dir(),
        config.get("panel_sets_dir") or paths.panel_sets_dir(),
        config.get("cache_dir") or paths.cache_dir())}
    base = {os.path.basename(p) for p in wanted}
    try:
        names = os.listdir(folder) if names is None else names
    except OSError:
        return ()
    return tuple(n for n in names if n in base and os.path.realpath(os.path.join(folder, n)) in wanted)


def ensure(config) -> str:
    """:func:`directory`, created when absent (0700 in the state directory)."""
    location = _where(config)
    if location.mode == STATE:
        private_files.private_dir(location.path)
    elif not os.path.isdir(location.path):
        private_files.makedirs(location.path)          # a shared folder that is there already keeps its mode
    return location.path


def describe(config) -> dict:
    """What start-up, the admin Health page and ``annzarro paths`` report."""
    location = resolve(config)
    return {"path": location.path, "mode": location.mode, "legacy": location.mode == LEGACY,
            "note": location.note}


def log_startup(config) -> None:
    """Say once at start-up where panel sets live when that deserves a word."""
    location = resolve(config)
    if location.note:
        (logger.info if location.mode == LEGACY else logger.warning)(location.note)


# --- annzarro panel-sets migrate -------------------------------------------------------------

@dataclass
class MigrationReport:
    source: str
    target: str
    copied: List[str]
    identical: List[str]      # already there, byte for byte
    conflicts: List[str]      # a different file of that name exists in the target
    failed: List[str]
    dry_run: bool
    locked: bool = True

    @property
    def ok(self) -> bool:
        return not self.conflicts and not self.failed


def _same(a: str, b: str) -> bool:
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            ca, cb = fa.read(1 << 20), fb.read(1 << 20)
            if ca != cb:
                return False
            if not ca:
                return True


def migrate(config, dry_run=False) -> MigrationReport:
    """Copy every panel set of ``<data_dir>/sessions`` to the new directory.

    Each copy is compared byte for byte with its source. A file already in the target that
    differs is a conflict and stays as it is; nothing is overwritten and nothing, anywhere, is
    deleted. Running it again reports the same files as identical.
    """
    source, target = legacy_dir(config), _new_dir(config)
    report = MigrationReport(source, target, [], [], [], [], dry_run)
    if os.path.realpath(source) == os.path.realpath(target):
        raise ValueError(f"panel_sets_dir is {source} itself; there is nothing to copy")
    if not os.path.isdir(source):
        return report
    names = sorted(n for n in os.listdir(source)
                   if n.endswith(".json") and os.path.isfile(os.path.join(source, n)))
    with contextlib.ExitStack() as stack:
        # Take the lock a server saves under, but never create its file in the data directory:
        # without one no server has saved here, so there is nobody to wait for.
        if os.path.exists(os.path.join(source, ".lock.lock")):
            try:
                stack.enter_context(session_store.locked(source))
            except PermissionError:       # a read-only data directory cannot take the lock
                report.locked = False
        if not dry_run and names:
            private_files.makedirs(target)
            try:
                os.chmod(target, 0o700)
            except OSError:
                pass
        for name in names:
            src, dst = os.path.join(source, name), os.path.join(target, name)
            if os.path.lexists(dst):
                (report.identical if os.path.isfile(dst) and _same(src, dst) else report.conflicts).append(name)
            elif dry_run:
                report.copied.append(name)
            else:
                try:
                    shutil.copy2(src, dst)
                    if private_files.closed(target):
                        private_files.tighten(dst)
                    if not _same(src, dst):
                        os.unlink(dst)       # our own half-copy, never the source
                        raise OSError("copy differs from the original")
                    report.copied.append(name)
                except OSError as e:
                    logger.warning("Panel set %s was not copied: %s", name, e)
                    report.failed.append(name)
    return report
