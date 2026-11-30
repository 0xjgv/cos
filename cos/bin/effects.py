"""Subprocess, git, ledger, Herdr, Rex and Reason helpers and the WAKE packet's fallback, shared by
cos/durable and the CLI's scripts; it imports neither."""
import base64
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import herdr
import leadpane
import profiles
import prstate
from claim import state_root
from identities import OWNER, as_conversation, conversation, current_ledger, herdr_route, owner_hash

REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


HUNG_S = minutes("COS_HUNG_MIN", 30)
STALLED_S = minutes("COS_STALLED_MIN", 120)
PANE_READ_S = 10
# machine.exec gives its program 60 seconds by default. Leave time for the result to cross the connection.
REMOTE_RESUME_S = 70


def run(*command, env=None, timeout=None):
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)
    return done.returncode == 0, done.stdout, done.stderr


def request_reviewers(pr, number, who, timeout=None):
    m = re.search(r"github\.com/([^/]+)/([^/]+)/pull/", pr)
    args = [a for r in who for a in ("-f", f"reviewers[]={r}")]
    return bool(m) and run(str(Path(__file__).resolve().parent / "cos-gh"), pr, "api", "-X", "POST",
                           f"repos/{m[1]}/{m[2]}/pulls/{number}/requested_reviewers", *args, timeout=timeout)[0]


def ask(task, text, to, key, env=None, timeout=None):
    """ledger ask with an idempotency key, so a repeated ask reuses its open item; its number, or None."""
    key = re.sub(r"[^A-Za-z0-9._:/@#+=-]", "-", key)[:128]
    ok, out, err = run("ledger", "ask", task, text, "--to", to, "--as", "heartbeat", "--json", "--key", key,
                       env=env, timeout=timeout)
    try:
        item = json.loads(out) if ok else {}
        return int(item.get("n") or item.get("seq"))
    except (ValueError, TypeError, AttributeError):
        print(f"cos: ledger ask {task} --to {to} failed: {err.strip()}", file=sys.stderr)
        return None


def ci_round(m, pr, owner, s):
    """The CI round a wake of s counts: after m, the round its owner last counted, one more when the new head
    shares a named failed check with m's, else 1; m itself at m's head; None for a wake with no ci-failed flag."""
    if "ci-failed" not in s["flags"]:
        return None
    m = m if m and m.get("owner") == owner else None
    if m and m["sha"] == s["sha"]:
        return m
    failed = sorted({c["name"] for c in s["checks"]["failed"]})
    k = m["round"] + 1 if m and (set(m["failed"]) & set(failed)) - {"checks failed"} else 1
    return {"pr": pr, "owner": owner, "sha": s["sha"], "failed": failed, "round": k}


GIT_S = 30


def git(where, *args):
    return run("git", "-C", where, *args, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=GIT_S)


def main_checkout(where):
    ok, out, _ = git(where, "rev-parse", "--path-format=absolute", "--git-common-dir") if where else (False, "", "")
    return str(Path(out.strip()).parent) if ok and out.strip() else None


@contextmanager
def root_lock(root):
    """Holds <root>/.git/cos-root.lock, so two callers changing one root take turns."""
    with open(Path(root) / ".git" / "cos-root.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def refresh_includes(t):
    """Reruns wt-impl for the lead's worktree, which recopies the root's updated include files."""
    f = t.get("fields") or {}
    wt, branch = f.get("worktree") or "", f.get("branch") or ""
    if not (wt and branch and Path(wt).is_dir()):
        return
    root = main_checkout(wt)
    if root is None:
        return
    try:
        with root_lock(root):
            done = subprocess.run(["wt-impl", branch], cwd=root, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=120)
            err = "" if done.returncode == 0 else done.stderr.strip()[-300:] or f"exit {done.returncode}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        err = str(exc)
    if err:
        print(f"cos: {t.get('id')}: wt-impl {branch} failed in {root}: {err}", file=sys.stderr)


def read_json(check, *command, env=None, timeout=None):
    ok, out, _ = run(*command, env=env, timeout=timeout)
    try:
        data = json.loads(out) if ok else None
    except ValueError:
        return None
    return data if data is not None and check(data) else None


def ledgers():
    """(the state root, each ledger directory under it: a named folder holding events.jsonl)."""
    root = state_root()
    dirs = sorted(d for d in Path(root).iterdir() if d.is_dir() and not d.name.startswith(".")) \
        if Path(root).is_dir() else []
    return root, [f"{root}/{d.name}" for d in dirs if (d / "events.jsonl").exists()]


def read_board(env=None):
    return read_json(lambda b: isinstance(b, dict) and isinstance(b.get("tasks"), list),
                     "ledger", "board", "--all", "--json", env=env, timeout=20)


def live_workers(env=None):
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("workers"), list),
                     "rex-agents", "status", "--all", env=env, timeout=10)
    if data is None:
        return None
    return [{"name": str(w.get("name")), "owner": str(w.get("owner")), "session": str(w.get("session") or ""),
             "block": str(w.get("block") or "")} for w in data["workers"] if isinstance(w, dict)]


