#!/usr/bin/env bash
# Step 3 (NO API KEY): extract stats from every slice using headless `claude -p`
# (runs on your Claude subscription). Bounded parallelism + per-call timeout + atomic writes.
cd "$(dirname "$0")" || exit 1
mkdir -p extracted_raw
MODEL="${MODEL:-claude-sonnet-4-6}"
MAXJOBS="${MAXJOBS:-4}"
TIMEOUT="${TIMEOUT:-360}"

# Single source of truth for the extraction spec (schema + rules). Every claude -p call below injects
# this file verbatim, so all applications are extracted with identical fields/rules/detail.
SKILL_FILE="${SKILL_FILE:-broadway_extraction_skill.md}"
SKILL="$(cat "$SKILL_FILE")"
[ -n "$SKILL" ] || { echo "ERROR: extraction skill file '$SKILL_FILE' is empty/missing"; exit 1; }

one() {
  local f="$1" slug out tmp PROMPT
  slug=$(basename "$f" | sed 's/__stats.pdf//')
  out="extracted_raw/$slug.json"; tmp="extracted_raw/.$slug.tmp"
  # "done" only if extracted with the CURRENT schema (must contain the identity field current_zoning);
  # older stats-only extractions re-run automatically to pick up the new identity fields.
  if [ -s "$out" ] && grep -q 'current_zoning' "$out" 2>/dev/null; then echo "skip(done) $slug"; return; fi
  PROMPT="Read the PDF file at $f and extract its data EXACTLY per the following spec.

$SKILL"
  timeout "$TIMEOUT" claude -p "$PROMPT" --allowedTools "Read" --dangerously-skip-permissions --output-format json --model "$MODEL" > "$tmp" 2>>extract_errors.log
  if [ -s "$tmp" ] && grep -q '"result"' "$tmp" 2>/dev/null; then mv "$tmp" "$out"; echo "OK $slug"; else rm -f "$tmp"; echo "FAIL/timeout $slug"; fi
}

n=0
for f in slices/*__stats.pdf; do
  [ -e "$f" ] || { echo "no slices"; exit 1; }
  sl=$(basename "$f" | sed 's/__stats.pdf//')
  if [ -n "$SLUGS" ] && [[ ",$SLUGS," != *",$sl,"* ]]; then continue; fi
  one "$f" &
  n=$((n+1))
  while [ "$(jobs -r | wc -l)" -ge "$MAXJOBS" ]; do wait -n 2>/dev/null || sleep 2; done
done
wait
echo "extraction pass done ($n slices considered)"
