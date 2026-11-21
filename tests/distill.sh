#!/usr/bin/env bash
# Covers: distill recording a run with no closed tasks without calling claude;
# --dry-run printing the prompt with the records, report and window paths and
# moving nothing; a claude run that succeeds moving the cursor and one that
# fails leaving it, so the next weekend run retries the same window; the
# session gets no push or PR command, and distill itself opens the manifest's
# PRs: at most 3, each under 150 changed lines, only distill-* branches of
# ~/.claude or the cos source repo ($COS_SRC); a branch of a repo with no origin
# stays local, is reported, and the run stays good; each opened PR is recorded
# on its manifest cause in outcomes.jsonl, and a line with no cause, a NUL byte or a lone surrogate is not opened;
# a second run on the same state refuses while the first holds the lease, and a
# process the session or a push hook leaves running does not hold it; a merged PR's
# long file list is read whole; a merged answer with no merge time records nothing; a failed append (a claimed fix's or a refresh's), retro
# or report step (the records gone, outcomes.jsonl unreadable, the report not writable, the causes
# path a symlink loop) fails the run with a notice and keeps the cursor; so does a cursor that
# cannot be read or written, its bytes kept; a good run's cursor write follows no stray last.tmp
# symlink and keeps the cursor's mode; a manifest that breaks after distill read it fails nothing;
# a pr row whose cause is not a slug is skipped.
set -euo pipefail
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/distill-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# claude logs its call, copies $STUB/manifest and $STUB/causes to the prompt's
# manifest and causes paths, runs $STUB/session and exits with $STUB/claude-status; gh logs and answers a PR URL per call
# (`gh pr list` prints $STUB/open-pr, `gh pr view <url>` drains stdin, logs <url>, chmods outcomes.jsonl to
# $STUB/mode.<number> and prints $STUB/pr-view.<number>; `gh api --paginate repos/o/r/pulls/<number>/files?per_page=100` drains
# stdin, logs the path to $STUB/api.log and prints $STUB/pr-files.<number>, one JSON array per page, or fails when
# there is none; `gh pr create` drains stdin; other calls fail); osascript is silent.
mkdir -p "$tmp/bin"
cat >"$tmp/bin/claude" <<'SH'
#!/bin/bash
echo "claude $*" >>"$STUB/log"
: >"$STUB/allowed"
on=0; for a in "$@"; do
  case $a in --allowedTools) on=1 ;; --*) on=0 ;; *) [ $on = 1 ] && echo "$a" >>"$STUB/allowed" ;; esac
