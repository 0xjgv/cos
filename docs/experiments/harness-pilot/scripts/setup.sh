#!/usr/bin/env bash
# Build the pilot's scratch world: a clone of cos at the task's base with no reachable later commit,
# origin pointed at a path that does not exist, one local branch per leg, a fresh ledger and state root,
# and a `cos` wrapper that pins restate and Reason to dead ends for everything a lead runs.
set -euo pipefail
S=${S:?set S to the scratchpad}
BASE=83aa5efd78a5c072a1c858d43ab1db205c1c8373
clone=$S/cos
[[ ! -e $clone ]] || { echo "exists: $clone" >&2; exit 1; }

git clone --quiet --no-checkout /Users/juan/Code/cos "$clone"
cd "$clone"
git checkout --quiet -B main "$BASE"
# Drop every ref that could reach a later commit: remote-tracking refs, other branches, tags not in the base.
git for-each-ref --format='%(refname)' refs/remotes | while read -r r; do git update-ref -d "$r"; done
git for-each-ref --format='%(refname:short)' refs/heads | { grep -vx main || true; } | while read -r b; do git branch -q -D "$b"; done
git tag --no-merged "$BASE" | while read -r t; do git tag -d "$t" >/dev/null; done
git remote set-url origin "$S/no-such-remote.git"
git reflog expire --expire=now --all
git gc --quiet --prune=now
git branch pilot-a "$BASE"
git branch pilot-b "$BASE"

# Fresh state root and ledger, outside ~/.local/state/cos.
mkdir -p "$S/state" "$S/bin" "$S/harness-pilot"
cp ~/.local/state/cos/machine.json "$S/state/machine.json"

cat >"$S/bin/cos" <<EOF
#!/bin/sh
# Pilot wrapper: every cos a lead or its hooks run talks to a closed port, a scratch state root and no Reason.
export COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9
export COS_STATE=$S/state REASON_NETWORK=$S/no-reason-network
exec /Users/juan/.local/bin/cos "\$@"
EOF
chmod +x "$S/bin/cos"

echo "clone HEAD: $(git rev-parse HEAD)"
echo "refs:"; git for-each-ref --format='  %(refname) %(objectname:short)'
echo "commits reachable from all refs not in base: $(git rev-list --all --not "$BASE" | wc -l | tr -d ' ')"
echo "11023d7 present: $(git cat-file -e 11023d74de6beb7de492ea04ac2da8e8fad25952 2>/dev/null && echo yes || echo no)"
echo "origin: $(git remote get-url origin)"
