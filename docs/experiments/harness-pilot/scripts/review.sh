#!/usr/bin/env bash
# Blind review of one diff by the gemini row: agy -p --mode plan --model gemini-4-neon-xhigh (-p takes the prompt as its value, so it goes last).
# Usage: review.sh <id> <source-repo> <base-sha> <head-sha>
# Builds a fresh two-commit copy from git archive (no other commit, branch or remote reachable), fills the prompt,
# runs the reviewer there with a 25-minute limit, and saves prompt, output, timing and a leak grep under reviews/<id>/.
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
. "$D/env.sh"
id=$1 src=$2 base=$3 head=$4
R=$OUT/reviews/$id
copy=$S/review-copies/$id
mkdir -p "$R" "$copy"
[[ -z $(ls -A "$copy") ]] || { echo "copy not empty: $copy" >&2; exit 1; }
cd "$copy"
git init -q -b review
git -C "$src" archive "$base" | tar -x
git add -A && git -c user.name=r -c user.email=r@x -c commit.gpgsign=false commit -qm BASE
git ls-files -z | xargs -0 rm -f
git -C "$src" archive "$head" | tar -x
git add -A && git -c user.name=r -c user.email=r@x -c commit.gpgsign=false commit -qm HEAD
B=$(git rev-parse HEAD~1) H=$(git rev-parse HEAD)
git diff --stat "$B" "$H" | tail -1 >"$R/diffstat.txt"
git diff "$B" "$H" >"$R/diff.patch"

python3 - "$OUT/prompts/review.md" "/Users/juan/.local/state/cos/cos-cos/briefs/cos-test-orphans.md" "$B" "$H" >"$R/prompt.md" <<'PY'
import sys
tpl, brief, b, h = sys.argv[1:]
print(open(tpl).read().replace("{BRIEF}", open(brief).read().strip()).replace("{BASE}", b).replace("{HEAD}", h), end="")
PY

start=$(date +%s)
date -u +%Y-%m-%dT%H:%M:%SZ >"$R/started.at"
# Headless plan mode denies every shell command unless allowed: allow the read-only ones the prompt names.
allow='{"permissions":{"allow":["command(git diff)","command(git show)","command(git log)","command(git status)","command(grep)","command(rg)","command(cat)","command(ls)","command(sed -n)","command(head)","command(tail)","command(wc)","command(find)"]}}'
timeout 1500 agy --mode plan --model gemini-4-neon-xhigh --settings "$allow" --output-format json --log-file "$R/agy.log" \
  -p "$(cat "$R/prompt.md")" >"$R/output.json" 2>"$R/stderr.txt"
echo "exit=$? seconds=$(( $(date +%s) - start ))" >"$R/timing.txt"
# Did the review look outside its copy?
grep -nE '#177|pull/177|\bgh (pr|api)\b|github\.com|/Users/juan/Code/cos' "$R/output.json" "$R/agy.log" >"$R/leak-grep.txt" 2>/dev/null
echo "leak-grep hits: $(wc -l <"$R/leak-grep.txt" | tr -d ' ')" >>"$R/timing.txt"
cat "$R/timing.txt"
