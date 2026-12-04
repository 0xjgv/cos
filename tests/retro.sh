#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/retro-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

mkdir -p "$tmp/bin"
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
[ -e "$STUB/gh-down" ] && exit 1
# Account "o" is logged in; its repos answer only to its token.
[ "$1 $2 $3 $4" = "auth token --user o" ] && { echo tok-o; exit 0; }
[ "$1" = auth ] && exit 1
[ "$GH_TOKEN" = tok-o ] || exit 1
case "$1 $2" in
  "pr view") cat >/dev/null; echo '{"createdAt":"2026-11-10T10:00:00Z","commits":[{"committedDate":"2026-11-10T09:00:00Z"},{"committedDate":"2026-11-10T11:00:00Z"}],"reviews":[{"state":"COMMENTED"},{"state":"APPROVED"}]}' ;;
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
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"set","task":"a","fields":{"repo":"~/r","sha":"abc1234","worktree":"/w/a","lead_conversation":"claude-code:a1","state":"active"}}
{"actor":"a","at":"2026-11-10T09:00:00Z","kind":"set","task":"a","fields":{"state":"blocked"}}
{"actor":"a","at":"2026-11-10T09:30:00Z","kind":"set","task":"a","fields":{"state":"active"}}
{"actor":"a","at":"2026-11-10T09:40:00Z","kind":"say","seq":5,"task":"a","text":"lesson: chief overruled port choice; brief named 8031"}
{"actor":"a","at":"2026-11-10T09:41:00Z","kind":"say","task":"a","text":"progress note"}
{"actor":"a","at":"2026-11-10T10:00:00Z","kind":"set","task":"a","fields":{"state":"review","pr":"https://github.com/o/r/pull/1"}}
{"actor":"driver","at":"2026-11-10T10:05:00Z","kind":"ask","task":"a","text":"Merge?"}
{"v":3,"actor":"human","at":"2026-11-10T13:00:00Z","kind":"decision","task":"a","item":"cos-x:ready:a","item_kind":"ready","verdict":"reject","reason":"split the migration","sha":"abc1234abc"}
{"actor":"human","at":"2026-11-10T13:01:00Z","kind":"decision","task":"a","request":3,"option":"x","why":"a v2 decision is no cos decide"}
{"actor":"driver","at":"2026-11-10T14:00:00Z","kind":"set","task":"a","fields":{"state":"done"}}
{"actor":"driver","at":"2026-11-01T08:00:00Z","kind":"new","lead":"old","task":"old","title":"Old"}
{"actor":"driver","at":"2026-11-01T09:00:00Z","kind":"set","task":"old","fields":{"state":"dropped"}}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"new","lead":"open","task":"open","title":"Open"}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"set","task":"open","fields":{"state":"active"}}
{"actor":"human","at":"2026-11-10T10:06:00Z","kind":"answer","task":null,"text":"merge"}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"new","lead":null,"task":"req-17","title":"Ship it","fields":{"kind":"request","from":"human","text":"Ship it"}}
{"actor":"driver","at":"2026-11-10T09:00:00Z","kind":"set","task":"req-17","fields":{"state":"dropped"}}
JSONL

out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $(wc -l <<<"$out") -eq 1 ]] || fail "expected one record, got: $out"
want='{"ledger":"cos-x","task":"a","title":"Task A","repo":"~/r","sha":"abc1234","outcome":"done","created":"2026-11-10T08:00:00Z","closed":"2026-11-10T14:00:00Z","hours":6,"blocked":1,"asks":1,"lessons":[{"seq":5,"at":"2026-11-10T09:40:00Z","text":"chief overruled port choice; brief named 8031","outcome":{"status":"watching","cause":null,"count":1,"last":"2026-11-10T09:40:00Z"}}],"wakes":[],"decisions":[{"item":"cos-x:ready:a","verdict":"reject","reason":"split the migration","at":"2026-11-10T13:00:00Z","sha":"abc1234abc"}],"pr":"https://github.com/o/r/pull/1","pr_commits_after_open":1,"pr_reviews":2,"pr_review_comments":3,"mode":"default","harness":"default","permission":"bypassPermissions"}'
[[ $(jq -cS . <<<"$out") == "$(jq -cS . <<<"$want")" ]] || { diff <(jq -S . <<<"$out") <(jq -S . <<<"$want") >&2 || true; fail "record"; }

[[ $("$root/bin/retro" | jq -r .task | paste -sd, -) == "a,old" ]] || fail "all closed tasks"

