"""``POST /api/v1/data/cell_groups``: cells into groups, with features and measures per group (SHR-29).

The dataset is named, as on every data route, by ``?dataset_path=`` (what the access gate and the path confinement
read). Four shapes share the route: ``boxes`` (box summaries of genes and scores over the cells shown, Cell-Gene
"Gene, over cells"; ``core/group_boxes.py``, documented there and in :func:`_boxes_response`), ``genes`` (the moments of every gene over one group of cells or a table's cells, SO-8a;
``core/gene_moments.py``, documented there and in :func:`_genes_response`), ``grouping`` (the groups of a list of partitionings, one code per cell, moments of
genes, scores and columns per group; ``core/cell_groups.py`` and ``core/group_features.py``) and ``grid`` (the dense
counts of a count plot; ``core/cell_grid.py``). The body is plan 1.2's::

    {"shape": "grouping" | "grid",         # default grouping
     "partitionings": [...], "sets": {...}, "subset": "<spec>" | {...},
     "small": {...}, "features": [...], "measures": [...], "want": {...},      # grouping
     "mode": "2d" | "1d" | "categorical" | "sets", "density": false,            # grid
     "want": {"histograms": [0]},                                               # grid: the distribution of these axes
     "group": [...], "member": "<set>", "layer": "X", "thresholds": [0],        # genes
     "estimate_only": false, "confirm": false, "force": false}

``force: true`` (which implies ``confirm``) runs a request whose estimate is refused for time, under
``limits.try_max_s``: a wall-clock deadline (the stream ends with ``error: try_time_exceeded``), one such run per user at a
time (``429 try_busy``), and only while the estimate is within ten times that limit (``estimate.try``). A size check is
never passed by it. A tried run's first frame (``start``) carries ``forced: true`` and ``deadline_s``.

A field the shape does not take is refused by the engine (``unknown_field``), a field no shape takes by the body
reader (``bad_request``). It follows the score route (``gene_score.py``) in the access gate, the CSRF check, the body
limit, ``estimate_only``, the cost tiers, ``confirm``, the framed stream and a closed connection.

Before the stream, everything is plain HTTP: ``400`` a bad request, ``404`` a missing dataset or source, ``409
confirmation_required``, ``413 groups_too_expensive`` (the tier is ``refused``) or ``request_too_large``, ``422`` a
limit (``grid_too_large``, ``too_many_partitionings``, ``obsp_too_large``).

**Stream** (``application/x-annzarro-groups-stream``), JSON lines then the binary blocks the ``result`` frame lists,
little-endian, in that order:

* ``start``: ``{codes: "hit" | "miss", lane, entries_total, queue}`` (a grid has no ``codes``). ``hit``: the grouping
  came from the worker's code cache (``CODES``, ``core/group_cache.py``) and is not resolved; ``entries_total`` is then
  the features' and measures' alone.
* ``progress``: ``{stage: groups | features | grid, done, total, entries_done, entries_total, running_s, queue}``.
* ``result``: the engine's reply (``groups``, ``partitionings``, ``features``, ``measures``, ``blocks`` for a grouping;
  ``axes``, ``measures``, ``blocks`` for a grid), or ``refused: {reason, count, limit, ...}`` and no blocks.
* ``error``: ``{reason, message}`` when the work fails after the stream began, also ``read_busy``.

**A queued request is told at once** (SHR-47): a request that has to wait for its lane or for room on the ledger is
sent a ``progress`` frame with its ``queue`` and ``done`` 0 and ``entries_done`` 0 before ``start``, and another when its
place changes. A wait past ``QUEUE_WAIT_S`` ends in the ``read_busy`` error frame.

**Lane** (SHR-41): the estimate's. ``light`` only inside the live tier and with no whole-matrix read (a gene of a CSR
or dense layer, a score, a wide obsm column, an obsp row past the live tier); everything else is ``heavy``.

**Ledger** (CMP-15): a request holds :func:`reservation` on the worker's ledger while it runs, and waits for room when
it does not fit.

**Code cache** (SHR-40, CMP-6): ``CODES`` keeps the groupings this worker resolved, within the server setting
``group_code_cache_mb``, as the ledger's evictable (emptied before any reservation waits). A grouping is looked up
before the request queues: a hit reads no column, so it takes the lane of what it still reads (its features and
measures; none: light) and reserves only that. Otherwise the grouping is looked up again when the job's turn comes:
a hit passes the codes to the engine, a miss claims the grouping, resolves it and keeps it as soon as the groups are
known (``group_features.compute``'s grouping event), before any gene is read. A request that finds its grouping
claimed by another waits for that resolve, giving its lane way meanwhile when another job waits for it.
"""
import json
import logging

from flask import jsonify, request

from .. import access, path_display
from ...core import cell_grid, cell_groups, gene_moments, gene_score, get_reader, read_guard, remote
from ...core import cost_limits, group_boxes, group_boxes_groups, group_boxes_points, group_cache, group_features
from ...core import subset as cell_subset
from . import compute_stream, data_routes
from ...core.user_error import client_text

logger = logging.getLogger(__name__)

#: Body size one request may have: 16 sets of 1M cells are 2.7 MB of base64 (CMP-9); a table of 12M cells does not
#: travel. It equals the score route's, and the server's own default for every request.
MAX_BODY_BYTES = 16 << 20
#: Seconds a request waits for its lane and its memory before it ends with the ``read_busy`` error frame.
QUEUE_WAIT_S = 30.0
#: Seconds a remote store may be read for one request.
REMOTE_COMPUTE_S = 1800.0
#: The most partitionings a request holds counted across nesting (a ``cell-group`` source holds a grouping of its
#: own): any real use is a few; a request of thousands is refused before the store is opened for any of them. The
#: default of limits.request_partitionings; the value in force is the request's.
MAX_PARTITIONINGS = cost_limits.COST_LIMITS["request_partitionings"].default
MIMETYPE = "application/x-annzarro-groups-stream"
#: Every field a shape takes; the engine refuses, per shape, those the shape does not (``unknown_field``).
_BODY_FIELDS = tuple(dict.fromkeys(("shape", "mode", "partitionings", "sets", "small", "subset", "features",
                                    "measures", "want", "density", "estimate_only", "confirm")
                                   + gene_moments.BODY_FIELDS + group_boxes.BODY_FIELDS
                                   + group_boxes_groups.BODY_FIELDS))

