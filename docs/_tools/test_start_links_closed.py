"""Fail-before test of start_links.check for closed panels (needs the demo store; starts a server).

  START_LINKS_PORT=8895 python docs/_tools/test_start_links_closed.py

1. split_panels separates tile ids from closed ones.
2. A real set with closed panels passes: they are found, closed, in the restored state.
3. The same set with one more closed panel the app cannot restore (an unknown type, so it is
   absent from the restored state) FAILS. The check must not pass a closed panel it cannot find.
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import start_links as sl  # noqa: E402
from shots import start_link  # noqa: E402

SRC = sl.PANELSETS / "tutorials" / "tut-dotplot-markers.json"
ps = json.loads(SRC.read_text())
open_ids, closed = sl.split_panels(ps["view"])
assert len(open_ids) == 1 and len(closed) == 8, (open_ids, closed)
assert set(closed.values()) == {"gene-signature"}, closed

tmp = Path(tempfile.mkdtemp(prefix="sl-closed-"))


def write(name, ps_):
    f = tmp / f"{name}.json"
    f.write_text(json.dumps(ps_))
    f.with_suffix(".url.txt").write_text(start_link(ps_["dataset"], ps_["view"]) + "\n")
    return f


good = write("good", ps)
bad = copy.deepcopy(ps)
bad["view"]["layout"]["panelConfigs"]["no-such-panel-1700000000000"] = {"id": "no-such-panel-1700000000000"}
bad = write("bad", bad)

assert sl.check(files=[good]) == 0, "a set whose closed panels are all restored must pass"
assert sl.check(files=[bad]) == 1, "a closed panel absent from the restored state must fail"
print("OK")