mkdir -p "$COS_STATE/cos-y"
cat >"$COS_STATE/cos-y/events.jsonl" <<'JSONL'
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"new","lead":"cm","task":"cm","title":"CM"}
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"set","task":"cm","fields":{"mode":"codemode","state":"active"}}
{"actor":"driver","at":"2026-11-10T09:00:00Z","kind":"set","task":"cm","fields":{"state":"done"}}
JSONL
[[ $("$root/bin/retro" --since 2026-11-05T00:00:00Z | jq -r 'select(.task == "cm") | .mode') == codemode ]] ||
  fail "code mode record"
jq -c 'if .kind == "set" and .fields.mode then .fields.profile = "poteto" | .fields.harness = "claude:sonnet:high" | .fields.permission = "auto" | .fields.worktree = "/w/cm" | .fields.lead_conversation = "claude-code:c1" else . end' "$COS_STATE/cos-y/events.jsonl" >"$COS_STATE/cos-y/e" &&
  mv "$COS_STATE/cos-y/e" "$COS_STATE/cos-y/events.jsonl"
# An old task's profile field reads as nothing.
[[ $("$root/bin/retro" --since 2026-11-05T00:00:00Z | jq -r 'select(.task == "cm") | "\(.harness) \(.permission) \(has("profile"))"') == "claude:sonnet:high auto false" ]] ||
  fail "harness record"
# permission: null unless a launch recorded a Claude worker (lead_conversation claude-code:..., absent when the only
# launch failed); then bypassPermissions with none or a cleared one, else the recorded mode.
perm() {
  jq -c --argjson f "$1" 'if .kind == "set" and .fields.state == "active" then .fields += $f else . end' "$COS_STATE/cos-y/e0" \
    >"$COS_STATE/cos-y/events.jsonl"
  "$root/bin/retro" --since 2026-11-05T00:00:00Z | jq -c 'select(.task == "cm") | .permission'
}
jq -c 'del(.fields.worktree, .fields.permission, .fields.harness, .fields.lead_conversation)' "$COS_STATE/cos-y/events.jsonl" >"$COS_STATE/cos-y/e0"
lead='"worktree": "/w/cm", "lead_conversation": "claude-code:c1"'
[[ $(perm '{}') == null ]] || fail "permission: leadless not null"
[[ $(perm '{"worktree": "/w/cm"}') == null ]] || fail "permission: failed-only launch not null"
[[ $(perm "{$lead}") == '"bypassPermissions"' ]] || fail "permission: Claude lead default"
[[ $(perm "{$lead, \"permission\": \"\"}") == '"bypassPermissions"' ]] || fail "permission: cleared"
[[ $(perm "{$lead, \"permission\": \"auto\"}") == '"auto"' ]] || fail "permission: auto"
# The worker that ran decides, not the task's harness field.
[[ $(perm "{$lead, \"harness\": \"codex:gpt-6.1-sol:medium\"}") == '"bypassPermissions"' ]] || fail "permission: Claude worker, stale codex harness"
[[ $(perm '{"worktree": "/w/cm", "lead_conversation": "codex:c1"}') == null ]] || fail "permission: Codex worker not null"
rm -r "$COS_STATE/cos-y"

w1='{"v":1,"kind":"wake","id":"a00000000001","at":"2026-11-10T10:10:00Z","task":"a","lead":"a","owner":"claude-code:o","conv":"claude-code:l","via":"lead","pr":"https://github.com/o/r/pull/1","number":1,"sha":"1111111111111111111111111111111111111111","flags":["ci-failed"],"failed":["lint"],"threads":0}'
w9='{"v":1,"kind":"wake","id":"a00000000009","at":"2026-11-10T10:20:00Z","task":"open","lead":"open","owner":"claude-code:o","conv":"claude-code:p","via":"lead","pr":"https://github.com/o/r/pull/9","number":9,"sha":"9999999999999999999999999999999999999999","flags":["ci-failed"],"failed":["test"],"threads":0}'
w2='{"v":1,"kind":"wake","id":"a00000000002","at":"2026-11-10T11:00:00Z","task":"a","lead":"a","owner":"claude-code:o","conv":null,"via":"resume","pr":"https://github.com/o/r/pull/1","number":1,"sha":"2222222222222222222222222222222222222222","flags":["ci-failed","review-threads"],"failed":["lint"],"threads":1}'
ws='{"v":1,"kind":"wake","id":"a00000000003","at":"2026-11-10T10:30:00Z","task":"a","lead":"a","owner":"claude-code:o","conv":null,"via":"session","to":"me/r","pr":"https://github.com/o/r/pull/1","number":1,"sha":"1111111111111111111111111111111111111111","flags":["ci-failed"],"failed":["lint"],"threads":0}'
printf '%s\n' "$w1" "$w9" "$ws" "$w2" >"$ledger/wakes.jsonl"
want='[{"at":"2026-11-10T10:10:00Z","via":"lead","sha":"1111111111111111111111111111111111111111","flags":["ci-failed"],"failed":["lint"]},
{"at":"2026-11-10T11:00:00Z","via":"resume","sha":"2222222222222222222222222222222222222222","flags":["ci-failed","review-threads"],"failed":["lint"]}]'
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
five='.wakes | map({at, via, sha, flags, failed})'
[[ $(wc -l <<<"$out") -eq 1 && $(jq -cS "$five" <<<"$out") == "$(jq -cS . <<<"$want")" ]] ||
  fail "wakes: listed per closed task: $out"
