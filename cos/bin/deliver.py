"""`cos teammate host`'s one action, deliver: a packet for a session on this machine, which the orchestrator sends
to this machine's cos-actions Reason session.

Request: {"id": <str>, "conv": "claude-code:<id>" or "codex:<id>", "pane": <the session's Rex block id, or null>,
          "cwd": <the session's directory>, "packet": <text>, "resume": <bool>, "reply": <a Restate awakeable id>,
          "fyi": <an ended PR's change_key, on its end notice only>}
Reply:   {"id": <the request's id>, "result": "delivered" | "resumed" | "failed" | "unknown" | "busy",
         "why": <text>}, the value the awakeable is resolved with through the orchestrator's ingress
         (COS_RESTATE_INGRESS)

Where the session is, read here: Reason resolves a conversation's address only on the session's own machine.

| Rex: the pane                       | Reason: the conversation | where     | deliver                       |
| runs a program other than a shell   | any                      | live      | send the packet to it         |
| none, not in Rex, or a bare shell   | no live session          | gone      | resume it with the packet     |
| none, not in Rex, or a bare shell   | a live session           | elsewhere | failed                        |
| cannot be read                      | cannot be read           | unknown   | unknown                       |

A live session that leads an open task on the PR fyi names (as a close request finds it) is sent the packet with
`reason-network send --fyi`, which starts no turn; any other, or one whose task's ledger cannot be read within
FYI_S of the request, a plain send.
A gone session not resumed replies with "gone": true too. A live pane with no Reason session (its reason-network MCP
disconnected) fails, its packet put as a ledger item to the lead of the open task it leads and the human popped up
once a week per conversation to reconnect it.

Close request: {"id", "conv", "close": <the ended PR's change_key>, "notice": "delivered" | "gone" | "missed",
"pane", "end": <when the session was told>, "reply"}, the same reply. The open lead task (active, review or
blocked) whose pr is that PR and whose lead is conv goes through `cos close`: delivered when it closed or no such
task is here, failed when `cos close` refused, or did not run because the lead missed its end notice (notice not
delivered, or gone then but live in Rex or Reason now) or a rex-agents worker cos close would stop is not verified
as conv on this task; each puts one item to the task's driver naming why, and a close that ran one on no task
naming the lead, the PR and cos close's line (`closed <task>: ...`; none when cos close found the task already
ended), with no ring (unknown when that item cannot be written, so the
orchestrator tries again, for that item only). A delivered or failed result is kept for a week by PR, conversation
and end, and a later request for the same end gets it again without acting.
A close_idle request, the same with "close_idle" in place of "close", which the orchestrator sends until its bound,
an ack delay after end, runs `cos close` only on a lead told gone and still gone, or whose one rex-agents worker
pane, as `cos board` reads it, is idle, waiting on a prompt or in error: any other pane (working, hung, a state
cos board does not know, one Rex cannot read), a lead in no worker pane or more than one, a pane the request names
that is not its worker's, or a read that fails (rex-agents status, or Rex and Reason for a gone lead) is busy, which
closes nothing, files no item and is not kept for its end. Only a close_idle request is answered busy.

Either read failing gives unknown. A gone session resumes only when the request says resume: a lead whose
rex-agents record its ledger task names with `rex-agents resume` as the task's owner, placed by leadpane, its husk
pane (a bare shell still labelled with its worker, as Rex restores it after a reboot) closed first, unless the
task's PR is merged or closed (failed) or cannot be read (unknown), or its worker's pane runs again (unknown);
a session with no rex-agents record with `claude --resume` in a new tab of the Rex session cos-sessions.

Only the person machine.json names as orchestrator is served. A repeated id acts once: its reply is kept for a
week in <state root>/deliveries.json and sent again to the repeat's awakeable, and an id whose first attempt was
cut short replies unknown.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import actions
import effects
import identities
import ingress
import leadpane
import machine
from claim import end_mark, state_root
from keys import change_key, is_pr

SESSION = "cos-actions"
SESSIONS = "cos-sessions"
KEEP_S = 7 * 86400


def parse(r):
    """r when it is a deliver or close request, else a ValueError naming what is wrong."""
    pane = r.get("pane")
    conv = ("conv", identities.conversation(r.get("conv")), "claude-code:<id> or codex:<id>")
    reply = ("reply", isinstance(r.get("reply"), str) and r["reply"], "an awakeable id")
    kind = next((k for k in ("close", "close_idle") if k in r), None)
    if kind:
        checks = (conv, (kind, is_pr(r[kind]) and change_key(r[kind]) == r[kind], "a PR URL"), reply)
    else:
        checks = (conv,
                  ("pane", pane is None or isinstance(pane, str) and pane.startswith("block:"),
                   "a Rex block id or null"),
                  ("cwd", isinstance(r.get("cwd"), str) and os.path.isabs(r["cwd"]), "an absolute path"),
                  ("packet", isinstance(r.get("packet"), str) and r["packet"].strip(), "text"),
                  ("resume", isinstance(r.get("resume"), bool), "true or false"), reply)
    for key, ok, want in checks:
        if not ok:
            raise ValueError(f"{key} must be {want}")
    return r


def pane_runs(pane):
    """Whether Rex runs a program other than a bare shell in pane: False for no pane, one Rex does not have, or a
    shell with no agent status records; None when Rex cannot be read."""
    if not pane:
        return False
    # `rex block call` finds a block only in the session it is scoped to; `session inspect` finds it anywhere.
    try:
        found = leadpane.view(pane)
        if found is None:
            return False
        return leadpane.runs(found["session_id"], pane) if isinstance(found.get("session_id"), str) else None
    except leadpane.Error:
        return None


# rex-agents resume's bound: deliveries run one at a time, so a hung resume must not stall the next.
RESUME_S = 120
# The Owner waits ingress.deliver_s() (90 s) for a reply, and the send may take its 60 s: an end notice's lead lookup
# ends FYI_S after act starts, and the notice goes as a plain send when it has not found the lead by then.
FYI_S = 20


def where(conv, pane):
    """(live | gone | elsewhere | unknown, the session's Reason address or None), by the table above."""
    runs = pane_runs(pane)
    address = None if runs is None else effects.conversation_address(conv)
    if runs is None or address is effects.READ_FAILED:
        return "unknown", None
    # No pane known (an entry written before panes were recorded): Reason's live session is the only evidence, so
    # it is live; with a pane known, a live Reason session whose pane does not run is another process's.
    return ("live" if runs or (address and not pane) else "elsewhere" if address else "gone"), address


def has_record(native):
    """Whether a rex-agents worker record holds the conversation native."""
    workers = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "rex-agents" / "workers"
    for record in workers.glob("*/*.json"):
        try:
            if json.loads(record.read_text()).get("id") == native:
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def lead_of(conv):
    """(ledger, task) of the task conv leads, an open one first: by its lead_conversation, else, for a task that
    records none, by its rex-agents record; None when no task's does; effects.READ_FAILED when a ledger's board
    cannot be read."""
    found, unread = [], False
    for ledger in effects.ledgers()[1]:
        board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        if board is None:
            unread = True
            continue
        for t in board["tasks"]:
            f = t.get("fields") or {}
            if conv == (f.get("lead_conversation")
                        or identities.worker_conversation(f.get("owner") or "", t.get("lead") or t.get("id") or "")):
                found.append((ledger, t))
    found.sort(key=lambda lt: lt[1].get("state") in ("done", "dropped"))
    if found and found[0][1].get("state") not in ("done", "dropped"):
        return found[0]
    return effects.READ_FAILED if unread else (found[0] if found else None)


def lead_task(url, conv, until=None):
    """(ledger, task) of the open task whose pr is url and whose lead is conv, else of such a task that reads done or
    dropped; None when no task's is; effects.READ_FAILED when none is open and a ledger's board cannot be read. With
    until, a time.monotonic() deadline, a board not read by then counts as one that cannot be read."""
    unread, ended = False, None
    for ledger in effects.ledgers()[1]:
        left = effects.BOARD_S if until is None else min(effects.BOARD_S, until - time.monotonic())
        board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger), left) if left > 0 else None
        if board is None:
            unread = True
            continue
        for t in board["tasks"]:
            fields = t.get("fields") or {}
            if t.get("state") == "todo" or change_key(fields.get("pr")) != url \
                    or conv not in (fields.get("lead_conversation"), identities.task_worker(ledger, t)[0]):
                continue
            if t["state"] not in ("done", "dropped"):
                return ledger, t
            ended = ended or (ledger, t)
    return effects.READ_FAILED if unread else ended


