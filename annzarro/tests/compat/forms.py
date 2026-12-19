"""The stored forms that Q52 asks about, and a scan of a stored value for them.

legacy_register.tsv rows dev-*: forms that were read for builds between releases. A corpus entry is what a release itself wrote, so a
form that no entry of any release holds was not written by a release. test_corpus_forms.py fails when one appears.
"""
import base64
import json
import zlib

# form -> what to find in a stored value: (kind, name[, value])
FORMS = {
    "order.keys": ("key-in", "order", "keys"),
    # of method options: a recipe or options object that names a method or an input layer (a store fingerprint also has `layers`)
    "offered": ("key-with", "offered"),
    "layers": ("key-with", "layers"),
    "pct_expressing": ("string", "pct_expressing"),
    "pct_above": ("string", "pct_above"),
    "detected": ("string", "detected"),
    "dotSizes": ("key", "dotSizes"),
    "density style image": ("key-value", "style", "image"),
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
            for form, rule in FORMS.items():
                if rule[0] == "key" and key == rule[1]:
                    yield form, where
                elif rule[0] == "key-with" and key == rule[1] and ("method" in value or "input" in value):
                    yield form, where
                elif rule[0] == "key-in" and key == rule[1] and isinstance(item, dict) and rule[2] in item:
                    yield form, f"{where}.{rule[2]}"
                elif rule[0] == "key-value" and key == rule[1] and item == rule[2]:
                    yield form, where
                elif rule[0] == "string" and key == rule[1]:
                    yield form, where
            yield from scan(item, where)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from scan(item, f"{path}[{i}]")
    elif isinstance(value, str):
        for form, rule in FORMS.items():
            if rule[0] == "string" and (value == rule[1] or value.endswith(":" + rule[1])):
                yield form, path
