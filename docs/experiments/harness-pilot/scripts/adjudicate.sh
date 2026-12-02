#!/usr/bin/env bash
# Adjudicate one diff's findings with the two adjudicators of cross-family-review.md, in parallel, blind to builder.
# Usage: adjudicate.sh <id>   (needs reviews/<id>/output.json and the review copy from review.sh)
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
. "$D/env.sh"
id=$1
R=$OUT/reviews/$id
A=$OUT/adjudications/$id
copy=$S/review-copies/$id
mkdir -p "$A"
n=$(python3 "$D/findings.py" "$R/output.json" "$A/findings.json" "$A/findings-key.json") || exit 1
echo "$n"
[[ $n != "0 findings" ]] || { echo "nothing to adjudicate" >"$A/skipped.txt"; exit 0; }
python3 - "$OUT/prompts/adjudicate.md" /Users/juan/.local/state/cos/cos-cos/briefs/cos-test-orphans.md "$R/diff.patch" \
  "$A/findings.json" >"$A/prompt.md" <<'PY'
import sys
tpl, brief, diff, findings = (open(p).read() for p in sys.argv[1:])
print(tpl.replace("{BRIEF}", brief.strip()).replace("{DIFF}", diff.rstrip()).replace("{FINDINGS}", findings.strip()), end="")
PY
cd "$copy" || exit 1
(
  s=$(date +%s)
  timeout 1500 claude -p --model claude-opus-5-5 --effort high --restricted \
    --disallowedTools Edit Write NotebookEdit Agent WebFetch WebSearch --output-format json \
    <"$A/prompt.md" >"$A/claude.json" 2>"$A/claude.stderr"
  echo "claude exit=$? seconds=$(( $(date +%s) - s ))" >"$A/claude.timing"
) &
(
  s=$(date +%s)
  timeout 1500 codex exec -m gpt-6.2-astra -c model_reasoning_effort=high -s read-only -C "$copy" \
    -o "$A/codex.last.md" --json "$(cat "$A/prompt.md")" >"$A/codex.jsonl" 2>"$A/codex.stderr"
  echo "codex exit=$? seconds=$(( $(date +%s) - s ))" >"$A/codex.timing"
) &
wait
cat "$A"/*.timing
