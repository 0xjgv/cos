#!/usr/bin/env bash
set -euo pipefail
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS COS_STATE

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-revive-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
hash() { printf '%s' "$1" | shasum -a 256 | cut -c 1-16; }

mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
[ "$1" = board ] && cat "$LEDGER_DIR/board.json"
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
if [ "$1 $3" = "--session --block" ]; then echo "$4" >>"$STUB/resumed-beside"; shift 4; fi
case $1 in
  status) cat "$STUB/workers.json" ;;
  resume)
    echo "$3 ${CLAUDE_CODE_SESSION_ID-}" >>"$STUB/resumed"
    [ -e "$STUB/lost-$3" ] && { echo "Error: No record for worker $3 at /x; yours: none" >&2; exit 1; }
    exit 0 ;;
esac
SH
cat >"$tmp/bin/rex" <<'SH'
#!/bin/sh
shift  # --autostart=false
case "$1 $2" in
  "block call") f=$STUB/$6.$( [ "$7" = process ] && echo process || echo status ); [ -e "$f" ] && cat "$f" ;;
  "block close") echo "$5" >>"$STUB/closed" ;;
  # leadpane.py's: no chief pane and no session yet, so each resume gets a new scratch tab; pane-down fails them.
  "--timeout 8s") [ -e "$STUB/pane-down" ] && { echo "Error: rex is down" >&2; exit 1; }
    case $3 in
      ls) echo '{"sessions": []}' ;;
      new) echo "$4" >>"$STUB/rex-new"; echo '{"session_id": "session:leads", "initial_windows": [{"block_ids": ["block:scratch"]}]}' ;;
      block) echo "$6" >>"$STUB/rex-closed" ;;
    esac ;;
  *) exit 2 ;;
esac
SH
chmod +x "$tmp/bin/"*
export STUB=$tmp PATH="$tmp/bin:$PATH"

me=claude-code:aaaa other=claude-code:bbbb
st=$tmp/state; a=$st/cos-a; b=$st/cos-b
mkdir -p "$a" "$b"; touch "$a/events.jsonl" "$b/events.jsonl"
task() { # id state owner [kind]
  jq -nc --arg id "$1" --arg s "$2" --arg o "$3" --arg k "${4-}" \
    '{id: $id, lead: $id, state: $s, fields: ({repo: "/repo/x", owner: $o} + (if $k == "" then {} else {kind: $k} end) | with_entries(select(.value != "")))}'
}
{
  echo '{"tasks": ['
  task live active "$me"; echo ,
  task husk review "$me"; echo ,
  task gone blocked "$me"; echo ,
  task lost active "$me"; echo ,
  task theirs active "$me"; echo ,
  task noowner active ""; echo ,
  task idle todo "$me"; echo ,
  task finished done "$me"
  echo ']}'
} >"$a/board.json"
echo '{"tasks": []}' >"$b/board.json"
mkdir -p "$st/solo"; touch "$st/solo/events.jsonl"
{ echo '{"tasks": ['; task o-r-1 active "$me" solo; echo ']}'; } >"$st/solo/board.json"
h=$(hash "$me") ho=$(hash "$other")
cat >"$tmp/workers.json" <<JSON
{"workers": [
  {"name": "live", "owner": "$h", "session": "s1", "block": "b-live"},
  {"name": "husk", "owner": "$h", "session": "s1", "block": "b-husk"},
  {"name": "theirs", "owner": "$ho", "session": "s1", "block": "b-theirs"}
]}
JSON
echo '{"foreground": {"name": "claude"}}' >"$tmp/b-live.process"
echo '{"records": [{"state": "working", "updated_at": "2026-11-21T10:00:00Z"}]}' >"$tmp/b-live.status"
echo '{"foreground": {"name": "-zsh"}}' >"$tmp/b-husk.process"
echo '{"records": []}' >"$tmp/b-husk.status"
touch "$tmp/lost-lost"
echo '{"session_id": "chief-1", "token": "t"}' >"$a/chief-address.json"

# rex-agents' records: each lead launched beside its driver, so its resume is placed.
export XDG_STATE_HOME="$tmp/xdg"
mkdir -p "$tmp/xdg/rex-agents/workers/$h"
for n in husk gone lost; do echo "{\"kind\": \"claude\", \"id\": \"c-$n\"}" >"$tmp/xdg/rex-agents/workers/$h/$n.json"; done
revive() { python3 "$root/bin/revive.py" "$@"; }

