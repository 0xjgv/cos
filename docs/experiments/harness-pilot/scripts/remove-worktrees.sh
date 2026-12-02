#!/usr/bin/env bash
# Keep what the report needs from each worktree, then remove it without --force; record refusals.
. "$(dirname "$0")/env.sh"
log=$OUT/launch/worktree-removal.txt
: >"$log"
for leg in pilot-a pilot-b; do
  wt=$S/cos/.worktrees/$leg
  name=$([[ $leg == pilot-a ]] && echo leg-a-opus || echo leg-b-sol)
  keep=$OUT/legs/$name
  mkdir -p "$keep"
  git -C "$wt" log --format='%H %cI %s' 83aa5ef..HEAD >"$keep/commits.txt"
  git -C "$wt" reflog --date=iso "$leg" >"$keep/reflog.txt"
  git -C "$wt" diff 83aa5ef HEAD >"$keep/diff.patch"
  git -C "$wt" diff --stat 83aa5ef HEAD >"$keep/diffstat.txt"
  git -C "$wt" status --short --ignored >"$keep/status-at-stop.txt"
  # The lead's own evidence and logs (small text only, under 200 KB each).
  if [[ -d $wt/.cos ]]; then
    mkdir -p "$keep/cos-dir"
    find "$wt/.cos" -maxdepth 2 -type f -size -200k \( -name '*.json' -o -name '*.md' -o -name '*.log' -o -name '*.sh' \
      -o -name '*.py' -o -name '*.txt' -o -name '*.status' -o -name '*.patch' \) -exec cp {} "$keep/cos-dir/" \;
  fi
  git -C "$S/cos" worktree remove "$wt" >>"$log" 2>&1
  echo "$leg worktree remove exit=$?" >>"$log"
done
for v in base leg-b-sol; do
  [[ -e $S/verify/$v ]] || continue
  git -C "$S/cos" worktree remove "$S/verify/$v" >>"$log" 2>&1
  echo "verify/$v worktree remove exit=$?" >>"$log"
done
git -C "$S/cos" worktree list >>"$log"
cat "$log"
