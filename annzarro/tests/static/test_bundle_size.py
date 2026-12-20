"""Guard (0.8.0): the Plotly bundle stays within plan 1.7.

Today 1,937,293 bytes (609,385 gzip). F6 adds heatmap, bar, pie and contour (measured 2,042,146 and 646,531); the
budget was 2,060,000 bytes and 655,000 gzip. 0.8.3 builds plotly.js's strict variant (precompiled regl shaders, so the page's
policy needs no 'unsafe-eval'): measured 2,307,107 and 719,029, budget 2,320,000 and 740,000. The fork's depth-blended 3D
transparency and one-vertex disc markers (02ee26646) add shader code: measured 2,339,612 and 729060, budget 2,360,000 and 740,000. The fork's perf-083 work (zero-copy positions, on-demand 3D picking, scattergl level of
detail) measured 2,363,607 and 738,306; the operator's decision of 2026-12-04 raised the raw budget to 2,370,000.
Nothing else may grow the file the page loads.

The packed size is taken with bzip2 since 0.9.9: gzip gives another number with every zlib (that file: 739,902 with the stock
one, 738,721 with 1.2.11 of Ubuntu, 741,687 with zlib-ng), so the test passed or failed by the computer. bzip2 gives 638,585
everywhere. Its budget leaves the room the stock gzip had, 98 bytes: 638,683.
"""
import bz2
import glob
import os
import zlib

import pytest

MAX_BYTES = 2_370_000
MAX_PACKED = 638_683
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def sizes(data):
    return len(data), len(bz2.compress(data, 9))


def over(data, max_bytes=MAX_BYTES, max_packed=MAX_PACKED):
    raw, packed = sizes(data)
    out = []
    if raw > max_bytes:
        out.append(f"{raw:,} bytes, budget {max_bytes:,}")
    if packed > max_packed:
        out.append(f"{packed:,} bzip2, budget {max_packed:,}")
    return out


def require_stock_zlib():
    """``ANNZARRO_REQUIRE_STOCK_ZLIB=1`` (the CI job of LAPTOP-QUEUE LQ1): the gzip size means something only under stock zlib."""
    if os.environ.get("ANNZARRO_REQUIRE_STOCK_ZLIB") == "1" and "zlib-ng" in zlib.ZLIB_RUNTIME_VERSION:
        pytest.fail(f"ANNZARRO_REQUIRE_STOCK_ZLIB=1 and this Python links {zlib.ZLIB_RUNTIME_VERSION}", pytrace=False)


def test_bundle_within_budget():
    require_stock_zlib()
    paths = glob.glob(os.path.join(REPO, "scripts", "plotly", "plotly-*-annzarro.min.js"))
    assert len(paths) == 1, f"expected one built bundle in scripts/plotly, found {paths}"
    with open(paths[0], "rb") as fh:
        bad = over(fh.read())
    assert not bad, os.path.basename(paths[0]) + ": " + "; ".join(bad)


def test_planted_oversize_is_found():
    big = os.urandom(MAX_BYTES + 1)                       # random bytes do not compress
    assert len(over(big)) == 2
    assert over(b"x" * 1000) == []
    assert over(b"x" * 1000, max_bytes=10) == ["1,000 bytes, budget 10"]