def pane_records(w, env=None):
    # shortcut: calls rex directly; switch when rex-agents status prints the state.
    if not (w.get("session") and w.get("block")):
        return None
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("records"), list) and all(
                         isinstance(r, dict) and isinstance(r.get("state"), str)
                         and isinstance(r.get("id", ""), str)
                         and prstate.epoch(r.get("updated_at")) is not None for r in d["records"]),
                     "rex", "--autostart=false", "block", "call", "-s", w["session"], "-b", w["block"],
                     "program_status", env=env, timeout=PANE_READ_S)
    return None if data is None else data["records"]


def root(records):
    return next((r for r in records if isinstance(r, dict) and not r.get("id")), {})


def classify(records, now):
    state = root(records).get("state")
    if state == "blocked":
        return "waiting_input"
    if state == "working":
        newest = max(prstate.epoch(r["updated_at"]) for r in records)
        return "hung" if now - newest >= HUNG_S else "working"
    return {"done": "idle", "idle": "idle", "error": "error"}.get(state, "unknown")


def resume_hint(t):
    f = t.get("fields") or {}
    kind, conv = OWNER.fullmatch(f.get("owner") or "").groups()
    resume = f"codex resume {conv}" if kind == "codex" else f"claude --resume {conv}"
    return f"cd {shlex.quote(f['cwd']) if f.get('cwd') else '~'} && {resume}"


def open_rows(board):
    tasks = board["tasks"]
    is_open = lambda t: t.get("state") not in ("done", "dropped")

    def wait_state(t, seen):
        w = (t.get("fields") or {}).get("wait_for") or ""
        if not w:
            return "none"
        if t.get("state") != "blocked" or w in seen:
            return "invalid"
        d = next((x for x in tasks if x.get("id") == w), None)
        if d is None or d.get("state") == "dropped":
            return "invalid"
        if d.get("state") == "done":
            return "ready"
        return "invalid" if wait_state(d, seen + [w]) == "invalid" else "waiting"

    rows = []
    for t in filter(is_open, tasks):
        f = t.get("fields") or {}
        a = f.get("after") or ""
        after = a if any(x.get("id") == a and is_open(x) for x in tasks) else "-"
        rows.append([t, after, f.get("wait_for") or "-", wait_state(t, [t.get("id")])])
    return rows


def lead_panes(t, workers):
    """(the panes named for t's lead, those of them its owner's conversation runs)."""
    h = owner_hash((t.get("fields") or {}).get("owner") or "")
    named = [w for w in workers if w["name"] == (t.get("lead") or t["id"])]
    return named, [w for w in named if h and w["owner"] == h]


def read_herdr_lead(ledger, t, call):
    route = herdr_route(t)
    if not all(route[k] for k in ("hc_machine", "hc_terminal", "hc_launch")):
        return "unknown", None
    try:
        if t["fields"].get("lead_resume"):
            if herdr.core_id(call=call) != route["hc_machine"]:
                return "unknown", None
            staged = leadpane.resumed_terminal(ledger, t, call=call)
            if not staged:
                if not leadpane.resume_expired(t):
                    return "unknown", None
            elif staged["state"] == "live":
                if type(staged.get("pid")) is not int:
                    return "unknown", None
                return "live", dict(staged, routed_address=staged["address"])
        address = herdr.terminal_address(route["hc_machine"], route["hc_terminal"], call=call)
        try:
            row = call("terminal.get", terminal=address, timeout=PANE_READ_S)
        except herdr.HerdrError as exc:
            if exc.kind not in ("not_found", "finished"):
                raise
            row = {}
        if row:
            labels = leadpane.launch_labels(ledger, t, route["hc_launch"])
            if str(row.get("address") or "").rsplit("/", 1)[-1] != route["hc_terminal"] \
                    or row.get("name") != route["hc_name"] or any((row.get("labels") or {}).get(k) != v
                                                                 for k, v in labels.items()):
                return "conflict", None
            if row.get("state") == "live":
                return "live", dict(row, routed_address=address)
            if row.get("state") != "finished":
                return "unknown", None
        prefix, sep, _ = address.rpartition("/")
        try:
            same_name = call("terminal.get", terminal=prefix + sep + route["hc_name"], timeout=PANE_READ_S)
        except herdr.HerdrError as exc:
            if exc.kind not in ("not_found", "finished"):
                raise
        else:
            if same_name.get("state") == "live":
                return "conflict", None
            if same_name.get("state") != "finished":
                return "unknown", None
        return "gone", None
    except (herdr.HerdrError, leadpane.Error, AttributeError, TypeError, LookupError):
        return "unknown", None


