#!/usr/bin/env bash
# Phase (b) end-to-end: discover NEW Broadway rezonings -> download -> slice -> extract -> review XLSX.
# Default = new-apps-only. Pass --refresh-existing or --all to widen scope.
cd "$(dirname "$0")" || exit 1
# no `set -e`: per-app failures must NOT abort the batch — they become flagged review rows.

echo "== 1/5 discover new apps =="
python phase_b.py discover "$@"
slugs=$(cat phase_b_slugs.txt 2>/dev/null)
if [ -z "$slugs" ]; then echo "No new apps — nothing to do."; exit 0; fi

echo "== 2/5 download + slice booklets =="
MANIFEST_FILE=phase_b_manifest.json python download_and_slice.py

echo "== 3/5 extract stats (batched claude -p session, no API key) =="
SLUGS="$slugs" BATCH=5 TIMEOUT=700 bash run_extract_batch.sh

echo "== 4/5 parse extractions =="
python parse_extracted.py

echo "== 5/5 assemble highlighted review XLSX =="
python phase_b.py assemble
echo "Done."