#: Bytes of the reservation: FX-E's measured formula for a resolve (superseding E3's), E5's additions for features.
_RESOLVE_TEMPORARIES = int(0.35 * 2 ** 30)  # what a resolve works on besides its codes and its source column
_RESOLVE_PAUSE_FREES = 128 << 20          # what a resolve gives back when it gives way (FX-E: keep = full - 128 MB)
_WIDE_COMBINATIONS = 65_534               # past this many possible combinations an intersection holds 4 B a cell more
_SEGMENT_TEMPORARIES = 180 << 20          # a feature job's segment temporaries, at most
_GRID_MEASURE_AT_LIMIT = 290 << 20        # a grid measure at the cell limit: moments, codes and the lookup
_COLUMN_ITEM = 8                          # a numeric source column is held as float64 at most
_PER_GROUP = 40                           # bytes of accumulator per group and feature or measure

#: What a hit that reads genes or measures reserves beyond its features' own figures. A hit has no resolve, whose
#: 0.35 GB of temporaries covered the read's own until then: on the 95.6M-cell store one dependant of 2 genes, a hit,
#: grew by 1364 MB and 1302 MB against the 1274.5 MB reserved (E6b's session-open runs), so the features' figures alone
#: undercount real memory by up to about 90 MB. The ledger must never count less than is held.
HIT_MARGIN_BYTES = 256 << 20

#: Seconds between looks at a grouping another request is resolving (and at the lane, whether to give it way).
_PENDING_POLL_S = 0.05

_error = compute_stream.error_response
_frame = compute_stream.frame

#: The resolved groupings of this worker (SHR-40), counted on its ledger and emptied by it first when room is needed.
CODES = group_cache.GroupCache(budget=lambda: compute_stream.CODE_CACHE_BYTES,
                               room=lambda: compute_stream.LEDGER.bound - compute_stream.LEDGER.held())
compute_stream.LEDGER.register_evictable("group codes", CODES.size, CODES.clear)


def _partitionings_in(body):
    """The partitionings of the raw body counted across nesting, stopping once they are over the limit. It reads only
    the lists the engine would parse as groupings, so a malformed body is the engine's to refuse."""
    total, pending = 0, [body.get("partitionings")]
    while pending:
        parts = pending.pop()
        if not isinstance(parts, list):
            continue
        total += len(parts)
        if total > cost_limits.get("request_partitionings"):
            return total
        for part in parts:
            source = part.get("source") if isinstance(part, dict) else None
            recipe = source.get("recipe") if isinstance(source, dict) and source.get("type") == "cell-group" else None
            if isinstance(recipe, dict):
                pending.append(recipe.get("partitionings"))
    return total


def _level_bound(part):
    """The most levels a partitioning can have, from its recipe alone (the store's categories are not counted)."""
    if part.member is not None or part.kind == "bool":
        return 3                                            # in, out and no value
    if part.binning is not None and part.binning.method != "categories":
        b = part.binning
        bins = b.bins if b.bins is not None else len(b.thresholds or ()) + 1
        return bins + 3                                     # the bins, the zero bin, the two outsides or no value
    if part.spec.levels is not None:
        return len(part.spec.levels) + 2                    # the levels, the rest and no value
    # ``unticked`` keeps every level it does not name: its count is the source's, which the recipe alone does not tell
    return cell_groups.grouping_limits()["levels"] + 2


def _resolve_bytes(parts, n_shown, n_cells, grid=False):
    """Bytes of resolving one grouping's ``parts`` (FX-E's measurement): 4 B a cell shown, the largest numeric
    source column (8 B a cell read: of every cell for ``edges_from: all``, else of the cells shown), 0.35 GB of
    temporaries, 4 B a cell more when an intersection may hold over 65,534 combinations; a score source adds 4 B a
    cell read and its own reservation (sized by the cells it reads, every cell under ``edges_from: all``), a
    ``cell-group`` source its own grouping's reservation while it runs.

    ``edges_within: kept`` adds one byte a cell shown for its mask when a factor above can leave cells out; with all
    cells and a subset on it adds one byte a dataset cell for the mask of the sweep and the largest thing the sweep
    holds (:func:`_sweep_bytes`). These two terms are computed from the design, not yet measured (FX-E measured the
    rest)."""
    full, column, combinations, kept = 4 * n_shown + _RESOLVE_TEMPORARIES, 0, 1, 0
    for i, part in enumerate(parts):
        combinations *= _level_bound(part)
        if part.nested is not None:
            full += _resolve_bytes(part.nested.parts, n_shown, n_cells)
            continue
        if part.kind != "number":
            continue
        binned_all = part.binning is not None and part.binning.edges_from == "all"
        n_source = n_cells if binned_all else n_shown
        column = max(column, _COLUMN_ITEM * n_source)
        if part.score is not None:
            accumulators, read_ahead = _score_bytes(part, n_source)
            full += 4 * n_source + accumulators + read_ahead
        if part.binning is not None and part.binning.edges_within == "kept" and any(cell_groups.can_leave_out(q) for q in parts[:i]):
            extra = n_shown
            if binned_all and n_shown < n_cells:
                extra += n_cells + _sweep_bytes(parts[:i], n_cells)
            kept = max(kept, extra)
    if not grid and len(parts) > 1 and combinations > _WIDE_COMBINATIONS:
        full += 4 * n_shown
    return full + column + kept


def _sweep_bytes(above, n_cells):
    """The most the sweep holds at once while it reads the factors above that can leave cells out over every cell: a
    grouping above is resolved over every cell, a score above is held with its own accumulators, and a column is streamed
    (it holds nothing past the temporaries)."""
    most = 0
    for part in above:
        if not cell_groups.can_leave_out(part):
            continue
        if part.nested is not None:
            most = max(most, _resolve_bytes(part.nested.parts, n_cells, n_cells))
        elif part.score is not None:
            accumulators, read_ahead = _score_bytes(part, n_cells)
            most = max(most, 4 * n_cells + accumulators + read_ahead)
    return most