CLOSE = Path(__file__).resolve().parent / "cos-close"


# A close result kept before its item to the driver is written: a retry writes only the item.
UNFILED = {"refused": "failed", "closed": "delivered"}


def close(r):
    """(result, why) of closing the task conv leads on the ended PR url, as a chief's cos close would. Not when the
    lead missed its end notice, nor when a rex-agents worker cos close would stop by name is not verified as conv on
    this task: those, like a refusal, go to the task's driver, one item per task and end. A close that ran tells the
    driver too, in one item on no task, so it outlives the task. A result already given for this end is given again;
    a result whose item could not be written retries only the item. A close_idle request closes a lead only once its
    pane reads that its turn is over, else it is busy."""
    idle = "close" not in r
    url, conv, end = r["close_idle" if idle else "close"], r["conv"], r.get("end") or r["id"]
    key = f"close {url} {conv} {end}"
    prior = (replies().get(key) or {}).get("reply") or {}
    if prior.get("result") in ("delivered", "failed"):
        return prior["result"], prior["why"]
    result, why, item = (UNFILED[prior["result"]], prior["why"], prior["item"]) if prior.get("result") in UNFILED \
        else closing(url, conv, r.get("notice"), r.get("pane"), idle)
    if item:
        unfiled = "closed" if result == "delivered" else "refused"
        keep(replies(), key, {"result": unfiled, "why": why, "item": item}, time.time())
        ledger, task, text, on = item
        env = dict({k: v for k, v in os.environ.items() if k != "LEDGER_AS"}, LEDGER_DIR=ledger)
        if not effects.ask(on, text, "driver", f"auto-close:{task}:{end}", env=env, timeout=20):
            return "unknown", f"{why}; the ledger item to its driver failed too"
    if result in ("delivered", "failed"):
        keep(replies(), key, {"result": result, "why": why}, time.time())
    return result, why