out=$(LEDGER_DIR=$a revive --dry-run) || fail "dry run failed: $out"
[[ ! -e $tmp/closed && ! -e $tmp/resumed ]] || fail "dry run acted"
grep -q '^cos-a/husk: husk: rex --autostart=false block close -s s1 b-husk$' <<<"$out" || fail "dry run husk line: $out"
grep -q '^cos-a/gone: resume as claude-code:aaaa' <<<"$out" || fail "dry run resume line: $out"

rc=0; out=$(LEDGER_DIR=$a revive) || rc=$?
[[ $rc == 1 ]] || fail "a lost conversation must exit 1, got $rc: $out"
grep -q '^cos-a/live: live$' <<<"$out" || fail "live lead: $out"
[[ $(cat "$tmp/closed") == b-husk ]] || fail "closed: $(cat "$tmp/closed")"
grep -q '^cos-a/husk: resumed$' <<<"$out" || fail "husk resumed: $out"
grep -q '^cos-a/gone: resumed$' <<<"$out" || fail "gone resumed: $out"
[[ $(sort "$tmp/resumed") == $'gone aaaa\nhusk aaaa\nlost aaaa' ]] || fail "resumed as owner: $(cat "$tmp/resumed")"
[[ $(sort -u "$tmp/resumed-beside") == block:scratch && $(sort -u "$tmp/rex-new") == cos-a-leads && $(grep -c . "$tmp/rex-closed") == 3 ]] ||
  fail "resumed beside: $(cat "$tmp/resumed-beside") in a tab of $(cat "$tmp/rex-new"), closed $(cat "$tmp/rex-closed")"
grep -qF "cos-a/lost: failed: conversation lost; from its chief run: LEDGER_DIR=$a cos start --recover lost" <<<"$out" || fail "lost: $out"
grep -q '^cos-a/theirs: skipped: a pane named theirs belongs to another conversation$' <<<"$out" || fail "theirs: $out"
grep -q '^cos-a/noowner: skipped: no owner recorded$' <<<"$out" || fail "noowner: $out"
! grep -qE '^cos-a/(idle|finished):' <<<"$out" || fail "a task not active/review/blocked acted on: $out"
grep -qF "cos-a: chief: cd /repo/x && LEDGER_DIR=$a cos chief --resume chief-1" <<<"$out" || fail "chief line: $out"

rm -f "$tmp/resumed" "$tmp/closed"
touch "$tmp/pane-down"
rc=0; out=$(LEDGER_DIR=$a revive) || rc=$?
[[ $rc == 1 && ! -e $tmp/closed && ! -e $tmp/resumed ]] || fail "rex down: closed a husk or resumed: $rc $out"
grep -qxF 'cos-a/husk: failed: no pane to open it beside: Error: rex is down' <<<"$out" || fail "rex down: $out"
rm "$tmp/pane-down"

rm -f "$tmp/resumed" "$tmp/closed" "$tmp/lost-lost" "$tmp/b-live.process"
exec 9>>"$a/chief.lock"; flock_held=0
python3 -c 'import fcntl,sys; fcntl.flock(9, fcntl.LOCK_EX)' && flock_held=1
rc=0; out=$(LEDGER_DIR=$a revive) || rc=$?
[[ $rc == 1 ]] || fail "an unreadable pane must exit 1, got $rc"
grep -q '^cos-a/live: failed: its pane cannot be read$' <<<"$out" || fail "unreadable: $out"
(( flock_held )) && ! grep -q 'chief:' <<<"$out" || fail "held chief lease printed a line: $out"
exec 9>&-

echo '{"foreground": {"name": "claude"}}' >"$tmp/b-live.process"
out=$(COS_STATE=$st revive --all --dry-run) || fail "--all failed: $out"
grep -q '^cos-a/gone:' <<<"$out" || fail "--all missed cos-a: $out"
! grep -q '^solo' <<<"$out" || fail "--all read the solo ledger: $out"
rc=0; revive 2>/dev/null || rc=$?; [[ $rc == 2 ]] || fail "no LEDGER_DIR and no --all must exit 2, got $rc"
rc=0; LEDGER_DIR=$a revive --bogus 2>/dev/null || rc=$?; [[ $rc == 2 ]] || fail "unknown option must exit 2, got $rc"
echo "revive: ok"