def _score_bytes(part, n_read):
    """``(accumulators, read-ahead)`` of a score's own reservation, as the score route holds it: the accumulators are
    sized by the cells the score is computed for (``n_read``: every cell under ``edges_from: all``)."""
    score = part.score
    return n_read * (8 + 2) * score.vectors, min(gene_score.READ_AHEAD_ENTRIES, score.entries) * 12


def reservation(plan, n_shown, codes_held=False):
    """``(full, keep)`` bytes a request holds on the ledger while it runs and while it has given way.

    ``codes_held``: the grouping came from the code cache, which holds (and counts) its codes, so nothing is resolved;
    a hit that reads features or measures adds ``HIT_MARGIN_BYTES`` while it reads.

    ``plan`` is a ``group_features.Plan`` (shape grouping) or a ``cell_grid.Plan`` (shape grid); ``n_shown`` the cells
    shown. A resolve: :func:`_resolve_bytes`, FX-E's measured formula. Features and measures (E5): the read-ahead
    (12 bytes an entry, up to a gene of every cell), the segment temporaries (180 MB), the accumulators of each group
    (40 bytes per feature or measure), a column per score or measure and its score's own reservation; a grid's
    measure at the cell limit adds 290 MB.

    ``keep`` is what stays held while the job has given way: the resolve's reservation less the 128 MB it gives
    back (FX-E), the columns in hand and the accumulators; the read-ahead and the segment temporaries are given back.
    """
    grid = isinstance(plan, cell_grid.Plan)
    work = plan.work
    top = plan.axes if grid else plan.groups.top.parts
    n_cells = plan.n_cells if grid else plan.groups.n_cells
    resolve = 0 if codes_held else _resolve_bytes(top, n_shown, n_cells, grid=grid)
    features_keep, features_full = 0, 0
    for vector in work.vectors:
        held = _COLUMN_ITEM * n_shown
        features_keep += held
        features_full += held
        if vector.part.score is not None:
            accumulators, read_ahead = _score_bytes(vector.part, n_shown)
            features_keep += 4 * n_shown + accumulators
            features_full += 4 * n_shown + accumulators + read_ahead
    n_items = len(work.features) + len(work.measures)
    per_group = _PER_GROUP * cell_groups.grouping_limits()["groups"] * n_items
    if work.reads:
        entries = sum(read.entries for read in work.reads)
        features_full += 12 * max(min(group_features.READ_AHEAD_ENTRIES, entries), min(entries, n_cells))
        features_full += _SEGMENT_TEMPORARIES
    if grid and work.measures:
        # measured at the default cell limit; the moments, codes and lookup grow with the limit in force
        at_limit = int(_GRID_MEASURE_AT_LIMIT * max(1.0, group_features.grid_cells() / group_features.MAX_GRID_MEASURE_CELLS))
        features_full += at_limit
        features_keep += at_limit
    keep = max(resolve - _RESOLVE_PAUSE_FREES, 0) + features_keep + per_group
    full = resolve + features_full + per_group
    if codes_held and (work.features or work.measures):
        full += HIT_MARGIN_BYTES
    return full, min(keep, full)


def _error_frame(exc):
    """The ``error`` frame for a failure after the stream began."""
    if isinstance(exc, read_guard.ReadBusyError):
        return compute_stream.busy_frame(exc)
    if isinstance(exc, gene_score.ScoreError):
        return {"type": "error", "reason": exc.reason, "message": exc.message}
    exceeded = remote.find_deadline_exceeded(exc)
    if exceeded is not None:
        return {"type": "error", "reason": "remote_deadline", "message": str(exceeded)}
    if remote.is_timeout(exc):
        logger.warning("Read timed out: %s", exc)
        return {"type": "error", "reason": "remote_timeout", "message": "Timed out reading the dataset"}
    logger.exception("Cell groups failed")
    return {"type": "error", "reason": "read_failed", "message": client_text(exc, "Failed to read the dataset")}


