#!/bin/bash
# Final gate for the 0.8.2 docs fix (package 4). Run from the repo root on the merged tree.
# Usage: PY=<python> docs/_tools/final_gate_082.sh
set -u
PY=${PY:-python}
fail=0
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
  echo "-- $pat"; grep -rlE -- "$pat" docs/tutorials docs/data docs/paper --include='*.md' | tr '\n' ' '; echo
done
for pat in "5 groups · 1,792 of 8,090" "Monocyte \| Young" "tut-cg-column" "Both ages sampled"; do
  echo "-- $pat"; grep -rnE -- "$pat" docs --include='*.md' | cut -c1-160
done
echo "== 4. start_links check"
$PY docs/_tools/start_links.py check || fail=1
echo "== 5. sphinx -W"
$PY -m sphinx -W -b html docs ${OUT:-/tmp/docs-gate-html} || fail=1
echo "== gate exit: $fail"; exit $fail
