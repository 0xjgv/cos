#!/usr/bin/env bash
# Save each pilot Rex session's screen, then kill the session: the leads' playground (cos start made it) and the
# sessions leg B opened for its own test runs. rex-agents cleanup refused (no native driver identity: the pilot
# launched as a human shell, owner "-").
. "$(dirname "$0")/env.sh"
out=$OUT/launch/rex-sessions-at-stop
mkdir -p "$out"
rex ls 2>&1 >"$out/rex-ls-before.txt"
for s in cos-harness-pilot-leads pilot-b-test-final pilot-b-chief-base pilot-b-test-retry pilot-b-chief-short pilot-b-chief-capture; do
  rex capture -s "$s" --trim >"$out/$s.txt" 2>&1
  rex kill "$s" >>"$out/kill.log" 2>&1
  echo "$s kill exit=$?" >>"$out/kill.log"
done
rex ls 2>&1 | grep -i pilot >"$out/rex-ls-after-pilot.txt"
cat "$out/kill.log"; echo "left:"; cat "$out/rex-ls-after-pilot.txt"