printf '42\nnot json\n{"v":1,"kind":"wa' >>"$ledger/wakes.jsonl"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z) || fail "wakes: a torn line is skipped: exited $?"
[[ $(jq -cS "$five" <<<"$out") == "$(jq -cS . <<<"$want")" ]] || fail "wakes: a torn line is skipped: $out"
{ printf '%s\n' "$w1" "$w9" "$w2"
  printf '%s' '{"v":1,"kind":"outcome","wake":"a00000000001","at":"2026-11-10T10:30:00Z","after_s":1200,"state":"OPEN","sha":"1111111111111111111111111111111111111111","pushed":false,"cleared":[],"still":["ci-failed"]}'
} >"$ledger/wakes.jsonl"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $(jq -c '.wakes[0].after_s' <<<"$out") == null ]] || fail "wakes: a record with no newline is skipped: $out"
{ printf '%s\n' "$w1" "$w9" "$w2"; printf '42\nnot json\n{"v":1,"kind":"wa'; } >"$ledger/wakes.jsonl"
cp "$ledger/events.jsonl" "$tmp/events.jsonl"
cat >>"$ledger/events.jsonl" <<'JSONL'
{"actor":"a","at":"2026-11-10T10:15:00Z","kind":"say","seq":15,"task":"a","text":"lesson: run lint before push"}
{"actor":"a","at":"2026-11-10T11:00:00Z","kind":"say","seq":16,"task":"a","text":"lesson: reply on the thread"}
{"actor":"heartbeat","at":"2026-11-10T11:05:00Z","kind":"say","task":"a","text":"ready: #1 @ 2222222"}
JSONL
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
jq -e '(.wakes[0].lessons | any(. == "run lint before push") and all(. != "reply on the thread"))
  and .wakes[1].lessons == ["reply on the thread"]' <<<"$out" >/dev/null ||
  fail "wakes: a lesson attaches to the latest earlier wake: $out"
jq -e 'all(.wakes[].lessons[]; . != "chief overruled port choice; brief named 8031")' <<<"$out" >/dev/null ||
  fail "wakes: a lesson before the first wake attaches to none: $out"
jq -e '[.lessons[].text] == ["chief overruled port choice; brief named 8031", "run lint before push", "reply on the thread"]' \
  <<<"$out" >/dev/null || fail "wakes: task lessons unchanged: $out"
