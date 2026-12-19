"""A stored grouping order for tests: these groups first, in this order."""


def chain_order(keys):
    """The manual order that puts `keys` first: the first is first, each next one is right after the one before it."""
    return {"mode": "manual", "anchors": [{"key": k, "after": keys[i - 1] if i else None} for i, k in enumerate(keys)]}
