#!/usr/bin/env bash
# One amended brief per leg, byte-identical, outside the report tree so a lead cannot browse the pilot's files.
set -euo pipefail
. "$(dirname "$0")/env.sh"
src=/Users/juan/.local/state/cos/cos-cos/briefs/cos-test-orphans.md
for leg in pilot-a pilot-b; do
  mkdir -p "$S/briefs/$leg"
  {
    cat "$src"
    printf '\n%s\n' 'Pilot run: no push, no PR, no `cos check`, no Reason messages of any kind (no send_message, no notify, no ask_user). Stop at a local commit plus `.cos/evidence.json` with `"pr": ""`, then record `DONE:` with `ledger say` only and end your turn.'
  } >"$S/briefs/$leg/cos-test-orphans.md"
done
shasum -a 256 "$S"/briefs/*/cos-test-orphans.md
