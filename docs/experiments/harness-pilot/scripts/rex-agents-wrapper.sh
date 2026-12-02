#!/bin/sh
# Pilot wrapper, installed as $S/bin/rex-agents: a lead's whole process tree (its tool shells and hooks, which
# reach the real cos through ~/.zshenv's PATH) gets the closed restate port, the scratch state root and no Reason.
S=/private/tmp/claude-503/-Users-juan-Code-cos--worktrees-feat-harness-pick/33c181cb-fc2f-4b65-8a8b-b756766c5d9f/scratchpad/pilot
if [ "${1-}" = launch ]; then
  shift
  exec /Users/juan/.local/bin/rex-agents launch \
    --env COS_RESTATE_INGRESS=http://127.0.0.1:9 --env COS_RESTATE_ADMIN=http://127.0.0.1:9 \
    --env "COS_STATE=$S/state" --env "REASON_NETWORK=$S/no-reason-network" "$@"
fi
exec /Users/juan/.local/bin/rex-agents "$@"