def closing(url, conv, notice, pane, idle):
    """(result, why, item): item is [ledger, task, text, the task to ask on ("-" for an ended one)] when the task's
    driver must decide or be told cos closed it. With idle, a lead whose pane may be mid-turn is busy."""
    found = lead_task(url, conv)
    if found is effects.READ_FAILED:
        return "unknown", "a ledger board could not be read, so its lead task is unknown", None
    if not found:
        return "delivered", f"no open task here has {conv} as the lead of {url}; nothing to close", None
    ledger, t = found
    wt = t["fields"].get("worktree") or ""
    if t["state"] in ("done", "dropped"):
        if not wt or not os.path.isdir(wt):
            return "delivered", f"{t['id']} is {t['state']} and its worktree is gone; nothing to close", None
        reopen = "state=active" if t["state"] == "done" else "state=todo, then state=active"
        why = (f"{t['id']} reads {t['state']} but its worktree {wt} is still there, so cos close never ran: "
               f"ledger set {t['id']} {reopen}, then cos close {t['id']}")
        return "failed", why, [ledger, t["id"], f"{url} ended: {why}", "-"]
    owner, name = t["fields"].get("owner") or "", t.get("lead") or t["id"]
    # A lead whose pane cannot be read may be mid-turn: busy for close_idle.
    no_read = "busy" if idle else "unknown"
    workers = effects.live_workers()
    if workers is None:
        return no_read, "rex-agents status could not be read here", None
    mine = [w for w in workers if w["name"] == name and w["owner"] == identities.owner_hash(owner)]
    # A gone lead stays gone only while neither its recorded pane, its worker's current one nor Reason has it.
    at = {where(conv, p)[0] for p in {pane, *(w["block"] for w in mine if w["block"])}} if notice == "gone" else set()
    if "unknown" in at:
        return no_read, "Rex or Reason could not be read here", None
    if notice not in ("delivered", "gone") or at - {"gone"}:
        why = (f"{conv} did not get the end notice of {url}; look at what it is doing, then run cos close {t['id']} "
               "when it is safe")
    elif (mine or identities.worker_record(owner, name)) and identities.task_worker(ledger, t)[0] != conv:
        why = f"the rex-agents worker {name} is not verified as {conv} on this task, and cos close would stop it"
    else:
        # cos board's read of the pane (board.from_rex): none for a lead in no worker pane or more than one, or whose
        # pane the request names is not its worker's (that pane may hold it mid-turn). A gone lead, still gone here
        # (above), has no turn to wait for.
        if idle and notice != "gone":
            one = len(mine) == 1 and (not pane or pane == mine[0]["block"])
            records = effects.pane_records(mine[0]) if one else None
            state = "unread" if records is None else effects.classify(records, time.time())
            if state not in ("idle", "waiting_input", "error"):
                return "busy", f"{name}'s pane reads {state}, so cos close waits for its turn to end", None
        env = dict({k: v for k, v in os.environ.items() if k != "LEDGER_AS"}, LEDGER_DIR=ledger)
        ok, out, err = effects.run(str(CLOSE), t["id"], env=env, timeout=RESUME_S)
        if ok:
            why = " ".join(out.split())
            if not why.startswith(f"closed {t['id']}:"):  # `<id> is already <state>`: a chief closed it meanwhile
                return "delivered", why, None
            return "delivered", why, [ledger, t["id"], f"{url} ended and cos closed its lead {name} ({t['id']}): {why}",
                                      "-"]
        why = " ".join(err.split())[-300:] or "cos close failed with no message"
    text = f"{url} ended, and cos close {t['id']} did not run or did not finish: {why}"
    return "failed", why, [ledger, t["id"], text, t["id"]]


