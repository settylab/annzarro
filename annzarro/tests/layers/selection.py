"""``--select-from FILE[:lane]``: run exactly the tests a manifest names.

The manifest is one of
  * a JSON object ``{"lanes": {"python": [...], "browser": [...]}}`` (or the lanes at the top level), where an
    entry is a node id string or an object with an ``"id"`` key (the L1 manifest keeps seconds and a reason
    beside it); ``FILE:lane`` picks the lane, and a manifest with several lanes needs one named;
  * a JSON array of entries;
  * a text file, one node id per line (blank lines and ``#`` comments ignored).

Selection is exact. A listed id that the run does not collect is an error (``pytest.UsageError``), never a
silent pass: a renamed test must not drop out of a gate unnoticed. Every id is compared as collected, i.e.
relative to the rootdir, with the parametrisation in brackets.
"""
import json
import os
import sys

import pytest

OPTION = "--select-from"


def _entry_id(entry):
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict) and isinstance(entry.get("id"), str):
        return entry["id"]
    raise pytest.UsageError("%s: an entry is neither a node id nor an object with an 'id': %r" % (OPTION, entry))


def _split_spec(spec):
    """``FILE`` or ``FILE:lane`` -> (path, lane or None). A path that exists as given wins."""
    if os.path.exists(spec):
        return spec, None
    path, sep, lane = spec.rpartition(":")
    if sep and path and lane and os.path.exists(path):
        return path, lane
    return spec, None


def read_manifest(spec):
    """The node ids a ``--select-from`` value names, in file order, without duplicates."""
    path, lane = _split_spec(spec)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise pytest.UsageError("%s: cannot read %s: %s" % (OPTION, path, exc))
    if path.endswith(".json"):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise pytest.UsageError("%s: %s is not valid JSON: %s" % (OPTION, path, exc))
        if isinstance(data, dict):
            lanes = data["lanes"] if isinstance(data.get("lanes"), dict) else data
            if lane is None:
                if len(lanes) != 1:
                    raise pytest.UsageError("%s: %s has lanes %s; name one (%s FILE:lane)"
                                            % (OPTION, path, sorted(lanes), OPTION))
                lane = next(iter(lanes))
            if lane not in lanes:
                raise pytest.UsageError("%s: %s has no lane %r (has %s)" % (OPTION, path, lane, sorted(lanes)))
            entries = lanes[lane]
        else:
            if lane is not None:
                raise pytest.UsageError("%s: %s has no lanes, so :%s cannot apply" % (OPTION, path, lane))
            entries = data
        if isinstance(entries, dict) and isinstance(entries.get("tests"), list):
            entries = entries["tests"]              # the picker's shape: {"budget": ..., "tests": [{"id": ...}]}
        if not isinstance(entries, list):
            raise pytest.UsageError("%s: the lane in %s is not a list" % (OPTION, path))
        ids = [_entry_id(e) for e in entries]
    else:
        if lane is not None:
            raise pytest.UsageError("%s: a text manifest has no lanes (got :%s)" % (OPTION, lane))
        ids = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    seen = set()
    ordered = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            ordered.append(i)
    if not ordered:
        raise pytest.UsageError("%s: %s names no tests" % (OPTION, spec))
    return ordered


def select_items(config, items):
    """Keep exactly the manifest's tests (in collection order); error on a listed id that was not collected."""
    spec = config.getoption("select_from")
    if not spec:
        return
    wanted = read_manifest(spec)
    collected = {it.nodeid for it in items}
    missing = [i for i in wanted if i not in collected]
    if missing and config.getoption("select_missing") == "warn":
        # a run on another environment (Python 3.10 with zarr 2: no format 3 cases, no gunicorn) lacks tests the manifest,
        # picked on the full environment, names; the strict runs (the gate's manifest stage, the 3.13 job) still catch a rename
        sys.stderr.write("\n%s: %d of %d listed tests do not exist in this environment and are left out (--select-missing warn)\n"
                         % (OPTION, len(missing), len(wanted)))
        missing = []
        wanted = [i for i in wanted if i in collected]
    if missing:
        shown = "\n  ".join(missing[:20])
        more = "\n  ... and %d more" % (len(missing) - 20) if len(missing) > 20 else ""
        message = ("%s: %d of %d listed tests were not collected (renamed, deleted, or filtered "
                   "out by other arguments):\n  %s%s" % (OPTION, len(missing), len(wanted), shown, more))
        if hasattr(config, "workerinput"):
            # an xdist worker: the controller reports the crash as an INTERNALERROR without our text
            os.write(2, ("\n" + message + "\n").encode("utf-8", "replace"))
        raise pytest.UsageError(message)
    keep_ids = set(wanted)
    keep = [it for it in items if it.nodeid in keep_ids]
    dropped = [it for it in items if it.nodeid not in keep_ids]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = keep
    config._annzarro_select = "select-from %s: %d tests" % (spec, len(keep))