class _Job:
    """One request past its refusals: the plan, the cells shown and what the stream needs of them."""

    def __init__(self, shape, plan, rows, want_codes, cached=None):
        self.shape, self.plan, self.rows, self.want_codes = shape, plan, rows, want_codes
        self.tried = None                              # a TriedRun, when the request was started with Try anyway
        self.grid = shape == "grid"
        self.cached = cached                           # the grouping from the code cache, found before queueing
        self.pinned = None                             # the cache key a hit found in the stream pinned
        self.entries = plan.entries if self.grid else plan.groups.entries
        self.lane = plan.lane if self.grid else plan.groups.lane
        if cached is not None:                         # it reads its features and measures only (SHR-41)
            work = plan.work
            live = gene_score.BASE_SECONDS + work.seconds <= gene_score.LIGHT_LANE_S
            self.lane = "light" if live and not work.whole_matrix else "heavy"
        self.tier = plan.tier if self.grid else plan.groups.tier
        self.n_cells = plan.n_cells if self.grid else plan.groups.n_cells
        self.dataset_path = plan.dataset_path if self.grid else plan.groups.dataset_path
        self.n_shown = self.n_cells if rows is None else int(rows.size)
        self.sets = plan.request.sets if self.grid else plan.groups.request.sets
        self.stages = len(plan.axes) if self.grid else len(plan.groups.top.parts)

    def queued_frame(self, job):
        return {"type": "progress", "stage": "grid" if self.grid else "groups", "done": 0, "total": self.stages,
                **compute_stream.progress_fields(job, 0, self.entries)}

    def _lookup(self, job):
        """``(cached grouping or None, claim or None)``: the code cache's answer for this grouping. While another
        request resolves it for a reply that ends with the resolve, wait for that, giving the lane way when asked."""
        key = group_cache.key_of(self.dataset_path, self.plan.groups.cache_key, self.n_shown)
        if key is None:
            return None, None
        while True:
            # every claim is filled as soon as its groups are known (the grouping event), so each may be waited for
            found = CODES.begin(key, self.plan.groups.request.histograms, prompt=True, pin=True)
            if isinstance(found, group_cache.Hit):
                self.pinned = key                      # unpinned when the stream ends
                return found.result, None
            if isinstance(found, group_cache.Claim):
                return None, found
            detach = found.attach(job.watch)           # the resolver is told a request that is connected waits for it
            try:
                while not found.wait(_PENDING_POLL_S):
                    if job.wanted():                   # the resolver may be the job this one would wait behind
                        job.wait()
            finally:
                detach()

    def frames(self, job):
        """The bytes of the stream, given the job the lane gave (the pause of the engine)."""
        events, claim = None, None
        entries = [0]                                  # stored entries read so far (the engine's on_entries)
        tried = self.tried
        pause = job if tried is None else tried.pause(job)
        extra = {} if tried is None else tried.fields()
        if tried is not None:
            tried.begin()

        def read(n):
            entries[0] += n
        try:
            with remote.deadline(REMOTE_COMPUTE_S if remote.is_remote_path(self.dataset_path) else None):
                start, total, cached = {"type": "start"}, self.entries, None
                if not self.grid:
                    cached, claim = (self.cached, None) if self.cached is not None else self._lookup(job)
                    start["codes"] = "miss" if cached is None else "hit"
                    if claim is not None:
                        job.depended_on = claim.awaited       # others wait for it until the grouping is filled
                    if cached is not None:
                        total = self.plan.work.entries            # the grouping's own entries are not read
                yield _frame({**start, "lane": self.lane, "entries_total": total, "queue": job.queue(), **extra})
                if self.grid:
                    events = cell_grid.compute(self.plan, self.rows, pause=pause)
                else:
                    events = group_features.compute(self.plan, self.rows, codes=cached, pause=pause, on_entries=read,
                                                    grouping_event=True)
                for kind, payload in events:
                    if kind == "grouping":                     # the groups are known: keep them before any gene is read
                        if claim is not None:
                            claim.fill(payload)
                        continue
                    if kind == "progress":
                        done = entries[0] if not self.grid else payload.get("entries_done", 0)
                        yield _frame({"type": "progress", **payload,
                                      **compute_stream.progress_fields(job, done, total)})
                        continue
                    head, blocks = payload.to_reply() if self.grid else payload.to_reply(self.want_codes)
                    yield _frame(head)
                    yield from compute_stream.block_bytes([array for _, array in blocks])
        except GeneratorExit:
            raise
        except gene_score.ScoreCancelled:
            if tried is not None and tried.exceeded:
                yield _frame(self._stopped(tried))
            return
        except Exception as exc:
            yield _frame(_error_frame(exc))
        finally:
            if claim is not None:
                claim.abandon()
            if self.pinned is not None:
                CODES.unpin(self.pinned)
                self.pinned = None
            if events is not None:
                events.close()

    def _stopped(self, tried):
        logger.info("tried grouping stopped at its deadline: dataset=%s estimate=%.0fs limit=%.0fs",
                    self.dataset_path, self.plan.estimate()["seconds"], tried.max_s)
        return tried.error_frame()


def _refusal(job, body, plan_layout):
    """The plain-HTTP answer to a cost tier that may not run now, or None."""
    hint = (" The matrix is stored by cell (CSR), which is slow to read by gene; a copy stored by gene "
            "(CSC) would be far faster." if plan_layout == "csr" else "")
    seconds = job.plan.estimate()["seconds"]
    return compute_stream.tier_refusal(
        job.tier, body.get("confirm", False), job.plan.estimate(), too_expensive="groups_too_expensive",
        forced=bool(body.get("force", False)),
        refused_message=f"This would take about {gene_score.duration(seconds)}; the limit is "
                        f"{gene_score.duration(gene_score.confirm_max_s())}. Use fewer genes or groups, or a subset.{hint}",
        confirm_message=f"This would take about {seconds:.0f} seconds. Send confirm: true to compute it.")


def _resolve_rows(app_, reader, dataset_path, body):
    """``(rows, None)``: the dataset rows of the body's ``subset`` (None: every cell), or ``(None, response)``."""
    if body.get("subset") is None:
        return None, None
    raw = body["subset"]
    try:
        resolved = cell_subset.resolve(reader, dataset_path, raw if isinstance(raw, str) else json.dumps(raw),
                                       app_.config, client=None, low=False)
    except cell_subset.SubsetError as exc:
        return None, _error(exc.status, exc.reason, exc.message)
    except Exception as exc:
        return None, data_routes._reader_error_response(exc, dataset_path)
    return (None if resolved is None else resolved.indices), None


#: Bytes a genes job holds beyond a grouping's resolve: its accumulators, 8 B each of ``4 + 2 * thresholds`` figures
#: and the result's 5 per threshold for every gene, a byte a cell for the mask, the read-ahead (12 B an entry) and the
#: segment temporaries. :func:`reservation` has a grouping's resolve.
def genes_reservation(plan, n_shown, cover_entries, codes_held=False):
    """``(full, keep)`` bytes a genes request holds on the ledger while it runs and while it has given way."""
    t = len(plan.request.thresholds)
    held = plan.n_cells + 8 * plan.n_var * (4 + 2 * t + 5 * t)
    if plan.request.all_groups:
        # every group's running and open-piece sums (gene_score.GroupSpanSums: 8 + 5 t float64 a group and gene), the
        # reply ([groups, n_var, t, 5]) and the codes by row: at most what limits.genes_all_groups_mb lets through
        reply = int(cost_limits.get("genes_all_groups_mb")) << 20
        held += reply * (8 + 5 * t) // (5 * t) + reply + 2 * plan.n_cells
    if plan.request.universe:                          # its mask, its accumulators and the block
        held += plan.n_cells + 8 * plan.n_var * (3 + 4 + 3)
    resolve_full = resolve_keep = 0
    if plan.groups is not None:
        empty = group_features.Work(features=(), measures=(), n_cells=plan.n_cells, reads=[], vectors=[],
                                    gene_target={}, vector_of={}, missing=[], entries=0, seconds=0.0,
                                    whole_matrix=False, layouts=[])
        resolve_full, resolve_keep = reservation(group_features.Plan(plan.groups, empty), n_shown, codes_held)
    full = resolve_full + held + 12 * min(gene_moments.READ_AHEAD_ENTRIES, cover_entries) + _SEGMENT_TEMPORARIES
    if codes_held:
        full += HIT_MARGIN_BYTES                       # a hit reads genes without a resolve's temporaries (as features)
    return full, min(resolve_keep + held, full)


