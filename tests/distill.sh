#!/usr/bin/env bash
# Covers: distill recording a run with no closed tasks without calling claude;
# --dry-run printing the prompt with the records, report and window paths and
# moving nothing; a claude run that succeeds moving the cursor and one that
# fails leaving it, so the next weekend run retries the same window; the
# session gets no push or PR command, and distill itself opens the manifest's
# PRs: at most 3, each under 150 changed lines, only distill-* branches of
# ~/.claude or the cos source repo ($COS_SRC); a branch of a repo with no origin
# stays local, is reported, and the run stays good; each opened PR is recorded
# on its manifest cause in outcomes.jsonl, and a line with no cause is not opened.
set -euo pipefail
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/distill-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# claude logs its call, copies $STUB/manifest and $STUB/causes to the prompt's
# manifest and causes paths and exits with $STUB/claude-status; gh logs and answers a PR URL per call
# (`gh pr list` prints $STUB/open-pr, `gh pr view <url>` drains stdin, logs <url> and prints $STUB/pr-view.<number>; other calls fail); osascript is silent.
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
echo "session done"
exit "$(cat "$STUB/claude-status" 2>/dev/null || echo 0)"
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/bash
[ "$1 $2 $3 $4" = "auth token --user 0xjgv" ] && { echo tok-0xjgv; exit 0; }
[ "$1" = auth ] && exit 1
[ "$1 $2" = "pr list" ] && { cat "$STUB/open-pr" 2>/dev/null; exit 0; }
[ "$1 $2" = "pr view" ] && { cat >/dev/null; echo "$3" >>"$STUB/view.log"; exec cat "$STUB/pr-view.${3##*/}"; }
[ "$1 $2" = "pr create" ] || exit 1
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
entry() { jq -nc --arg r "$1" --arg b "$2" --arg f "${3:-$COS_STATE/distill/$2.body.md}" '{repo:$r,branch:$b,title:("distill: "+$b),body:$f,cause:($b | ltrimstr("distill-"))}'; }
cursor="$COS_STATE/distill/last"

# No ledgers: the run is recorded and claude never runs.
out=$("$root/bin/distill")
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

out=$("$root/bin/distill" --dry-run)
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

echo 1 >"$tmp/claude-status"
"$root/bin/distill" >/dev/null 2>&1 && fail "failed claude run exits 0"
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
  out=$("$root/bin/distill") || fail "$1: the run failed"; report=$(cat "$COS_STATE"/distill/????-??-??.md 2>/dev/null) || :; }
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
out=$("$root/bin/distill")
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
out=$("$root/bin/distill")
[[ $out == "https://github.com/o/r/pull/1" && $(wc -l <"$tmp/gh.log") -eq 3 &&
  $(prs | jq -c 'select(.pr == "https://github.com/o/r/pull/1") | del(.at)') == "$a"$'\n'"$a" ]] || fail "rerun reopened: $out $(prs)"
rm "$tmp/open-pr"
# A branch that changes only Markdown is prose: its row says code false.
branch distill-prose 1 md
entry "$HOME/.claude" distill-prose >"$tmp/manifest"
causes_run "prs: a Markdown-only branch is recorded as prose"
[[ $(prs | tail -1 | jq -c 'del(.at)') == '{"v":1,"kind":"pr","cause":"prose","pr":"https://github.com/o/r/pull/4","state":"open","code":false}' ]] ||
  fail "prs: a Markdown-only branch is recorded as prose: $(prs)"
# Each PR whose last row is open is asked again: merged or closed gets a row, code
# carried from the open row; gh down, a dry run or a malformed row records nothing. A claimed fix
# in the causes file is recorded only when merged, code from its files.
rm "$tmp/manifest"
for p in --help https://evil.example/o/r/pull/1; do jq -nc --arg p "$p" '{v: 1, kind: "pr", cause: "forged", pr: $p, state: "open", code: true}' >>"$outcomes"; done
echo '{"v":1,"kind":"pr","cause":["forged"],"pr":"https://github.com/o/r/pull/1","state":"open","code":true}' >>"$outcomes"
n=$(wc -l <"$outcomes")
causes_run "refresh: gh down records nothing"
[[ $(wc -l <"$outcomes") -eq $n ]] || fail "refresh: gh down records nothing: $(prs)"
for i in 1 2 3; do echo '{"state":"MERGED","mergedAt":"2026-11-12T12:00:00Z"}' >"$tmp/pr-view.$i"; done
echo '{"state":"CLOSED","mergedAt":null}' >"$tmp/pr-view.4"
echo '{"state":"MERGED","mergedAt":"2026-11-13T00:00:00Z","files":[{"path":"a.md"},{"path":"b.sh"}]}' >"$tmp/pr-view.37"
echo '{"state":"OPEN","mergedAt":null,"files":[{"path":"b.sh"}]}' >"$tmp/pr-view.38"
"$root/bin/distill" --dry-run >/dev/null
[[ $(wc -l <"$outcomes") -eq $n ]] || fail "refresh: a dry run records nothing: $(prs)"
printf '%s\n' '{"cause":"claimed","pr":"https://github.com/o/r/pull/37"}' '{"cause":"claimed","pr":"https://github.com/o/r/pull/38"}' \
  '{"cause":null,"pr":"https://github.com/o/r/pull/37"}' '{"pr":"https://github.com/o/r/pull/37"}' \
  '{"cause":"claimed","pr":"https://evil.example/o/r/pull/37"}' '{"cause":"claimed","pr":"https://github.com/o/r/pull/40"}' >"$tmp/causes"
