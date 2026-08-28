#!/usr/bin/env bash
# publish.sh — refresh the bundled data snapshots + the map, and push them so the shared repo and the
# GitHub Pages site are current. Run this after a refresh (`bash run_prep.sh`) when you want to publish.
#
#   bash publish.sh
#
# It does NOT scrape or change any data — it only snapshots what's already on disk and pushes.
set -e
cd "$(dirname "$0")"

# 1. refresh the bundled ground-truth tracker from your live master (env var, else the parent folder)
MASTER="${BROADWAY_TRACKER:-../Broadway Plan Tracker.xlsb}"
if [ -f "$MASTER" ]; then
  cp "$MASTER" "Broadway Plan Tracker.xlsb"
  echo "== refreshed bundled tracker from: $MASTER"
else
  echo "== no live master at '$MASTER' — keeping the committed tracker snapshot"
fi

# 2. regenerate the map (index.html) from the current working sheet + refresh the coordinate cache
echo "== regenerating map"
python make_map.py

# 3. commit + push whatever changed (the .gitignore keeps private backups/caches out)
git add -A
if git diff --cached --quiet; then
  echo "== nothing changed — repo already up to date."
else
  git commit -m "Publish: refresh bundled tracker/sheet + map ($(date +%Y-%m-%d))"
  git push origin main
  echo "== pushed. Live map + repo updated: https://akhan2106.github.io/broadway-map/"
fi
