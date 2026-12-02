#!/usr/bin/env python3
"""Print every descendant of the given root pids (pid ppid pgid command), from one ps snapshot."""
import subprocess
import sys

rows = {}
for line in subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,command="], capture_output=True, text=True).stdout.splitlines():
    parts = line.split(None, 3)
    if len(parts) == 4:
        rows[int(parts[0])] = (int(parts[1]), int(parts[2]), parts[3])
kids = {}
for pid, (ppid, _, _) in rows.items():
    kids.setdefault(ppid, []).append(pid)
todo = [int(p) for p in sys.argv[1:]]
seen = set()
while todo:
    p = todo.pop()
    if p in seen or p not in rows:
        continue
    seen.add(p)
    todo += kids.get(p, [])
for p in sorted(seen):
    ppid, pgid, cmd = rows[p]
    print(p, ppid, pgid, cmd[:160])