mv "$tmp/events.jsonl" "$ledger/events.jsonl"
cat >"$ledger/wakes.jsonl" <<'JSONL'
{"v":1,"kind":"wake","id":"b00000000001","at":"2026-11-10T10:10:00Z","task":"a","lead":"a","owner":"claude-code:o","conv":"claude-code:l","via":"lead","pr":"https://github.com/o/r/pull/1","number":1,"sha":"1111111111111111111111111111111111111111","flags":["ci-failed"],"failed":["lint"],"threads":0}
{"v":1,"kind":"outcome","wake":"b00000000001","at":"2026-11-10T10:20:00Z","after_s":600,"state":"OPEN","sha":"1111111111111111111111111111111111111111","pushed":false,"cleared":[],"still":["ci-failed"]}
{"v":1,"kind":"wake","id":"b00000000002","at":"2026-11-10T10:20:00Z","task":"a","lead":"a","owner":"claude-code:o","conv":"claude-code:l","via":"lead","pr":"https://github.com/o/r/pull/1","number":1,"sha":"1111111111111111111111111111111111111111","flags":["ci-failed","review-threads"],"failed":["lint"],"threads":1}
{"v":1,"kind":"outcome","wake":"b00000000002","at":"2026-11-10T10:35:00Z","after_s":900,"state":"OPEN","sha":"3333333333333333333333333333333333333333","pushed":true,"cleared":["ci-failed"],"still":["review-threads"]}
{"v":1,"kind":"wake","id":"b00000000003","at":"2026-11-10T10:40:00Z","task":"a","lead":"a","owner":"claude-code:o","conv":"claude-code:l","via":"lead","pr":"https://github.com/o/r/pull/1","number":1,"sha":"3333333333333333333333333333333333333333","flags":["review-threads"],"failed":[],"threads":1}
JSONL
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
want='{"id":"b00000000001","at":"2026-11-10T10:10:00Z","via":"lead","sha":"1111111111111111111111111111111111111111","flags":["ci-failed"],"failed":["lint"],"after_s":600,"pushed":false,"cleared":[],"still":["ci-failed"],"state":"OPEN","lessons":[],"actions":null}'
[[ $(jq -cS '.wakes[0]' <<<"$out") == "$(jq -cS . <<<"$want")" ]] || fail "wakes: a wake carries its outcome: $out"
printf '%s\n' '{"v":1,"wake":"b00000000001","status":"empty","end":"prompt","labels":[]}' \
  '{"v":1,"wake":"b00000000001","status":"labelled","end":"next-wake","labels":["make:test","git:push"],"counts":{"make:test":1,"git:push":1}}' \
  >"$ledger/actions.jsonl"
printf '{"v":1,"wake":"b00000000002","status":"labelled"' >>"$ledger/actions.jsonl"
acts=$("$root/bin/retro" --since 2026-11-05T00:00:00Z) || fail "wakes: actions: exited $?"
jq -e '.wakes[0].actions == {labels: ["make:test", "git:push"], status: "labelled", end: "next-wake"}
  and .wakes[1].actions == null and .wakes[2].actions == null' <<<"$acts" >/dev/null || fail "wakes: actions attached: $acts"
rm "$ledger/actions.jsonl"
[[ $(jq '.wakes | (map(select(any(.flags[]; . == "ci-failed"))) | .[0].at | fromdate) as $from
  | map(select(any(.cleared[]?; . == "ci-failed"))) | .[0] | (.at | fromdate) + .after_s - $from' <<<"$out" 2>/dev/null) == 1500 ]] ||
  fail "wakes: clears in 1500 s: $out"
jq -e '.wakes[2] | [.after_s, .pushed, .cleared, .still, .state] == [null, null, null, null, null]' <<<"$out" >/dev/null ||
  fail "wakes: a wake with no outcome: $out"
printf '%s\n' '{"v":1,"kind":"outcome","wake":"b00000000000","at":"2026-11-10T10:50:00Z","after_s":60,"state":"OPEN","sha":"3333333333333333333333333333333333333333","pushed":false,"cleared":["review-threads"],"still":[]}' >>"$ledger/wakes.jsonl"
was=$out
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z) || fail "wakes: an outcome with no wake is skipped: exited $?"
[[ $out == "$was" ]] || fail "wakes: an outcome with no wake is skipped: $out"
printf '%s\n' '{"v":1,"kind":"outcome","wake":"b00000000001","at":"2026-11-10T10:25:00Z","after_s":900,"state":"OPEN","sha":"4444444444444444444444444444444444444444","pushed":true,"cleared":["ci-failed"],"still":[]}' >>"$ledger/wakes.jsonl"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $out == "$was" ]] || fail "wakes: the first outcome of a wake counts: $out"
{ printf '%s\n' '{"v":1,"kind":"outcome","wake":"b00000000001"}' \
    '{"v":1,"kind":"outcome","wake":"b00000000001","at":"2026-11-10T10:12:00Z","after_s":120,"sha":"1111111111111111111111111111111111111111","pushed":false,"cleared":[],"still":["ci-failed"]}' \
    '{"v":1,"kind":"outcome","wake":"b00000000001","at":"2026-11-10T10:12:00Z","after_s":120,"state":"OPEN","sha":"1111111111111111111111111111111111111111","pushed":"false","cleared":[],"still":["ci-failed"]}'
  cat "$ledger/wakes.jsonl"; } >"$tmp/wakes.next"
