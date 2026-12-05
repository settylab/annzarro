#!/usr/bin/env bash
# Succeeds only if full-suite.yml (L3) has a successful, non-partial run whose head
# commit is exactly the given commit. Used as the first job of release.yml and
# build.yml, and runnable by hand before tagging:
#
#   GH_TOKEN=$(gh auth token) .github/scripts/check-l3-green.sh <sha> [owner/repo]
#
# A dispatch with a `tests` list is titled "[partial]" and never counts. Scheduled
# runs of other branches are dispatched on those branches (see full-suite.yml), so
# a run's head commit is always the commit whose tests it ran (workflow_run runs: see below).
set -euo pipefail

sha="${1:?usage: check-l3-green.sh <commit sha> [owner/repo]}"
repo="${2:-${GITHUB_REPOSITORY:-}}"
if [ -z "$repo" ]; then
  repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
fi

# A run can end "success" with every test job skipped (an ordinary PR, a nightly
# that found a green commit), so a run only counts when its "L3 verdict" job ran and
# passed. That job exists only when the matrix ran, and fails unless every cell passed.
# A run counts by its head commit, except runs triggered by workflow_run (a push to main
# after Tests passed): GitHub gives those the head of main at trigger time, which may be
# newer than the commit Tests tested, so they are matched by their title
# "main @ <tested sha>" (full-suite.yml run-name) instead.
ids=$(gh api "repos/$repo/actions/workflows/full-suite.yml/runs?head_sha=$sha&status=success&per_page=100" \
  --jq '.workflow_runs[]
        | select(.head_sha == "'"$sha"'" and .conclusion == "success" and .event != "workflow_run")
        | select((.display_title // "") | contains("[partial]") | not)
        | .id')
ids="$ids
$(gh api "repos/$repo/actions/workflows/full-suite.yml/runs?event=workflow_run&status=success&per_page=100" \
  --jq '.workflow_runs[]
        | select(.conclusion == "success" and ((.display_title // "") | endswith("main @ '"$sha"'")))
        | .id')"

runs=""
for id in $ids; do
  ok=$(gh api "repos/$repo/actions/runs/$id/jobs?per_page=100" \
    --jq '[.jobs[] | select(.name == "L3 verdict" and .conclusion == "success")] | length')
  if [ "$ok" -gt 0 ]; then
    runs="$runs https://github.com/$repo/actions/runs/$id"
  fi
done

if [ -z "${runs# }" ]; then
  echo "::error::No green Full suite (L3) run on commit $sha. Run full-suite.yml on this commit (push to main, the release PR, or workflow_dispatch on the branch) and wait for it to pass before tagging." >&2
  exit 1
fi
echo "Full suite (L3) is green on $sha:"
echo "$runs"