def herdr_lead(ledger, t):
    """(state, terminal): verify the stored launch against the runtime, including a reused name."""
    try:
        with herdr.client() as call:
            return read_herdr_lead(ledger, t, call)
    except herdr.HerdrError:
        return "unknown", None


def herdr_activity(row):
    status = row.get("status")
    status = status if isinstance(status, dict) else {}
    state = {"blocked": "waiting_input", "done": "idle"}.get(status.get("state"), status.get("state"))
    return state or "live", status.get("message") or status.get("msg")


def close_herdr(ledger, task):
    with herdr.client() as call:
        if herdr.core_id(call=call) != task["fields"].get("lead_machine"):
            raise leadpane.Error("close this Herdr lead on the machine that hosts it")
        state, row = read_herdr_lead(ledger, task, call)
        if state == "live":
            call("terminal.kill", terminal=row["routed_address"])
            state, _ = read_herdr_lead(ledger, task, call)
    if state != "gone":
        raise leadpane.Error(f"Herdr terminal for {task['id']} is {state}. Its worktree stays")


def resume_lead(ledger, t, text, timeout=None):
    """Refreshes the lead's include files, then reopens its conversation beside its parent as the task's owner."""
    if (t.get("fields") or {}).get("runner") == "hc":
        try:
            fields = t["fields"]
            if herdr.core_id() != fields.get("lead_machine"):
                return False
            if not fields.get("lead_resume") and herdr_lead(ledger, t)[0] != "gone":
                return False
            refresh_includes(t)
            return bool(leadpane.resume_hc(ledger, t, text))
        except (herdr.HerdrError, leadpane.Error, profiles.Error, OSError, subprocess.SubprocessError) as exc:
            print(f"cos: {t['id']}: Herdr resume failed: {exc}", file=sys.stderr)
            return False
    refresh_includes(t)
    owner, beside = t["fields"]["owner"], t["fields"].get("parent_pane")
    resume = ["rex-agents", "resume", "--name", t.get("lead") or t["id"], "--task", text]
    try:
        return leadpane.run(ledger, resume, lambda argv: run(*argv, env=as_conversation(owner), timeout=timeout)[0],
                            owner, beside=beside)
    except (leadpane.Error, OSError) as exc:
        print(f"cos: {t['id']}: no pane to resume it beside: {exc}", file=sys.stderr)
        return False


def matching_assignment(task, request):
    if not isinstance(task, dict) or task.get("state") not in ("active", "review", "blocked", "todo") \
            or (task.get("fields") or {}).get("runner") != "hc":
        return False
    route = herdr_route(task)
    return all(route[key] == request[key] for key in ("conv", *herdr.HC_LOCATION))


def resume_herdr_assignment(request):
    """Reopen an exact, gone lead on this core using its local worktree and saved conversation."""
    try:
        if request["hc_machine"] != herdr.core_id():
            return "failed", "the WAKE belongs to another Herdr core", "identity"
        assignments = []
        for ledger in ledgers()[1]:
            board = read_board(dict(os.environ, LEDGER_DIR=ledger))
            if board is None:
                return "unknown", "a ledger could not be read for Herdr recovery", None
            assignments.extend((ledger, t["id"]) for t in board["tasks"] if matching_assignment(t, request))
        if not assignments:
            return "failed", "no open Herdr lead matches the departed terminal", "not_found"
        if len(assignments) != 1:
            return "unknown", "more than one lead matches the departed Herdr terminal", None
        ledger, task_id = assignments[0]
        with leadpane.lock(ledger, wait=8):
            task = json.loads(leadpane.ledger_call(ledger, "show", "--json", task_id))
            if not matching_assignment(task, request):
                return "failed", "the lead's recorded Herdr launch changed before recovery", "identity"
            if not task["fields"].get("lead_resume"):
                with herdr.client() as call:
                    state, _ = read_herdr_lead(ledger, task, call)
                    if state == "unknown":
                        return "unknown", "the departed Herdr lead could not be verified", None
                    if state != "gone":
                        return "failed", f"the recorded Herdr lead is {state}", "identity"
                    terminals = call("terminal.list", labels={"cos.conv": request["conv"]}).get("terminals")
                    if not isinstance(terminals, list) or any(not isinstance(row, dict)
                                                               or row.get("state") not in ("live", "finished")
                                                               for row in terminals):
                        return "unknown", "Herdr could not establish whether the conversation is active", None
                    if any(row.get("state") == "live" for row in terminals):
                        return "failed", "the conversation already has a live Herdr terminal", "identity"
            packet = herdr.CONTROL.sub(lambda m: repr(m[0])[1:-1], request["packet"])
            recovered = leadpane.resume_hc(ledger, task, packet, locked=True)
        return "resumed", f"reopened {request['hc_name']} at {recovered['hc_terminal']}", None
    except (leadpane.MissingConversation, leadpane.ResumeEnded, profiles.Error) as exc:
        return "failed", str(exc), None
    except (herdr.HerdrError, leadpane.Error, LookupError, ValueError, OSError, subprocess.SubprocessError) as exc:
        return "unknown", f"Herdr recovery did not confirm launch: {exc}", None