def transcript_home(native):
    """The Claude config directory holding the newest transcript of native, of actions.homes(), or None."""
    # A session moved between accounts leaves a copy in each: the newest is the one it runs on.
    found = []
    for h in actions.homes():
        for p in Path(h).glob(f"projects/*/{native}.jsonl"):
            try:
                found.append((p.stat().st_mtime, h))
            except OSError:
                pass  # gone since the glob, or a dangling link
    return max(found)[1] if found else None


def open_tab(conv, cwd, argv):
    """argv in a new tab of the Rex session cos-sessions, made when there is none, labeled conv."""
    sessions = leadpane.rex("ls", "--json")["sessions"]
    found = next((s["session_id"] for s in sessions if s.get("label") == SESSIONS), None)
    if found:
        leadpane.rex("run", "-s", found, "-c", cwd, "--focus=false", "--label", conv, "--json", "--", *argv)
    else:
        leadpane.rex("new", SESSIONS, "-c", cwd, "--window", conv, "--json", "--", *argv)


def resume(conv, cwd, packet):
    """(result, why) of reopening the gone session conv with packet as its next prompt."""
    kind, native = identities.OWNER.fullmatch(conv).groups()
    if end_mark(conv).exists():
        return "failed", f"{conv} exited cleanly, so cos never resumes it"
    found, record = lead_of(conv), has_record(native)
    if found is effects.READ_FAILED:
        return "unknown", "a ledger board could not be read, so whether it leads a task is unknown"
    if record and not found:
        return "failed", "its rex-agents record names no ledger task, so its owner is unknown here"
    if found:
        ledger, t = found
        lead = t.get("lead") or t["id"]
        if t.get("state") in ("done", "dropped"):
            return "failed", f"{lead}'s task is {t['state']}, so it is never resumed"
        if not record:
            return "failed", f"{lead} has no rex-agents record here: cos start --recover {t['id']}"
        # where() found no live Reason session; resume_lead asks the rest of refusal() after its refresh.
        result, why = effects.resume_lead(ledger, t, packet, conv, timeout=RESUME_S)
        return result, f"{why} in {Path(ledger).name}" if result == "resumed" else why
    if kind != "claude-code":
        return "failed", f"no resume here for a {kind} session with no rex-agents record"
    home = transcript_home(native)
    if not home:
        return "failed", f"no transcript of {conv} on this machine"
    if not os.path.isdir(cwd):
        return "failed", f"{cwd} is not a directory on this machine"
    # A Rex tab runs the login shell's environment: CLAUDE_CONFIG_DIR is set only for a transcript outside ~/.claude.
    config = [] if home == str(Path.home() / ".claude") else ["/usr/bin/env", f"CLAUDE_CONFIG_DIR={home}"]
    try:
        open_tab(conv, cwd, [*config, shutil.which("claude") or "claude", "--resume", native, "--", packet])
    except (leadpane.Error, LookupError, TypeError) as exc:
        return "failed", f"Rex did not open its tab: {exc}"
    return "resumed", f"claude --resume in a new tab of the Rex session {SESSIONS}"


