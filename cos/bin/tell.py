#!/usr/bin/env python3
"""cos tell "<message>": a lead's message to its parent (a DONE:, FAILED: or QUESTION:), from the lead's shell.

It files "<LEDGER_AS>: <message>" in LEDGER_DIR as an open inbox item to the driver, from the lead and on no task, so it
stays open after the lead's task ends; the same words again find it while it is open. Then it rings the ledger's live chief at the Reason address it has now
(flag.told, as cos flag does), so a chief that restarted under a new address is reached; Reason names the lead as the
sender, so the chief can reply. The item is filed with --ring, so with no live chief reached its ring stays pending,
and cos watchdog --auto rings the chief with it until one is reached.
Exits 0 once the item is written, 1 when the ledger refuses it, 2 with no message or no LEDGER_DIR and LEDGER_AS.

Runs under the system python3 (3.9); stdlib only."""
import hashlib
import json
import os
import sys

import effects
import flag

USAGE = 'usage: cos tell "<message>"'


def main(argv):
    ledger, me = os.environ.get("LEDGER_DIR"), os.environ.get("LEDGER_AS")
    if len(argv) != 1 or not argv[0].strip() or not ledger or not me:
        print(USAGE + ("" if ledger and me else "\n  run it in a lead's shell: it needs LEDGER_DIR and LEDGER_AS"),
              file=sys.stderr)
        return 2
    text = f"{me}: {argv[0].strip()}"
    key = "tell:" + hashlib.sha256(text.encode(errors="surrogateescape")).hexdigest()[:16]
    ok, out, err = effects.run("ledger", "ask", "-", text, "--to", "driver", "--json", "--key", key, "--ring")
    if not ok:
        print(f"cos tell: ledger ask failed: {err.strip()}", file=sys.stderr)
        return 1
    print(flag.told(ledger, json.loads(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
