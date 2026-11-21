#!/usr/bin/env bash
# Covers: distill recording a run with no closed tasks without calling claude;
# --dry-run printing the prompt with the records, report and window paths and
# moving nothing; a claude run that succeeds moving the cursor and one that
# fails leaving it, so the next weekend run retries the same window; the
# session gets no push or PR command, and distill itself opens the manifest's
# PRs: at most 3, each under 150 changed lines, only distill-* branches of
# ~/.claude or the cos source repo ($COS_SRC); a branch of a repo with no origin
# stays local, is reported, and the run stays good.
set -euo pipefail
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/distill-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# claude logs its call, copies $STUB/manifest to the prompt's manifest path
# and exits with $STUB/claude-status; gh logs and answers a PR URL per call
# (`gh pr list` prints $STUB/open-pr; other calls fail); osascript is silent.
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
echo "session done"
exit "$(cat "$STUB/claude-status" 2>/dev/null || echo 0)"
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/bash
[ "$1 $2 $3 $4" = "auth token --user 0xjgv" ] && { echo tok-0xjgv; exit 0; }
[ "$1" = auth ] && exit 1
[ "$1 $2" = "pr list" ] && { cat "$STUB/open-pr" 2>/dev/null; exit 0; }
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
# <name> <lines> commits a file of that many lines on a branch off origin/main.
git init -q --bare -b main "$tmp/origin.git"
git_q clone "$tmp/origin.git" "$HOME/.claude"
git_q -C "$HOME/.claude" commit --allow-empty -m init
git_q -C "$HOME/.claude" push origin main
git -C "$HOME/.claude" remote set-url origin git@github.com-0xjgv:0xjgv/.claude.git
git -C "$HOME/.claude" remote set-url --push origin "$tmp/origin.git"
git init -q -b main "$COS_SRC"
branch() {
  git_q -C "$HOME/.claude" switch -c "$1" origin/main
  seq "$2" >"$HOME/.claude/$1.txt"
  git_q -C "$HOME/.claude" add . && git_q -C "$HOME/.claude" commit -m "distill: $1"
  git_q -C "$HOME/.claude" switch main
  printf 'Task t1: "lesson: x"\n' >"$COS_STATE/distill/$1.body.md"
}
entry() { jq -nc --arg r "$1" --arg b "$2" --arg f "${3:-$COS_STATE/distill/$2.body.md}" '{repo:$r,branch:$b,title:("distill: "+$b),body:$f}'; }
cursor="$COS_STATE/distill/last"

# No ledgers: the run is recorded and claude never runs.
out=$("$root/bin/distill")
[[ $out == "distill: no closed tasks since "* ]] || fail "empty week: $out"
[[ -s $cursor && ! -e $tmp/log ]] || fail "empty week moves the cursor without claude"

# One task closed after the cursor.
echo "2026-11-01T00:00:00Z" >"$cursor"
mkdir -p "$COS_STATE/cos-x"
cat >"$COS_STATE/cos-x/events.jsonl" <<'JSONL'
{"at":"2026-11-10T08:00:00Z","kind":"new","task":"a","title":"A"}
{"at":"2026-11-10T09:00:00Z","kind":"set","task":"a","fields":{"state":"done"}}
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
[[ $(cat "$cursor") == 2026-11-01T00:00:00Z && ! -e $tmp/log ]] || fail "dry run moved something"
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

# Five causes: a, b, d small; c over 150 lines; e past the cap of 3; plus a
# branch outside distill-* and a repo outside the two.
branch distill-a 10; branch distill-b 149; branch distill-c 151
branch distill-d 1; branch distill-e 1; branch other 1
git_q -C "$HOME/.claude" branch distill-empty origin/main
mkdir -p "$HOME/.ssh" && echo secret >"$HOME/.ssh/id_rsa"
printf 'x\n' >"$COS_STATE/distill/distill-empty.body.md"
{ entry "$HOME/.claude" distill-a; entry "$HOME/.claude" distill-b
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

# A same-day rerun keeps the open PR of a branch; refusing every branch says so.
echo "2026-11-01T00:00:00Z" >"$cursor"
echo "https://github.com/o/r/pull/7" >"$tmp/open-pr"
entry "$HOME/.claude" distill-a >"$tmp/manifest"
out=$("$root/bin/distill")
[[ $out == "https://github.com/o/r/pull/7" && $(wc -l <"$tmp/gh.log") -eq 3 ]] || fail "rerun reopened: $out"
rm "$tmp/open-pr"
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
