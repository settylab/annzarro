"""A set of names kept as 64-bit hashes, for an axis too long to hold as Python strings.

Three million names as ``str`` objects in a ``set`` hold about 400 MB (more for long names). The check asks of the names only "is this string one?"
and "where in this text does one start?", so the set is kept as the sorted ``hash(name)`` of each name (8 bytes a name: 24 MB at 3,000,000), a
bucket table over them (top bits of the hash, 16 MB), the distinct lengths of the names and the head filter ``redact.LengthIndex`` scans with
(16 MB): about 56 MB whatever the length of the names.

**A collision only over-redacts.** Two different names with the same 64-bit hash are one entry; a string that is not a name but has a name's hash
is taken for one. For 3,000,000 names the chance that any string asked about collides is about 1.6e-13 a lookup; the effect is that the string
is written as ``<cell name>`` (redaction) or, for a Values-on check, that one missing cell goes unreported. The hash is Python's ``hash(str)``
(SipHash, 64 bits, salted per process): the set lives in the process that built it and is never written out or compared across processes. A
set is exact where it matters for secrecy: it never misses a name it holds.

The set is built piece by piece (:class:`Builder`): only a piece of decoded names (:data:`string_chunks.PIECE_ROWS`) exists at a time.
"""
import operator
from typing import Any, Iterable, List, Optional

import numpy as np

_MASK = (1 << 64) - 1
BUCKET_BITS_MAX = 22      # chosen: 2**22 buckets (16 MB of int32) at most; 3,000,000 names fill them at 0.7 a bucket


class NameSet:
    """The names as hashes. Supports ``in`` (a string), ``len`` (the distinct hashes) and :meth:`nbytes`; it cannot be iterated (the strings are gone)."""

    __slots__ = ("_hashes", "_view", "_starts", "_shift", "all_lengths", "lengths", "heads")

    def __init__(self, hashes: np.ndarray, all_lengths: Iterable[int], heads: bytearray, min_length: int) -> None:
        self._hashes = hashes                                            # sorted, distinct, uint64
        self._view = memoryview(hashes)
        bits = max(8, min(BUCKET_BITS_MAX, int(len(hashes)).bit_length()))
        self._shift = 64 - bits
        buckets = (hashes >> np.uint64(self._shift)).astype(np.int64)
        self._starts = np.zeros((1 << bits) + 1, dtype=np.int32)
        np.cumsum(np.bincount(buckets, minlength=1 << bits), out=self._starts[1:])
        self._starts = memoryview(self._starts)
        self.all_lengths = frozenset(int(n) for n in all_lengths)
        self.lengths: List[int] = sorted((n for n in self.all_lengths if n >= min_length), reverse=True)
        self.heads = heads

    def __len__(self) -> int:
        return len(self._hashes)

    def __iter__(self):
        raise TypeError("a NameSet holds hashes, not names")

    def __contains__(self, s: Any) -> bool:
        if type(s) is not str or len(s) not in self.all_lengths:
            return False
        h = hash(s) & _MASK
        b = h >> self._shift
        view, starts = self._view, self._starts
        for i in range(starts[b], starts[b + 1]):
            if view[i] == h:
                return True
        return False

    def nbytes(self) -> int:
        """The memory the set holds (the hashes, the buckets, the head filter)."""
        return self._hashes.nbytes + len(self._starts) * 4 + len(self.heads) + 8 * len(self.all_lengths) + 400


class Builder:
    """Builds a :class:`NameSet` from pieces (``(joined bytes, lengths)`` pairs of ``string_chunks``, or lists of strings), a chunk at a time:
    a chunk's pieces count only after :meth:`commit`, :meth:`restart` drops them (the chunk is read again another way)."""

    def __init__(self) -> None:
        from annzarro.agent.plotspec import redact
        self._head, self._mask, self._min = operator.itemgetter(slice(0, redact.PREFIX_KEY)), redact._HEAD_MASK, redact.SUBSTRING_MIN
        self.heads = bytearray(1 << redact.HEAD_BITS)
        self._marks = np.frombuffer(self.heads, dtype=np.uint8)
        self._hashes: List[np.ndarray] = []
        self._lengths: set = set()
        self._pending: List[np.ndarray] = []
        self._pending_lengths: set = set()
        self.rows = 0                                                    # the names added so far (held as one 8-byte hash each, until finish)

    def nbytes(self) -> int:
        """The bytes the builder holds now: the head filter and a hash a name added."""
        return len(self.heads) + 8 * self.rows

    def add(self, piece: Any) -> None:
        from annzarro.core.string_chunks import piece_names
        parts = piece_names(piece)
        count = len(parts)
        if not count:
            return
        self.rows += count
        self._pending.append(np.fromiter(map(hash, parts), dtype=np.int64, count=count))
        self._pending_lengths.update(np.unique(np.fromiter(map(len, parts), dtype=np.int64, count=count)).tolist())
        marks = np.fromiter(map(hash, map(self._head, parts)), dtype=np.int64, count=count)
        self._marks[marks & self._mask] = 1                              # the head filter only gains marks: a void chunk leaves harmless ones

    def commit(self) -> None:
        self._hashes.extend(self._pending)
        self._lengths |= self._pending_lengths
        self._pending, self._pending_lengths = [], set()

    def restart(self) -> None:
        self.rows -= sum(len(p) for p in self._pending)
        self._pending, self._pending_lengths = [], set()

    def finish(self) -> NameSet:
        self.commit()
        if self._hashes:
            joined = np.concatenate(self._hashes).view(np.uint64)
        else:
            joined = np.empty(0, dtype=np.uint64)
        self._hashes = []
        joined.sort()
        if joined.size > 1:
            keep = np.empty(joined.size, dtype=bool)
            keep[0] = True
            np.not_equal(joined[1:], joined[:-1], out=keep[1:])
            joined = joined[keep]
        return NameSet(joined, self._lengths, self.heads, self._min)
