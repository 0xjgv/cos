#!/usr/bin/env bash
# Covers: retro printing one record per task closed (done or dropped) at or
# after --since across every ledger under COS_STATE, with hours, blocked
# transitions, asks, lessons, the prompt sha and the lead's mode; skipping open tasks and tasks
# closed before --since; PR counts from gh, null PR counts when gh fails, and
# a nonzero exit when a ledger cannot be read.
set -euo pipefail
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/retro-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# gh serves a PR opened at 10:00 with commits at 09:00 and 11:00, two reviews
# and three inline comments; gh-down makes every call fail.
mkdir -p "$tmp/bin"
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
[ -e "$STUB/gh-down" ] && exit 1
# Account "o" is logged in; its repos answer only to its token.
[ "$1 $2 $3 $4" = "auth token --user o" ] && { echo tok-o; exit 0; }
[ "$1" = auth ] && exit 1
[ "$GH_TOKEN" = tok-o ] || exit 1
case "$1 $2" in
  "pr view") echo '{"createdAt":"2026-11-10T10:00:00Z","commits":[{"committedDate":"2026-11-10T09:00:00Z"},{"committedDate":"2026-11-10T11:00:00Z"}],"reviews":[{"state":"COMMENTED"},{"state":"APPROVED"}]}' ;;
  "api repos/o/r/pulls/1/comments") echo 3 ;;
  *) exit 2 ;;
esac
SH
chmod +x "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH" STUB="$tmp" COS_STATE="$tmp/cos state"

ledger="$COS_STATE/cos-x"
mkdir -p "$ledger"
cat >"$ledger/events.jsonl" <<'JSONL'
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"new","lead":"a","task":"a","title":"Task A"}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"set","task":"a","fields":{"repo":"~/r","sha":"abc1234","state":"active"}}
{"actor":"a","at":"2026-11-10T09:00:00Z","kind":"set","task":"a","fields":{"state":"blocked"}}
{"actor":"a","at":"2026-11-10T09:30:00Z","kind":"set","task":"a","fields":{"state":"active"}}
{"actor":"a","at":"2026-11-10T09:40:00Z","kind":"say","task":"a","text":"lesson: chief overruled port choice; brief named 8031"}
{"actor":"a","at":"2026-11-10T09:41:00Z","kind":"say","task":"a","text":"progress note"}
{"actor":"a","at":"2026-11-10T10:00:00Z","kind":"set","task":"a","fields":{"state":"review","pr":"https://github.com/o/r/pull/1"}}
{"actor":"driver","at":"2026-11-10T10:05:00Z","kind":"ask","task":"a","text":"Merge?"}
{"actor":"driver","at":"2026-11-10T14:00:00Z","kind":"set","task":"a","fields":{"state":"done"}}
{"actor":"driver","at":"2026-11-01T08:00:00Z","kind":"new","lead":"old","task":"old","title":"Old"}
{"actor":"driver","at":"2026-11-01T09:00:00Z","kind":"set","task":"old","fields":{"state":"dropped"}}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"new","lead":"open","task":"open","title":"Open"}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"set","task":"open","fields":{"state":"active"}}
{"actor":"human","at":"2026-11-10T10:06:00Z","kind":"answer","task":null,"text":"merge"}
JSONL

out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $(wc -l <<<"$out") -eq 1 ]] || fail "expected one record, got: $out"
want='{"ledger":"cos-x","task":"a","title":"Task A","repo":"~/r","sha":"abc1234","outcome":"done","created":"2026-11-10T08:00:00Z","closed":"2026-11-10T14:00:00Z","hours":6,"blocked":1,"asks":1,"lessons":["chief overruled port choice; brief named 8031"],"pr":"https://github.com/o/r/pull/1","pr_commits_after_open":1,"pr_reviews":2,"pr_review_comments":3,"mode":"default"}'
[[ $(jq -cS . <<<"$out") == "$(jq -cS . <<<"$want")" ]] || { diff <(jq -S . <<<"$out") <(jq -S . <<<"$want") >&2; fail "record"; }

# Without --since every closed task is printed, oldest ledger order kept.
[[ $("$root/bin/retro" | jq -r .task | paste -sd, -) == "a,old" ]] || fail "all closed tasks"

# A code-mode lead's record carries its mode.
mkdir -p "$COS_STATE/cos-y"
cat >"$COS_STATE/cos-y/events.jsonl" <<'JSONL'
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"new","lead":"cm","task":"cm","title":"CM"}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"set","task":"cm","fields":{"mode":"codemode","state":"active"}}
{"actor":"driver","at":"2026-11-10T09:00:00Z","kind":"set","task":"cm","fields":{"state":"done"}}
JSONL
[[ $("$root/bin/retro" --since 2026-11-05T00:00:00Z | jq -r 'select(.task == "cm") | .mode') == codemode ]] ||
  fail "code mode record"
rm -r "$COS_STATE/cos-y"

# gh failing leaves the PR counts null and the record intact.
touch "$tmp/gh-down"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $(jq -c '[.pr_commits_after_open, .pr_reviews, .pr_review_comments, .hours]' <<<"$out") == '[null,null,null,6]' ]] ||
  fail "gh down: $out"

# A ledger that cannot be read fails retro, so distill keeps its cursor.
mkdir -p "$COS_STATE/cos-bad"
printf '{"kind":"new",\n' >"$COS_STATE/cos-bad/events.jsonl"
"$root/bin/retro" >/dev/null 2>&1 && fail "unreadable ledger exits 0"
rm -r "$COS_STATE/cos-bad"

# No ledgers prints nothing and succeeds.
[[ -z $(COS_STATE="$tmp/none" "$root/bin/retro") ]] || fail "no ledgers"

echo "retro: ok"