def popup(text):
    """Whether the human's pop-up was sent: to machine.json's notify person, else this machine's own. revive and
    restart-stale use it too."""
    to = machine.notify_to() or (effects.read_json(lambda d: isinstance(d, dict), effects.REASON, "who", "--json",
                                                   timeout=60) or {}).get("person")
    return isinstance(to, str) and bool(to) and effects.run(effects.REASON, "send", "--notify", to, text, timeout=60)[0]


def off_reason(r):
    """Why a session in a live pane but off Reason (its reason-network MCP disconnected) missed r's packet, after
    the fallback: the packet as an item to the lead of the open task it leads, read when it starts or resumes, and
    one pop-up per conversation (kept a week) telling the human how to reconnect it."""
    conv, pane = r["conv"], r["pane"]
    found, item, task, done = lead_of(conv), None, "", []
    if found is effects.READ_FAILED:
        done.append("a ledger board could not be read, so no inbox item")
    elif found and found[1].get("state") not in ("done", "dropped"):
        ledger, t = found
        lead, task = t.get("lead") or t["id"], f" ({Path(ledger).name}/{t['id']})"
        env = dict({k: v for k, v in os.environ.items() if k != "LEDGER_AS"}, LEDGER_DIR=ledger)
        text = f"cos could not send you this over Reason, which has no live session for you:\n{r['packet']}"
        # Keyed by the packet: the orchestrator's retries of one WAKE (each a new id) reuse one open item.
        key = f"wake:{conv}:{hashlib.sha256(r['packet'].encode()).hexdigest()[:16]}"
        item = effects.ask(t["id"], text, lead, key, env=env, timeout=20)
        done.append(f"inbox item #{item} for {lead}" if item else f"the inbox item for {lead} failed")
    key = f"offreason {conv}"
    if key in replies():
        done.append("human already popped up")
    else:
        went = f"went to its ledger inbox as #{item}" if item else "was not delivered"
        sent = popup(f"cos: {conv}{task} runs in pane {pane} here but has no Reason session, so its WAKE {went}; "
                     "in that pane run /mcp and reconnect reason-network")
        if sent:
            keep(replies(), key, {"pane": pane}, time.time())
        done.append("human popped up" if sent else "the pop-up failed")
    return f"pane {pane} runs a program, but Reason has no live session for {conv}; {', '.join(done)}"