def resume_herdr_wake(request):
    key = request.get("id") if isinstance(request, dict) else None
    if not isinstance(key, str) or not key or request.get("resume") is not True \
            or not herdr.valid_hc_location(request) or not conversation(request.get("conv")) \
            or not isinstance(request.get("packet"), str) or not request["packet"].startswith("WAKE "):
        return {"id": key, "result": "failed", "why": "invalid Herdr recovery request"}
    return herdr.once(request, resume_herdr_assignment, operation="resume")


def deliver_herdr_wake(request):
    reply = herdr.deliver_hc(request)
    if request.get("resume") is not True or reply["result"] != "failed" \
            or reply.get("kind") not in ("not_found", "finished"):
        return reply
    try:
        with herdr.client() as call:
            target = herdr.terminal_address(request["hc_machine"], request["hc_terminal"], call=call)
            if "/" in target:
                payload = base64.b64encode(json.dumps(request).encode()).decode("ascii")
                out = call("machine.exec", on=target.split("/")[0], argv=["cos", "herdr-resume-wake"],
                           input=payload, timeout=REMOTE_RESUME_S)
        if "/" not in target:
            return resume_herdr_wake(request)
        if out.get("code") != 0 or out.get("timed_out") is not False or out.get("truncated") is not False:
            raise ValueError("the remote cos recovery command did not finish successfully")
        recovered = json.loads(base64.b64decode(out["stdout"], validate=True))
        if not isinstance(recovered, dict) or recovered.get("id") != request["id"] \
                or recovered.get("result") not in ("resumed", "failed", "unknown") \
                or not isinstance(recovered.get("why"), str):
            raise ValueError("the remote cos recovery command did not return a matching reply")
        return recovered
    except (herdr.HerdrError, LookupError, TypeError, ValueError) as exc:
        return dict(reply, result="unknown", why=f"Herdr recovery is unconfirmed: {exc}", kind="unavailable")


READ_FAILED = object()


def as_reason(conv):
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    return as_conversation(conv, env)


def conversation_address(conv, timeout=60):
    who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                    REASON, "who", "--json", env=as_reason(conv), timeout=timeout)
    if who is None:
        return READ_FAILED
    live = [x for x in who["sessions"] if x.get("is_me") and x.get("status") != "offline"]
    return max(reversed(live), key=lambda s: s.get("since") or 0).get("address") if live else None


def packet(s, ci=None):
    k = ci["round"] if ci else 0
    try:
        return prstate.packet(s, k)
    except Exception:
        return (f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}\n"
                + (prstate.round_line(k) + "\n" if k >= 2 else "")
                + 'do: run cos pr "$LEDGER_AS" and fix what it shows; push once, then end your turn.')


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["resume-herdr-wake"]:
            # A remote core's launching shell may have carried a different agent's ledger context.
            os.environ.pop("LEDGER_DIR", None)
            try:
                request = json.load(sys.stdin)
            except ValueError:
                request = None
            print(json.dumps(resume_herdr_wake(request)))
            sys.exit(0)
        ledger = current_ledger()
        if not ledger:
            raise leadpane.Error("cannot locate the ledger")
        if sys.argv[1] == "with-close-lock":
            with leadpane.lock(ledger):
                env = dict(os.environ, COS_HC_CLOSE_LOCK_PID=str(os.getpid()))
                sys.exit(subprocess.call([str(Path(__file__).with_name("cos-close")), *sys.argv[2:]], env=env))
        if sys.argv[1] == "close-herdr":
            close_herdr(ledger, json.load(sys.stdin))
        else:
            sys.exit(2)
    except (herdr.HerdrError, leadpane.Error, OSError) as exc:
        print(f"cos-close: {exc}", file=sys.stderr)
        sys.exit(1)
