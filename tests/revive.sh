#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS COS_STATE

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-revive-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
hash() { printf '%s' "$1" | shasum -a 256 | cut -c 1-16; }

mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
[ "$1" = board ] && { cat "$LEDGER_DIR/board.json"; exit; }
echo "ledger $*" >>"$STUB/ledger-log"
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
[ "$1 $2" = "resume --help" ] && { echo "--tab | --new-session [LABEL] | --with WORKER"; exit; }
echo "$*" >>"$STUB/rex-agents-argv"
case $1 in
  status) cat "$STUB/workers.json" ;;
  resume)
    n=$(printf '%s\n' "$@" | sed -n '/^--name$/{n;p;}')
    echo "$n ${CLAUDE_CODE_SESSION_ID-}" >>"$STUB/resumed"
    [ -e "$STUB/lost-$n" ] && { echo "Error: No record for worker $n at /x; yours: none" >&2; exit 1; }
    # Another reviver reopened it meanwhile (its pane, after-$n, runs, or not): rex-agents refuses either way.
    [ -e "$STUB/taken-$n" ] && { [ -e "$STUB/after-$n.json" ] && cp "$STUB/after-$n.json" "$STUB/workers.json"
      echo "Error: Worker $n already has a Rex pane; close it before relaunching" >&2; exit 1; }
    exit 0 ;;
esac
SH
cat >"$tmp/bin/rex" <<'SH'
#!/bin/sh
shift  # --autostart=false
case "$1 $2" in
  "block call") f=$STUB/$6.$( [ "$7" = process ] && echo process || echo status ); [ -e "$f" ] && cat "$f" ;;
  "block close") [ -e "$STUB/pane-down" ] && { echo "Error: rex is down" >&2; exit 1; }; echo "$5" >>"$STUB/closed" ;;
  "--timeout 8s") [ -e "$STUB/pane-down" ] && { echo "Error: rex is down" >&2; exit 1; }
    case $3 in
      ls) echo '{"sessions": []}' ;;
      *) echo "rex $*" >>"$STUB/rex-changed"; exit 2 ;;
    esac ;;
  *) exit 2 ;;
esac
SH
# Reason runs with a stripped environment, so the stub holds its own path.
cat >"$tmp/bin/reason-network" <<SH
#!/bin/sh
if [ -e "$tmp/live-\$CLAUDE_CODE_SESSION_ID" ]; then
  echo '{"sessions": [{"is_me": true, "status": "active", "address": "lp/elsewhere", "since": 1}]}'