mv "$tmp/wakes.next" "$ledger/wakes.jsonl"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $out == "$was" ]] || fail "wakes: the first complete outcome counts: $out"
mkdir -p "$COS_STATE/cos-w"
cat >"$COS_STATE/cos-w/events.jsonl" <<'JSONL'
{"actor":"driver","at":"2026-11-10T08:00:00Z","kind":"new","lead":"w","task":"w","title":"W"}
{"actor":"driver","at":"2026-11-10T09:00:00Z","kind":"set","task":"w","fields":{"state":"done"}}
JSONL
cp "$ledger/wakes.jsonl" "$COS_STATE/cos-w/wakes.jsonl"
chmod 000 "$COS_STATE/cos-w/wakes.jsonl"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z 2>"$tmp/err") || fail "wakes: an unreadable log: exited $?"
[[ $(jq -r '"\(.task) \(.wakes | length)"' <<<"$out" | paste -sd, -) == "w 0,a 3" ]] ||
  fail "wakes: an unreadable log, later ledgers still print: $out"
grep -q "cos-w/wakes.jsonl" "$tmp/err" || fail "wakes: an unreadable log names it on stderr: '$(cat "$tmp/err")'"
rm -rf "$COS_STATE/cos-w"
rm "$ledger/wakes.jsonl"

mkdir -p "$COS_STATE/cos-z" "$COS_STATE/distill"
cat >"$COS_STATE/cos-z/events.jsonl" <<'JSONL'
{"actor":"driver","at":"2026-11-11T08:00:00Z","kind":"new","seq":1,"task":"z","title":"Z"}
{"actor":"driver","at":"2026-11-11T08:00:00Z","kind":"set","seq":2,"task":"z","fields":{"state":"active"}}
{"actor":"z","at":"2026-11-11T09:00:00Z","kind":"say","seq":3,"task":"z","text":"lesson: z one"}
{"actor":"z","at":"2026-11-11T10:00:00Z","kind":"say","seq":4,"task":"z","text":"lesson: z two"}
{"actor":"z","at":"2026-11-11T10:30:00Z","kind":"say","seq":5,"task":"z","text":"lesson: z three"}
{"actor":"z","at":"2026-11-11T10:40:00Z","kind":"say","seq":6,"task":"z","text":"lesson: z four"}
{"actor":"driver","at":"2026-11-11T11:00:00Z","kind":"set","seq":7,"task":"z","fields":{"state":"done"}}
JSONL
row() { jq -nc --arg l "$1" --argjson s "$2" --arg t "$3" --arg said "$4" --argjson c "$5" --arg cr "${6:-2026-11-10T08:00:00Z}" \
  '{v:1,at:"2026-11-13T00:00:00Z",kind:"lesson",ledger:$l,seq:$s,task:$t,created:$cr,said:$said,cause:$c}'; }
pr() { printf '{"v":1,"at":"2026-11-13T00:00:00Z","kind":"pr","cause":"%s","pr":"https://github.com/o/r/pull/%s","state":"%s","code":%s,"merged_at":"%s"}\n' "$@"; }
{ row cos-x 5 a 2026-11-10T09:40:00Z '"port-choice"'; row cos-z 3 z 2026-11-11T09:00:00Z '"port-choice"'
  row cos-z 4 z 2026-11-11T10:00:00Z '"other"'; row cos-z 4 z 2026-11-11T10:00:00Z '"port-choice"'
  row cos-z 5 z 2026-11-11T10:30:00Z null; row cos-gone 7 a 2026-11-12T09:00:00Z '"port-choice"'; } >"$COS_STATE/distill/outcomes.jsonl"
pc='"status":"watching","cause":"port-choice","count":3,"last":"2026-11-12T09:00:00Z"'
want="{\"k\":\"cos-x/5\",$pc} {\"k\":\"cos-z/3\",$pc} {\"k\":\"cos-z/4\",$pc}
{\"k\":\"cos-z/5\",\"status\":\"watching\",\"cause\":null,\"count\":1,\"last\":\"2026-11-11T10:30:00Z\"}
{\"k\":\"cos-z/6\",\"status\":\"watching\",\"cause\":null,\"count\":1,\"last\":\"2026-11-11T10:40:00Z\"}"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $(jq -cS '.ledger as $l | .lessons[] | {k: "\($l)/\(.seq)"} + .outcome' <<<"$out") == "$(jq -cS . <<<"$want")" ]] ||
  fail "outcomes: a cause counts distinct tasks across ledgers: $out"