def act(r):
    """(result, why) of delivering the request r, and {"gone": true} for a gone session it does not resume."""
    if "close" in r or "close_idle" in r:
        return close(r)
    conv, pane, until = r["conv"], r.get("pane"), time.monotonic() + FYI_S
    at, address = where(conv, pane)
    if at == "unknown":
        return "unknown", "Rex or Reason could not be read here"
    if at == "elsewhere":
        return "failed", f"{conv} has a live Reason session, but not in pane {pane or '(none given)'} here"
    if at == "live":
        if not address:
            return "failed", off_reason(r)
        found = r.get("fyi") and lead_task(r["fyi"], conv, until)
        fyi = ["--fyi"] if found and found is not effects.READ_FAILED \
            and found[1]["state"] not in ("done", "dropped") else []
        ok, _, err = effects.run(effects.REASON, "send", *fyi, address, r["packet"], timeout=60)
        return ("delivered", f"sent to {address}" + (" as an FYI" if fyi else "")) if ok else \
            ("failed", f"reason-network send to {address} failed: {' '.join(err.split())[-200:]}")
    if not r["resume"]:
        return "failed", f"{conv} is gone here and the request does not resume it", {"gone": True}
    return resume(conv, r["cwd"], r["packet"])


def log_path():
    return Path(state_root()) / "deliveries.json"


def replies():
    try:
        seen = json.loads(log_path().read_text())
    except (OSError, ValueError):
        return {}
    return seen if isinstance(seen, dict) else {}


def keep(seen, key, reply, now):
    """seen with key's reply (None while it acts), less what is older than KEEP_S, written atomically."""
    seen = {k: v for k, v in seen.items() if isinstance(v, dict) and now - (v.get("at") or 0) < KEEP_S}
    seen[key] = {"at": now, "reply": reply}
    target = log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".deliveries.")
    with os.fdopen(fd, "w") as f:
        json.dump(seen, f)
    os.replace(tmp, target)


def say(text):
    print(f"cos deliver: {text}", file=sys.stderr, flush=True)


def answer(r, reply):
    if isinstance(r.get("reply"), str) and r["reply"]:
        try:
            ingress.resolve_awakeable(r["reply"], reply)
        except ingress.Error as e:
            say(f"{reply['id']}: reply failed: {e}")


def serve(sender, body):
    boss = (machine.read() or {}).get("orchestrator")
    if not boss or sender.split("/", 1)[0] != boss:
        say(f"refused a message from {sender}: " + (f"only {boss} delivers here" if boss else
                                                    "machine.json names no orchestrator (cos machine --write "
                                                    "--orchestrator <person>)"))
        return
    try:
        r = json.loads(body)
    except ValueError:
        # The human's pop-up rides here when notify names this machine's person (machine.notify_to): Reason showed it.
        say(f"{sender}: a notice, no reply: {' '.join(body.split())[:120]}")
        return
    if not isinstance(r, dict) or not isinstance(r.get("id"), str) or not r["id"]:
        say(f"{sender}: not a deliver request")
        answer(r if isinstance(r, dict) else {},
               {"id": None, "result": "failed", "why": "not a deliver request: it needs an id"})
        return
    key = r["id"]
    seen = replies()
    if key in seen and isinstance(seen[key], dict):
        reply = seen[key].get("reply") or {"id": key, "result": "unknown",
                                          "why": "an earlier attempt at this id was cut short"}
        say(f"{key}: repeated, {reply['result']} again")
        answer(r, reply)
        return
    try:
        parse(r)
    except ValueError as e:
        reply = {"id": key, "result": "failed", "why": f"bad request: {e}"}
    else:
        keep(seen, key, None, time.time())
        try:
            result, why, *more = act(r)
        except Exception as e:  # the orchestrator hears unknown now, not after its wait
            result, why, more = "unknown", f"deliver failed here: {type(e).__name__}: {e}", []
        reply = {"id": key, "result": result, "why": why, **(more[0] if more else {})}
    keep(replies(), key, reply, time.time())
    say(f"{key} {r.get('conv')}: {reply['result']}: {reply['why']}")
    answer(r, reply)
