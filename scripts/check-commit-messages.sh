#!/usr/bin/env bash
# Fails when a commit in BASE..HEAD has a Co-authored-by line crediting Claude.
# Usage: scripts/check-commit-messages.sh BASE HEAD (BASE empty or all zeros: HEAD alone).
set -euo pipefail
base=${1:-}
head=${2:-HEAD}
if [ -z "$base" ] || [ "$base" = "0000000000000000000000000000000000000000" ]; then
  commits=$(git rev-list -1 "$head")
else
  commits=$(git rev-list "$base..$head")
fi
bad=0
for commit in $commits; do
  if grep -i -q -E '^co-authored-by:.*(claude|anthropic)' <<< "$(git log -1 --format=%B "$commit")"; then
    echo "::error::$(git log -1 --format='%h %s' "$commit" | cut -c1-120): a Co-authored-by line credits Claude. Remove it from the commit message before this lands."
    bad=1
  fi
done
if [ "$bad" -eq 0 ]; then
  echo "No commit credits Claude as a co-author ($(echo "$commits" | grep -c .) checked)."
fi
exit "$bad"
