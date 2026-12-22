#!/bin/bash
# Final gate for the 0.8.2 docs fix (package 4). Run from the repo root on the merged tree.
# Usage: PY=<python> OUT=<html dir> docs/_tools/final_gate_082.sh            all steps
#        STEP4_SHARD=I/N START_LINKS_PORT=889x ANNZARRO_DOCS_DATA=<dir> ONLY=4 PY=... docs/_tools/final_gate_082.sh
#          runs only step 4 on shard I of N (each shard is one run-test call, to fit the time limit)
set -u
PY=${PY:-python}
# step 4 requires every link: the Tahoe-100M views are checked against this store unless another is named
export ANNZARRO_SCALE_STORE="${ANNZARRO_SCALE_STORE:-$HOME/annzarro-test-data/demo-clones/tahoe_95.6M.zarr}"
fail=0
if [ "${ONLY:-}" != 4 ]; then
echo "== 1. log2 grep (only the two math.log2 code lines each in chunking.md, preparing-a-store.md allowed)"
hits=$(grep -rnE "log2|log₂" docs --include='*.md' | grep -vE "math\.log2")
[ -z "$hits" ] && echo ok || { echo "$hits"; fail=1; }
echo "== 2. old example genes / phrases in the six rewritten tutorials"
T=docs/tutorials
grep -nE "S100a9|S100a8|Cd79a|hsc_fold_change|hsc_vs_monocyte|stem cells change|naive and memory" \
  $T/cells-and-genes.md $T/compare-cell-states.md $T/group-statistics.md $T/marker-dot-plot.md $T/gene-set-analysis.md $T/gene-groups.md \
  || echo "none"
echo "(review hits by hand: marker-dot-plot Part 1 marker genes are expected)"
echo "== 3. cross-page numbers (table 0.6): counts per page, review for disagreement"
for pat in "7,018" "190" "-0\.061" "-0\.31" "\+0\.30" "\+0\.24" "\+0\.41" "1,792" "180" "123" "115" "75 "; do
  echo "-- $pat"; grep -rlE --include='*.md' -- "$pat" docs/tutorials docs/data docs/paper | tr '\n' ' '; echo
done
for pat in "5 groups · 1,792 of 8,090" "Monocyte \| Young" "tut-cg-column" "Both ages sampled"; do
  echo "-- $pat"; grep -rnE --include='*.md' -- "$pat" docs | cut -c1-160
done
fi
echo "== 4. start_links check ${STEP4_SHARD:-all}"
$PY docs/_tools/start_links.py check --require-all ${STEP4_SHARD:+--shard $STEP4_SHARD} || fail=1
if [ "${ONLY:-}" != 4 ]; then
echo "== 5. sphinx -W"
$PY -m sphinx -W -b html docs ${OUT:-/tmp/docs-gate-html} || fail=1
fi
echo "== gate exit: $fail"; exit $fail
