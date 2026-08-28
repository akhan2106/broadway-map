#!/usr/bin/env bash
# Option A: extract a BATCH of slices per ONE claude -p session (the session reads each PDF and writes
# each extraction JSON itself), instead of a separate session per file. Pays the session-startup cost
# once per batch -> much less overhead/throttling. Stays on the Claude subscription.
#   env: BATCH (slices per session, default 5), MODEL, TIMEOUT (per batch), SLUGS (comma subset)
cd "$(dirname "$0")" || exit 1
mkdir -p extracted_raw
MODEL="${MODEL:-claude-sonnet-4-6}"
BATCH="${BATCH:-5}"
TIMEOUT="${TIMEOUT:-600}"
SKILL_FILE="${SKILL_FILE:-broadway_extraction_skill.md}"
SKILL="$(cat "$SKILL_FILE")"
[ -n "$SKILL" ] || { echo "ERROR: skill file '$SKILL_FILE' empty/missing"; exit 1; }

# collect pending slices (no current-schema extraction yet)
pending=()
for f in slices/*__stats.pdf; do
  [ -e "$f" ] || break
  sl=$(basename "$f" | sed 's/__stats.pdf//')
  if [ -n "$SLUGS" ] && [[ ",$SLUGS," != *",$sl,"* ]]; then continue; fi
  out="extracted_raw/$sl.json"
  if [ -s "$out" ] && grep -q 'current_zoning' "$out" 2>/dev/null; then continue; fi
  pending+=("$f")
done
echo "${#pending[@]} slices pending; batch size $BATCH"
[ ${#pending[@]} -eq 0 ] && { echo "nothing to extract"; exit 0; }

i=0; b=0
while [ $i -lt ${#pending[@]} ]; do
  batch=("${pending[@]:i:BATCH}"); i=$((i+BATCH)); b=$((b+1))
  list=""
  for f in "${batch[@]}"; do
    sl=$(basename "$f" | sed 's/__stats.pdf//')
    list+=$'\n'"- Read the PDF \"$f\", extract per the SPEC, and Write ONLY the resulting JSON object to \"extracted_raw/$sl.json\""
  done
  PROMPT="You are extracting City of Vancouver rezoning PROJECT STATISTICS from several sliced PDF booklets in ONE session. Do EACH task below in turn — read the PDF, extract per the SPEC, then use the Write tool to save ONLY the JSON object (no markdown, no prose) to the exact path given. Complete ALL tasks.

TASKS:$list

SPEC:
$SKILL"
  echo "== batch $b: ${#batch[@]} slices (one session) =="
  timeout "$TIMEOUT" claude -p "$PROMPT" --allowedTools "Read,Write" --dangerously-skip-permissions --model "$MODEL" >/dev/null 2>>extract_errors.log
  for f in "${batch[@]}"; do
    sl=$(basename "$f" | sed 's/__stats.pdf//')
    if [ -s "extracted_raw/$sl.json" ] && grep -q current_zoning "extracted_raw/$sl.json" 2>/dev/null; then echo "  OK $sl"; else echo "  MISS $sl (retries next run)"; fi
  done
done
echo "batch extraction done ($b session(s))"