class _GenesJob(_Job):
    """One ``genes`` request past its refusals. Its grouping is looked up, claimed and kept as a grouping's own is
    (:class:`_Job`); the cells' coverage is exact once the group is known (a hit, or a table's cells), else it is the
    whole layer until the grouping is resolved, and the tier of the exact figure is then applied in the stream."""

    def __init__(self, plan, rows, mask, cover, est, cached=None, force=False, universe=None):
        self.shape, self.plan, self.rows, self.want_codes, self.grid = "genes", plan, rows, False, False
        self.universe = universe                        # a bool per cell, when the request asks for the universe
        self.force, self.tried = force, None            # force: Try anyway was asked for; tried: the run holding its slot
        self.mask, self.cover, self.estimate, self.cached, self.pinned = mask, cover, est, cached, None
        self.entries, self.lane, self.tier = est["entries"], est["lane"], est["tier"]
        if plan.groups is not None and cached is None:      # the resolve's own entries come before the genes'
            self.entries += plan.groups.entries
        self.n_cells, self.dataset_path = plan.n_cells, plan.dataset_path
        self.n_shown = plan.n_cells if rows is None else int(rows.size)
        self.confirm = plan.request.confirm
        self.limits = cost_limits.snapshot()           # the stream runs after the request: its limits are this request's

    def queued_frame(self, job):
        return {"type": "progress", "stage": "genes", "done": 0, "total": self.entries,
                **compute_stream.progress_fields(job, 0, self.entries)}

    def _refused_frame(self, est):
        message = (f"This would take about {gene_score.duration(est['seconds'])}; the limit is "
                   f"{gene_score.duration(est['max_s'])}. Use a subset." if est["tier"] == "refused" else
                   f"This would take about {est['seconds']:.0f} seconds. Send confirm: true to compute it.")
        reason = "groups_too_expensive" if est["tier"] == "refused" else "confirmation_required"
        return {"type": "result", "version": gene_moments.ALGORITHM_VERSION, "shape": "genes",
                "refused": {"reason": reason, "message": message, "seconds": est["seconds"], "tier": est["tier"],
                            "limit": est["max_s"] if est["tier"] == "refused" else est["auto_max_s"],
                            "estimate": est}}

    def frames(self, job):
        claim, events, mask, cover, est = None, None, self.mask, self.cover, self.estimate
        universe = self.universe
        entries = [0]
        tried = self.tried                              # taken before the stream when the estimate was known
        if tried is not None:
            tried.begin()

        def read(n):
            entries[0] += n
        try:
            with remote.deadline(REMOTE_COMPUTE_S if remote.is_remote_path(self.dataset_path) else None):
                grouped = self.plan.groups is not None
                cached = None
                if grouped:
                    cached, claim = (self.cached, None) if self.cached is not None else self._lookup(job)
                    if claim is not None:
                        job.depended_on = claim.awaited       # others wait for it until the grouping is filled
                yield _frame({"type": "start", **({"codes": "miss" if cached is None else "hit"} if grouped else {}),
                              "lane": self.lane, "entries_total": self.entries, "queue": job.queue(),
                              **({} if tried is None else tried.fields())})
                if grouped:
                    grouping = None
                    events = cell_groups.compute(self.plan.groups, self.rows, codes=cached,
                                                 pause=job if tried is None else tried.pause(job), on_entries=read)
                    for kind, payload in events:
                        if kind == "progress":
                            yield _frame({"type": "progress", **payload,
                                          **compute_stream.progress_fields(job, entries[0], self.entries)})
                        else:
                            grouping = payload
                    if claim is not None and grouping.refused is None:
                        claim.fill(grouping)
                    if grouping.refused is not None:
                        yield _frame({"type": "result", "version": gene_moments.ALGORITHM_VERSION, "shape": "genes",
                                      "n_shown": self.n_shown, "refused": grouping.refused})
                        return
                    if self.plan.request.all_groups:      # every group's moments must fit, now their number is known
                        with cost_limits.override(**self.limits):
                            over = gene_moments.check_all_groups(self.plan, len(grouping.groups))
                        if over is not None:
                            yield _frame({"type": "result", "version": gene_moments.ALGORITHM_VERSION,
                                          "shape": "genes", "n_shown": self.n_shown, "refused": over})
                            return
                    with cost_limits.override(**self.limits):
                        mask = gene_moments.mask_of(self.plan, self.rows, grouping)
                    if self.plan.request.universe:
                        universe = gene_moments.universe_of(self.plan, self.rows, grouping)
                    if self.mask is None:              # the exact figures, now the group is known
                        cover = gene_moments.coverage(self.plan, mask, universe)
                        with cost_limits.override(**self.limits):
                            est = gene_moments.estimate(self.plan, cover)
                            message = self._refused_frame(est)
                        if self.force and tried is None and est["tier"] == "refused":
                            # the exact figure is known now: Try anyway is honoured here, as it is before the stream when known
                            tried = self.tried = compute_stream.tried_run_of(True, est["tier"], est)
                            if tried is not None and not tried.claim():
                                yield _frame({"type": "error", "reason": "try_busy",
                                              "message": "Another tried run of yours is still going."})
                                return
                            if tried is not None:
                                tried.begin()
                        if (est["tier"] == "refused" and tried is None) or (est["tier"] == "confirm" and not (self.confirm or self.force)):
                            yield _frame(message)
                            return
                base = entries[0]                          # what the resolve read; the genes' reads follow
                for kind, payload in gene_moments.compute(self.plan, mask, pause=job if tried is None else tried.pause(job),
                                                          n_shown=self.n_shown, entries_total=cover["entries"],
                                                          universe=universe):
                    if kind == "progress":
                        yield _frame({"type": "progress", **payload, **compute_stream.progress_fields(
                            job, base + payload["done"], base + payload.get("total", cover["entries"]))})
                        continue
                    head, blocks = payload.to_reply()
                    head["estimate"] = est
                    yield _frame(head)
                    yield from compute_stream.block_bytes([array for _, array in blocks])
        except GeneratorExit:
            raise
        except gene_score.ScoreCancelled:
            if tried is not None and tried.exceeded:
                yield _frame(tried.error_frame())
            return
        except Exception as exc:
            yield _frame(_error_frame(exc))
        finally:
            if claim is not None:
                claim.abandon()
            if self.pinned is not None:
                CODES.unpin(self.pinned)
                self.pinned = None
            if events is not None:
                events.close()
            if tried is not None:
                tried.release()