was=$out
printf '42\nnot json\n%s\n%s' "$(row cos-z 5 z 2026-11-11T10:30:00Z '"port-choice"' | jq -c '.v = 2')" \
  "$(row cos-z 5 z 2026-11-11T10:30:00Z '"port-choice"')" >>"$COS_STATE/distill/outcomes.jsonl"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z) || fail "outcomes: a torn or foreign line is skipped: exited $?"
[[ $out == "$was" ]] || fail "outcomes: a torn or foreign line is skipped: $out"
chmod 000 "$COS_STATE/distill/outcomes.jsonl"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z 2>"$tmp/err") || fail "outcomes: an unreadable file: exited $?"
[[ $(jq -c '[.lessons[].outcome.cause]' <<<"$out" | paste -sd, -) == '[null],[null,null,null,null]' &&
  $(wc -l <"$tmp/err") -eq 1 ]] && grep -q "distill/outcomes.jsonl" "$tmp/err" ||
  fail "outcomes: an unreadable file costs one stderr line: $out $(cat "$tmp/err")"
chmod 644 "$COS_STATE/distill/outcomes.jsonl"
{ echo; row cos-z 4 z 2026-11-11T10:00:00Z '"opened"'; row cos-z 5 z 2026-11-11T10:30:00Z '"closed"'
  row cos-z 6 z 2026-11-11T10:40:00Z '"prose"'; pr port-choice 7 open true; pr port-choice 7 merged true 2026-11-12T12:00:00Z
  pr opened 8 open true; pr closed 9 closed true; pr prose 10 merged false 2026-11-12T12:00:00Z; } >>"$COS_STATE/distill/outcomes.jsonl"
fx='"status":"fixed-by","pr":"https://github.com/o/r/pull/7","cause":"port-choice","count":3,"last":"2026-11-12T09:00:00Z"'
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
want=$(jq -cS . <<<"{\"k\":\"cos-x/5\",$fx} {\"k\":\"cos-z/3\",$fx}")
[[ $(jq -cS '.ledger as $l | .lessons[] | select(.outcome.cause == "port-choice") | {k: "\($l)/\(.seq)"} + .outcome' <<<"$out") == "$want" ]] ||
  fail "outcomes: a merged code PR fixes every lesson of its cause: $out"
[[ $(jq -r '.lessons[].outcome | select(.cause != "port-choice") | "\(.cause) \(.status)"' <<<"$out" | paste -sd, -) == \
  "opened watching,closed watching,prose watching" ]] || fail "outcomes: an open, closed or prose PR leaves the cause watching: $out"
pc() { "$root/bin/retro" --since 2026-11-05T00:00:00Z | jq -c '.lessons[].outcome | select(.cause == "port-choice") | [.status, .pr, .failed_fix, .merged_at]' | sort -u; }
row cos-gone 8 a 2026-11-13T09:00:00Z '"port-choice"' >>"$COS_STATE/distill/outcomes.jsonl"
[[ $(pc) == '["fixed-by","https://github.com/o/r/pull/7",null,null]' ]] || fail "outcomes: a lesson after the merge on an older task is no failed fix: $(pc)"
row cos-gone 9 b 2026-11-13T09:00:00Z '"port-choice"' 2026-11-12T12:00:00Z >>"$COS_STATE/distill/outcomes.jsonl"
[[ $(pc) == '["watching",null,"https://github.com/o/r/pull/7","2026-11-12T12:00:00Z"]' ]] || fail "outcomes: a cause back after its fix is a failed fix: $(pc)"
pr port-choice 11 merged true 2026-11-13T10:00:00Z >>"$COS_STATE/distill/outcomes.jsonl"
[[ $(pc) == '["fixed-by","https://github.com/o/r/pull/11",null,null]' ]] || fail "outcomes: a later merged fix clears the flag: $(pc)"
rm -rf "$COS_STATE/cos-z" "$COS_STATE/distill"

touch "$tmp/gh-down"
out=$("$root/bin/retro" --since 2026-11-05T00:00:00Z)
[[ $(jq -c '[.pr_commits_after_open, .pr_reviews, .pr_review_comments, .hours]' <<<"$out") == '[null,null,null,6]' ]] ||
  fail "gh down: $out"

mkdir -p "$COS_STATE/cos-bad"
printf '{"kind":"new",\n' >"$COS_STATE/cos-bad/events.jsonl"
"$root/bin/retro" >/dev/null 2>&1 && fail "unreadable ledger exits 0"
rm -r "$COS_STATE/cos-bad"

[[ -z $(COS_STATE="$tmp/none" "$root/bin/retro") ]] || fail "no ledgers"

echo "retro: ok"
