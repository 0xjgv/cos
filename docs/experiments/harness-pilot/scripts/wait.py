#!/usr/bin/env python3
"""Wait without model turns: every 60 s read each pending leg's task in the scratch ledger and exit when one says
DONE:/FAILED:, opens an ask, or MAX_MIN passes. Usage: wait.py <state-file> pilot-a [pilot-b] (env from env.sh)."""
import json
import subprocess
import sys
import time

MAX_MIN = 120
state_file, legs = sys.argv[1], sys.argv[2:]
start = time.time()
while True:
    events = []
    for leg in legs:
        out = subprocess.run(["ledger", "show", "--json", leg], capture_output=True, text=True)
        try:
            task = json.loads(out.stdout)
        except ValueError:
            events.append(f"{leg}: ledger show failed: {out.stderr.strip()[:200]}")
            continue
        for h in task.get("history", []):
            text = str(h.get("text") or "")
            if h.get("kind") == "say" and text.startswith(("DONE:", "FAILED:")):
                events.append(f"{leg}: {h.get('at')} {text[:300]}")
            elif h.get("kind") == "ask":
                events.append(f"{leg}: ASK {h.get('at')} {text[:300]}")
    with open(state_file, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} poll {legs} events={len(events)}\n")
    if events:
        print("\n".join(events))
        sys.exit(0)
    if time.time() - start > MAX_MIN * 60:
        print(f"timeout after {MAX_MIN} min: {legs}")
        sys.exit(3)
    time.sleep(60)
