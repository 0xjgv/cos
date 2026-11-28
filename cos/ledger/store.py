import json
import os
import time
from pathlib import Path


class Corrupt(Exception):
    pass


class Store:
    """A ledger's events.jsonl. Only the Ledger object writes it, one exclusive call at a time, so it takes no lock."""

    def __init__(self, root):
        self.root = Path(root)
        self.log = self.root / "events.jsonl"
        self.staged = []

    def read(self):
        if not self.log.exists():
            return [], 0
        lines = self.log.read_bytes().split(b"\n")
        tail = lines.pop()
        events = []
        for n, line in enumerate(lines, 1):
            try:
                event = json.loads(line)
            except ValueError:
                raise Corrupt(f"malformed line {n}") from None
            if event.get("seq") != len(events) + 1:
                raise Corrupt(f"sequence gap at line {n}")
            if event.get("v") != 3:
                raise Corrupt(f"line {n} (seq {event['seq']}) is not a v3 event")
            events.append(event)
        return events, len(tail)

    def stage(self, events, torn, event):
        """The event numbered after events, held in staged until commit writes it."""
        if torn:
            event = dict(event, repaired_torn_bytes=torn)
        event = {"seq": len(events) + 1, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
        self.staged.append(event)
        return event

    def commit(self, staged):
        """Write the staged events the log does not hold yet, after cutting a torn tail, and return the log as it
        stands then. A replay of a commit that already landed writes nothing."""
        self.root.mkdir(parents=True, exist_ok=True)
        events, torn = self.read()
        if torn:
            with open(self.log, "r+b") as fh:
                fh.truncate(self.log.stat().st_size - torn)
                os.fsync(fh.fileno())
        todo = [e for e in staged if e["seq"] > len(events)]
        if todo and todo[0]["seq"] != len(events) + 1:
            raise Corrupt(f"sequence gap: the log ends at seq {len(events)}, the next event is seq {todo[0]['seq']}")
        if todo:
            with open(self.log, "ab") as fh:
                fh.write(b"".join(json.dumps(e, sort_keys=True).encode() + b"\n" for e in todo))
                fh.flush()
                os.fsync(fh.fileno())
        return events + todo
