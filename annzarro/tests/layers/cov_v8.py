"""V8 coverage ranges to covered source lines.

Shared by the browser plugin (CDP ``Profiler.takePreciseCoverage``) and the Node runner (``NODE_V8_COVERAGE``).
Both deliver ``functions``: a list of ``{"ranges": [{"startOffset", "endOffset", "count"}, ...]}``. Offsets count
UTF-16 code units, so a character outside the BMP takes two. Ranges nest: an inner range overrides the outer one
(the outer is listed first when two start together).
"""
import os

_cache = {}     # path -> (mtime_ns, size, n_units, [(lineno, start_unit, end_unit), ...])


def _units_of(chars):
    return len(chars) if chars.isascii() else sum(2 if ord(c) > 0xFFFF else 1 for c in chars)


def _countable_spans(text):
    """``[(lineno, start, end)]`` in UTF-16 units: the span from the first to the last non-blank character of every
    line that holds code. Blank lines, ``//`` lines and block-comment lines are left out; code after a closing
    ``*/`` on the same line is kept. (A ``/*`` inside a string is mistaken for a comment: accepted.)"""
    spans = []
    unit = 0
    in_block = False
    for no, line in enumerate(text.split("\n"), 1):
        n_units = _units_of(line)
        p = 0                           # char index where code may start
        if in_block:
            k = line.find("*/")
            if k < 0:
                unit += n_units + 1
                continue
            in_block = False
            p = k + 2
        while True:                     # skip leading whitespace and whole or opening block comments
            while p < len(line) and line[p].isspace():
                p += 1
            if line.startswith("/*", p):
                k = line.find("*/", p + 2)
                if k < 0:
                    in_block = True
                    p = len(line)
                    break
                p = k + 2
                continue
            break
        if p < len(line) and not line.startswith("//", p):
            end = len(line.rstrip())
            if end > p:
                spans.append((no, unit + _units_of(line[:p]), unit + _units_of(line[:end])))
        unit += n_units + 1
    return unit - 1, spans


def _spans(path):
    st = os.stat(path)
    hit = _cache.get(path)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2], hit[3]
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    n, spans = _countable_spans(text)
    _cache[path] = (st.st_mtime_ns, st.st_size, n, spans)
    return n, spans


def covered_lines(path, functions):
    """Sorted 1-based numbers of the code lines of ``path`` with at least one executed character."""
    n, spans = _spans(path)
    flags = bytearray(n + 1)
    ranges = [(r["startOffset"], r["endOffset"], 1 if r["count"] > 0 else 0)
              for f in functions for r in f["ranges"]]
    ranges.sort(key=lambda r: (r[0], -r[1]))
    for s, e, c in ranges:
        s = max(0, min(s, n + 1))
        e = max(s, min(e, n + 1))
        if c:
            flags[s:e] = b"\x01" * (e - s)
        else:
            flags[s:e] = b"\x00" * (e - s)
    return [no for no, a, b in spans if flags.find(1, a, b) != -1]


def runs(lines):
    """``[3, 4, 5, 9]`` to ``[[3, 5], [9, 9]]`` (compact on disk)."""
    res = []
    for ln in lines:
        if res and res[-1][1] == ln - 1:
            res[-1][1] = ln
        else:
            res.append([ln, ln])
    return res


def unruns(rs):
    return {i for a, b in rs for i in range(a, b + 1)}