done
manifest=$(printf '%s\n' "$@" | sed -n 's/^PR manifest: //p')
[ -f "$STUB/manifest" ] && cp "$STUB/manifest" "$manifest"
causes=$(printf '%s\n' "$@" | sed -n 's/^Causes: //p')
[ -f "$STUB/causes" ] && cp "$STUB/causes" "$causes"
[ -f "$STUB/session" ] && sh "$STUB/session"
echo "session done"
exit "$(cat "$STUB/claude-status" 2>/dev/null || echo 0)"
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/bash
[ "$1 $2 $3 $4" = "auth token --user 0xjgv" ] && { echo tok-0xjgv; exit 0; }
[ "$1" = auth ] && exit 1
[ "$1 $2" = "pr list" ] && { cat "$STUB/open-pr" 2>/dev/null; exit 0; }
[ "$1 $2" = "pr view" ] && { cat >/dev/null; echo "$3" >>"$STUB/view.log"; n=${3##*/}
  [ -f "$STUB/mode.$n" ] && chmod "$(cat "$STUB/mode.$n")" "$COS_STATE/distill/outcomes.jsonl"
  exec cat "$STUB/pr-view.$n"; }
[ "$1 $2" = "api --paginate" ] && { cat >/dev/null; echo "$3" >>"$STUB/api.log"; n=${3%/files?per_page=100}; n=${n##*/}
  [ -f "$STUB/pr-files.$n" ] || exit 1; exec cat "$STUB/pr-files.$n"; }
[ "$1 $2" = "pr create" ] || exit 1
cat >/dev/null
echo "gh $* (in $PWD as $GH_TOKEN)" >>"$STUB/gh.log"
echo "https://github.com/o/r/pull/$(wc -l <"$STUB/gh.log" | tr -d ' ')"
SH
printf '#!/bin/sh\n' >"$tmp/bin/osascript"
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" COS_STATE="$tmp/cos" HOME="$tmp/home" COS_SRC="$tmp/cos-src"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
git_q() { git -c user.name=t -c user.email=t@t "$@" >/dev/null 2>&1; }

# $HOME/.claude is a clone of a bare origin; its origin URL (through an ssh
# host alias) names the GitHub owner 0xjgv, whose token gh gets, and pushes go to the bare repo. branch
# <name> <lines> [ext] commits a file of that many lines on a branch off origin/main.
git init -q --bare -b main "$tmp/origin.git"
git_q clone "$tmp/origin.git" "$HOME/.claude"
git_q -C "$HOME/.claude" commit --allow-empty -m init
git_q -C "$HOME/.claude" push origin main
git -C "$HOME/.claude" remote set-url origin git@github.com-0xjgv:0xjgv/.claude.git
git -C "$HOME/.claude" remote set-url --push origin "$tmp/origin.git"
git init -q -b main "$COS_SRC"
branch() {
  git_q -C "$HOME/.claude" switch -c "$1" origin/main
  seq "$2" >"$HOME/.claude/$1.${3:-txt}"
  git_q -C "$HOME/.claude" add . && git_q -C "$HOME/.claude" commit -m "distill: $1"
  git_q -C "$HOME/.claude" switch main
  printf 'Task t1: "lesson: x"\n' >"$COS_STATE/distill/$1.body.md"
}
# view <number> <STATE> <mergedAt|null> <changedFiles> [<file>...]: gh's answer on PR <number>, its files one page.
view() {
  local n=$1
  jq -nc --arg s "$2" --arg m "$3" --argjson c "$4" '{state: $s, mergedAt: (if $m == "null" then null else $m end), changedFiles: $c}' >"$tmp/pr-view.$n"
  shift 4; jq -nc '[$ARGS.positional[] | {filename: .}]' --args "$@" >"$tmp/pr-files.$n"; }
entry() { jq -nc --arg r "$1" --arg b "$2" --arg f "${3:-$COS_STATE/distill/$2.body.md}" '{repo:$r,branch:$b,title:("distill: "+$b),body:$f,cause:($b | ltrimstr("distill-"))}'; }
cursor="$COS_STATE/distill/last"

# No ledgers: the run is recorded and claude never runs.
out=$("$root/bin/distill.py")
[[ $out == "distill: no closed tasks since "* ]] || fail "empty week: $out"
[[ -s $cursor && ! -e $tmp/log ]] || fail "empty week moves the cursor without claude"

# One task closed after the cursor, with two lessons, and one closed before it.
echo "2026-11-01T00:00:00Z" >"$cursor"
mkdir -p "$COS_STATE/cos-x"
cat >"$COS_STATE/cos-x/events.jsonl" <<'JSONL'
{"seq":1,"at":"2026-10-20T08:00:00Z","kind":"new","task":"old","title":"Old"}
{"seq":2,"at":"2026-10-20T08:10:00Z","kind":"say","task":"old","text":"lesson: old one"}
{"seq":3,"at":"2026-10-20T09:00:00Z","kind":"set","task":"old","fields":{"state":"done"}}
{"seq":4,"at":"2026-11-10T08:00:00Z","kind":"new","task":"a","title":"A"}
{"seq":5,"at":"2026-11-10T08:10:00Z","kind":"say","task":"a","text":"lesson: a one"}
{"seq":6,"at":"2026-11-10T08:20:00Z","kind":"say","task":"a","text":"lesson: a two"}
{"seq":7,"at":"2026-11-10T09:00:00Z","kind":"set","task":"a","fields":{"sha":"cos-0.1","state":"done"}}
JSONL
cat >"$COS_STATE/cos-x/wakes.jsonl" <<'JSONL'
{"v":1,"kind":"wake","id":"a00000000001","at":"2026-11-10T08:30:00Z","task":"a","lead":"a","owner":"claude-code:o","conv":"claude-code:l","via":"lead","pr":"https://github.com/o/r/pull/1","number":1,"sha":"1111111111111111111111111111111111111111","flags":["ci-failed"],"failed":["lint"],"threads":0}
JSONL

out=$("$root/bin/distill.py" --dry-run)
grep -q '^# Distill' <<<"$out" || fail "dry run prompt"
grep -q "^Window start: 2026-11-01T00:00:00Z$" <<<"$out" || fail "dry run window"
grep -q "^Records: $COS_STATE/distill/.*\.jsonl$" <<<"$out" || fail "dry run records"
grep -q "^Earlier distill commits:" <<<"$out" || fail "dry run distill commits"
grep -q "^PR manifest: $COS_STATE/distill/.*\.prs\.jsonl$" <<<"$out" || fail "dry run manifest"
grep -q "^PR cap: 3 PRs, each at most 150 changed lines$" <<<"$out" || fail "dry run cap"
grep -q "^Outcomes: $COS_STATE/distill/outcomes\.jsonl$" <<<"$out" || fail "dry run outcomes"
grep -q "^Causes: $COS_STATE/distill/.*\.causes\.jsonl$" <<<"$out" || fail "dry run causes"
[[ $(cat "$cursor") == 2026-11-01T00:00:00Z && ! -e $tmp/log ]] || fail "dry run moved something"
# The prompt names the records by path; no lesson text ("a one-off" is the prompt's own).
grep -qE 'a two|a one($|[^-])' <<<"$out" && fail "dry run: the prompt holds lesson text"
# The records carry each task's wakes, and the prompt says how to read them.
jq -e '.wakes | length == 1' "$COS_STATE"/distill/*.jsonl >/dev/null || fail "records carry wakes"
grep -q '`wakes`' <<<"$out" || fail "dry run names wakes"

# While one run holds the per-state lease (this shell's fd 8, locked by a python that
# has exited), another run, dry or not, refuses with a notice and touches nothing.
day=$(date +%Y-%m-%d)
echo '{"repo":"x"}' >"$COS_STATE/distill/$day.prs.jsonl"
echo '{"ledger":"cos-x","seq":5,"cause":null}' >"$COS_STATE/distill/$day.causes.jsonl"
exec 8>>"$COS_STATE/distill/distill.lock"
python3 -c 'import fcntl; fcntl.flock(8, fcntl.LOCK_EX | fcntl.LOCK_NB)'
snap() { (cd "$COS_STATE/distill" && find . -type f -exec shasum {} + | sort); }
was=$(snap)
for a in --dry-run ""; do
  out=$("$root/bin/distill.py" $a) && fail "lease: a second run$a exits 0"
  [[ $out == "distill: another run holds $COS_STATE/distill/distill.lock" && $(snap) == "$was" && ! -e $tmp/log ]] ||
    fail "lease: a second run$a touched something: $out"
done
exec 8>&-
rm "$COS_STATE/distill/$day.prs.jsonl" "$COS_STATE/distill/$day.causes.jsonl"
# distill holds the lease for its whole run: a run started from inside its session refuses.
printf 'rm "$STUB/session"; %q/bin/distill.py >"$STUB/nested"\n' "$root" >"$tmp/session"
"$root/bin/distill.py" >/dev/null || fail "lease: a run with a nested run fails"
grep -qxF "distill: another run holds $COS_STATE/distill/distill.lock" "$tmp/nested" || fail "lease: a nested run: $(cat "$tmp/nested")"
rm "$tmp/nested"; echo "2026-11-01T00:00:00Z" >"$cursor"
# The session gets no lease fd: a process it leaves running does not hold the lease after distill exits.
echo 'rm "$STUB/session"; sleep 30 & echo $! >"$STUB/sleeper"' >"$tmp/session"
"$root/bin/distill.py" >/dev/null || fail "lease: a run whose session leaves a process fails"
"$root/bin/distill.py" --dry-run >/dev/null && s=0 || s=$?
kill "$(cat "$tmp/sleeper")"; rm "$tmp/sleeper"; echo "2026-11-01T00:00:00Z" >"$cursor"
[[ $s -eq 0 ]] || fail "lease: a process the session left holds the lease"

echo 1 >"$tmp/claude-status"
"$root/bin/distill.py" >/dev/null 2>&1 && fail "failed claude run exits 0"
[[ $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "failed run moved the cursor"
grep -q -- '--permission-mode dontAsk' "$tmp/log" || fail "claude runs without dontAsk"
grep -q -- 'bypassPermissions' "$tmp/log" && fail "claude runs with bypassPermissions"
grep -qE 'Bash\(git push|Bash\(gh pr create' "$tmp/log" && fail "the session may push or open PRs"

# The commands the prompt asks for match a rule. Per the permission docs a
# trailing `:*` is ` *`, a word boundary, so `bash test/:*` misses test files.
allows() {
  local rule
  while read -r rule; do
    rule=${rule#Bash(} rule=${rule%)} rule=${rule%:\*}
    [[ $rule == *\* ]] || rule+=" *"
    [[ $1 == ${rule%\*} || $1 == ${rule%\*}* || $1 == "${rule% \*}" ]] && return 0
  done <"$tmp/allowed"
  return 1
}
for c in "make test" "bash tests/retro.sh" "cos retro --since x" "git commit -m distill:x" "wt-impl distill-2026-11-17-x" "jq -s . r.jsonl"; do
  allows "$c" || fail "the session cannot run: $c"
done

# The session's causes file: distill appends a lesson row to outcomes.jsonl for
# each line naming a lesson retro printed (task, created and said from retro), with
# a slug or null, refuses the rest without failing the run, and reports the
# window's lessons that have no row.
outcomes="$COS_STATE/distill/outcomes.jsonl"
echo 0 >"$tmp/claude-status"
# causes_run <label> [<cursor>]: one good run from the old cursor; $out is its notice, $report its report.
causes_run() { rm -f "$COS_STATE"/distill/????-??-??.md; echo "${2:-2026-11-01T00:00:00Z}" >"$cursor"
  out=$("$root/bin/distill.py") || fail "$1: the run failed"; report=$(cat "$COS_STATE"/distill/????-??-??.md 2>/dev/null) || :; }
causes_run "causes: unassigned count"
grep -qxF -- "- lessons left unassigned: 2 of 2" <<<"$report" && ! grep -q "refused" <<<"$report" ||
  fail "causes: unassigned count: $report"
printf '%s\n' 'not json' '{"ledger":"cos-x","seq":5,"cause":"Port Choice"}' '{"ledger":"cos-x","seq":99,"cause":null}' \
  '{"ledger":"cos-x","seq":4,"cause":null}' '{"ledger":"cos-x","seq":5,"cause":3}' '{"cause":"x"}' '{}' \
  '{"ledger":"cos-x","seq":5,"cause":"abc\n"}' '{"cause":"abc\n","pr":"https://github.com/o/r/pull/1"}' \
  '{"cause":"abc","pr":"https://github.com/o/r/pull/1\n"}' >"$tmp/causes"
causes_run "causes: a bad line is refused"
[[ $(cat "$cursor") != 2026-11-01T00:00:00Z && ! -s $outcomes ]] && grep -qxF -- "- cause lines refused: 10" <<<"$report" ||
  fail "causes: a bad line is refused: $report"
echo '{"ledger":"cos-x","seq":5,"cause":"port-choice"}' >"$tmp/causes"
causes_run "causes: a row per lesson line"
[[ $(jq -c 'del(.at)' "$outcomes") == '{"v":1,"kind":"lesson","ledger":"cos-x","seq":5,"task":"a","created":"2026-11-10T08:00:00Z","said":"2026-11-10T08:10:00Z","cause":"port-choice"}' &&
  $(jq -r .at "$outcomes") == "$(cat "$cursor")" &&
  $("$root/bin/retro" --since 2026-11-01T00:00:00Z | jq -c '[.lessons[].outcome.cause]') == '["port-choice",null]' ]] ||
  fail "causes: a row per lesson line: $(cat "$outcomes")"
grep -qxF -- "- lessons left unassigned: 1 of 2" <<<"$report" || fail "causes: unassigned count: $report"
# A lesson line with no cause key is refused; only an explicit null clears a cause.
echo '{"ledger":"cos-x","seq":5}' >"$tmp/causes"
causes_run "causes: a line with no cause key"
grep -qxF -- "- cause lines refused: 1" <<<"$report" &&
  [[ $("$root/bin/retro" --since 2026-11-01T00:00:00Z | jq -c '[.lessons[].outcome.cause]') == '["port-choice",null]' ]] ||
  fail "causes: a line with no cause key is refused: $report $(cat "$outcomes")"
# An older lesson the session counted is checked against every closed task. A torn
# last line in the file is ended first, so it never swallows a row.
printf '%s' '{"v":1,"kind":"le' >>"$outcomes"
printf '%s\n' '{"ledger":"cos-x","seq":2,"cause":"port-choice"}' '{"ledger":"cos-x","seq":6,"cause":null}' >"$tmp/causes"
causes_run "causes: an older lesson is recorded"
grep -qxF '{"v":1,"kind":"le' "$outcomes" || fail "causes: a torn last line swallows a row: $(cat "$outcomes")"
[[ $("$root/bin/retro" | jq -c '[.task, .lessons[].outcome]') == '["a",{"status":"watching","cause":"port-choice","count":2,"last":"2026-11-10T08:10:00Z"},{"status":"watching","cause":null,"count":1,"last":"2026-11-10T08:20:00Z"}]
["old",{"status":"watching","cause":"port-choice","count":2,"last":"2026-11-10T08:10:00Z"}]' ]] ||
  fail "causes: an older lesson is recorded: $(cat "$outcomes")"
grep -qxF -- "- lessons left unassigned: 0 of 2" <<<"$report" || fail "causes: unassigned count: $report"
was=$("$root/bin/retro")
causes_run "causes: a rerun changes nothing"
[[ $("$root/bin/retro") == "$was" ]] || fail "causes: a rerun changes nothing: $("$root/bin/retro")"
rm "$tmp/causes"
echo "2026-11-01T00:00:00Z" >"$cursor"

# Five causes: a, b, d small; c over 150 lines; e past the cap of 3; plus a
# branch outside distill-* and a repo outside the two.
branch distill-a 10; branch distill-b 149; branch distill-c 151
branch distill-d 1; branch distill-e 1; branch distill-f 1; branch other 1
git_q -C "$HOME/.claude" branch distill-empty origin/main
mkdir -p "$HOME/.ssh" && echo secret >"$HOME/.ssh/id_rsa"
printf 'x\n' >"$COS_STATE/distill/distill-empty.body.md"
{ entry "$HOME/.claude" distill-f | jq -c 'del(.cause)'
  entry "$HOME/.claude" distill-a; entry "$HOME/.claude" distill-b
  entry "$HOME/.claude" distill-c; entry "$HOME/.claude" other
  entry "$tmp" distill-x; entry "$HOME/.claude" distill-empty
  entry "$HOME/.claude" distill-d
  entry "$HOME/.claude" distill-e
  entry "$HOME/.claude" distill-d "$HOME/.ssh/id_rsa"
  entry "$HOME/.claude" distill-b "$COS_STATE/distill/../../home/.ssh/id_rsa"; } >"$tmp/manifest"

echo 0 >"$tmp/claude-status"
out=$("$root/bin/distill.py")
[[ $out == "https://github.com/o/r/pull/1 https://github.com/o/r/pull/2 https://github.com/o/r/pull/3" ]] \
  || fail "success notice: $out"
[[ $(cat "$cursor") != 2026-11-01T00:00:00Z ]] || fail "good run keeps the cursor"
[[ $(wc -l <"$tmp/gh.log") -eq 3 ]] || fail "opened $(wc -l <"$tmp/gh.log") PRs, cap is 3"
for b in a b d; do
  grep -q -- "--draft --base main --head distill-$b --title distill: distill-$b --body-file $COS_STATE/distill/distill-$b.body.md (in $HOME/.claude as tok-0xjgv)" "$tmp/gh.log" \
    || fail "distill-$b not opened as a draft"
  git -C "$tmp/origin.git" rev-parse -q --verify "distill-$b" >/dev/null || fail "distill-$b not pushed"
done
for b in distill-c other distill-e; do
  grep -q -- "--head $b " "$tmp/gh.log" && fail "$b opened"
  git -C "$tmp/origin.git" rev-parse -q --verify "$b" >/dev/null && fail "$b pushed"
done
report=$(cat "$COS_STATE"/distill/????-??-??.md)
grep -q "distill-c: not opened, 151 changed lines (limit 150)" <<<"$report" || fail "over-size not reported: $report"
grep -q "other: not opened, not a distill-\* branch of $COS_SRC or ~/.claude" <<<"$report" || fail "bad branch not reported"
grep -q "distill-x: not opened, not a distill-\* branch of $COS_SRC or ~/.claude" <<<"$report" || fail "bad repo not reported"
grep -q "distill-e: not opened, over the cap of 3 PRs" <<<"$report" || fail "over-cap not reported"
[[ $(grep -c "distill-[bd]: not opened, no title or no body file in $COS_STATE/distill" <<<"$report") -eq 2 ]] \
  || fail "outside body files not refused"
grep -q "distill-empty: not opened, missing or no diff against origin/main" <<<"$report" || fail "empty branch not refused"
grep -q "distill-a: https://github.com/o/r/pull/1" <<<"$report" || fail "opened PR not reported"
# Each opened PR is a pr row on its manifest cause; a .txt file is code.
prs() { jq -cR 'fromjson? | objects | select(.kind == "pr")' "$outcomes"; }
a='{"v":1,"kind":"pr","cause":"a","pr":"https://github.com/o/r/pull/1","state":"open","code":true}'
[[ $(prs | jq -c 'del(.at)') == "$a"'
{"v":1,"kind":"pr","cause":"b","pr":"https://github.com/o/r/pull/2","state":"open","code":true}
{"v":1,"kind":"pr","cause":"d","pr":"https://github.com/o/r/pull/3","state":"open","code":true}' &&
  $(prs | jq -r .at | sort -u) == "$(cat "$cursor")" ]] || fail "prs: an opened PR is recorded on its cause: $(prs)"
grep -qxF -- "- distill-f: not opened, no cause slug" <<<"$report" && ! grep -q -- "--head distill-f " "$tmp/gh.log" &&
  ! git -C "$tmp/origin.git" rev-parse -q --verify distill-f >/dev/null && [[ $(prs | wc -l) -eq 3 ]] ||
  fail "prs: a line with no cause is not opened: $report"

# A same-day rerun keeps the open PR of a branch; refusing every branch says so.
echo "2026-11-01T00:00:00Z" >"$cursor"
echo "https://github.com/o/r/pull/1" >"$tmp/open-pr"
entry "$HOME/.claude" distill-a >"$tmp/manifest"
# A process a push hook leaves running (the push is up to date, the hook still runs) does not hold the lease.
printf '#!/bin/sh\nsleep 30 & echo $! >"$STUB/sleeper"\n' >"$HOME/.claude/.git/hooks/pre-push"
chmod +x "$HOME/.claude/.git/hooks/pre-push"
out=$("$root/bin/distill.py")
"$root/bin/distill.py" --dry-run >/dev/null && s=0 || s=$?
[[ $s -eq 0 && -s $tmp/sleeper ]] || fail "lease: a process a push hook left holds the lease"
kill "$(cat "$tmp/sleeper" 2>/dev/null)" 2>/dev/null || :; rm -f "$tmp/sleeper" "$HOME/.claude/.git/hooks/pre-push"
[[ $out == "https://github.com/o/r/pull/1" && $(wc -l <"$tmp/gh.log") -eq 3 &&
  $(prs | jq -c 'select(.pr == "https://github.com/o/r/pull/1") | del(.at)') == "$a"$'\n'"$a" ]] || fail "rerun reopened: $out $(prs)"
rm "$tmp/open-pr"
# A branch that changes only Markdown is prose: its row says code false.
branch distill-prose 1 md
entry "$HOME/.claude" distill-prose >"$tmp/manifest"
causes_run "prs: a Markdown-only branch is recorded as prose"
[[ $(prs | tail -1 | jq -c 'del(.at)') == '{"v":1,"kind":"pr","cause":"prose","pr":"https://github.com/o/r/pull/4","state":"open","code":false}' ]] ||
  fail "prs: a Markdown-only branch is recorded as prose: $(prs)"
# Each PR whose last row is open is asked again: merged gets a row with code from its
# files as merged (b opened with code merges prose, late-code the reverse), closed a row;
# gh down, a dry run or a malformed row records nothing, and a PR closed over 30 days ago is
# not asked. A claimed fix in the causes file is recorded only when merged, code from its files.
rm "$tmp/manifest"
printf '%s\n' '{"v":1,"at":"2026-11-01T00:00:00Z","kind":"pr","cause":"late-code","pr":"https://github.com/o/r/pull/50","state":"open","code":false}' \
  '{"v":1,"at":"2026-01-01T00:00:00Z","kind":"pr","cause":"stale","pr":"https://github.com/o/r/pull/51","state":"closed","code":true}' >>"$outcomes"
for p in --help https://evil.example/o/r/pull/1; do jq -nc --arg p "$p" '{v: 1, kind: "pr", cause: "forged", pr: $p, state: "open", code: true}' >>"$outcomes"; done
echo '{"v":1,"kind":"pr","cause":["forged"],"pr":"https://github.com/o/r/pull/1","state":"open","code":true}' >>"$outcomes"
n=$(wc -l <"$outcomes")
causes_run "refresh: gh down records nothing"
[[ $(wc -l <"$outcomes") -eq $n ]] || fail "refresh: gh down records nothing: $(prs)"
for i in 1 3 50; do view $i MERGED 2026-11-12T12:00:00Z 2 x.md x.txt; done
view 2 MERGED 2026-11-12T12:00:00Z 1 x.md
view 4 CLOSED null 0
view 37 MERGED 2026-11-13T00:00:00Z 2 a.md b.sh
view 38 OPEN null 1 b.sh
"$root/bin/distill.py" --dry-run >/dev/null
[[ $(wc -l <"$outcomes") -eq $n ]] || fail "refresh: a dry run records nothing: $(prs)"
printf '%s\n' '{"cause":"claimed","pr":"https://github.com/o/r/pull/37"}' '{"cause":"claimed","pr":"https://github.com/o/r/pull/38"}' \
  '{"cause":null,"pr":"https://github.com/o/r/pull/37"}' '{"pr":"https://github.com/o/r/pull/37"}' \
  '{"cause":"claimed","pr":"https://evil.example/o/r/pull/37"}' '{"cause":"claimed","pr":"https://github.com/o/r/pull/40"}' \
  '{"cause":"claimed","pr":"https://github.com/o\nx/r/pull/41"}' '{"ledger":"cos-x","seq":6,"cause":"late-code"}' >"$tmp/causes"
causes_run "refresh"
new=$(tail -n +$((n + 1)) "$outcomes" | jq -c '[.cause, (.pr | strings |= ltrimstr("https://github.com/o/r/pull/")), .state, .code, .merged_at]')
[[ $(head -3 <<<"$new" | paste -sd' ' -) == '["a","1","merged",true,"2026-11-12T12:00:00Z"] ["b","2","merged",false,"2026-11-12T12:00:00Z"] ["d","3","merged",true,"2026-11-12T12:00:00Z"]' ]] ||
  fail "refresh: a merged PR is recorded with code from its files: $new"
grep -qxF '["late-code","50","merged",true,"2026-11-12T12:00:00Z"]' <<<"$new" &&
  [[ $("$root/bin/retro" | jq -c '.lessons[] | select(.seq == 6) | .outcome | [.status, .pr]') == '["fixed-by","https://github.com/o/r/pull/50"]' ]] ||
  fail "refresh: a PR opened as prose that merges code is a fix: $new"
grep -qxF '["prose","4","closed",false,null]' <<<"$new" || fail "refresh: a closed PR is recorded: $new"
grep -qxF '["claimed","37","merged",true,"2026-11-13T00:00:00Z"]' <<<"$new" || fail "claimed: a merged PR is recorded: $new"
[[ $(wc -l <<<"$new") -eq 7 ]] && grep -qxF -- "- claimed fix https://github.com/o/r/pull/38 for claimed: not recorded, not merged" <<<"$report" ||
  fail "claimed: an unmerged PR is refused: $new $report"
grep -qxF -- "- claimed fix https://github.com/o/r/pull/40 for claimed: not recorded, cannot read it" <<<"$report" &&
  grep -qxF -- "- cause lines refused: 4" <<<"$report" || fail "claimed: a malformed or unread claim is refused: $report"
grep -qE 'help|evil|/41$|^x/' "$tmp/view.log" && fail "refresh: a forged PR is asked: $(cat "$tmp/view.log")"
grep -q /51 "$tmp/view.log" && fail "refresh: a PR closed over 30 days ago is asked"
grep -qs /pulls/38/ "$tmp/api.log" && fail "files: an unmerged PR's files are asked: $(cat "$tmp/api.log")"
# A closed PR asked again: still closed adds no row; reopened and merged with code, a merged row fixes its cause.
n=$(wc -l <"$outcomes"); rm "$tmp/causes"
causes_run "refresh: still closed"
[[ $(wc -l <"$outcomes") -eq $n ]] || fail "refresh: a PR still closed adds a row: $(tail -n +$((n + 1)) "$outcomes")"
# A merged answer with no files list records nothing; the PR stays open and is asked again.
echo '{"v":1,"kind":"pr","cause":"no-files","pr":"https://github.com/o/r/pull/64","state":"open","code":true}' >>"$outcomes"
echo '{"state":"MERGED","mergedAt":"2026-11-13T00:00:00Z"}' >"$tmp/pr-view.64"
n=$(wc -l <"$outcomes")
for i in 1 2; do
  causes_run "refresh: merged with no files, run $i"
  [[ $(wc -l <"$outcomes") -eq $n && $(grep -cx 'https://github.com/o/r/pull/64' "$tmp/view.log") -eq $i ]] ||
    fail "refresh: merged with no files, run $i: $(tail -n +$((n + 1)) "$outcomes")"
done
# A merged answer with no merge time is unreadable: a refresh records nothing and asks again, a claim is reported.
echo '{"v":1,"kind":"pr","cause":"no-time","pr":"https://github.com/o/r/pull/65","state":"open","code":true}' >>"$outcomes"
for i in 65 66; do view $i MERGED null 1 b.sh; done
echo '{"cause":"claimed-no-time","pr":"https://github.com/o/r/pull/66"}' >"$tmp/causes"
n=$(wc -l <"$outcomes")
for i in 1 2; do
  causes_run "refresh: merged with no merge time, run $i"
  [[ $(wc -l <"$outcomes") -eq $n && $(grep -cx 'https://github.com/o/r/pull/65' "$tmp/view.log") -eq $i ]] &&
    grep -qxF -- "- claimed fix https://github.com/o/r/pull/66 for claimed-no-time: not recorded, cannot read it" <<<"$report" ||
    fail "refresh: merged with no merge time, run $i: $(tail -n +$((n + 1)) "$outcomes") $report"
done
rm "$tmp/causes"
view 4 MERGED 2026-11-14T00:00:00Z 1 b.sh
echo '{"ledger":"cos-x","seq":6,"cause":"prose"}' >"$tmp/causes"
causes_run "refresh: closed then merged"
grep -qF '"cause":"prose","pr":"https://github.com/o/r/pull/4","state":"merged","code":true,"merged_at":"2026-11-14T00:00:00Z"}' "$outcomes" &&
  [[ $("$root/bin/retro" | jq -c '.lessons[] | select(.seq == 6) | .outcome | [.status, .pr]') == '["fixed-by","https://github.com/o/r/pull/4"]' ]] ||
  fail "refresh: a closed PR reopened and merged: $(tail -n +$((n + 1)) "$outcomes")"
# An open row whose cause is not a slug (a lone surrogate no row can encode) is skipped, not asked;
# a later open PR still gets its merged row.
printf '%s\n' '{"v":1,"kind":"pr","cause":"bad-\ud800","pr":"https://github.com/o/r/pull/80","state":"open","code":true}' \
  '{"v":1,"kind":"pr","cause":"zz-valid","pr":"https://github.com/o/r/pull/81","state":"open","code":true}' >>"$outcomes"
for i in 80 81; do view $i MERGED 2026-11-14T00:00:00Z 1 b.sh; done
causes_run "refresh: a malformed cause"
[[ $(prs | jq -c 'select(.pr == "https://github.com/o/r/pull/81") | [.cause, .state, .code]' | tail -1) == '["zz-valid","merged",true]' ]] &&
  ! grep -qx https://github.com/o/r/pull/80 "$tmp/view.log" || fail "refresh: a malformed cause: $(prs | tail -3)"
grep -v '/pull/80"' "$outcomes" >"$tmp/outcomes" && cat "$tmp/outcomes" >"$outcomes"
# A merged PR whose file list is long (120 paths of 1,250 characters on two pages, the first code) is read whole, never cut by a pipe.
echo '{"v":1,"kind":"pr","cause":"long","pr":"https://github.com/o/r/pull/74","state":"open","code":false}' >>"$outcomes"
view 74 MERGED 2026-11-14T00:00:00Z 120
for p in 0 1; do jq -nc --argjson p "$p" '[range(60) as $i | {filename: ("d/" * 620 + "f\($p)-\($i)" + if $p + $i == 0 then ".sh" else ".md" end)}]'; done >"$tmp/pr-files.74"
causes_run "files: a long list never settles"
last=$(prs | jq -c 'select(.pr == "https://github.com/o/r/pull/74") | [.cause, .state, .code]' | tail -1)
[[ $last == '["long","merged",true]' ]] || fail "files: a long list never settles: $last"
# A merged PR's files come from every page, each name from the JSON. Code on any page makes it a fix;
# code false needs a list as long as the PR's changedFiles, else no row and the PR is asked again.
for c in big:70 nl:71 short-code:72 short-prose:73; do
  jq -nc --arg c "${c%:*}" --arg p "https://github.com/o/r/pull/${c#*:}" '{v: 1, kind: "pr", cause: $c, pr: $p, state: "open", code: true}' >>"$outcomes"
done
view 70 MERGED 2026-11-15T00:00:00Z 101 d{1..100}.md && echo '[{"filename":"tool.sh"}]' >>"$tmp/pr-files.70"
view 71 MERGED 2026-11-15T00:00:00Z 1 $'docs/a\nb.md'
view 72 MERGED 2026-11-15T00:00:00Z 5 a.md b.sh
view 73 MERGED 2026-11-15T00:00:00Z 5 a.md
printf '%s\n' '{"cause":"claimed-big","pr":"https://github.com/o/r/pull/70"}' '{"cause":"claimed-short","pr":"https://github.com/o/r/pull/73"}' >"$tmp/causes"
n=$(wc -l <"$outcomes")
causes_run "files"
new=$(tail -n +$((n + 1)) "$outcomes")
[[ $(jq -c 'select(.cause | test("big")) | [.cause, .state, .code]' <<<"$new" | paste -sd' ' -) == '["big","merged",true] ["claimed-big","merged",true]' ]] ||
  fail "files: code past the first 100 files: $new"
last=$(jq -c 'select(.cause == "nl") | [.cause, .state, .code]' <<<"$new")
[[ $last == '["nl","merged",false]' ]] || fail "files: a Markdown name with a newline is code: $last"
last=$(jq -c 'select(.cause == "short-code") | [.cause, .state, .code]' <<<"$new")
[[ $last == '["short-code","merged",true]' ]] || fail "files: a short list with code: $last"
[[ -z $(jq -c 'select(.cause == "short-prose" or .cause == "claimed-short")' <<<"$new") ]] &&
  grep -qxF -- "- claimed fix https://github.com/o/r/pull/73 for claimed-short: not recorded, cannot read it" <<<"$report" ||
  fail "files: a short list with no code is recorded: $new $report"
asked=$(grep -cx https://github.com/o/r/pull/73 "$tmp/view.log"); rm "$tmp/causes"
causes_run "files: the next run"
[[ $(grep -cx https://github.com/o/r/pull/73 "$tmp/view.log") -eq $((asked + 1)) ]] || fail "files: a short list is not asked again"
# A cause back after its merged fix: the report names the PR and each window task it
# was seen on, the notice the PR; a run with none has no section.
grep -q "Failed fixes" <<<"$report" && fail "failed fix: a section with none: $report"
view 39 MERGED 2026-11-01T00:00:00Z 1 b.sh
cat >>"$COS_STATE/cos-x/events.jsonl" <<'JSONL'
{"seq":8,"at":"2026-10-30T08:00:00Z","kind":"new","task":"before","title":"Before"}
{"seq":9,"at":"2026-11-11T08:00:00Z","kind":"say","task":"before","text":"lesson: before one"}
{"seq":10,"at":"2026-11-11T09:00:00Z","kind":"set","task":"before","fields":{"sha":"cos-0.0","state":"done"}}
JSONL
printf '%s\n' '{"cause":"port-choice","pr":"https://github.com/o/r/pull/39"}' '{"ledger":"cos-x","seq":9,"cause":"port-choice"}' >"$tmp/causes"
causes_run "failed fix"
grep -qxF -- "- port-choice: https://github.com/o/r/pull/39 did not remove it; seen on cos-x/a (cos-0.1)" <<<"$report" ||
  fail "failed fix: the report names the PR and the task: $report"
grep -q "cos-x/before" <<<"$report" && fail "failed fix: names a task created before the merge: $report"
[[ $out == "no changes; failed fix: https://github.com/o/r/pull/39" ]] || fail "failed fix: the notice names the PR: $out"
# A window whose only task with the cause was created before the merge still names the PR.
causes_run "failed fix: no task after the merge" 2026-11-11T00:00:00Z
grep -qxF -- "- port-choice: https://github.com/o/r/pull/39 did not remove it" <<<"$report" &&
  [[ $out == "no changes; failed fix: https://github.com/o/r/pull/39" ]] || fail "failed fix: no task after the merge: $out $report"
# Two claimed fixes whose first append fails (the gh stub makes outcomes.jsonl
# read-only while answering the first, writable again for the second): the run fails.
if [[ $(id -u) -ne 0 ]]; then
  for i in 60 61; do view $i MERGED 2026-11-13T00:00:00Z 1 b.sh; done
  echo 444 >"$tmp/mode.60"; echo 644 >"$tmp/mode.61"
  printf '%s\n' '{"cause":"c60","pr":"https://github.com/o/r/pull/60"}' '{"cause":"c61","pr":"https://github.com/o/r/pull/61"}' >"$tmp/causes"
  echo "2026-11-01T00:00:00Z" >"$cursor"
  out=$("$root/bin/distill.py" 2>/dev/null) && fail "claimed: a failed first append exits 0"
  [[ $out == "distill failed; see "* && $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "claimed: a failed first append: $out"
  rm "$tmp/mode.60" "$tmp/mode.61" "$tmp/causes"
  # The same for the refresh: the first of two open PRs that merged fails its append.
  for i in 62 63; do
    jq -nc --arg i "$i" '{v: 1, kind: "pr", cause: "r\($i)", pr: "https://github.com/o/r/pull/\($i)", state: "open", code: true}' >>"$outcomes"
    view "$i" MERGED 2026-11-13T00:00:00Z 1 b.sh
  done
  echo 444 >"$tmp/mode.62"; echo 644 >"$tmp/mode.63"
  out=$("$root/bin/distill.py" 2>/dev/null) && fail "refresh: a failed first append exits 0"
  log=$(ls "$COS_STATE"/distill/????-??-??.log)
  [[ $out == "distill failed; see $log" && $(cat "$cursor") == 2026-11-01T00:00:00Z ]] && grep -qF "$outcomes" "$log" ||
    fail "refresh: a failed first append: $out"
  chmod 644 "$outcomes"; rm "$tmp/mode.62" "$tmp/mode.63"
fi
# A retro that fails fails the run, with a notice, and keeps the cursor: the full retro
# for an older lesson (a ledger whose old task has a bad time breaks only that one) and
# the retro behind Failed fixes (the session breaks a ledger after the first retro).
mkdir -p "$COS_STATE/cos-old"
printf '%s\n' '{"seq":1,"at":"bad","kind":"new","task":"o"}' '{"seq":2,"at":"2026-10-01T00:00:00Z","kind":"set","task":"o","fields":{"state":"done"}}' \
  >"$COS_STATE/cos-old/events.jsonl"
echo '{"ledger":"cos-x","seq":2,"cause":"port-choice"}' >"$tmp/causes"
echo "2026-11-01T00:00:00Z" >"$cursor"
out=$("$root/bin/distill.py" 2>/dev/null) && fail "a failed older-lesson retro exits 0"
[[ $out == "distill failed; see "* && $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "a failed older-lesson retro: $out"
rm -r "$COS_STATE/cos-old" "$tmp/causes"
echo 'mkdir -p "$COS_STATE/cos-bad" && echo "{\"kind\":\"new\"," >"$COS_STATE/cos-bad/events.jsonl"' >"$tmp/session"
out=$("$root/bin/distill.py" 2>/dev/null) && fail "a failed final retro exits 0"
[[ $out == "distill failed; see "* && $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "a failed final retro: $out"
rm -r "$COS_STATE/cos-bad" "$tmp/session"
# A report step that fails fails the run and keeps the cursor: the session removes the records,
# makes outcomes.jsonl write-only (not as root), puts a directory where the report goes, or makes
# the causes path a symlink loop (a stat error other than missing is never "no causes").
for s in 'rm "$COS_STATE"/distill/????-??-??.jsonl' 'chmod 200 "$COS_STATE/distill/outcomes.jsonl"' \
  'r="$COS_STATE/distill/$(date +%Y-%m-%d).md"; rm -f "$r"; mkdir "$r"' \
  'c="$(date +%Y-%m-%d).causes.jsonl"; ln -s "$c" "$COS_STATE/distill/$c"'; do
  [[ $s != chmod* || $(id -u) -ne 0 ]] || continue
  echo "$s" >"$tmp/session"
  out=$("$root/bin/distill.py" 2>/dev/null) && fail "report: [$s] exits 0"
  [[ $out == "distill failed; see "* && $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "report: [$s]: $out / cursor $(cat "$cursor")"
  chmod 600 "$outcomes"; rm -rf "$COS_STATE/distill/$day.md"; echo "2026-11-01T00:00:00Z" >"$cursor"
done
rm "$tmp/session"
# An outcomes file distill cannot read fails the run with a notice and keeps the cursor.
if [[ $(id -u) -ne 0 ]]; then
  chmod 000 "$outcomes"; echo "2026-11-01T00:00:00Z" >"$cursor"
  out=$("$root/bin/distill.py" 2>/dev/null) && fail "unreadable outcomes exits 0"
  [[ $out == "distill: cannot read or write $outcomes" && $(cat "$cursor") == 2026-11-01T00:00:00Z ]] ||
    fail "unreadable outcomes: $out"
  chmod 600 "$outcomes"
fi
rm "$outcomes"
# A cursor distill cannot read (write-only, not as root) fails the run with a notice and keeps
# its bytes; only a missing cursor starts a seven-day window.
printf '2026-11-01T00:00:00Z\n' >"$cursor"; cp "$cursor" "$tmp/cursor.was"
if [[ $(id -u) -ne 0 ]]; then
  chmod 200 "$cursor"
  out=$("$root/bin/distill.py" 2>/dev/null) && s=0 || s=$?
  chmod 600 "$cursor"
  [[ $s -eq 1 && $out == "distill failed; see "* ]] && cmp -s "$cursor" "$tmp/cursor.was" ||
    fail "unreadable cursor: exit $s: $out / cursor $(od -c "$cursor")"
fi
# A cursor write that fails (no file may grow under ulimit -f 0; the empty window writes nothing
# before it) keeps the old cursor's bytes and fails the run with a notice. Python ignores SIGXFSZ, so
# the write raises EFBIG; it runs as the real interpreter, since a python3 shim script may write first.
printf '2099-01-01T00:00:00Z\n' >"$cursor"; cp "$cursor" "$tmp/cursor.was"
py=$(python3 -c 'import sys; print(sys.executable)')
out=$(ulimit -f 0; "$py" "$root/bin/distill.py" 2>/dev/null) && s=0 || s=$?
[[ $s -eq 1 && $out == "distill failed; see "* ]] && cmp -s "$cursor" "$tmp/cursor.was" &&
  [[ -z $(find "$COS_STATE/distill" -name '.last.*') ]] ||
  fail "failed cursor write: exit $s: $out / cursor $(od -c "$cursor") / $(ls -A "$COS_STATE/distill")"
# The new cursor goes to a temp file of distill's own: a last.tmp symlink left beside it is not
# followed, its target untouched, and the cursor moves.
echo kept >"$tmp/sentinel"; ln -s "$tmp/sentinel" "$cursor.tmp"; echo "2026-11-01T00:00:00Z" >"$cursor"
"$root/bin/distill.py" >/dev/null || fail "cursor: a run with a last.tmp symlink fails"
[[ $(cat "$tmp/sentinel") == kept && ! -L $cursor && $(cat "$cursor") != 2026-11-01T00:00:00Z ]] ||
  fail "cursor: a last.tmp symlink was followed: sentinel $(cat "$tmp/sentinel") / $(ls -l "$cursor")"
rm "$cursor.tmp"
# A good run keeps the cursor's mode, whatever the umask (0640 is neither umask 022's nor a temp file's).
mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
for m in 600 640; do
  echo "2026-11-01T00:00:00Z" >"$cursor"; chmod "$m" "$cursor"
  (umask 022; "$root/bin/distill.py" >/dev/null) || fail "cursor: a run with a $m cursor fails"
  [[ $(mode "$cursor") == "$m" && $(cat "$cursor") != 2026-11-01T00:00:00Z ]] ||
    fail "cursor: a $m cursor is now $(mode "$cursor"): $(cat "$cursor")"
done
# The rename is the commit point. A directory distill cannot open (0300) fails the run before it,
# the old cursor's bytes kept; a directory fsync that fails after it is a warning, and the run, whose
# cursor has moved, succeeds. Both runs take the empty window, which writes nothing else that reads.
if [[ $(id -u) != 0 ]]; then
  printf '2099-01-01T00:00:00Z\n' >"$cursor"; cp "$cursor" "$tmp/cursor.was"
  chmod 300 "$COS_STATE/distill"
  out=$("$root/bin/distill.py" 2>/dev/null) && s=0 || s=$?
  chmod 700 "$COS_STATE/distill"
  [[ $s -eq 1 && $out == "distill failed; see "* ]] && cmp -s "$cursor" "$tmp/cursor.was" ||
    fail "cursor: an unopenable directory: exit $s: $out / cursor $(cat "$cursor")"
fi
mkdir -p "$tmp/dirsync"
cat >"$tmp/dirsync/sitecustomize.py" <<'PY'
import errno, os, stat
_fsync = os.fsync
def fsync(fd):
    if stat.S_ISDIR(os.fstat(fd).st_mode):
        raise OSError(errno.EIO, os.strerror(errno.EIO))
    return _fsync(fd)
os.fsync = fsync
PY
printf '2099-01-01T00:00:00Z\n' >"$cursor"
out=$(PYTHONPATH="$tmp/dirsync" "$root/bin/distill.py" 2>"$tmp/dirsync.err") && s=0 || s=$?
[[ $s -eq 0 && $out == "distill: no closed tasks since 2099-01-01T00:00:00Z" && $(cat "$cursor") != 2099-01-01T00:00:00Z ]] &&
  grep -q "cursor advanced; crash durability unconfirmed" "$tmp/dirsync.err" ||
  fail "cursor: a failed directory fsync: exit $s: $out / cursor $(cat "$cursor") / $(cat "$tmp/dirsync.err")"
# A manifest line with a NUL byte in a field is refused and reported; the line after it still opens.
echo "2026-11-01T00:00:00Z" >"$cursor"; rm -f "$COS_STATE"/distill/????-??-??.md
{ entry "$HOME/.claude" distill-d | jq -c '.body += "\u0000x"'; entry "$HOME/.claude" distill-a; } >"$tmp/manifest"
out=$("$root/bin/distill.py" 2>/dev/null) || fail "manifest: a NUL byte fails the run: $out"
report=$(cat "$COS_STATE"/distill/????-??-??.md)
[[ $out == https://github.com/o/r/pull/* && $(cat "$cursor") != 2026-11-01T00:00:00Z ]] &&
  grep -qxF -- "- distill-d: not opened, a field holds a NUL byte or a lone surrogate" <<<"$report" && grep -q "^- distill-a: https://github.com/o/r/pull/" <<<"$report" ||
  fail "manifest: a NUL byte: $out $report"
# So is one with a lone surrogate (\ud800), which no path or argument can encode.
echo "2026-11-01T00:00:00Z" >"$cursor"; rm -f "$COS_STATE"/distill/????-??-??.md
{ entry "$HOME/.claude" distill-e | sed 's/"body":"\([^"]*\)"/"body":"\1\\ud800"/'; entry "$HOME/.claude" distill-a; } >"$tmp/manifest"
out=$("$root/bin/distill.py" 2>/dev/null) || fail "manifest: a lone surrogate fails the run: $out"
report=$(cat "$COS_STATE"/distill/????-??-??.md)
[[ $out == https://github.com/o/r/pull/* && $(cat "$cursor") != 2026-11-01T00:00:00Z ]] &&
  grep -qxF -- "- distill-e: not opened, a field holds a NUL byte or a lone surrogate" <<<"$report" &&
  grep -q "^- distill-a: https://github.com/o/r/pull/" <<<"$report" || fail "manifest: a lone surrogate: $out $report"
# A manifest a push hook turns into a symlink loop after distill read it changes nothing: the notice
# comes from what distill read, so nothing that can fail runs after the cursor moves.
echo "2026-11-01T00:00:00Z" >"$cursor"
entry "$HOME/.claude" distill-a >"$tmp/manifest"
cat >"$HOME/.claude/.git/hooks/pre-push" <<'SH'
#!/bin/sh
m="$COS_STATE/distill/$(date +%Y-%m-%d).prs.jsonl"; rm -f "$m"; ln -s "$m" "$m"
SH
chmod +x "$HOME/.claude/.git/hooks/pre-push"
out=$("$root/bin/distill.py" 2>/dev/null) && s=0 || s=$?
rm "$HOME/.claude/.git/hooks/pre-push"
[[ $s -eq 0 && $out == https://github.com/o/r/pull/* && -L $COS_STATE/distill/$day.prs.jsonl &&
  $(cat "$cursor") != 2026-11-01T00:00:00Z ]] || fail "manifest: a loop after distill read it: exit $s: $out / cursor $(cat "$cursor")"
echo "2026-11-01T00:00:00Z" >"$cursor"
entry "$HOME/.claude" distill-c >"$tmp/manifest"
out=$("$root/bin/distill.py")
[[ $out == "distill opened no PRs; see "* ]] || fail "all refused notice: $out"

# A PR that fails to open fails the run and keeps the cursor.
echo "2026-11-01T00:00:00Z" >"$cursor"
printf '#!/bin/sh\nexit 1\n' >"$tmp/bin/gh"
entry "$HOME/.claude" distill-a >"$tmp/manifest"
"$root/bin/distill.py" >/dev/null 2>&1 && fail "failed PR open exits 0"
[[ $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "failed PR open moved the cursor"

# A manifest with a line that is not a JSON object fails the run.
{ entry "$HOME/.claude" distill-a; echo '"oops"'; } >"$tmp/manifest"
"$root/bin/distill.py" >/dev/null 2>&1 && fail "bad manifest exits 0"
[[ $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "bad manifest moved the cursor"

# A branch of a repo with no origin remote stays local, is listed in the
# report, and the run still counts as good.
git_q -C "$COS_SRC" commit --allow-empty -m init
git_q -C "$COS_SRC" switch -c distill-local
echo x >"$COS_SRC/x.txt" && git_q -C "$COS_SRC" add . && git_q -C "$COS_SRC" commit -m "distill: local"
git_q -C "$COS_SRC" switch main
printf 'Task t1\n' >"$COS_STATE/distill/distill-local.body.md"
echo "2026-11-01T00:00:00Z" >"$cursor"
entry "$COS_SRC" distill-local >"$tmp/manifest"
"$root/bin/distill.py" >/dev/null 2>&1 || fail "no-remote branch fails the run"
[[ $(cat "$cursor") != 2026-11-01T00:00:00Z ]] || fail "no-remote branch kept the cursor"
grep -qxF -- "- local only, no remote: $COS_SRC distill-local" "$COS_STATE"/distill/????-??-??.md ||
  fail "no-remote branch not reported: $(cat "$COS_STATE"/distill/????-??-??.md)"
git -C "$COS_SRC" rev-parse -q --verify distill-local >/dev/null || fail "no-remote branch removed"

# No manifest: a good run with no changes.
echo "2026-11-01T00:00:00Z" >"$cursor"
rm "$tmp/manifest"
out=$("$root/bin/distill.py")
[[ $out == "no changes" ]] || fail "no-change notice: $out"

echo "distill: ok"