def _genes_response(app_, reader, dataset_path, body, force=False):
    """``shape: "genes"``: the moments of every gene over one group (SO-8a, ``core/gene_moments.py``).

    The body: ``partitionings`` and ``group`` (a group's key), or ``sets`` and ``member`` (a table's cells), ``layer``,
    ``thresholds``, and the route's ``subset``, ``estimate_only`` and ``confirm``. Before the stream everything is
    plain HTTP as for a grouping. ``estimate_only`` answers ``{"estimate": {..., "coverage": {entries, layer_entries,
    fraction, known, n_group}}}``: the stored entries of the data chunks the group's rows touch (exact when the group
    is known: a table's cells, or a grouping in the code cache; else the whole layer, ``known`` false). A known
    estimate in the ``refused`` tier is ``413 groups_too_expensive``, in ``confirm`` without ``confirm: true`` a
    ``409``. An unknown one runs: the grouping is resolved (and kept) and the exact figure then ends the stream in
    a ``result`` frame with ``refused: {reason: groups_too_expensive | confirmation_required, ...}`` when it
    needs to. The stream is a grouping's: ``start`` (``codes`` hit or miss for a group), ``progress`` (``stage``
    ``groups`` then ``genes``, whose ``done`` and ``total`` are entries), then ``result`` (``moments`` block
    ``[n_var, 5 * thresholds]``, threshold-major) or ``error``."""
    try:
        parsed = gene_moments.parse_request(body)
        plan = gene_moments.plan(reader, dataset_path, parsed)
    except gene_score.ScoreError as exc:
        return _error(exc.status, exc.reason, exc.message, **exc.extra)
    except Exception as exc:
        return data_routes._reader_error_response(exc, dataset_path)
    rows, failure = _resolve_rows(app_, reader, dataset_path, body)
    if failure is not None:
        return failure
    n_shown = plan.n_cells if rows is None else int(rows.size)
    for ref, members in parsed.sets.items():
        if members.size != n_shown:
            return _error(400, "set_length_mismatch", f"Set '{ref}' has {members.size} cells; the request shows "
                          f"{n_shown}.", count=int(members.size), shown=n_shown)
    unpin, cached, mask, universe = None, None, None, None
    try:
        if plan.groups is not None:
            key = group_cache.key_of(dataset_path, plan.cache_key, n_shown)
            cached = None if key is None else CODES.peek(key, parsed.grouping.histograms, pin=True)
            if cached is not None:                    # pinned until the stream ends, however it ends
                unpin = lambda: CODES.unpin(key)       # noqa: E731
        if plan.groups is None or cached is not None:
            mask = gene_moments.mask_of(plan, rows, cached)
            if parsed.universe:
                universe = gene_moments.universe_of(plan, rows, cached)
        cover = gene_moments.coverage(plan, mask, universe)
        estimate = gene_moments.estimate(plan, cover, resolve=plan.groups is not None and cached is None)
        failure = None
        if parsed.estimate_only:
            failure = jsonify({"estimate": estimate, "missing": {}})
        elif mask is not None:
            failure = _genes_refusal(estimate, parsed.confirm, force)
        if failure is not None:
            if unpin is not None:
                unpin()
            return failure
        job = _GenesJob(plan, rows, mask, cover, estimate, cached=cached, force=force, universe=universe)
        if mask is not None:                          # the figure is known: a tried run takes its slot now (429 when taken)
            job.tried = compute_stream.tried_run_of(force, estimate["tier"], estimate)
            if job.tried is not None and not job.tried.claim():
                if unpin is not None:
                    unpin()
                return compute_stream.tried_busy()
        full, keep = genes_reservation(plan, n_shown, cover["entries"], codes_held=cached is not None)
    except gene_score.ScoreError as exc:
        if unpin is not None:
            unpin()
        return _error(exc.status, exc.reason, exc.message, **exc.extra)
    except BaseException:
        if unpin is not None:
            unpin()
        raise

    def admit():
        if job.lane != "heavy":
            return lambda: None
        admitted = read_guard.admit(full)
        admitted.__enter__()
        return lambda: admitted.__exit__(None, None, None)
    def release():
        if unpin is not None:
            unpin()
        if job.tried is not None:
            job.tried.release()
    try:
        return compute_stream.respond(
            job.lane, nbytes=full, keep_bytes=keep, what="this request", wait_s=QUEUE_WAIT_S, admit=admit,
            admit_bytes=full if job.lane == "heavy" else 0, on_release=release,
            work=job.frames, queued_frame=job.queued_frame, mimetype=MIMETYPE,
            headers={"X-Annzarro-Groups-Version": str(cell_groups.ALGORITHM_VERSION)})
    except BaseException:
        if job.tried is not None:
            job.tried.release()
        raise


def _respond(job, full, keep, admit, unpin, tried):
    """The stream of a request past its refusals; a tried run gives its slot back with the other releases."""
    release = unpin if tried is None else (lambda: (unpin() if unpin else None, tried.release()))
    try:
        return compute_stream.respond(
            job.lane, nbytes=full, keep_bytes=keep, what="this request", wait_s=QUEUE_WAIT_S, admit=admit,
            admit_bytes=full if job.lane == "heavy" else 0, on_release=release,
            work=job.frames, queued_frame=job.queued_frame, mimetype=MIMETYPE,
            headers={"X-Annzarro-Groups-Version": str(cell_groups.ALGORITHM_VERSION)})
    except BaseException:
        if tried is not None:
            tried.release()
        raise


