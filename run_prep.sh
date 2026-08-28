#!/usr/bin/env bash
# PREP (Broadway Plan, deterministic): discover + classify (new / revised-stats / dates-update) ->
# download + slice ALL new+revised booklets -> emit the work order. After this, process the PDFs in
# slices/ with a Claude Code session (this one or a fresh one) following CLAUDE_CODE_INSTRUCTIONS.md.
cd "$(dirname "$0")" || exit 1

echo "== 1/5 discover + classify =="
python prep.py classify "$@"

slugs=$(cat prep_slugs.txt 2>/dev/null)
if [ -n "$slugs" ]; then
  echo "== 2/5 download + slice all new + revised-stats booklets =="
  MANIFEST_FILE=prep_manifest.json python download_and_slice.py
else
  echo "== 2/5 no booklets needed (only dates-updates / unchanged) =="
fi

echo "== 3/5 referral reports for APPROVED apps (booklet removed; stats in Appendix G/H) =="
python download_referrals.py

echo "== 4/5 finalize work order =="
python prep.py finalize

echo "== 5/5 auto-apply confirmed Council outcomes (approvals / referred-back) to the sheet =="
python apply_outcomes.py

echo ""
echo "DOWNLOAD COMPLETE ($(pwd))."
echo "Next: (a) if new/revised apps were found, follow CLAUDE_CODE_INSTRUCTIONS.md to extract the slices/"
echo "PDFs into Broadway_Claude_<date>.xlsx; (b) regenerate + push the map (python make_map.py; git -C deploy ...)."