causes_run "refresh"
new=$(tail -n +$((n + 1)) "$outcomes" | jq -c '[.cause, (.pr | ltrimstr("https://github.com/o/r/pull/")), .state, .code, .merged_at]')
[[ $(head -3 <<<"$new" | paste -sd' ' -) == '["a","1","merged",true,"2026-11-12T12:00:00Z"] ["b","2","merged",true,"2026-11-12T12:00:00Z"] ["d","3","merged",true,"2026-11-12T12:00:00Z"]' ]] ||
  fail "refresh: a merged PR is recorded: $new"
grep -qxF '["prose","4","closed",false,null]' <<<"$new" || fail "refresh: a closed PR is recorded: $new"
grep -qxF '["claimed","37","merged",true,"2026-11-13T00:00:00Z"]' <<<"$new" || fail "claimed: a merged PR is recorded: $new"
[[ $(wc -l <<<"$new") -eq 5 ]] && grep -qxF -- "- claimed fix https://github.com/o/r/pull/38 for claimed: not recorded, not merged" <<<"$report" ||
  fail "claimed: an unmerged PR is refused: $new $report"
grep -qxF -- "- claimed fix https://github.com/o/r/pull/40 for claimed: not recorded, cannot read it" <<<"$report" &&
  grep -qxF -- "- cause lines refused: 3" <<<"$report" || fail "claimed: a malformed or unread claim is refused: $report"
grep -qE 'help|evil' "$tmp/view.log" && fail "refresh: a forged PR is asked: $(cat "$tmp/view.log")"
# A cause back after its merged fix: the report names the PR and each window task it
# was seen on, the notice the PR; a run with none has no section.
grep -q "Failed fixes" <<<"$report" && fail "failed fix: a section with none: $report"
echo '{"state":"MERGED","mergedAt":"2026-11-01T00:00:00Z","files":[{"path":"b.sh"}]}' >"$tmp/pr-view.39"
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
# An outcomes file distill cannot read fails the run with a notice and keeps the cursor.
if [[ $(id -u) -ne 0 ]]; then
  chmod 000 "$outcomes"; echo "2026-11-01T00:00:00Z" >"$cursor"
  out=$("$root/bin/distill" 2>/dev/null) && fail "unreadable outcomes exits 0"
  [[ $out == "distill: cannot read or write $outcomes" && $(cat "$cursor") == 2026-11-01T00:00:00Z ]] ||
    fail "unreadable outcomes: $out"
  chmod 600 "$outcomes"
fi
rm "$tmp/causes" "$outcomes"
echo "2026-11-01T00:00:00Z" >"$cursor"
entry "$HOME/.claude" distill-c >"$tmp/manifest"
out=$("$root/bin/distill")
[[ $out == "distill opened no PRs; see "* ]] || fail "all refused notice: $out"

# A PR that fails to open fails the run and keeps the cursor.
echo "2026-11-01T00:00:00Z" >"$cursor"
printf '#!/bin/sh\nexit 1\n' >"$tmp/bin/gh"
entry "$HOME/.claude" distill-a >"$tmp/manifest"
"$root/bin/distill" >/dev/null 2>&1 && fail "failed PR open exits 0"
[[ $(cat "$cursor") == 2026-11-01T00:00:00Z ]] || fail "failed PR open moved the cursor"

# A manifest with a line that is not a JSON object fails the run.
{ entry "$HOME/.claude" distill-a; echo '"oops"'; } >"$tmp/manifest"
"$root/bin/distill" >/dev/null 2>&1 && fail "bad manifest exits 0"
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
"$root/bin/distill" >/dev/null 2>&1 || fail "no-remote branch fails the run"
[[ $(cat "$cursor") != 2026-11-01T00:00:00Z ]] || fail "no-remote branch kept the cursor"
grep -qxF -- "- local only, no remote: $COS_SRC distill-local" "$COS_STATE"/distill/????-??-??.md ||
  fail "no-remote branch not reported: $(cat "$COS_STATE"/distill/????-??-??.md)"
git -C "$COS_SRC" rev-parse -q --verify distill-local >/dev/null || fail "no-remote branch removed"

# No manifest: a good run with no changes.
echo "2026-11-01T00:00:00Z" >"$cursor"
rm "$tmp/manifest"
out=$("$root/bin/distill")
[[ $out == "no changes" ]] || fail "no-change notice: $out"

echo "distill: ok"
