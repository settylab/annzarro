# Laptop and operator queue

One entry per item: commit; what to check and how; expected; why not on the nexus; what depends on it.
Status: open | done | failed (notes) | changed | waived.

## LQ1 (open) Bundle gzip budget: host-sensitive on the nexus
- Commit: 687ad2ce (baseline) and every later commit.
- Check: `python -m pytest annzarro/tests/static/test_bundle_size.py` with a Python whose zlib is stock zlib (CI's,
  macOS python.org or Homebrew); expect pass.
- Nexus result: `test_bundle_within_budget` / `test_bundle_stays_within_its_size_budget` fail with
  "plotly-2.35.3-annzarro.min.js: 741,687 gzip, budget 740,000". The nexus Python (Homebrew 3.13) links zlib-ng
  (`zlib.ZLIB_VERSION` = `1.3.1.zlib-ng`), which compresses differently; the same file under stock zlib 1.2.11 gives
  738,721 bytes (passes). No code change made; the test is untouched.
- Why not here: no stock-zlib Python 3.11+ on the nexus host.
- Depends on it: nothing; the nexus treats this one failure as known at every gate.
