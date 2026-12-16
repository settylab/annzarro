"""The ordering core of the element graph (design-0100-plot-spec.md section 5).

Pure Python and no import of ``annzarro``: the builder gives it the elements (``nodes``) and what flows between them (``edges``), and it says
in what order they can be computed, which cannot be, and which are held back by those. It reads no panel set and no descriptor.
"""
import heapq


def order(nodes, edges, unresolved=()):
    """Order the elements of a view so that each comes after everything it is computed from.

    ``nodes``: the element ids, in the order that breaks ties (the document's panel order, then the aspect order). An id appears once.
    ``edges``: ``[(from, to, what)]``; ``from`` is computed before ``to``, and ``what`` (``rows``, ``filter``, ``groups``...) is carried
    along and decides nothing. ``unresolved``: elements whose own inputs could not be named (a reference to nothing, say).

    Returns a dict:

    ``order``      the ``ok`` elements by Kahn's algorithm, the earliest position in ``nodes`` first among those ready
    ``cycles``     one entry for each strongly connected part of more than one element, or of one with an edge to itself: its elements in
                   the order of ``nodes``; the entries by the position of their first element
    ``status``     every element, in the order of ``nodes``: ``ok``; ``cyclic`` (on an entry of ``cycles``); ``unresolved`` (in
                   ``unresolved`` and not cyclic); ``blocked`` (reached from a cyclic or unresolved element and neither itself)
    ``blocked_by`` for each blocked element, its nearest cyclic or unresolved ancestors: those with a path to it that crosses no other
                   such element, in the order of ``nodes``

    Raises ``ValueError`` for an id twice in ``nodes``, and for an edge or an unresolved id that ``nodes`` does not hold: a silent drop
    would show as an element that is ordered while something it needs is not.
    """
    names = list(nodes)
    position = {}
    for i, name in enumerate(names):
        if name in position:
            raise ValueError(f"The element {name!r} is in nodes twice.")
        position[name] = i
    count = len(names)
    after = [set() for _ in range(count)]
    for edge in edges:
        a, b = edge[0], edge[1]
        for end in (a, b):
            if end not in position:
                raise ValueError(f"The edge {a!r} -> {b!r} names {end!r}, which is not in nodes.")
        after[position[a]].add(position[b])
    loose = set()
    for name in unresolved:
        if name not in position:
            raise ValueError(f"The unresolved element {name!r} is not in nodes.")
        loose.add(position[name])

    parts = _strongly_connected(count, after)
    on_cycle = [False] * count
    cycles = []
    for part in parts:
        if len(part) > 1 or part[0] in after[part[0]]:
            for i in part:
                on_cycle[i] = True
            cycles.append(sorted(part))
    cycles.sort()
    held = [on_cycle[i] or i in loose for i in range(count)]

    # blocked: reached from a held element and not held itself; each source stops at the next held element it meets
    blockers = {}
    for source in range(count):
        if not held[source]:
            continue
        seen = {source}
        todo = [source]
        while todo:
            for nxt in after[todo.pop()]:
                if nxt in seen or held[nxt]:
                    continue
                seen.add(nxt)
                blockers.setdefault(nxt, []).append(source)
                todo.append(nxt)

    # Kahn over what is neither held nor blocked (every one of its inputs is such an element too)
    free = [i for i in range(count) if not held[i] and i not in blockers]
    is_free = set(free)
    waiting = [0] * count
    for i in free:
        for nxt in after[i]:
            if nxt in is_free:
                waiting[nxt] += 1
    ready = [i for i in free if not waiting[i]]
    heapq.heapify(ready)
    ordered = []
    while ready:
        i = heapq.heappop(ready)
        ordered.append(i)
        for nxt in after[i]:
            if nxt not in is_free:
                continue
            waiting[nxt] -= 1
            if not waiting[nxt]:
                heapq.heappush(ready, nxt)

    def status_of(i):
        if on_cycle[i]:
            return "cyclic"
        if i in loose:
            return "unresolved"
        return "blocked" if i in blockers else "ok"

    return {
        "order": [names[i] for i in ordered],
        "cycles": [[names[i] for i in cycle] for cycle in cycles],
        "status": {names[i]: status_of(i) for i in range(count)},
        "blocked_by": {names[i]: [names[j] for j in sorted(blockers[i])] for i in range(count) if i in blockers},
    }


def _strongly_connected(count, after):
    """Tarjan's algorithm without recursion (a long chain of elements must not reach the interpreter's limit): the parts, each a list."""
    index = [None] * count
    low = [0] * count
    on_stack = [False] * count
    stack = []
    parts = []
    counter = 0
    for root in range(count):
        if index[root] is not None:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack[root] = True
        work = [(root, iter(sorted(after[root])))]
        while work:
            node, successors = work[-1]
            for nxt in successors:
                if index[nxt] is None:
                    index[nxt] = low[nxt] = counter
                    counter += 1
                    stack.append(nxt)
                    on_stack[nxt] = True
                    work.append((nxt, iter(sorted(after[nxt]))))
                    break
                if on_stack[nxt]:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    part = []
                    while True:
                        member = stack.pop()
                        on_stack[member] = False
                        part.append(member)
                        if member == node:
                            break
                    parts.append(part)
    return parts
