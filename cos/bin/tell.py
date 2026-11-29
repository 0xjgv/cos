#!/usr/bin/env python3
"""Send a message to a cos lead or its recorded Herdr parent."""

import json
import os
import subprocess
import sys
import uuid

try:
    from . import claim, herdr
    from .identities import conversation
except ImportError:
    import claim
    import herdr
    from identities import conversation

USAGE = "usage: cos tell <lead|--parent> <message>"
ROUTE = ("hc_name", "hc_terminal", "hc_machine", "hc_launch")


def parent_route(conv):
    route = claim.hc_where()
    if not route or herdr.core_id() != route["hc_machine"]:
        raise ValueError("this conversation has no local Herdr route")
    terminal = herdr.rpc("terminal.get", terminal=route["hc_terminal"])
    labels = terminal.get("labels") or {}
    conv = conv or labels.get("cos.conv")
    if (terminal.get("state") != "live" or terminal.get("name") != route["hc_name"]
            or labels.get("cos.launch") != route["hc_launch"] or labels.get("cos.conv") != conv
            or not conversation(conv)):
        raise ValueError("this conversation has no verified Herdr terminal")
    return dict({key: route[key] for key in ROUTE}, conv=conv)


def destination(task, parent):
    fields = task["fields"]
    if parent:
        route = {key: fields.get(f"parent_{key}") for key in ROUTE}
        route["conv"] = fields.get("owner")
    elif fields.get("runner") == "hc":
        route = {"hc_name": task.get("lead") or task["id"], "hc_terminal": fields.get("lead_terminal"),
                 "hc_machine": fields.get("lead_machine"), "hc_launch": fields.get("lead_launch"),
                 "conv": fields.get("lead_conversation")}
    else:
        route = {}
    if not all(route.get(key) for key in ROUTE) or not conversation(route.get("conv")):
        raise ValueError("the recorded conversation has no verified Herdr route")
    return route


def read_task(name):
    got = subprocess.run(["ledger", "show", "--json", "--", name], check=True, capture_output=True,
                         text=True, stdin=subprocess.DEVNULL, timeout=10)
    return json.loads(got.stdout)


def main(args):
    try:
        if len(args) == 2 and args[0] == "--parent-route":
            print(json.dumps(parent_route(args[1])))
            return 0
        if len(args) != 2 or (args[0].startswith("-") and args[0] != "--parent") or not args[1].strip():
            print(USAGE, file=sys.stderr)
            return 2
        parent = args[0] == "--parent"
        task = os.environ.get("LEDGER_AS") if parent else args[0]
        if not task:
            raise ValueError("LEDGER_AS must name the lead that is sending to its parent")
        route = destination(read_task(task), parent)
        reply = herdr.deliver_hc(dict(route, id=uuid.uuid4().hex, packet=args[1]))
    except (herdr.HerdrError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        print(f"cos tell: {exc}", file=sys.stderr)
        return 1
    print(f"{reply['result']}: {reply['why']}", file=sys.stdout if reply["result"] == "delivered" else sys.stderr)
    return 0 if reply["result"] == "delivered" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
