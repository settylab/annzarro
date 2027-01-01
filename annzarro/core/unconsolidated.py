"""Open a local zarr 3 group from the nodes' own metadata, at every depth.

zarr 3 writes a ``consolidated_metadata`` entry (an empty one for a group without members of its own listing) into every group's own
metadata when a store is consolidated. A child group that is read by itself, because the root has no listing any more or it is
not to be used, answers its members from that entry: ``var`` of such a store has no members at all, and its genes were numbered.
:func:`own_members` makes the store classes this package opens with take that entry out of what they read, so every group lists and
opens its members from the files. The root's listing is not touched: it names the members of every depth, and the children's own
metadata is not read then. Nothing is ever written to the dataset.
"""
import json

import zarr

_GROUP_DOCS = ("/.zgroup", "/zarr.json")

_classes = {}


def own_members(base, empty_alone=False):
    """``base``, a zarr 3 store class, that takes no listing from a child group. ``empty_alone``: but one that names members, for a store
    that cannot be listed (http), where it may be all there is. Made once for each."""
    if (base, empty_alone) not in _classes:
        class OwnMembers(base):
            async def get(self, key, prototype, byte_range=None):
                buf = await super().get(key, prototype, byte_range)
                if buf is None or byte_range is not None or not key.endswith(_GROUP_DOCS):
                    return buf
                try:
                    doc = json.loads(buf.to_bytes())
                except ValueError:
                    return buf
                if not isinstance(doc, dict) or "consolidated_metadata" not in doc:
                    return buf
                listing = doc["consolidated_metadata"]
                if empty_alone and isinstance(listing, dict) and listing.get("metadata"):
                    return buf
                del doc["consolidated_metadata"]
                return prototype.buffer.from_bytes(json.dumps(doc).encode("utf-8"))

        OwnMembers.__name__ = "OwnMembers" + base.__name__
        _classes[base, empty_alone] = OwnMembers
    return _classes[base, empty_alone]


def open_group(path):
    """The root group of the local store at ``path``, read-only, every group from its own metadata (zarr 3 only)."""
    from . import store_confine
    return zarr.open_group(store_confine.local_store(path), mode="r", use_consolidated=False)