def _genes_refusal(estimate, confirm, forced=False):
    """The plain-HTTP answer to a known cost tier of a genes request that may not run now, or None."""
    seconds = estimate["seconds"]
    return compute_stream.tier_refusal(
        estimate["tier"], confirm, estimate, too_expensive="groups_too_expensive", forced=forced,
        refused_message=f"This would take about {gene_score.duration(seconds)}; the limit is "
                        f"{gene_score.duration(estimate['max_s'])}. The group is spread over the matrix, and the matrix is "
                        f"read in whole chunks; use a subset.",
        confirm_message=f"This would take about {seconds:.0f} seconds. Send confirm: true to compute it.")


#: Bytes of a boxes job beside the read-ahead and the segment temporaries: one gene's values of the cells shown held as
#: float64 twice (the cells shown, then a z-score's or a segment's copy), a score's values as float64.
_BOX_VALUE_BYTES = 16


def boxes_reservation(plan, n_shown):
    """``(full, keep)`` bytes a boxes request holds on the ledger while it runs and while it has given way: the
    read-ahead (12 B an entry) and the segment temporaries, one gene's values of the cells shown twice over, each
    score's column and its own reservation, the select's bound (``binning``) and the reply's blocks."""
    work = plan.work
    entries = sum(read.entries for read in work.reads)
    keep = 0
    full = 0
    if work.reads:
        full += 12 * max(min(group_features.READ_AHEAD_ENTRIES, entries), min(entries, plan.n_cells))
        full += _SEGMENT_TEMPORARIES + _BOX_VALUE_BYTES * min(plan.n_cells, max(entries, 1))
    for vector in work.vectors:
        held = _COLUMN_ITEM * n_shown
        keep += held
        full += held
        if vector.part.score is not None:
            accumulators, read_ahead = _score_bytes(vector.part, n_shown)
            keep += 4 * n_shown + accumulators
            full += 4 * n_shown + accumulators + read_ahead
    r = plan.request
    boxes = len(work.features)
    if r.over == "groups":
        # the grouping's resolve, the statistic matrix it may hold (box_values), the one pass's block, the boxes
        groups = cell_groups.grouping_limits()["groups"]
        full += _resolve_bytes(plan.groups.top.parts, n_shown, plan.n_cells)
        held = 8 * min(group_boxes_groups.held_values(r, groups), int(cost_limits.get("box_values")))
        full += held + 40 * groups * 2                 # the matrix, and one gene's moments and a set row's sums
        keep += held
        if plan.route == "one_pass":
            full += (int(cost_limits.get("genes_all_groups_mb")) << 20) * 4     # the pass's sums and its block
        boxes = len(r.rows) * (groups if r.boxes == "group_genes" else 1)
    elif r.over == "group_cells":
        # the grouping's resolve, the codes' lookups (a group and an order for each cell shown, 8 B each, a few
        # times over), one gene's entries sorted by group, and a box per row and group
        groups = cell_groups.grouping_limits()["groups"]
        full += _resolve_bytes(plan.groups.top.parts, n_shown, plan.n_cells) + 4 * 8 * plan.n_cells
        boxes = min(len(r.features) * groups, int(cost_limits.get("box_count")))
    reply = 8 * boxes * (len(group_boxes.STATS) + r.bins + 2 * r.extremes)
    points = getattr(r, "points", None)            # (the boxes over groups take none)
    if points is not None:                             # the sample: a row and a value (4 B each) per point and feature
        reply += 8 * min(boxes * min(group_boxes_points.per_box(points, boxes).max, n_shown), int(cost_limits.get("box_points")))
    full += reply + 8 * 65_536 * 2                     # the select's counts (binning.SELECT_BUCKETS) and the reply
    keep += reply
    return full, min(keep, full)


class _BoxesJob(_Job):
    """One ``boxes`` request past its refusals: no grouping, the features' reads and their boxes."""

    def __init__(self, plan, rows):
        self.shape, self.plan, self.rows, self.want_codes, self.grid = "boxes", plan, rows, False, False
        self.tried, self.cached, self.pinned = None, None, None
        self.entries, self.lane, self.tier = plan.entries, plan.lane, plan.tier
        self.n_cells, self.dataset_path = plan.n_cells, plan.dataset_path
        self.n_shown = plan.n_cells if rows is None else int(rows.size)
        self.sets = {}

    def queued_frame(self, job):
        return {"type": "progress", "stage": "features", "done": 0, "total": len(self.plan.work.features),
                **compute_stream.progress_fields(job, 0, self.entries)}

    def frames(self, job):
        events = None
        entries = [0]
        tried = self.tried
        pause = job if tried is None else tried.pause(job)
        if tried is not None:
            tried.begin()

        def read(n):
            entries[0] += n
        try:
            with remote.deadline(REMOTE_COMPUTE_S if remote.is_remote_path(self.dataset_path) else None):
                yield _frame({"type": "start", "lane": self.lane, "entries_total": self.entries, "queue": job.queue(),
                              **({} if tried is None else tried.fields())})
                events = group_boxes.compute(self.plan, self.rows, pause=pause, on_entries=read)
                for kind, payload in events:
                    if kind == "progress":
                        yield _frame({"type": "progress", **payload,
                                      **compute_stream.progress_fields(job, entries[0], self.entries)})
                        continue
                    head, blocks = payload.to_reply()
                    yield _frame(head)
                    yield from compute_stream.block_bytes([array for _, array in blocks])
        except GeneratorExit:
            raise
        except gene_score.ScoreCancelled:
            if tried is not None and tried.exceeded:
                yield _frame(self._stopped(tried))
            return
        except Exception as exc:
            yield _frame(_error_frame(exc))
        finally:
            if events is not None:
                events.close()


