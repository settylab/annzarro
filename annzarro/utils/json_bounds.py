"""How deep a JSON value may be nested, and when it is written indented.

Indentation is for a person who opens the file: a value that is small and flat is written indented, any other on one line.
"""

#: Containers one inside the other that a request may hold: under what each supported Python still reads and writes.
DEEPEST = 920
#: What is written indented is at most this deep and about this long.
INDENTED_DEPTH, INDENTED_LENGTH = 32, 1 << 20


def _exceeds(value, depth_bound, length_bound=None):
    """Whether ``value`` lies deeper than ``depth_bound``, or is longer than ``length_bound`` as text (about).

    One walk without recursion, which keeps only the containers still to be entered: a long flat list costs it nothing.
    """
    stack, length = [((value,), 0)], 0
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict):
            if length_bound is not None:
                length += sum(len(str(key)) + 4 for key in node)
            node = node.values()
        for child in node:
            if isinstance(child, (dict, list, tuple)):
                if depth >= depth_bound:
                    return True
                stack.append((child, depth + 1))
                length += 2
            elif length_bound is not None:
                length += len(child) + 4 if isinstance(child, str) else 6
            if length_bound is not None and length > length_bound:
                return True
    return False


def too_deep(value):
    """Whether ``value``, read from a request, is nested deeper than :data:`DEEPEST`."""
    return _exceeds(value, DEEPEST)


def layout(value, indent):
    """``indent`` where ``value`` is small and flat, else None: what ``json.dumps(value, indent=...)`` is given."""
    return None if indent is None or _exceeds(value, INDENTED_DEPTH, INDENTED_LENGTH) else indent
