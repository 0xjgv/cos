# Row 4, WAKE handling: a WAKE reaches a lead as Reason mail (deliver.py act: `reason-network send <address>`), so a
# harness needs Reason to hand mail to a live session, busy or idle. Read-only: the Reason hooks each harness's user
# config runs, the doorbell's chief-only inputs, and the deliver and doorbell tests (stubs only).
here=$(cd "$(dirname "$0")" && pwd -P)
repo=$(cd "$here/../../../.." && pwd -P)
cd "$repo" || exit 1
export LEDGER_AS=leaked-ledger-as LEDGER_DIR=/nonexistent/leaked-ledger-dir COS_ROLE=leaked-cos-role BUMP=leaked-bump
export COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9
export REASON_NETWORK=/nonexistent/leaked-reason-network
printf '===== deliver.py: a live session gets the packet by reason-network send; a gone one resumes\n'
grep -n 'effects.REASON, "send", address\|no resume here for a\|def act' cos/bin/deliver.py
printf '\n===== Reason hooks in each harness user config (event and command only)\n'
python3 - <<'PY'
import json, os, re
home = os.path.expanduser("~")
def show(label, events):
    for e, cmd in events:
        if "reason-network" in cmd:
            print(f"{label}: {e}: {cmd[:90]}")
c = json.load(open(f"{home}/.claude/settings.json")).get("hooks", {})
show("claude-code ~/.claude/settings.json", [(e, h.get("command", "")) for e, gs in c.items() for g in gs for h in g.get("hooks", [])])
print("claude-code: mail arrives over the reason-network MCP server (claude mcp list in reason-mcp.txt), no hook named")
x = json.load(open(f"{home}/.codex/hooks.json")).get("hooks", {})
show("codex ~/.codex/hooks.json", [(e, h.get("command", "")) for e, gs in x.items() for g in gs for h in g.get("hooks", [g])])
a = json.load(open(f"{home}/.gemini/config/hooks.json"))
show("agy ~/.gemini/config/hooks.json", [(e, h.get("command", "")) for grp, ev in a.items() if isinstance(ev, dict)
                                          for e, gs in ev.items() if isinstance(gs, list) for g in gs for h in g.get("hooks", [g])])
PY
printf '\n===== agy-print.txt: PreInvocation fires per model call in a turn, and Reason injected text after the tool call\n'
grep -o '"hookEventName":"PreInvocation","initialNumSteps":[0-9]*,"invocationNum":[0-9]*' docs/experiments/harness-conformance/agy-print.txt
printf '\n===== doorbell.py: chief-only inputs (chief.json, the agy pid as parent)\n'
grep -n 'chief.json\|def alive\|getppid\|def conversation' cos/bin/doorbell.py
grep -n 'def doorbell\|doorbell(' cos/chief.py
printf '\n===== tests: doorbell and deliver (stubs)\n'
python3.13 -m unittest tests.test_doorbell tests.test_deliver 2>&1 | tail -n 4
printf '[exit %s]\n' "${PIPESTATUS[0]}"
