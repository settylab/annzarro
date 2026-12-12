"""The stage frame refuses every request that is not a read (static/js/stage/stage-mode.js), and a route added later is refused until it is
listed there: this walks the URL map of an app with agents on and sign-in on, and compares it with the frame's own list of reads."""
import re
from pathlib import Path

from annzarro.tests.server.agent_helpers import make_world

STAGE = Path(__file__).resolve().parents[3] / "static" / "js" / "stage" / "stage-mode.js"
#: the POST routes that only read, which the app calls while it draws
READS = {"/api/v1/data/cell_groups", "/api/v1/data/gene_score", "/api/v1/datasets/lookup"}


def frame_reads():
    text = STAGE.read_text()
    found = re.search(r"var READS = /(.+)/;", text)
    assert found, "stage-mode.js lists the reads it lets through as READS"
    return re.compile(found.group(1).replace("\\/", "/"))


def non_get_paths(app):
    out = set()
    for rule in app.url_map.iter_rules():
        if rule.methods - {"GET", "HEAD", "OPTIONS"}:
            out.add(re.sub(r"<[^>]+>", "x", rule.rule))
    return out


def test_the_frame_lets_through_exactly_the_known_reads_and_refuses_every_other_write(tmp_path):
    app = make_world(tmp_path, auth=True)
    reads, paths = frame_reads(), non_get_paths(app)
    assert len(paths) > 40, "the walk found the app's write routes"
    allowed = {p for p in paths if reads.search(p)}
    assert allowed == READS, f"the frame lets through {sorted(allowed ^ READS)} that this test does not list as a read"
    for sample in ("/api/v1/sessions/duplicate", "/api/v1/sessions/rename", "/api/v1/sessions/owner", "/api/v1/sessions/save", "/api/v1/agent/pair"):
        assert sample in paths or any(re.fullmatch(re.sub("x", "[^/]+", p), sample) for p in paths), sample
        assert not reads.search(sample), f"{sample} must be refused in the frame"
