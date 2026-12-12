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

## LQ2 (open) `test_rapid_settle` [large-three_plots_in_turn] fails 5/5 on the nexus at baseline
- Commit: 687ad2ce (baseline, = v0.9.1 + design files); not touched by the agent work.
- Check: `ANNZARRO_REQUIRE_BROWSER=1 python -m pytest annzarro/tests/browser/test_rapid_settle.py -k large-three_plots_in_turn`
  on macOS (and, if possible, the CI runner); expect 2 passed.
- Nexus result: `test_settle` and `test_plot_draws_once` [large-three_plots_in_turn] fail with
  "P1: 4 requests in flight, 3 of them needed by the final view", in both baseline full suites and in 5 of 5 repeats
  (Slurm 13969248). Chromium 156 headless shell, SwiftShader WebGL, Linux, glibc-2.39 userland via patchelf.
- Why not here: the test reads no clock, so a host-only failure points at the browser build or environment, which
  only a second machine can separate. If it also fails on macOS it is a 0.9.1 defect (P1: a request not needed by the
  final view is left in flight) and becomes a work item.
- Depends on it: nothing in M1; the nexus treats these two ids as known failures at every gate until answered.

## LQ3 (open) Listing-signature tests: coarse file timestamps on the nexus kernel
- Commit: 687ad2ce (baseline); not touched by the agent work.
- Check: `python -m pytest annzarro/tests/server/test_dataset_listing_consolidated.py::test_an_in_place_rewrite_of_zmetadata_changes_the_listing_signature annzarro/tests/server/test_admin_audit.py::test_verify_cached_follows_changes`
  five times on macOS; expect 5 of 5 passes.
- Nexus result: fail intermittently at baseline (repeat 5, Slurm 13969281: `test_verify_cached_follows_changes` failed
  in 4 runs, the `.zmetadata` test in 3 runs). The failing signature shows the rewritten file with the same size and the
  same nanosecond mtime as before: Linux 5.4 stamps files with a coarse (per-tick) clock, so a same-size rewrite within
  one tick is invisible to an mtime-based signature. Newer kernels (multigrain timestamps) and APFS do not do this.
- Why not here: needs a host with fine-grained file timestamps.
- Depends on it: nothing in M1. If it also fails on macOS, the listing signature needs a content check (a work item).
