"""The view that comes with a share link: how the owner's page looked, for the guest's page to open with.

It is cleaned when the link is made, as a panel set stored in a dataset is: only the keys the page knows, without the places it names and without what
is the owner's to give. The cells shown stay as they are. A view in which a folder's path is left, in a title or a condition, is refused: taking a
condition out would show other cells."""
from __future__ import annotations

import json
import os
import re
import urllib.parse

from annzarro.agent.schema import drop_user_keys
from annzarro.core.dataset_panel_sets import _view_of

from . import atomic_store, confinement

#: chosen: the longest view a link keeps, as JSON
MAX_BYTES = 512 * 1024


class ViewError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def folder(config) -> str:
    from .agent.instance import state_dir
    return str(state_dir(config) / "share-views")


def _file(config, lid) -> str:
    return os.path.join(folder(config), f"{lid}.json")


#: A path from the root of a computer: two parts after a slash that begins a word (not the "/" of a unit, a gene or an address, nor a place in the
#: dataset), a Windows drive or share, or a file address
_PLACE = re.compile(r"""(?:^|[\s"'`(\[{<>=,;:|])/(?!(?:X|obs|obsm|varm|obsp|varp|layers|uns)/|var/[^/\s]+(?!\S)|raw/(?:X|varm?)(?![^/\s]))[^/\s]+/[^/\s]|(?<![A-Za-z])[A-Za-z]:(?:\\|/[^/\s]+/)
                        |\\\\[^\\\s]+\\|\bfile:/""", re.IGNORECASE | re.VERBOSE)


def _spellings(text):
    """``text`` as it stands and as it reads once the escapes of an address and of JSON are undone."""
    for _ in range(3):
        yield text
        text = urllib.parse.unquote(text).replace("\\/", "/")
    yield text


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, inner in value.items():
            yield str(key)
            yield from _texts(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _texts(inner)


def cleaned(config, view, path) -> dict:
    """``view`` as a guest of the dataset at the real path ``path`` may have it."""
    if not isinstance(view, dict):
        raise ViewError("bad_view")
    try:
        if len(json.dumps(view)) > MAX_BYTES:
            raise ViewError("bad_view")
        kept = drop_user_keys({"view": _view_of(view)})["view"]
        kept.pop("store", None)
        if isinstance(kept.get("subset"), dict):
            kept["subset"] = {k: v for k, v in kept["subset"].items() if k != "intent"}
        roots = {str(r).rstrip(os.sep) for root in confinement.allowed_roots(config) for r in (root, os.path.realpath(root))}
        roots = {r for r in roots | {os.path.dirname(path)} if r}
        if any(root in said or _PLACE.search(said) for text in _texts(kept) for said in _spellings(text) for root in roots):
            raise ViewError("view_has_path")
    except (AttributeError, TypeError, RecursionError):
        raise ViewError("bad_view") from None
    return kept


def keep(config, lid, view) -> None:
    from annzarro.utils import private_files
    if not os.path.isdir(folder(config)):
        private_files.makedirs(folder(config))
    atomic_store.write_json(_file(config, lid), view)


def read(config, lid):
    """The view of a link, or None."""
    try:
        with open(_file(config, lid), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def forget(config, lid) -> None:
    try:
        os.unlink(_file(config, lid))
    except OSError:
        pass
