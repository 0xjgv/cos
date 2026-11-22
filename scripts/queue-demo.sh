#!/usr/bin/env bash
# queue-demo.sh — a throwaway state root with one queue item of each kind, to try cos queue,
# cos decide and cos queue --serve from this checkout without touching ~/.local/state/cos.
#
#   eval "$(scripts/queue-demo.sh)"     # prints what to run on stderr
#
# It writes a temp dir with: cos and ledger shims running this checkout (python3.13), stubs for
# rex, rex-agents and reason-network (sends and resumes are logged to $COS_DEMO/sent and
# $COS_DEMO/resumed; nothing leaves the machine), and ledger cos-demo: a lead waiting on a prompt
# (p), an ask for the human, a heartbeat alert, a ready PR whose lead is live (r), a ready PR whose
# lead is gone (g) and a stalled PR (s). The PRs are fixtures in pr-state.json; no gh call is made.
set -euo pipefail
src=$(cd "$(dirname "$0")/.." && pwd)
demo=$(mktemp -d "${TMPDIR:-/tmp}/cos-queue-demo.XXXXXX")
mkdir -p "$demo/bin"
py=$(command -v python3.13)
cat >"$demo/bin/cos" <<SH
#!/bin/sh
exec $py -c "import sys; sys.path.insert(0, '$src'); from cos.cli import main; sys.exit(main())" "\$@"
SH
cat >"$demo/bin/ledger" <<SH
#!/bin/sh
exec $py -c "import sys; sys.path.insert(0, '$src'); from cos.ledger.cli import main; sys.exit(main())" "\$@"
SH
cat >"$demo/bin/rex-agents" <<SH
#!/bin/sh
case \$1 in status) cat $demo/workers.json ;; resume) echo "\$3: \$5" >>$demo/resumed ;; esac
SH
cat >"$demo/bin/rex" <<SH
#!/bin/sh
[ -e $demo/\$7.status ] && exec cat $demo/\$7.status; exit 1
SH
cat >"$demo/bin/reason-network" <<SH
#!/bin/sh
case \$1 in
  who) f=$demo/who-\$CLAUDE_CODE_SESSION_ID; [ -e "\$f" ] && cat "\$f" || echo '{"person":"demo","sessions":[]}' ;;
  send) shift; echo "\$*" >>$demo/sent ;;
esac
SH
chmod +x "$demo/bin/"*

DEMO=$demo python3 - <<'PY'
import hashlib, json, os, time
from datetime import datetime, timezone
from pathlib import Path

d = Path(os.environ["DEMO"])
iso = lambda ago: datetime.fromtimestamp(time.time() - ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
me = "claude-code:demo"
h = hashlib.sha256(me.encode()).hexdigest()[:16]
(d / "workers.json").write_text(json.dumps({"workers": [
    {"name": n, "owner": h, "session": "demo-session", "block": f"b-{n}"} for n in ("p", "r", "s")]}))
(d / "b-p.status").write_text(json.dumps({"records": [
    {"state": "blocked", "msg": "Allow Bash: rm -rf build/?", "updated_at": iso(900)}]}))
for n in ("r", "s"):
    (d / f"b-{n}.status").write_text(json.dumps({"records": [{"state": "working", "updated_at": iso(30)}]}))
workers = d / "xdg/rex-agents/workers" / h
workers.mkdir(parents=True)
(workers / "r.json").write_text(json.dumps({"kind": "claude", "id": "conv-r"}))
(d / "who-conv-r").write_text(json.dumps({"person": "demo", "sessions": [
    {"is_me": True, "status": "online", "address": "demo/r@here", "since": 1}]}))

ledger = d / "state/cos-demo"
ledger.mkdir(parents=True)
events = []
ev = lambda kind, at, actor="driver", **f: events.append(
    {"seq": len(events) + 1, "v": 3, "at": iso(at), "actor": actor, "kind": kind, **f})
titles = {"p": "Rename the build dir", "r": "Add retry to uploads", "g": "Fix login redirect",
          "s": "Bump the parser", "q": "Cache the board"}
for task, n in (("p", 0), ("q", 0), ("r", 1), ("g", 2), ("s", 3)):
    ev("new", 20000, task=task, title=titles[task], lead=task)
    ev("set", 20000, task=task, fields=dict({"state": "active", "owner": me},
                                           **({"pr": f"https://github.com/demo/app/pull/{n}"} if n else {})))
ev("ask", 5400, task="r", to="human", text="Use exponential backoff or a fixed 2s retry?", options=[])
ev("ask", 4000, actor="heartbeat", task=None, to="driver", options=[], key="alert:waiting:q#1",
   text="waiting:q: its pane waits on a prompt: tell the human, do not answer it; cos board shows the prompt")
(ledger / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))

def pr(n, ready, updated, committed):
    url = f"https://github.com/demo/app/pull/{n}"
    return {"state": "OPEN", "number": n, "title": titles["rgs"[n - 1]], "url": url, "task_url": url,
            "sha": f"{n}" * 40, "review": "APPROVED" if ready else "REVIEW_REQUIRED", "ready": ready, "flags": [],
            "checks": {"rollup": "SUCCESS", "pass": 3, "failed": [], "pending": []},
            "updated_at": iso(updated), "committed_at": iso(committed), "cycle": "demo"}
prs = {"r": pr(1, True, 3000, 7200), "g": pr(2, True, 3000, 9000), "s": pr(3, False, 4 * 3600, 4 * 3600)}
(ledger / "pr-state.json").write_text(json.dumps({"schema": 1, "cycle": "demo", "checked_at": iso(60), "prs": prs}))
# The heartbeat's cos evidence verdicts: a ready PR is listed once its evidence passed at the head.
(ledger / "heartbeat-sent.json").write_text(json.dumps({f"{s['url']}:evidence": json.dumps(
    {"pr": s["url"], "key": "demo", "sha": s["sha"], "ok": True, "lines": []}) for s in (prs["r"], prs["g"])}))
PY

cat >&2 <<EOF
Demo state root: $demo/state (ledger cos-demo). In this shell, try:
  cos queue
  cos decide cos-demo:ready:r reject --reason "split the retry change from the refactor"; cat \$COS_DEMO/sent
  cos decide cos-demo:ready:g reject --reason "wrong base branch"; cat \$COS_DEMO/resumed
  cos decide cos-demo:ask:#11 approve --reason "exponential"
  cos decide cos-demo:prompt:p note --reason "approve rm in build/ by default"
  cos queue --serve            # open the URL it prints
  ledger show r                # LEDGER_DIR=\$COS_STATE/cos-demo: the decision events
cos decide refuses inside an agent (LEDGER_AS, COS_CHIEF_TOKEN, CLAUDECODE or CODEX_THREAD_ID set):
run it from your own terminal, or to try that refusal, from an agent's shell as is.
Remove it with: rm -rf $demo
EOF
printf 'export COS_DEMO=%q COS_STATE=%q XDG_STATE_HOME=%q REASON_NETWORK=%q LEDGER_DIR=%q PATH=%q\n' \
  "$demo" "$demo/state" "$demo/xdg" "$demo/bin/reason-network" "$demo/state/cos-demo" "$demo/bin:$PATH"
