"""The stored forms that Q52 asks about, and a scan of a stored value for them.

legacy_register.tsv rows dev-*: forms that were read for builds between releases. A corpus entry is what a release itself wrote, so a
form that no entry of any release holds was not written by a release. test_corpus_forms.py fails when one appears.
"""
import base64
import json
import zlib

# form -> what to find in a stored value: (kind, name[, values]). One rule for every place a reader looks.
FORMS = {
    "order.keys": ("key-in", "order", "keys"),
    # of method options, a signature, a Gene Table's scoreOptions and a Cell Grouping: the readers take both with or without
    # `method` and `input` beside them, since a missing one is the old form they exist for
    "offered": ("key", "offered"),
    # only as a list: a Count Plot's live `layers` is an object of switches, and a store fingerprint's list is under store.fp
    "layers": ("key-list", "layers"),
    "pct_expressing": ("string", "pct_expressing"),
    "pct_above": ("string", "pct_above"),
    # No release's page writes it, but every release documents it for links and the HTTP API (docs/reference/deep-links.md,
    # docs/reference/http-api.md), so its readers stay. It is scanned like the others, to show a release that does write it.
    "detected": ("string", "detected"),
    "dotSizes": ("key", "dotSizes"),
    "density style": ("key-value", "style", ("image", "contours")),
    "dendrograms true/false": ("key-bool", "dendrograms"),
    "override keep": ("item-key", "groupOverrides", "keep"),
}


def decode_link(link):
    """The view a share link carries ('#view=z1.<url-safe base64 of raw deflate>', or plain url-safe base64 of JSON)."""
    payload = link.split("#view=", 1)[1]
    if payload.startswith("z1."):
        payload = payload[3:]
        raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        return json.loads(zlib.decompress(raw, -15))
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def scan(value, path="$"):
    """(form, where) for every form in a stored JSON value; a string is a hit when it is the id or is inside an id such as stat:pct_above."""
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}"
            for form, (kind, name, *rest) in FORMS.items():
                if key != name:
                    continue
                if kind in ("key", "string"):
                    yield form, where
                elif kind == "key-list" and isinstance(item, list) and not path.endswith(".store.fp"):
                    yield form, where
                elif kind == "key-bool" and isinstance(item, bool):
                    yield form, where
                elif kind == "key-value" and item in rest[0]:
                    yield form, where
                elif kind == "key-in" and isinstance(item, dict) and rest[0] in item:
                    yield form, f"{where}.{rest[0]}"
                elif kind == "item-key" and isinstance(item, list):
                    for i, entry in enumerate(item):
                        if isinstance(entry, dict) and rest[0] in entry:
                            yield form, f"{where}[{i}].{rest[0]}"
            yield from scan(item, where)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from scan(item, f"{path}[{i}]")
    elif isinstance(value, str):
        for form, rule in FORMS.items():
            if rule[0] == "string" and (value == rule[1] or value.endswith(":" + rule[1])):
                yield form, path