def _boxes_response(app_, reader, dataset_path, body, force=False):
    """``shape: "boxes"``: box summaries of genes and scores over the cells shown (``core/group_boxes.py``; Cell-Gene
    "Gene, over cells", design cellgene-box-legend-083 A.8).

    Everything before the stream is a grouping's: ``400`` a bad request (``bad_request`` for ``bins``, ``extremes``,
    ``whisker`` or ``over`` out of range), ``estimate_only`` answers ``{"estimate", "missing"}``, the tiers answer
    ``409 confirmation_required`` and ``413 groups_too_expensive`` (``force`` tries a refused one, as for a
    grouping). The stream: ``start`` (no ``codes``), ``progress`` (stage ``features``), then ``result`` with the
    blocks ``box_stats`` ``[features, 14]``, ``box_hist`` ``[features, bins]`` and ``box_extremes``
    ``[features, 2, extremes]``, or ``error``."""
    try:
        parsed = group_boxes.parse_request(body)
        plan = group_boxes.plan(reader, dataset_path, parsed)
    except gene_score.ScoreError as exc:
        return _error(exc.status, exc.reason, exc.message, **exc.extra)
    except Exception as exc:
        return data_routes._reader_error_response(exc, dataset_path)
    estimate = plan.estimate()
    if parsed.estimate_only:
        return jsonify({"estimate": estimate, "missing": path_display.own(plan.missing)})
    job = _BoxesJob(plan, None)
    refusal = _refusal(job, {**body, "force": force}, estimate["layout"])
    if refusal is not None:
        return refusal
    tried = compute_stream.tried_run_of(force, job.tier, estimate)
    rows, failure = _resolve_rows(app_, reader, dataset_path, body)
    if failure is not None:
        return failure
    job = _BoxesJob(plan, rows)
    full, keep = boxes_reservation(plan, job.n_shown)

    def admit():
        if job.lane != "heavy":
            return lambda: None
        admitted = read_guard.admit(full)
        admitted.__enter__()
        return lambda: admitted.__exit__(None, None, None)
    if tried is not None:
        if not tried.claim():
            return compute_stream.tried_busy()
        job.tried = tried
    return _respond(job, full, keep, admit, None, tried)


def register_cell_groups_routes(app_, api_version):
    @app_.route(f"/api/{api_version}/data/cell_groups", methods=["POST"])
    @access.gate("dataset")
    def cell_groups_route():
        dataset_path = request.args.get("dataset_path")
        if not dataset_path:
            return _error(400, "bad_request", "dataset_path parameter is required")
        try:
            reader = get_reader(dataset_path)    # a missing store answers before the body is looked at, as on every route
        except Exception as exc:
            return data_routes._reader_error_response(exc, dataset_path)
        body, refusal = compute_stream.read_body(_BODY_FIELDS, MAX_BODY_BYTES)
        if refusal:
            return _error(*refusal)
        force = bool(body.pop("force", False))        # the route's, not the engine's: it reads no field of it
        count, most = _partitionings_in(body), cost_limits.get("request_partitionings")
        if count > most:
            return _error(422, "too_many_partitionings",
                          f"A request holds at most {most} partitionings, groupings used as sources "
                          f"included; this one holds {count} or more.", count=count, limit=most)
        if body.get("shape") == "genes":
            return _genes_response(app_, reader, dataset_path, body, force)
        if body.get("shape") == "boxes":
            return _boxes_response(app_, reader, dataset_path, body, force)
        try:
            if body.get("shape") == "grid":
                shape, parsed = "grid", cell_grid.parse_request(body)
                plan = cell_grid.plan(reader, dataset_path, parsed)
                missing = {}
            else:
                shape, parsed = "grouping", cell_groups.parse_request(body)
                plan = group_features.plan(reader, dataset_path, parsed)
                missing = plan.missing
        except gene_score.ScoreError as exc:
            return _error(exc.status, exc.reason, exc.message, **exc.extra)
        except Exception as exc:
            return data_routes._reader_error_response(exc, dataset_path)
        job = _Job(shape, plan, None, shape == "grouping" and parsed.want_codes)
        estimate = plan.estimate()

        if parsed.estimate_only:
            return jsonify({"estimate": estimate, "missing": path_display.own(missing)})
        refusal = _refusal(job, {**body, "force": force}, estimate["layout"])
        if refusal is not None:
            return refusal
        tried = compute_stream.tried_run_of(force, job.tier, estimate)

        rows = None
        if body.get("subset") is not None:
            raw = body["subset"]
            try:
                resolved = cell_subset.resolve(reader, dataset_path, raw if isinstance(raw, str) else json.dumps(raw),
                                               app_.config, client=None, low=False)
            except cell_subset.SubsetError as exc:
                return _error(exc.status, exc.reason, exc.message)
            except Exception as exc:
                return data_routes._reader_error_response(exc, dataset_path)
            rows = None if resolved is None else resolved.indices
        job = _Job(shape, plan, rows, job.want_codes)
        for ref, members in job.sets.items():
            if members.size != job.n_shown:
                return _error(400, "set_length_mismatch",
                              f"Set '{ref}' has {members.size} cells; the request shows {job.n_shown}.",
                              count=int(members.size), shown=job.n_shown)
        unpin = None
        if shape == "grouping":                        # a hit reads no column: its lane and memory are its features'
            key = group_cache.key_of(dataset_path, plan.groups.cache_key, job.n_shown)
            cached = None if key is None else CODES.peek(key, parsed.histograms, pin=True)
            if cached is not None:                     # pinned until the stream ends, however it ends
                job = _Job(shape, plan, rows, job.want_codes, cached=cached)
                unpin = lambda: CODES.unpin(key)       # noqa: E731

        full, keep = reservation(plan, job.n_shown, codes_held=job.cached is not None)

        def admit():
            if job.lane != "heavy":
                return lambda: None
            admitted = read_guard.admit(full)
            admitted.__enter__()
            return lambda: admitted.__exit__(None, None, None)
        if tried is not None:
            if not tried.claim():
                if unpin is not None:
                    unpin()
                return compute_stream.tried_busy()
            job.tried = tried
        return _respond(job, full, keep, admit, unpin, tried)