else echo '{"sessions": []}'; fi
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
[ "$1 $2" = "api graphql" ] || exit 1
for a; do case $a in n0=*) n=${a#n0=} ;; esac; done
[ -e "$STUB/pr-$n" ] && jq -nc --arg s "$(cat "$STUB/pr-$n")" '{data: {p0: {pullRequest: {state: $s, headRefOid: "a1"}}}}'
SH
chmod +x "$tmp/bin/"*
export STUB=$tmp PATH="$tmp/bin:$PATH" REASON_NETWORK=$tmp/bin/reason-network COS_STATE=$tmp/state

me=claude-code:aaaa other=claude-code:bbbb
st=$tmp/state; a=$st/cos-a; b=$st/cos-b
mkdir -p "$a" "$b"; touch "$a/events.jsonl" "$b/events.jsonl"
task() {
  jq -nc --arg id "$1" --arg s "$2" --arg o "$3" --arg pr "${5-}" \
    '{id: $id, lead: $id, state: $s, fields: ({repo: "/repo/x", owner: $o, pr: $pr} | with_entries(select(.value != "")))}'
}
{
  echo '{"tasks": ['
  task live active "$me"; echo ,
  task husk review "$me"; echo ,
  task gone blocked "$me" "" https://github.com/o/r/pull/1 | jq -c '.fields += {harness: "claude:opus:medium", model: "claude-opus-5-5", effort: "high"}'; echo ,
  task merged review "$me" "" https://github.com/o/r/pull/2; echo ,
  task closed blocked "$me" "" https://github.com/o/r/pull/3; echo ,
  task unread active "$me" "" https://github.com/o/r/pull/4; echo ,
  task clean active "$me"; echo ,
  task far active "$me"; echo ,
  task lost active "$me"; echo ,
  task theirs active "$me"; echo ,
  task noowner active ""; echo ,
  task retired active "$me" | jq -c '.fields += {model: "claude-3-opus-20240229", effort: "high"}'; echo ,
  task other active "$me" | jq -c '.fields += {model: "claude-sonnet-5-5", effort: "xhigh"}'; echo ,
  task own review "$me" "" https://github.com/o/r/pull/5 | jq -c '.lead = null'; echo ,
  task ownnopr active "$me" | jq -c '.lead = null'; echo ,
  task idle todo "$me"; echo ,
  task finished done "$me"
  echo ']}'
} >"$a/board.json"
echo '{"tasks": []}' >"$b/board.json"
h=$(hash "$me") ho=$(hash "$other")
cat >"$tmp/workers.json" <<JSON
{"workers": [
  {"name": "live", "owner": "$h", "session": "s1", "block": "b-live"},
  {"name": "husk", "owner": "$h", "session": "s1", "block": "b-husk"},
  {"name": "retired", "owner": "$h", "session": "s1", "block": "b-retired"},
  {"name": "other", "owner": "$h", "session": "s1", "block": "b-other"},
  {"name": "theirs", "owner": "$ho", "session": "s1", "block": "b-theirs"}
]}
JSON
echo '{"foreground": {"name": "claude"}}' >"$tmp/b-live.process"
echo '{"records": [{"state": "working", "updated_at": "2026-11-21T10:00:00Z"}]}' >"$tmp/b-live.status"
for b in b-husk b-retired b-other; do echo '{"foreground": {"name": "-zsh"}}' >"$tmp/$b.process"; echo '{"records": []}' >"$tmp/$b.status"; done
touch "$tmp/lost-lost"
echo OPEN >"$tmp/pr-1"; echo MERGED >"$tmp/pr-2"; echo CLOSED >"$tmp/pr-3"; echo OPEN >"$tmp/pr-5"

export XDG_STATE_HOME="$tmp/xdg"
mkdir -p "$tmp/xdg/rex-agents/workers/$h"
# lost has no record and no recorded conversation: nothing to check, and its resume says it is lost.
for n in husk gone merged closed unread clean far; do echo "{\"kind\": \"claude\", \"id\": \"c-$n\"}" >"$tmp/xdg/rex-agents/workers/$h/$n.json"; done
# A resume reruns the model and effort a record holds: gone's are its task's, though its harness's alias names
# a newer model; other's are not.
echo '{"kind": "claude", "id": "c-gone", "model": "claude-opus-5-5", "effort": "high"}' >"$tmp/xdg/rex-agents/workers/$h/gone.json"
echo '{"kind": "claude", "id": "c-other", "model": "claude-opus-5-5", "effort": "medium"}' >"$tmp/xdg/rex-agents/workers/$h/other.json"
revive() { python3 "$root/bin/revive.py" "$@"; }
mkdir -p "$st/.sessions/ended"; echo prompt_input_exit >"$st/.sessions/ended/claude-code:c-clean"
touch "$tmp/live-c-far"
xdg_before=$(find "$tmp/xdg" | sort)

rc=0; out=$(LEDGER_DIR=$a revive --dry-run) || rc=$?
[[ $rc == 1 ]] || fail "dry run with an unreadable PR must exit 1, got $rc: $out"
[[ ! -e $tmp/closed && ! -e $tmp/resumed && ! -e $tmp/ledger-log ]] || fail "dry run acted"
grep -q '^cos-a/husk: husk: rex --autostart=false block close -s s1 b-husk$' <<<"$out" || fail "dry run husk line: $out"
grep -q '^cos-a/gone: resume as claude-code:aaaa' <<<"$out" || fail "dry run resume line: $out"

rc=0; out=$(LEDGER_DIR=$a revive) || rc=$?
[[ $rc == 1 ]] || fail "a lost conversation must exit 1, got $rc: $out"
grep -q '^cos-a/live: live$' <<<"$out" || fail "live lead: $out"
# A lead revive stops on (a retired model, another model's record) has its husk closed too: the cos start --recover
# that relaunches it refuses a lead rex-agents still lists.
[[ $(sort "$tmp/closed") == $'b-husk\nb-other\nb-retired' ]] || fail "closed: $(cat "$tmp/closed")"
grep -q '^cos-a/husk: resumed$' <<<"$out" || fail "husk resumed: $out"
grep -q '^cos-a/gone: resumed$' <<<"$out" || fail "gone resumed: $out"
[[ $(sort "$tmp/resumed") == $'gone aaaa\nhusk aaaa\nlost aaaa' ]] || fail "resumed as owner: $(cat "$tmp/resumed")"
# No playground yet: each resume opens a new tab of cos-a-leads, aimed at no pane, and cos writes no rex-agents record.
[[ $(grep '^resume' "$tmp/rex-agents-argv" | cut -d ' ' -f 1-5 | sort -u) == $'resume --new-session cos-a-leads --name gone\nresume --new-session cos-a-leads --name husk\nresume --new-session cos-a-leads --name lost' ]] ||
  fail "resumes not placed in the playground: $(cat "$tmp/rex-agents-argv")"
grep -qE -e '--session|--block|--tab' "$tmp/rex-agents-argv" && fail "a resume aimed at a pane: $(cat "$tmp/rex-agents-argv")"
[[ $(find "$tmp/xdg" | sort) == "$xdg_before" ]] || fail "cos wrote rex-agents state: $(find "$tmp/xdg")"
[[ ! -e $tmp/rex-changed ]] || fail "revive changed Rex itself: $(cat "$tmp/rex-changed")"
grep -qF "cos-a/lost: failed: conversation lost; recover it from its parent: LEDGER_DIR=$a cos start --recover lost" <<<"$out" || fail "lost: $out"
grep -qx "cos-a/clean: skipped: clean's lead exited cleanly, so cos never resumes it" <<<"$out" || fail "clean: $out"
grep -qx "cos-a/far: skipped: far's lead runs elsewhere (lp/elsewhere)" <<<"$out" || fail "far: $out"
grep -qx "cos-a/merged: skipped: merged's PR https://github.com/o/r/pull/2 is merged: cos close merged, never resume it" <<<"$out" || fail "merged: $out"
grep -qx "cos-a/closed: skipped: closed's PR https://github.com/o/r/pull/3 is closed: cos close closed, never resume it" <<<"$out" || fail "closed: $out"
grep -qx "cos-a/unread: failed: unread's PR state cannot be read, so it is not resumed" <<<"$out" || fail "unread: $out"
grep -q '^cos-a/theirs: skipped: a pane named theirs belongs to another conversation$' <<<"$out" || fail "theirs: $out"
grep -q '^cos-a/noowner: skipped: no owner recorded$' <<<"$out" || fail "noowner: $out"
# The chief's own tasks (ledger new with no --lead): no lead to resume, with an open PR or none.
for n in own ownnopr; do
  grep -qx "cos-a/$n: skipped: no lead: the chief owns it" <<<"$out" || fail "$n: $out"
done
# A lead whose recorded model is retired is not resumed (its conversation would rerun that model): the human is asked
# which harness to relaunch it on.
gone="claude-3-opus-20240229 is retired, so the relaunch of retired stopped; reply with the harness to relaunch on, then the chief sets model= and effort= on the task and reruns cos start --recover retired"
grep -qxF "cos-a/retired: failed: $gone" <<<"$out" || fail "retired: $out"
[[ $(cat "$tmp/ledger-log") == "ledger ask retired $gone --to human --key model-unavailable:retired:claude-3-opus-20240229" ]] ||
  fail "retired: want the ask, ledger ran $(cat "$tmp/ledger-log")"
# A lead whose record runs another model or effort than its task's is not resumed: cos start --recover relaunches it.
grep -qxF "cos-a/other: failed: its conversation runs claude-opus-5-5 at effort medium, not the task's claude-sonnet-5-5 at effort xhigh; relaunch it on the task's: LEDGER_DIR=$a cos start --recover other" <<<"$out" ||
  fail "other model: $out"
! grep -qE '^cos-a/(idle|finished):' <<<"$out" || fail "a task not active/review/blocked acted on: $out"
grep -qE 'chief:|cos chief' <<<"$out" && fail "a chief line: $out"

rm -f "$tmp/resumed" "$tmp/closed"
touch "$tmp/pane-down"
rc=0; out=$(LEDGER_DIR=$a revive) || rc=$?
[[ $rc == 1 && ! -e $tmp/closed && ! -e $tmp/resumed ]] || fail "rex down: closed a husk or resumed: $rc $out"
grep -qxF 'cos-a/husk: failed: no place in the playground: Error: rex is down' <<<"$out" || fail "rex down: $out"
grep -qxF "cos-a/other: failed: its conversation runs claude-opus-5-5 at effort medium, not the task's claude-sonnet-5-5 at effort xhigh; relaunch it on the task's: LEDGER_DIR=$a cos start --recover other; closing its husk: Error: rex is down" <<<"$out" ||
  fail "rex down, other model: $out"
rm "$tmp/pane-down"

rm -f "$tmp/resumed" "$tmp/closed" "$tmp/lost-lost" "$tmp/b-live.process"
rc=0; out=$(LEDGER_DIR=$a revive) || rc=$?
[[ $rc == 1 ]] || fail "an unreadable pane must exit 1, got $rc"
grep -q '^cos-a/live: failed: its pane cannot be read$' <<<"$out" || fail "unreadable: $out"
# So is a shell pane whose status record Rex's schema does not allow (no updated_at), which leadpane.runs, the check
# the asker's pane and deliver share, would read as running: revive closes a husk, so it reads its pane strictly.
echo '{"foreground": {"name": "-zsh"}}' >"$tmp/b-live.process"
echo '{"records": [{"state": "working"}]}' >"$tmp/b-live.status"
out=$(LEDGER_DIR=$a revive) && fail "a malformed status record must exit 1"
grep -q '^cos-a/live: failed: its pane cannot be read$' <<<"$out" || fail "malformed status record: $out"
echo '{"records": [{"state": "working", "updated_at": "2026-11-21T10:00:00Z"}]}' >"$tmp/b-live.status"

echo '{"foreground": {"name": "claude"}}' >"$tmp/b-live.process"
out=$(COS_STATE=$st revive --all --dry-run) || [[ $? == 1 ]] || fail "--all failed: $out"
grep -q '^cos-a/gone:' <<<"$out" || fail "--all missed cos-a: $out"
# Another reviver reopened the lead between the look and the resume: rex-agents refuses, and the lead is live.
{ echo '{"tasks": ['; task taken active "$me"; echo ']}'; } >"$st/cos-b/board.json"
echo '{"kind": "claude", "id": "c-taken"}' >"$tmp/xdg/rex-agents/workers/$h/taken.json"
touch "$tmp/taken-taken"
cp "$tmp/workers.json" "$tmp/workers-before.json"
jq -c --arg h "$h" '.workers += [{name: "taken", owner: $h, session: "s1", block: "b-taken"}]' "$tmp/workers.json" >"$tmp/after-taken.json"
echo '{"foreground": {"name": "claude"}}' >"$tmp/b-taken.process"
echo '{"records": [{"state": "working", "updated_at": "2026-11-21T10:00:00Z"}]}' >"$tmp/b-taken.status"
rc=0; out=$(LEDGER_DIR=$st/cos-b revive) || rc=$?
[[ $rc == 0 ]] || fail "a lead another reviver reopened is no failure, got $rc: $out"
grep -qx 'cos-b/taken: live: reopened by another reviver' <<<"$out" || fail "taken: $out"
# The same refusal while that pane runs nothing (a shell): a failure, not live.
cp "$tmp/workers-before.json" "$tmp/workers.json"
echo '{"foreground": {"name": "-zsh"}}' >"$tmp/b-taken.process"; echo '{"records": []}' >"$tmp/b-taken.status"
rc=0; out=$(LEDGER_DIR=$st/cos-b revive) || rc=$?
[[ $rc == 1 ]] || fail "a refusal over a pane that runs nothing must fail, got $rc: $out"
grep -qx 'cos-b/taken: failed: Error: Worker taken already has a Rex pane; close it before relaunching' <<<"$out" || fail "taken, shell: $out"
cp "$tmp/workers-before.json" "$tmp/workers.json"

rc=0; revive 2>/dev/null || rc=$?; [[ $rc == 2 ]] || fail "no LEDGER_DIR and no --all must exit 2, got $rc"
rc=0; LEDGER_DIR=$a revive --bogus 2>/dev/null || rc=$?; [[ $rc == 2 ]] || fail "unknown option must exit 2, got $rc"
echo "revive: ok"
