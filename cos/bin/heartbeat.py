"""cos heartbeat's cycle and board; cos-heartbeat documents what they do.

  heartbeat.py [--once] [<handled-line>]   the loop (run by cos-heartbeat under its lease)
  heartbeat.py --board [--all] [--live]    the board

One cycle reads the ledger board and inbox, the live workers (`rex-agents status --all`)
and each live lead's pane state (`rex block call ... program_status`, once per pane), every open PR
(prstate.states: one GraphQL call per repo owner, with the untracked branches), `reason-network who`
once, and heartbeat-sent.json once. It saves heartbeat-sent.json atomically right
after each send or resume that marks it (a SIGKILL must not repeat a WAKE or a
pop-up), and once at the end for the marks of pure checks. Runs under the system
python3 (3.9); stdlib only.
"""

import fcntl
import hashlib
import json
import os
import shlex
import re
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

import pace
import prstate
from leases import lease_status, write_owner

HERE = Path(__file__).resolve().parent
LEDGER = os.environ.get("LEDGER_DIR") or "."
REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


SILENT_S = minutes("COS_SILENT_MIN", 90)
STALLED_S = minutes("COS_STALLED_MIN", 120)
WAIT_S = minutes("COS_HUMAN_WAIT_MIN", 60)
# shortcut: a ledger's wakes.jsonl is pruned only at the end of a cycle that runs for it, so an
# idle ledger (which --once --all skips) keeps its old lines, at most WAKES_MAX_LINES; prune
# the skipped ledgers in the --all loop if idle ledgers matter.
WAKES_KEPT_S = 90 * 24 * 3600
WAKES_MAX_LINES = 20000
HUNG_S = minutes("COS_HUNG_MIN", 30)
STALE_S = minutes("COS_WAKE_STALE_MIN", 120)  # a delivered wake still the PR's state this long: unresolved:
PANE_READ_S = 10  # a pane read that hangs longer must not hold the cycle and its lease
RESUME_TEXT = ('Your pane ended and cos-heartbeat reopened this conversation. Check your worktree, your PR '
               '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')


def solo_resume_text(pr):
    """The wake a gone cos watch session reads when its PR has nothing to fix: nothing reopened it."""
    return (f"cos-heartbeat: your session ended while it watched {pr}. Check your worktree and the PR "
            f"(cos pr {pr}), then carry on; cos unwatch {pr} stops the watch.")


NUDGE_TEXT = ('cos-heartbeat: your PR is ready to merge and your task has no lesson: line, though it was woken. '
              'Record one per correction you took (a review thread, a red CI run, an overruled assumption, a '
              'blocked command) now: ledger say "$LEDGER_AS" "lesson: <what was wrong> -> <what was right>; '
              '<link or file:line>". The merge closes you.')
# Ended PRs the human merged this recently get no pop-up: they know.
HUMAN_MERGED_S = 600
WHO_HOLD = 3  # cycles an ended PR's close waits for a who read, so its sessions hear it


def human_merged(s):
    """Whether the PR was merged by the account the heartbeat reads GitHub as (the
    human's) in the last HUMAN_MERGED_S; False when either is unknown."""
    at = prstate.epoch(s.get("merged_at") or "")
    return (s.get("state") == "MERGED" and bool(s.get("merged_by")) and s.get("merged_by") == s.get("viewer")
            and at is not None and time.time() - at < HUMAN_MERGED_S)


CHASE_TEXT = (f"cos-heartbeat: no ledger event from you for {SILENT_S // 60} minutes. Record where you are with "
              'ledger say "$LEDGER_AS" "<status>"; do not answer this message.')


def run(*command, env=None, timeout=None):
    """(ok, stdout, stderr) of a command run with no stdin; not ok when it outlives timeout seconds."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)
    return done.returncode == 0, done.stdout, done.stderr


def read_json(check, *command, env=None, timeout=None):
    """The command's JSON output when it succeeds and check holds on it, else None."""
    ok, out, _ = run(*command, env=env, timeout=timeout)
    try:
        data = json.loads(out) if ok else None
    except ValueError:
        return None
    return data if data is not None and check(data) else None


def read_board(env=None):
    return read_json(lambda b: isinstance(b, dict) and isinstance(b.get("tasks"), list),
                     "ledger", "board", "--all", "--json", env=env)


def since(iso):
    """Seconds since an ISO timestamp; raises ValueError when it is not one."""
    at = prstate.epoch(iso)
    if at is None:
        raise ValueError(f"not a timestamp: {iso!r}")
    return time.time() - at


def live_workers(env=None):
    """[{name, owner, session, block}] of every live rex-agents worker in every Rex session, whichever
    conversation launched it (`rex-agents status --all`); None when the read fails."""
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("workers"), list),
                     "rex-agents", "status", "--all", env=env)
    if data is None:
        return None
    return [{"name": str(w.get("name")), "owner": str(w.get("owner")), "session": str(w.get("session") or ""),
             "block": str(w.get("block") or "")} for w in data["workers"] if isinstance(w, dict)]


def pane_records(w, env=None):
    """The OSC 7501 records Rex holds for worker row w's pane; None when the read fails.
    shortcut: calls rex directly; switch when rex-agents status prints the state."""
    if not (w.get("session") and w.get("block")):
        return None
    # A reply off Rex's schema (every record an object with a state, a stamp and, when
    # it has one, an id that is text: the id decides root from child) or a
    # read that hangs past PANE_READ_S observes nothing, like a failed read.
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("records"), list) and all(
                         isinstance(r, dict) and isinstance(r.get("state"), str)
                         and isinstance(r.get("id", ""), str)
                         and prstate.epoch(r.get("updated_at")) is not None for r in d["records"]),
                     "rex", "--autostart=false", "block", "call", "-s", w["session"], "-b", w["block"],
                     "program_status", env=env, timeout=PANE_READ_S)
    return None if data is None else data["records"]


def root(records):
    """The pane's root record, the one with no id; {} when there is none."""
    return next((r for r in records if isinstance(r, dict) and not r.get("id")), {})


def classify(records):
    """The lead's activity state from its pane's records. waiting_input while its root is
    blocked on a prompt, whatever the kind. A working root is hung when it has had no Rex
    status update for COS_HUNG_MIN: the newest report, root or child, arrived that long
    ago (a record's updated_at is when its last report arrived). A record's stamp does not track progress, so hung is no sign
    of trouble: it raises no alert, the lead is chased like an idle one, and the board
    shows it.
    unknown (no root, a state not known) keeps today's behavior. records are as
    pane_records checked them: objects, each with a state and a stamp that parses."""
    state = root(records).get("state")
    if state == "blocked":
        return "waiting_input"
    if state == "working":
        newest = max(prstate.epoch(r["updated_at"]) for r in records)
        return "hung" if time.time() - newest >= HUNG_S else "working"
    return {"done": "idle", "idle": "idle", "error": "error"}.get(state, "unknown")


OWNER = re.compile(r"(claude-code|codex):([^\s:]+)")


def owner_hash(owner):
    """rex-agents' owner of the workers a conversation launched: sha256 of "<kind>:<id>",
    16 hex digits; None when owner is not a conversation."""
    return hashlib.sha256(owner.encode()).hexdigest()[:16] if OWNER.fullmatch(owner or "") else None


def as_conversation(owner, base=None):
    """An environment in which rex-agents and reason-network see conversation owner.
    shortcut: sets the conversation's id variable for one subprocess; use
    rex-agents --owner once rex-agents has it."""
    kind, conv = OWNER.fullmatch(owner).groups()
    env = {k: v for k, v in (os.environ if base is None else base).items()
           if k not in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CLAUDECODE")}
    env["CODEX_THREAD_ID" if kind == "codex" else "CLAUDE_CODE_SESSION_ID"] = conv
    return env


def worker_conversation(owner, name):
    """The conversation of owner's rex-agents worker name ("<kind>:<id>"), else None.
    shortcut: reads rex-agents' worker record; switch when rex-agents status prints it."""
    path = (Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
            / "rex-agents" / "workers" / owner_hash(owner) / f"{name}.json")
    try:
        rec = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict):
        return None
    conv = f"{'codex' if rec.get('kind') == 'codex' else 'claude-code'}:{rec.get('id')}"
    return conv if OWNER.fullmatch(conv) else None


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def resume_hint(t):
    """The shell line that reopens a solo task's conversation in its directory."""
    f = t.get("fields") or {}
    kind, conv = OWNER.fullmatch(f.get("owner") or "").groups()
    resume = f"codex resume {conv}" if kind == "codex" else f"claude --resume {conv}"
    return f"cd {shlex.quote(f['cwd']) if f.get('cwd') else '~'} && {resume}"


def open_rows(board):
    """[task, open merge predecessor or "-", wait_for or "-", wait status] per open task.
    The whole wait chain is validated, so a cycle cannot silently park every owner."""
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


READ_FAILED = object()


def as_reason(conv):
    """An environment in which reason-network takes conversation conv as its own session:
    only its id is set, no session variable of the heartbeat's own shell."""
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    return as_conversation(conv, env)


def conversation_address(conv):
    """The live Reason address of conversation conv ("<kind>:<id>"), None when it has
    none, READ_FAILED when who failed. Reason marks a conversation's own session is_me
    when only its id is set."""
    who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                    REASON, "who", "--json", env=as_reason(conv))
    if who is None:
        return READ_FAILED
    live = [x for x in who["sessions"] if x.get("is_me") and x.get("status") != "offline"]
    return latest(live).get("address") if live else None


def latest(sessions):
    """The session with the greatest since, the last of equals (jq max_by)."""
    return max(reversed(sessions), key=lambda s: s.get("since") or 0) if sessions else None


def complete_outcome(r):
    """Whether r is a whole v1 outcome line: each field retro reads, of its type (retro's
    complete checks the same)."""
    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)
    return (isinstance(r, dict) and num(r.get("v")) and r["v"] == 1 and r.get("kind") == "outcome"
            and all(isinstance(r.get(k), str) for k in ("wake", "at", "state", "sha"))
            and num(r.get("after_s")) and isinstance(r.get("pushed"), bool)
            and all(isinstance(r.get(k), list) for k in ("cleared", "still"))
            and isinstance(r.get("next", ""), str))


class Cycle:
    """One heartbeat cycle: what it read, what it sent, what it marks."""

    def __init__(self, home=None, who=None):
        """home holds its marks and wake log: the ledger, else Untracked's directory.
        who: reason-network who's answer already read this cycle."""
        home = Path(home or LEDGER)
        self.sent_path = home / "heartbeat-sent.json"
        self.wakes_path = home / "wakes.jsonl"
        self.sent = prstate.load(self.sent_path)
        self.changed = False
        self.who = who
        self.read = None
        self.name = Path(LEDGER).name or "cos"  # what the human's pop-ups open with
        self.alerts = set()
        self.notes = {}  # alert: what its inbox item says before the hint
        self.inbox, self.live = [], []
        self.addresses = {}
        self.pane_reads = {}
        self.chief_read = None
        self.unread = set()  # tasks whose PR read failed this cycle
        self.vanished = set()  # leads gone together this cycle: read blind, not resumed

    def was(self, key):
        v = self.sent.get(key)
        return "" if v is None or v is False else str(v)

    def resumed(self, task, owner):
        """Whether owner was already resumed or given its resume line for task. The mark
        names the owner ("1" is one from before owners were recorded), so a new owner,
        such as a session that took a watch over, gets its own."""
        return self.was(f"resume:{task}") in ("1", owner) and bool(owner)

    def mark(self, key, value):
        if self.sent.get(key) != str(value):
            self.sent[key] = str(value)
            self.changed = True

    def new_wake(self, pr, key, s):
        """Whether the PR's wake mark is not this wake. A bare wake_key is a mark from
        before recipients were recorded: the same wake."""
        return self.was(f"{pr}:wake") not in (key, s.get("wake_key"))

    def woke(self, pr, key, t, s, via, to=None):
        """Record the wake, so the same (sha, flags, threads) never wakes twice. A new
        wake gets a line in wakes.jsonl, and <pr>:wake-open names it and its delivery
        time ("<id> <epoch>"); a wake still open then gets its outcome, naming this one
        next when its line is on disk. A wake to session address to (a session on the
        PR's branch) keeps its marks under "<pr> <to>" and names it in its line."""
        now, at = int(time.time()), f"{pr} {to}" if to else pr
        if self.new_wake(at, key, s):
            wake = digest(f"{at} {key} {time.time()}")
            ok = self.log_wake({
                "v": 1, "kind": "wake", "id": wake, "at": prstate.now_iso(), "task": t["id"],
                "lead": t.get("lead") or t["id"], "owner": (t.get("fields") or {}).get("owner") or "",
                "conv": t.get("conv"), "via": via, "pr": pr, "number": s["number"], "sha": s["sha"],
                "flags": s["flags"], "failed": [c["name"] for c in s["checks"]["failed"]],
                "threads": len(s["threads"]), **({"to": to} if to else {})})
            self.observe(at, s, replaced=True, next_id=wake if ok else None)
            self.mark(f"{at}:wake-open", f"{wake} {now}" if ok else "")
            self.mark(f"{at}:woken-at", now)  # the same key sent again (a release) keeps its age
        self.mark(f"{at}:wake", key)

    def observe(self, pr, s, replaced=False, next_id=None):
        """Write the open wake's outcome once the head, the flag set or the PR state
        differs from what it was sent for, or a new wake replaces it (next_id, when that
        wake's line is on disk). Nothing when the read failed (s is {}). <pr>:wake-open is
        blanked once the line is on disk, or found there already (one outcome per wake); a
        mark that does not parse blanks it and writes nothing.
        shortcut: times are accurate to one cycle (330 s), and cleared means no longer
        flagged, not fixed; read the PR between cycles if a reader needs either."""
        wake, _, at = self.was(f"{pr}:wake-open").partition(" ")
        if not s or not wake:
            return
        key = self.was(f"{pr}:wake").split("/")
        if len(key) < 2 or not at.isdigit():
            self.mark(f"{pr}:wake-open", "")
            return
        sha, flags = key[0], key[1].split("+")
        if not replaced and (s["sha"], s["flags"], s["state"]) == (sha, flags, "OPEN"):
            return
        line = {"v": 1, "kind": "outcome", "wake": wake, "at": prstate.now_iso(),
                "after_s": int(time.time()) - int(at), "state": s["state"], "sha": s["sha"],
                "pushed": s["sha"] != sha, "cleared": [f for f in flags if f not in s["flags"]],
                "still": [f for f in flags if f in s["flags"]]}
        if next_id:
            line["next"] = next_id
        if self.has_outcome(wake) or self.log_wake(line):
            self.mark(f"{pr}:wake-open", "")

    def observe_all(self, pr, s):
        """observe the lead's wake on the PR and each session's ("<pr> <address>")."""
        self.observe(pr, s)
        for k in [k for k in self.sent if k.startswith(f"{pr} ") and k.endswith(":wake-open")]:
            self.observe(k[:-len(":wake-open")], s)

    def has_outcome(self, wake):
        """Whether wakes.jsonl already holds wake's outcome: a cycle that appended it died,
        or failed to save, before blanking <pr>:wake-open. Only a complete outcome on a whole
        line counts: a torn tail is cut by the next append. Read under the ledger's lease,
        so no other heartbeat appends meanwhile."""
        try:
            with open(self.wakes_path, "rb") as fh:
                for line in fh:
                    if not line.endswith(b"\n") or wake.encode() not in line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if complete_outcome(r) and r["wake"] == wake:
                        return True
        except OSError:
            pass  # no log yet, or none readable: the append says so
        return False

    def log_wake(self, record):
        """Append one line to <ledger>/wakes.jsonl and fsync it, cutting a torn tail first
        (bytes after the last newline). False, with one stderr line, when it cannot be
        written: the wake stands."""
        path = self.wakes_path
        try:
            with open(path, "a+b") as fh:
                size = fh.seek(0, os.SEEK_END)
                if size:
                    fh.seek(size - 1)
                    if fh.read(1) != b"\n":
                        fh.seek(0)
                        fh.truncate(fh.read().rfind(b"\n") + 1)
                fh.write(json.dumps(record, sort_keys=True).encode() + b"\n")
                fh.flush()
                os.fsync(fh.fileno())
        except OSError as exc:
            print(f"cos-heartbeat: cannot write {path}: {exc}", file=sys.stderr)
            return False
        return True

    def prune_wakes(self):
        """Keep wakes.jsonl within WAKES_KEPT_S and WAKES_MAX_LINES: rewrite the kept lines
        to a temp file in the ledger's directory and rename it. One stderr line when it fails.
        It reads the whole file each cycle (about 4 ms at the cap), so a cycle that died
        between an append and its prune is pruned by the next, quiet or not."""
        path, cutoff = self.wakes_path, time.time() - WAKES_KEPT_S

        def fresh(line):
            try:
                at = prstate.epoch(json.loads(line).get("at"))
            except (ValueError, AttributeError):
                return False
            return at is not None and at >= cutoff

        try:
            with open(path, "rb") as fh:
                lines = fh.readlines()
            if not lines or (fresh(lines[0]) and len(lines) <= WAKES_MAX_LINES):
                return
            keep = [line for line in lines if fresh(line)][-WAKES_MAX_LINES:]
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".wakes.")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.writelines(keep)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, path)
            except BaseException:
                os.unlink(tmp)
                raise
        except (FileNotFoundError, IsADirectoryError):  # no log to prune; a failed append already said so
            return
        except OSError as exc:
            print(f"cos-heartbeat: cannot prune {path}: {exc}", file=sys.stderr)

    def save(self):
        """Write heartbeat-sent.json once, if the cycle changed it. False when that fails."""
        if not self.changed:
            return True
        try:
            prstate.save(self.sent_path, self.sent)
        except OSError as exc:
            print(f"cos-heartbeat: cannot write {self.sent_path}: {exc}", file=sys.stderr)
            return False
        self.changed = False
        return True

    def sessions(self):
        """reason-network who's sessions, read at most once a cycle; None when it fails."""
        if self.who is None:  # a failed read is retried at the next send
            self.who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                                 REASON, "who", "--json")
        return self.who["sessions"] if self.who else None

    def notify(self, text):
        """Pop text up on the human's screen, after the ledger's name."""
        # .person, not the is_me session: a detached heartbeat runs in no agent session.
        me = self.sessions() is not None and self.who.get("person")
        if not me:
            return False
        return run(REASON, "send", "--notify", me, f"{self.name} {text}")[0]

    def chief(self):
        """chief_address(), read at most once a cycle."""
        if self.chief_read is None:
            self.chief_read = chief_address()
        return self.chief_read

    def address(self, conv):
        """conversation_address, read once a cycle per conversation."""
        if conv not in self.addresses:
            self.addresses[conv] = conversation_address(conv)
        return self.addresses[conv]

    def records(self, w):
        """pane_records, read once a cycle per pane."""
        if w["block"] not in self.pane_reads:
            self.pane_reads[w["block"]] = pane_records(w)
        return self.pane_reads[w["block"]]

    def to_lead(self, t, text):
        """Send text to the task's conversation (a lead's worker's, a solo task's owner),
        resolved to its live Reason session."""
        conv = t.get("conv")
        to = conv and self.address(conv)
        return isinstance(to, str) and bool(to) and run(REASON, "send", to, text)[0]

    def locate(self, t):
        """(where t's lead is, its own live panes), from the task's recorded owner, never the name
        alone: "live" or "gone" (t["conv"] set to the conversation its worker records, else None),
        or why nothing tells: "owner" (no owner, or the lead's name on another conversation's pane
        or on two of its owner's), "vanished" (gone with over half the leads
        this cycle) or "unread" (a solo session's Reason read failed). A solo task (cos watch)
        is live while its owner's Reason session is."""
        f = t.get("fields") or {}
        owner = f.get("owner") or ""
        h = owner_hash(owner)
        if h is None:
            return "owner", []
        if f.get("kind") == "solo":
            t["conv"] = owner
            to = self.address(owner)
            return ("unread" if to is READ_FAILED else "gone" if to is None else "live"), []
        rows, mine = self.panes(t, h)
        if len(mine) > 1 or (rows and not mine):
            return "owner", mine
        if t["id"] in self.vanished:
            return "vanished", mine
        # The worker record outlives its pane: a resumed lead's wake names its conversation too.
        t["conv"] = worker_conversation(owner, t.get("lead") or t["id"])
        return ("live" if mine else "gone"), mine

    def reopen(self, t, text, key):
        """Reopen t's gone lead with text, as the conversation that launched it; whether it went
        out. A solo session cannot be reopened: text waits as an inbox item for it (keyed key)
        and the human gets the line that reopens it."""
        task, lead, f = t["id"], t.get("lead") or t["id"], t.get("fields") or {}
        if f.get("kind") != "solo":
            return run("rex-agents", "resume", "--name", lead, "--task", text, env=as_conversation(f["owner"]))[0]
        n = self.ask(task, text, lead, key)
        return n is not None and self.notify(
            f"{task}: {lead} is gone and its PR {f.get('pr') or ''} waits on it. Reopen it with: {resume_hint(t)}; "
            f"it reads #{n} with: LEDGER_DIR={shlex.quote(str(Path(LEDGER).resolve()))} ledger inbox --as {lead}")

    def reach(self, t, text, key):
        """Deliver text to t's lead as a cycle would (cos decide): (whether it reached the lead, how).
        Its live session, else a gone lead reopened with it (a gone solo session gets it as an
        inbox item and the human the line that reopens it, as a cycle does). When neither goes out
        (nothing tells where the lead is, the live list unread, a send failed), an inbox item for
        it, keyed key, which a running lead never reads on its own: not reached."""
        where = self.locate(t)[0] if self.live is not None else "unread"
        solo = (t.get("fields") or {}).get("kind") == "solo"
        if where == "live" and self.to_lead(t, text):
            return True, "sent to its session"
        if where == "gone" and self.reopen(t, text, key):
            return True, "left in its inbox, and you got the line that reopens it" if solo else "reopened with it"
        n = self.ask(t["id"], text, t.get("lead") or t["id"], key)
        return False, "no inbox item either" if n is None else f"left as inbox item #{n}, which it reads only when told"

    def on_branch(self, pr, s):
        """The addresses of the live Reason sessions on this machine whose repo and branch
        (from who) are the PR's head; None when who fails."""
        sessions, m = self.sessions(), prstate.URL.search(pr)
        if sessions is None:
            return None
        repo = (s.get("head_repo") or (f"{m[1]}/{m[2]}" if m else "")).lower()
        return {x["address"] for x in sessions if isinstance(x, dict) and x.get("address")
                and x.get("machine") == self.who.get("machine") and x.get("status") != "offline"
                and s.get("branch") and x.get("branch") == s["branch"] and str(x.get("repo") or "").lower() == repo}

    def wake_sessions(self, pr, t, s, skip):
        """Send each session on the PR's branch but those in skip (its lead, its chief) the
        WAKE packet once per (sha, flags, threads), as a cos watch session gets it. A failed
        send is retried next cycle and raises nothing: the sessions are not cos's."""
        packet = None
        for to in sorted((self.on_branch(pr, s) or set()) - skip):
            if not self.new_wake(f"{pr} {to}", s["wake_key"], s):
                continue
            packet = packet or self.packet(t["id"], s)  # built once: it may fetch check logs
            if run(REASON, "send", to, packet)[0]:
                self.woke(pr, s["wake_key"], t, s, "session", to=to)
                self.save()

    def tell_ended(self, pr, s, label, extra, skip):
        """One line to each live session on the ended PR's branch and in extra (its lead,
        when known), but those in skip, once per session per PR. Whether every one was told."""
        state, told = s["state"].lower(), True
        for to in sorted(((self.on_branch(pr, s) or set()) | {x for x in extra if isinstance(x, str) and x}) - skip):
            if self.was(f"{pr}:ended-told:{to}"):
                continue
            if run(REASON, "send", to, f"cos-heartbeat: {label} {pr} {state}; nothing more comes for it. "
                                       "Carry on with what waited on it, if anything.")[0]:
                self.mark(f"{pr}:ended-told:{to}", 1)
                self.save()
            else:
                told = False
        return told

    def pop_ended(self, pr, s, label, tail=""):
        """The human's one pop-up for an ended PR, none when they merged it themselves
        moments ago (human_merged)."""
        if self.was(f"{pr}:ended-popped"):
            return
        if human_merged(s) or self.notify(f"{label} {s['state'].lower()}: {pr}{tail}"):
            self.mark(f"{pr}:ended-popped", 1)
            self.save()

    def lessons(self, task):
        """How many `lesson:` lines the task holds; None when the ledger read fails."""
        t = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("history"), list),
                      "ledger", "show", task, "--json")
        return None if t is None else sum(1 for e in t["history"] if isinstance(e, dict) and e.get("kind") == "say"
                                          and str(e.get("text") or "").startswith("lesson:"))

    def show(self, t):
        """Set the live lead's Reason status (who's doing line) to its task and state, from
        the ledger, every cycle. Reason forgets a status when the session restarts, so
        each cycle sets it again; a failed set is retried by the next."""
        doing = f"cos {t['id']} ({t.get('state')}): {t.get('title')}"
        ok, _, err = run(REASON, "status", doing, env=as_reason(t["conv"]))
        if not ok:
            print(f"cos-heartbeat: {t['id']}: reason-network status failed: {err.strip()}", file=sys.stderr)

    def ask(self, task, text, to, key):
        """Open one inbox item for `to` per key, on task; its number, else None."""
        key = re.sub(r"[^A-Za-z0-9._:/@#+=-]", "-", key)[:128]
        ok, out, err = run("ledger", "ask", task, text, "--to", to, "--as", "heartbeat", "--json", "--key", key)
        try:
            item = json.loads(out) if ok else {}
            n = int(item.get("n") or item.get("seq"))
        except (ValueError, TypeError, AttributeError):
            print(f"cos-heartbeat: ledger ask {task} --to {to} failed: {err.strip()}", file=sys.stderr)
            return None
        return n

    def remind(self, n):
        """Pop inbox item n up on the human's screen."""
        text = next((i.get("text") for i in self.inbox if i.get("n") == n), None)
        return text not in (None, False) and self.notify(f"#{n} waits on you: {text}")

    def due_reminders(self, t):
        """[(n, text)] of the task's reminders (ledger remind) that are due and not yet sent."""
        return [(r["n"], r["text"]) for r in t.get("reminders") or []
                if since(r["due"]) >= 0 and not self.was(f"remind:#{r['n']}")]

    def ci_round(self, task, pr, owner, s):
        """The ci-rounds mark a WAKE on s would leave, None when s has no ci-failed. A new
        head whose failed checks share a name with the last counted round's is the next
        round, any other starts at 1, the same head keeps its round. A mark for another
        owner or PR does not count."""
        if "ci-failed" not in s["flags"]:
            return None
        m = prstate.ci_rounds(self.sent, task, pr)
        m = m if m and m.get("owner") == owner else None
        if m and m["sha"] == s["sha"]:
            return m
        failed = sorted({c["name"] for c in s["checks"]["failed"]})
        # "checks failed" stands for failures GitHub did not name: never the same check.
        k = m["round"] + 1 if m and (set(m["failed"]) & set(failed)) - {"checks failed"} else 1
        return {"pr": pr, "owner": owner, "sha": s["sha"], "failed": failed, "round": k}

    def escalate(self, task, pr, owner, s, wake_id):
        """Raise unresolved: and ci-rounds: for an open PR whose read succeeded. Waking never
        stops; these tell the chief a lead is not getting its PR through."""
        at, sha, flags = self.was(f"{pr}:woken-at"), s["sha"][:7], "+".join(s["flags"])
        if flags and not self.new_wake(pr, wake_id, s) and at.isdigit() and time.time() - int(at) >= STALE_S:
            a = f"unresolved:{task}@{sha}"  # the WAKE delivered for this very state, unanswered by a push
            self.alerts.add(a)
            self.notes[a] = f"WAKE {flags} · PR #{s['number']} delivered {prstate.ago(time.time() - int(at))} ago"
        rounds = prstate.ci_rounds(self.sent, task, pr)
        if rounds and rounds.get("owner") == owner and rounds["round"] >= prstate.CI_ROUNDS_ALERT:
            a = f"ci-rounds:{task}@{rounds['sha'][:7]}"
            self.alerts.add(a)
            self.notes[a] = (f"round {rounds['round']}: {', '.join(rounds['failed'])} failed again on "
                             f"PR #{s['number']} @ {rounds['sha'][:7]}")

    def counted(self, task, ci):
        """Record the ci round of a WAKE just delivered to the lead (ci from ci_round)."""
        if ci:
            self.mark(f"ci-rounds:{task}", json.dumps(ci, sort_keys=True))

    def evidence(self, t, pr, s):
        """Whether cos evidence passes for the task at the PR head. It runs once per head and
        evidence file (path and mtime), so a file rewritten at the same head is checked again
        with no push. A failure raises evidence:<task> naming the failing lines and sends them
        to the lead once per head; a read of the PR that failed inside it is retried next cycle."""
        task, f = t["id"], t.get("fields") or {}
        ev = f.get("evidence") or ""
        try:
            stamp = Path(f.get("worktree") or "", ev).stat().st_mtime_ns if ev else "-"
        except (OSError, TypeError):
            stamp = "-"
        key = f"{s['sha']} {ev} {stamp}"
        m = prstate.evidence(self.sent, pr)
        if not m or m["key"] != key:
            ok, out, err = run("cos", "evidence", task, timeout=60)
            lines = [line[len("cos-evidence: "):] for line in err.splitlines() if line.startswith("cos-evidence: ")][:10]
            # Not a verdict on the file: a timeout or a missing cos (no cos-evidence line), the
            # task or the PR unreadable. Held, any alert kept, asked again next cycle.
            if not ok and (not lines or re.fullmatch(rf"{re.escape(task)}: (no open task|gh pr view \S+ failed)", lines[0])):
                if self.was(f"alert:evidence:{task}"):
                    self.alerts.add(f"evidence:{task}")
                return False
            m = {"pr": pr, "key": key, "sha": s["sha"], "ok": ok, "lines": [] if ok else lines}
            self.mark(f"{pr}:evidence", json.dumps(m, sort_keys=True))
            self.save()
        if m["ok"]:
            return True
        a, sha = f"evidence:{task}", s["sha"][:7]
        self.alerts.add(a)
        self.notes[a] = f"PR #{s['number']} is ready but cos evidence fails at {sha}: {'; '.join(m['lines'])}"
        if self.was(f"{pr}:evidence-told") != s["sha"] and self.to_lead(t, (
                f"cos-heartbeat: PR #{s['number']} @ {sha} is ready to merge, but cos evidence fails, so the "
                "human is not told:\n" + "\n".join(m["lines"]) + '\ndo: fix .cos/evidence.json at the PR head '
                'until cos evidence "$LEDGER_AS" passes; the ready notice goes out then.')):
            self.mark(f"{pr}:evidence-told", s["sha"])
            self.save()
        return False

    def rerequest(self, task, pr, s):
        """Re-request the reviewers not yet re-requested for this sha, in one GitHub call."""
        m = re.search(r"github\.com/([^/]+)/([^/]+)/pull/", pr)
        sha = s["sha"][:7]
        who = [r for r in s["rerequest"] if m and not self.was(f"{pr}:rerequested:{r}").startswith(f"{sha} ")]
        if not who:
            return
        args = [a for r in who for a in ("-f", f"reviewers[]={r}")]
        if run(str(HERE / "cos-gh"), pr, "api", "-X", "POST",
               f"repos/{m[1]}/{m[2]}/pulls/{s['number']}/requested_reviewers", *args)[0]:
            for r in who:
                self.mark(f"{pr}:rerequested:{r}", f"{sha} {int(time.time())}")
            self.save()
        else:
            self.alerts.add(f"rerequest:{task}")

    def check(self, board=None, read=None, live=None, untracked=None):
        """The cycle's alerts; None when a ledger, Rex or snapshot write failed. --once --all
        passes the board, the PR states and the workers it read once for every ledger. A
        loop passes its Untracked: its reads join this ledger's in one GraphQL call per owner."""
        self.board = board = board or read_board()
        if board is None:
            return None
        if untracked and read is None:
            try:
                extra = untracked.keys([board])
            except Exception:  # odd who or snapshot data must not skip this ledger's cycle
                traceback.print_exc()
                extra = []
            self.who = self.who or untracked.cycle.who
            urls = [t["fields"]["pr"] for t in board["tasks"]
                    if t.get("state") not in ("done", "dropped") and (t.get("fields") or {}).get("pr")]
            read = self.read = prstate.states(urls + extra) if extra else None
        self.inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--for", "human", "--as", "heartbeat", "--json")
        if self.inbox is None:
            return None
        self.live = live if live is not None else live_workers()
        if self.live is None:
            return None
        snap_path = Path(LEDGER) / "pr-state.json"
        try:
            snap = prstate.refresh(snap_path, board, read)
        except OSError as exc:
            print(f"cos-heartbeat: cannot write {snap_path}: {exc}", file=sys.stderr)
            return None
        for i in self.inbox:
            try:
                if i.get("status") == "open" and i.get("to") == "human" and since(i.get("at")) >= WAIT_S:
                    self.alerts.add(f"human-wait:#{i.get('n')}")
            except ValueError as exc:
                self.bad(f"#{i.get('n')}", exc)
        rows = open_rows(board)
        self.vanished = self.gone_together(rows, snap)
        released = []
        try:
            for t, after, wait_for, wait_status in rows:
                # Bad data in one task (a timestamp, a snapshot entry) skips only that task.
                try:
                    if self.act(t, after, wait_for, wait_status, snap):
                        released.append(t["id"])
                except Exception as exc:
                    self.bad(t.get("id"), exc)
        finally:
            # Each send saved its marks at once; this saves the checks', also on SIGTERM.
            saved = self.save()
        self.prune_wakes()
        if not saved:
            # The release would repeat each cycle unmarked: tell the chief.
            self.alerts.update(f"dependency:{task}" for task in released)
        return self.alerts

    def panes(self, t, h):
        """(the live panes named as t's lead, those of them launched by owner hash h)."""
        rows = [w for w in self.live if w["name"] == (t.get("lead") or t["id"])]
        return rows, [w for w in rows if w["owner"] == h]

    def gone_together(self, rows, snap):
        """The gone leads this cycle would resume, when they are two or more and over half of
        the leads it would resume if gone; else none. That many leaving at once is one bad
        Rex read (rex-agents on another Rex server succeeds with no workers), not each its
        own exit, so act() reads them blind (cf. Agent Orchestrator's mass-death breaker)."""
        seen = {}
        for t, _, _, wait_status in rows:
            try:
                task, f = t.get("id"), t.get("fields") or {}
                h, s = owner_hash(f.get("owner") or ""), snap["prs"].get(task) or {}
                if (h is None or f.get("kind") == "solo" or t.get("state") not in ("active", "review", "blocked")
                        or wait_status in ("waiting", "invalid") or self.resumed(task, f["owner"])
                        or (f.get("pr") and s.get("cycle") == snap["cycle"] and s.get("state") in ("MERGED", "CLOSED"))):
                    continue  # not resumed: no owner, a watch, idle, waiting, resumed already, or its PR ended
                named, mine = self.panes(t, h)
                if len(mine) <= 1 and not (named and not mine):  # else an owner: alert
                    seen[task] = not mine
            except Exception:
                continue  # act() reports its bad data
        gone = {task for task, g in seen.items() if g}
        return gone if len(gone) >= 2 and 2 * len(gone) > len(seen) else set()

    def bad(self, what, exc):
        print(f"cos-heartbeat: {what}: skipped, bad data: {exc!r}", file=sys.stderr)
        self.alerts.add(f"bad-data:{what}")

    def act(self, t, after, wait_for, wait_status, snap):
        """Act on one open task, adding its alerts. True when its dependency release went out."""
        task, lead, tstate = t["id"], t.get("lead") or t["id"], t.get("state")
        silent = tstate == "active" and since(t.get("updated")) >= SILENT_S
        f = t.get("fields") or {}
        pr, owner, solo = f.get("pr") or "", f.get("owner") or "", f.get("kind") == "solo"
        s = (snap["prs"].get(task) or {}) if pr else {}
        updated = prstate.epoch(s.get("updated_at") or "")
        if s.get("cycle") != snap["cycle"] or updated is None:
            s = {}  # its read failed this cycle
            if pr:
                self.unread.add(task)
        self.observe_all(pr, s)  # before the merged or closed return, so a merge is seen
        state = s.get("state") or ""
        if state in ("MERGED", "CLOSED"):
            if self.was(f"ci-rounds:{task}"):
                self.mark(f"ci-rounds:{task}", "")
            # Every live session on its branch hears it once, its lead included, before the
            # close: the close ends the task, after which nothing reads its PR again. While
            # who fails the close waits, at most WHO_HOLD cycles, with no alert; then only
            # the lead is told and the close goes on, so Reason down never stalls it.
            held = int(self.was(f"{pr}:who-held") or 0)
            if self.sessions() is None and held < WHO_HOLD:
                self.mark(f"{pr}:who-held", held + 1)
                return False
            if solo:  # no worktree or worker to clean: tell the watching session, then end the watch
                addr = self.address(owner) if owner else None
                if addr is READ_FAILED:
                    return False  # unknown whether it is live: keep the watch, tell it next cycle
                if addr and not run(REASON, "send", addr, f"cos-heartbeat: {pr} {state.lower()}; its watch is closed. "
                                  "Carry on with what waited on it, if anything.")[0]:
                    self.alerts.add(f"no-worker:{task}")
                    return False
                self.tell_ended(pr, s, task, set(), {addr, self.chief()[1]})
                to = "done" if state == "MERGED" else "dropped"
                ok, out = run("ledger", "set", task, f"state={to}")[0], f"closed {task}: {pr} {state}, state={to}"
                err, lead_to = "", None
            else:
                h = owner_hash(owner)
                mine = self.panes(t, h)[1] if h else []
                conv = worker_conversation(owner, lead) if len(mine) == 1 else None
                lead_to = self.address(conv) if conv else None
                self.tell_ended(pr, s, task, {lead_to}, {self.chief()[1]})
                # The chief hears it once per PR: an inbox item (on no task, so retro's asks
                # stay the lead's) and a ring when it is live. Both go before the close ends
                # the task. A failed ring, or a failed ask, falls back to the human's pop-up;
                # only when that fails too is the close held, and retried next cycle.
                n = self.was(f"{pr}:ended")
                if not n:
                    n = self.ask("-", f"ended:{task}: {pr} {state.lower()}; the heartbeat closes its lead. "
                                 "Record its lessons, start what waited on it, then answer this item.",
                                 "driver", f"{pr}:ended")
                    if n is not None:
                        self.mark(f"{pr}:ended", n)
                        self.save()
                chief = self.chief()[1]
                if (chief or n is None) and not self.was(f"{pr}:ended-rang"):
                    line = f"ended:{task} {pr} {state.lower()}" + \
                        ("; its ledger inbox item failed" if n is None else f" (ledger inbox #{n})")
                    if not ((chief and run(REASON, "send", chief, f"cos-heartbeat {Path(LEDGER).name}: {line}")[0])
                            or self.notify(f"the chief was not rung: {line}")):
                        return False
                    if n is None:
                        self.mark(f"{pr}:ended", "-")  # no item: the ring or pop-up stands for it
                    self.mark(f"{pr}:ended-rang", 1)
                    self.save()
                ok, out, err = run("cos", "close", task)
            if ok:  # a refused close keeps the pop-up for the close that succeeds; the chief hears close-failed
                self.pop_ended(pr, s, task, f"; {out.strip()}")
            else:
                self.alerts.add(f"close-failed:{task}")
                # The lead is told once why its close is held: it may be the one to fix it.
                if isinstance(lead_to, str) and lead_to and not self.was(f"{pr}:close-told") and run(
                        REASON, "send", lead_to, f"cos-heartbeat: cos close {task} refused: "
                        f"{(err or out).strip()[:300]}. Fix what it names; the heartbeat runs it again each cycle.")[0]:
                    self.mark(f"{pr}:close-told", 1)
                    self.save()
            return False
        # blind: nothing tells whether the lead is live or where it is, so this cycle
        # neither resumes, chases nor wakes it; the PR's other work goes on.
        where, mine = self.locate(t)
        blind, gone = where in ("owner", "vanished", "unread"), where == "gone"
        unknown = False  # live, but where its session is is unknown
        activity, observed = "unknown", False  # read only from the lead's own pane
        if where in ("owner", "vanished"):
            self.alerts.add(f"{where}:{task}")
        elif where == "live" and not solo:
            records = self.records(mine[0])
            observed = records is not None
            activity = classify(records) if observed else "unknown"
            unknown = not t["conv"]
            if t["conv"]:
                self.show(t)
        if activity == "waiting_input" or (not (solo or gone or observed) and self.was(f"alert:waiting:{task}")):
            self.alerts.add(f"waiting:{task}")  # a blind lead or a failed pane read observed nothing: keep it

        # A wake is sent once per (head, flags, threads) and recipient: a new owner (a lead
        # relaunched by another chief, a session that took a watch over) gets the outstanding work once.
        wake_id = f"{s.get('wake_key')}@{owner}"
        # ci rounds start over on a green read, a new owner or another PR; pending or unread holds them.
        rounds = prstate.ci_rounds(self.sent, task, pr)
        if self.was(f"ci-rounds:{task}") and (not rounds or rounds.get("owner") != owner
                                              or (s.get("checks") or {}).get("rollup") == "SUCCESS"):
            self.mark(f"ci-rounds:{task}", "")

        reminders = self.due_reminders(t)

        def resume(text):
            """Reopen a gone lead with text and its due reminders, as the conversation that
            launched it. A solo session cannot be reopened: its text waits in the ledger and
            the human gets the line that reopens it."""
            if reminders:
                text += "\nReminders you set, now due:\n" + "\n".join(f"#{n}: {r}" for n, r in reminders)
            key = digest((wake_id if s else "resume") + "".join(f"#{n}" for n, _ in reminders))
            ok = self.reopen(t, text, f"wake:{task}:{key}")
            if ok:
                for n, _ in reminders:
                    self.mark(f"remind:#{n}", 1)
            return ok
        if reminders and not gone and not blind:
            for n, text in reminders:
                if self.to_lead(t, f"cos-heartbeat: reminder #{n}: {text}"):
                    self.mark(f"remind:#{n}", 1)
                    self.save()
                else:
                    self.alerts.add(f"no-worker:{task}")
        if state == "OPEN" and wait_status in ("waiting", "invalid"):
            self.escalate(task, pr, owner, s, wake_id)  # a wait does not resolve the PR: keep its alerts
        if wait_status == "waiting":
            if self.was(f"resume:{task}"):
                self.mark(f"resume:{task}", "")
            return False
        if wait_status == "invalid":
            self.alerts.add(f"dependency:{task}")
            return False
        flags = "+".join(s.get("flags") or [])
        if wait_status == "ready" and blind:
            pass  # the release waits until the lead can be reached
        elif wait_status == "ready":
            if gone and self.resumed(task, owner):
                self.alerts.add(f"no-worker:{task}")
                return False
            held = ("--if", f"wait_for={wait_for}", "--if", "state=blocked")
            # Under the ledger's lock, only if the lead still waits on this task: a wait it
            # changed since this cycle read the board stands, and nothing is sent.
            if not run("ledger", "set", task, *held, "state=active", "wait_for=", "--as", "heartbeat")[0]:
                return False
            wake = (f"cos-heartbeat: dependency {wait_for} is done; cos-heartbeat set you active and cleared wait_for. "
                    f"Verify its result; if it does not unblock you, set state=blocked wait_for={wait_for} again.")
            # shortcut: a kill between the set and the send, or a failed re-park below, leaves
            # the lead active and untold; the silent chase reaches it. Upgrade to a pending-release mark.
            if not (resume(wake) if gone else self.to_lead(t, wake)):
                # The lead was not told: park it again, so the release retries next cycle.
                run("ledger", "set", task, "--if", "state=active", "--if", "wait_for=",
                    "state=blocked", f"wait_for={wait_for}", "--as", "heartbeat")
                self.alerts.add(f"no-worker:{task}")
                return False
            if gone:
                self.mark(f"resume:{task}", owner)
            # The release already asks the lead to check the PR; do not wake it
            # again for this same head and flags on the next cycle.
            if state == "OPEN" and flags:
                self.woke(pr, wake_id, t, s, "release")
            if state == "OPEN":
                self.escalate(task, pr, owner, s, wake_id)
            self.save()
            return True
        # A wake is due when the PR has work for its lead it was not woken for.
        due = not blind and state == "OPEN" and bool(flags) and self.new_wake(pr, wake_id, s)
        # Only the lead's own WAKE counts a ci round; a release's message is not one.
        ci = self.ci_round(task, pr, owner, s) if due else None
        if gone and tstate in ("active", "review", "blocked"):
            if self.resumed(task, owner):
                if solo and reminders:  # its resume line went out before these came due
                    resume("cos-heartbeat: reminders you set came due while your session was closed.")
                self.alerts.add(f"no-worker:{task}")
            elif resume(self.packet(task, s, ci) if due else solo_resume_text(pr) if solo else RESUME_TEXT):
                self.mark(f"resume:{task}", owner)
                if due:
                    self.woke(pr, wake_id, t, s, "ask" if solo else "resume")
                    self.counted(task, ci)
                self.save()
            else:
                self.alerts.add(f"no-worker:{task}")
            due = False
        elif not gone and not blind and self.was(f"resume:{task}"):
            self.mark(f"resume:{task}", "")
        # chase:<task> counts the cycles since the chase, which counts as 1.
        chased = self.was(f"chase:{task}")
        if not silent:
            if chased:
                self.mark(f"chase:{task}", "")
        elif gone or blind:
            pass
        elif activity in ("working", "waiting_input"):
            pass  # a lead at work or on a prompt is not silent: no chase, no silent:, the count holds
        elif not chased:
            if self.to_lead(t, CHASE_TEXT):
                self.mark(f"chase:{task}", 1)
                self.save()
            else:
                self.alerts.add(f"silent:{task}")
        else:
            self.mark(f"chase:{task}", int(chased) + 1)
            if int(chased) >= 3:
                self.alerts.add(f"silent:{task}")
        if state != "OPEN":
            return False
        if s["rerequest"]:
            self.rerequest(task, pr, s)
        if due and not gone:
            if self.to_lead(t, self.packet(task, s, ci)):
                self.woke(pr, wake_id, t, s, "lead")
                self.counted(task, ci)
                self.save()
            else:
                self.alerts.add(f"no-worker:{task}")
        if flags and not blind:
            # Every other session on its branch gets the packet too: not the lead (one
            # packet, not two; skipped when its address is unknown), nor the chief.
            lead_to = self.address(t["conv"]) if t.get("conv") and not gone else None
            if lead_to is not READ_FAILED and not unknown:
                self.wake_sessions(pr, t, s, {lead_to, self.chief()[1]})
        sha = s["sha"][:7]
        self.escalate(task, pr, owner, s, wake_id)
        if s["ready"]:
            if after != "-":
                pass
            elif not solo and not self.evidence(t, pr, s):
                pass  # held until cos evidence passes at this head
            elif self.was(f"{pr}:ready") != sha and not self.notify(
                    f"{task}: #{s['number']} {s['title']} {pr} is ready to merge (review {s['review']}, "
                    f"{'no checks' if s['checks']['rollup'] == 'NONE' else 'checks green'})"):
                self.alerts.add(f"pr-ready:{task}")
            else:
                if self.was(f"{pr}:ready") != sha:
                    # The chief hears it too: due marks, so a failure retries next cycle
                    # (a notice from before these marks owes nothing).
                    self.mark(f"{pr}:ready-said", f"due {sha}")
                    self.mark(f"{pr}:ready-told", f"due {sha}")
                self.mark(f"{pr}:ready", sha)
                self.save()
                # On the task, and over Reason when a chief is live.
                if self.was(f"{pr}:ready-said") == f"due {sha}" and \
                        run("ledger", "say", task, f"ready: #{s['number']} @ {sha}")[0]:
                    self.mark(f"{pr}:ready-said", sha)
                    self.save()
                chief = self.chief()[1]
                if chief and self.was(f"{pr}:ready-told") == f"due {sha}" and run(
                        REASON, "send", chief, f"cos-heartbeat {Path(LEDGER).name}: ready to merge, told the human: "
                                               f"{task} #{s['number']} {pr} @ {sha}")[0]:
                    self.mark(f"{pr}:ready-told", sha)
                    self.save()
            # Once per head: a lead that was woken but recorded no lesson is asked for them
            # before the merge closes it. The ready notice never waits on this.
            if (self.was(f"{pr}:ready") == sha and self.was(f"{pr}:lessons-asked") != sha and not solo
                    and not gone and not blind and self.was(f"{pr}:wake")):
                n = self.lessons(task)
                if n is not None and (n or self.to_lead(t, NUDGE_TEXT)):
                    self.mark(f"{pr}:lessons-asked", sha)
                    self.save()
        elif time.time() - updated >= STALLED_S and not flags and self.was(f"{pr}:stalled") != sha:
            if self.notify(f"PR {pr} has had no GitHub activity for {STALLED_S // 60} minutes: "
                           f"checks {s['checks']['rollup']}, review {s['review']}"):
                self.mark(f"{pr}:stalled", sha)
                self.save()
            else:
                self.alerts.add(f"stalled:{task}")
        return False

    @staticmethod
    def packet(task, s, ci=None):
        """The WAKE message for the task's PR, with the work in it and its ci round (ci
        from ci_round); a short one when the packet cannot be built."""
        k = ci["round"] if ci else 0
        try:
            return prstate.packet(s, k)
        except Exception:
            return (f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}\n"
                    + (prstate.round_line(k) + "\n" if k >= 2 else "")
                    + 'do: run cos pr "$LEDGER_AS" and fix what it shows; push once, then end your turn.')


HINTS = {
    "no-worker": "resume failed or its live pane has no Reason session: rex-agents resume --name <lead> to see why",
    "silent": "the chase failed or was ignored three cycles: reach it with list_team",
    "stalled": "telling the human its PR waits on review failed: request the review",
    "rerequest": "re-requesting a reviewer failed: cos pr <lead>, then request it",
    "close-failed": "cos close refused: run it to see why",
    "pr-ready": "telling the human its PR is ready failed: tell them",
    "human-wait": "the reminder to the human failed: remind them",
    "waiting": "its pane waits on a prompt: tell the human, do not answer it; cos board shows the prompt",
    "dependency": "its wait_for is missing, dropped or cyclic: repair it",
    "bad-data": "a field it reads is malformed: ledger show it and fix the field",
    "owner": "no owner field, or its lead's pane is another conversation's or not one: ledger show it",
    "unresolved": "a WAKE it was sent is still its PR's state: read the PR (cos pr <lead>) and ledger show <lead>, "
                  "then re-brief it, take it over or tell the human",
    "ci-rounds": "the same CI check failed on 3 or more of its heads in a row: read the PR (cos pr <lead>) and "
                 "ledger show <lead>, then re-brief it, take it over or tell the human",
    "evidence": "its PR is ready but cos evidence fails at the head, so the human was not told; the lead has "
                "the failing lines: check it fixes them (cos evidence <lead>), or tell the human",
    "vanished": "over half its leads left rex-agents status --all in one cycle, so none was resumed: check REX_SERVER "
                "and Rex; if they ended, rex-agents resume --name <lead>",
}


# Alerts read from a task's PR: kept while its read fails, since nothing was observed.
PR_ALERTS = ("pr-ready", "stalled", "rerequest", "close-failed", "unresolved", "ci-rounds", "evidence")


# The alerts that need a judgment, not routine work: alert_line's decision group. cos queue lists those
# that are the human's (review_queue.COVERS); evidence is the lead's to fix.
DECISION_ALERTS = ("pr-ready", "evidence", "human-wait", "waiting")


def alert_line(alerts):
    decision = [a for a in sorted(alerts) if a.split(":", 1)[0] in DECISION_ALERTS]
    ops = [a for a in sorted(alerts) if a not in decision]
    return " ".join(([f"decision: {' '.join(decision)}"] if decision else [])
                    + ([f"ops: {' '.join(ops)}"] if ops else []))


def chief_address():
    """(live, address): the live chief's Reason address (cos chief-address); without
    one, whether a chief still holds the ledger's chief.lock (live, address unknown)."""
    lookup = HERE / "chiefaddr.py"
    if lookup.exists():
        ok, out, _ = run(sys.executable, str(lookup), "lookup")
        if ok and out.strip():
            return True, out.strip()
    try:
        return lease_status(Path(LEDGER) / "chief.lock")[0], None
    except OSError:
        return False, None


def deliver(cycle, found):
    """Alerts become messages, not exits. Each alert new since it last cleared gets one
    inbox item for the chief (ledger ask --to driver) and one doorbell line: to the live
    chief over Reason, else a pop-up for the human. An alert that clears answers its item.
    heartbeat-sent.json keeps alert:<a> (its item; - when none is due, ? when the ask
    failed and is retried), rang:<a> (bell sent) and count:<a> (its occurrence, which
    keys the ask) apart, so a failed bell retries without a second item. The occurrence
    and ? are saved before the ask, so a crash between them retries the same keyed ask.
    Items go on no task (ledger ask -): an item on a task would count as the task's own
    event and hide a silent lead. An alert read from a task's PR (PR_ALERTS) whose read
    failed this cycle is kept, not cleared: nothing was observed. Delivery is at least once: a crash after
    a send and before its mark repeats that send. A lead's open item for the chief that has
    waited WAIT_S is rung once the same way (mark driver-wait:#<n>). Prints every alert's line when one is new."""
    held = {k[6:] for k in cycle.sent if k.startswith("alert:")}
    for a in sorted(held - found):
        kind, _, subject = a.partition(":")
        if kind in PR_ALERTS and subject.split("@")[0] in cycle.unread:
            continue
        n = cycle.was(f"alert:{a}")
        if n.isdigit():
            ok, out, err = run("ledger", "answer", n, "cleared", "--as", "heartbeat")
            # Someone answered it first (the chief, once it acted): it is closed all the same.
            if not ok and not re.search(r"is (answered|closed)|[Uu]nknown", out + err):
                continue  # retried next cycle
        for key in (f"alert:{a}", f"rang:{a}"):
            cycle.sent.pop(key, None)
        cycle.changed = True
    new = []
    for a in sorted(found):
        if a in held and cycle.was(f"alert:{a}") != "?":
            continue
        if a.startswith("human-wait:#") and a[12:].isdigit() and cycle.remind(int(a[12:])):
            cycle.mark(f"alert:{a}", "-")  # the human was reminded: nothing for the chief
            cycle.mark(f"rang:{a}", 1)
            continue
        if a not in held:
            new.append(a)
            cycle.mark(f"count:{a}", int(cycle.was(f"count:{a}") or 0) + 1)
            cycle.mark(f"alert:{a}", "?")  # ? (re)tries the ask, under this occurrence's key
            cycle.save()
        occurrence = cycle.was(f"count:{a}")
        note = f"{cycle.notes[a]}; " if a in cycle.notes else ""
        n = cycle.ask("-", f"{a}: {note}{HINTS.get(a.split(':')[0], '')}", "driver", f"alert:{a}#{occurrence}")
        if n is not None:
            cycle.mark(f"alert:{a}", n)
            cycle.save()
    ring = sorted(a for a in found if not cycle.was(f"rang:{a}") and cycle.was(f"alert:{a}"))
    live, chief = cycle.chief()
    if ring:
        items = " ".join(f"#{cycle.was(f'alert:{a}')}" for a in ring if cycle.was(f"alert:{a}").isdigit())
        line = f"cos-heartbeat {Path(LEDGER).name}: {alert_line(ring)}" + (f" (ledger inbox {items})" if items else "")
        to_human = f"{'the chief has no Reason address' if live else 'no chief is live'}: {alert_line(ring)}" + \
            (f"; ledger inbox {items}" if items else "")
        if (chief and run(REASON, "send", chief, line)[0]) or cycle.notify(to_human):
            for a in ring:
                cycle.mark(f"rang:{a}", 1)
            cycle.save()
    # An item left for the chief (a lead's QUESTION:, DONE:, FAILED:) that has waited
    # $COS_HUMAN_WAIT_MIN: one Reason line to a live chief, else a pop-up for the human.
    items = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--for", "driver", "--as", "heartbeat", "--json") or []
    for i in items:
        try:
            waited = since(i.get("at"))
            due = i.get("status") == "open" and i.get("to") == "driver" and i.get("from") != "heartbeat" \
                and waited >= WAIT_S and not cycle.was(f"driver-wait:#{i.get('n')}")
        except ValueError:
            continue
        if not due:
            continue
        text = str(i.get("text"))[:300]
        line = f"cos-heartbeat {Path(LEDGER).name}: #{i.get('n')} from {i.get('from')} has waited {int(waited // 60)}m in your inbox: {text}"
        to_human = f"{'the chief has no Reason address' if live else 'no chief is live'}: #{i.get('n')} from {i.get('from')} waits: {text}"
        if (chief and run(REASON, "send", chief, line)[0]) or cycle.notify(to_human):
            cycle.mark(f"driver-wait:#{i.get('n')}", 1)
            cycle.save()
    cycle.save()
    if new:
        print(alert_line(found), flush=True)


def run_cycle(cycle, *args, untracked=None):
    """One cycle and its deliveries; a bug or odd data skips it, as a failed read does.
    Its alerts; None when it did not run. With untracked, the sessions on untracked
    branches are served after it."""
    try:
        found = cycle.check(*args, untracked=untracked)
        if found is not None:
            deliver(cycle, found)
    except Exception:
        traceback.print_exc()
        return None
    if untracked and cycle.read:
        try:
            untracked.act(cycle.read)
        except Exception:
            traceback.print_exc()
    return found


def state_root():
    """The directory of the ledgers: beside $LEDGER_DIR, else
    ${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}."""
    if os.environ.get("LEDGER_DIR"):
        return os.path.dirname(os.path.realpath(os.environ["LEDGER_DIR"]))
    return os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def ledgers():
    """Every ledger (a directory with events.jsonl) under state_root(), as `cos board --all` walks them."""
    root = state_root()
    dirs = sorted(d for d in Path(root).iterdir() if d.is_dir() and not d.name.startswith(".")) \
        if Path(root).is_dir() else []
    return root, [f"{root}/{d.name}" for d in dirs if (d / "events.jsonl").exists()]


LEAD_STATUS = re.compile(r"cos \S+ \(\w+\): ")  # the Reason status Cycle.show sets on a live lead


class Untracked:
    """Live sessions on this machine on a branch whose open PR no ledger tracks (a session
    started by hand, a reviewer): each gets the WAKE packets a cos watch session gets and
    one line when the PR ends, and the human one pop-up then. Its marks and wake log live
    in <state root>/.sessions, which no ledger walk reads, and only the heartbeat holding
    .sessions/lock (taken without waiting, held for one cycle) serves them, so two
    heartbeats never send twice. A branch is read by its tree URL in the cycle's GraphQL
    call; its open PR is then watched (watch:<url>) until it ends or no session is left on it.
    shortcut: a fork's PR is matched by the session's own repo only, so a session on a
    fork never matches; read the session's upstream if forks matter."""

    def __init__(self, lease, home):
        self.lease, self.cycle = lease, Cycle(home)
        self.cycle.name = "cos"
        self.tracked, self.watched, self.keys_read, self.leads = set(), set(), [], set()

    @classmethod
    def take(cls):
        """The Untracked of this cycle, None when another heartbeat holds its lock."""
        home = Path(state_root()) / ".sessions"
        try:
            home.mkdir(parents=True, exist_ok=True)
            lease = open(home / "lock", "a+")
        except OSError as exc:
            print(f"cos-heartbeat: cannot open {home}/lock: {exc}", file=sys.stderr)
            return None
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lease.close()
            return None
        return cls(lease, home)

    def close(self):
        self.cycle.save()
        self.cycle.prune_wakes()
        self.lease.close()

    def keys(self, boards):
        """The URLs to read this cycle: each live session's untracked branch (a tree URL)
        and each watched PR. A session that is a cos lead (its Reason status) is skipped:
        its task tracks its PR. [] when who fails."""
        sessions = self.cycle.sessions()
        if sessions is None:
            return []
        pairs = set()  # (repo, branch) of every open task: its branch field and its PR's head
        for b in boards:
            for t in b.get("tasks") or []:
                f = t.get("fields") or {}
                m = prstate.URL.search(f.get("pr") or "")
                if t.get("state") in ("done", "dropped"):
                    continue
                if m:  # a task with no PR yet: its lead is skipped by its status
                    self.tracked.add(f["pr"])
                    if f.get("branch"):
                        pairs.add((f"{m[1]}/{m[2]}".lower(), f["branch"]))
        for ledger in ledgers()[1]:  # the other ledgers' open tasks, from their snapshots
            snap = prstate.load(Path(ledger) / "pr-state.json")
            for e in (snap.get("prs") or {}).values():
                url = str(e.get("task_url") or e.get("url") or "") if isinstance(e, dict) else ""
                m = prstate.URL.search(url)
                if m and (e.get("cycle") == snap.get("cycle") or e.get("read_failed")):
                    self.tracked.add(url)
                    if e.get("branch"):
                        pairs.add(((e.get("head_repo") or f"{m[1]}/{m[2]}").lower(), e["branch"]))
        keys = set()
        for x in sessions:
            if not isinstance(x, dict):
                continue
            repo, branch = str(x.get("repo") or ""), str(x.get("branch") or "")
            if LEAD_STATUS.match(str(x.get("doing") or "")):
                self.leads.add(x.get("address"))
            if (x.get("machine") != self.cycle.who.get("machine") or x.get("status") == "offline"
                    or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not branch or branch == "HEAD"
                    or LEAD_STATUS.match(str(x.get("doing") or ""))
                    or (repo.lower(), branch) in pairs):
                continue
            keys.add(f"https://github.com/{repo}/tree/{branch}")
        self.watched = {k[len("watch:"):] for k in self.cycle.sent if k.startswith("watch:")}
        self.keys_read = sorted(keys | self.watched)
        return self.keys_read

    def unwatch(self, url, ended):
        """Stop watching url; on its end, drop every mark of it too (it is never read again)."""
        for k in [k for k in self.cycle.sent if k == f"watch:{url}" or
                  (ended and k.startswith((f"{url}:", f"{url} ")))]:
            del self.cycle.sent[k]
            self.cycle.changed = True

    def act(self, read):
        """Wake, tell and pop up for each untracked PR read this cycle."""
        c, prs = self.cycle, {}
        for key in self.keys_read:  # a watched PR's own read first: the tree read lists only open ones
            s = read.get(key)
            if isinstance(s, dict) and s.get("url"):
                prs.setdefault(s["url"], s)
        for url, s in sorted(prs.items()):
            try:
                if url in self.tracked:  # a ledger took it over: its cycle serves its sessions
                    self.unwatch(url, False)
                    continue
                m = prstate.URL.search(url)
                label = f"{m[1]}/{m[2]}#{s['number']}"
                t = {"id": label, "lead": "-"}
                c.observe_all(url, s)
                if s["state"] == "OPEN":
                    if not c.on_branch(url, s):
                        self.unwatch(url, False)  # shortcut: its wake marks stay until it ends
                        continue
                    c.mark(f"watch:{url}", 1)
                    if s["flags"]:
                        c.wake_sessions(url, t, s, self.leads)
                elif s["state"] in ("MERGED", "CLOSED"):
                    told = c.tell_ended(url, s, label, set(), self.leads)
                    c.pop_ended(url, s, label)
                    if told and c.was(f"{url}:ended-popped"):  # else read again next cycle, to retry
                        self.unwatch(url, True)
            except Exception as exc:  # one odd PR must not stop the others
                print(f"cos-heartbeat: {url}: skipped, bad data: {exc!r}", file=sys.stderr)
        c.save()


def use_ledger(ledger):
    """Point this process (the cycle and every command it runs) at ledger."""
    global LEDGER
    LEDGER = ledger
    os.environ["LEDGER_DIR"] = ledger


def sent_bytes(ledger):
    """The ledger's heartbeat-sent.json as bytes; None when it cannot be read."""
    try:
        return (Path(ledger) / "heartbeat-sent.json").read_bytes()
    except OSError:
        return None


def once_all():
    """One cycle over every ledger with an open task or an open inbox item: the boards and
    workers read once, every open PR in one GraphQL call per repo owner, then each
    ledger's cycle under its own lease (heartbeat.lock), taken without waiting, so an
    overlapping run or a running `cos heartbeat` skips that ledger instead of acting
    twice. A ledger whose heartbeat-sent.json changed after that read reads its own PRs
    again under the lease. Stateless between runs but for each ledger's heartbeat-sent.json."""
    root, found = ledgers()
    boards, started = {}, int(time.time())
    for ledger in found:
        board = read_board(dict(os.environ, LEDGER_DIR=ledger))
        if board is None:
            print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: ledger read failed; skipped", file=sys.stderr)
            continue
        if open_rows(board) or any((board.get("inbox") or {}).values()):
            due = pace.skip(ledger, board, started)  # cos pace: no PR read until due
            if due:
                print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: paced: next {pace.hhmm(due)}", file=sys.stderr)
                continue
            boards[ledger] = board
    untracked = Untracked.take()
    try:
        return once_all_read(boards, untracked, started)
    finally:
        if untracked:
            untracked.close()


def once_all_read(boards, untracked, started):
    """once_all after its board reads: one PR read for every ledger and untracked branch,
    each ledger's cycle (started: the run's start, for cos pace), then the untracked sessions.
    A paced ledger's branches stay tracked through its pr-state.json snapshot (Untracked.keys)."""
    extra = []
    try:
        extra = untracked.keys(list(boards.values())) if untracked else []
    except Exception:  # odd who or snapshot data must not skip the ledgers
        traceback.print_exc()
    if not boards and not extra:
        return 0
    live = live_workers() if boards else []
    if live is None:
        print(f"cos-heartbeat: {prstate.now_iso()} rex-agents status --all failed; every ledger skipped", file=sys.stderr)
        return 1
    urls = [t["fields"]["pr"] for b in boards.values() for t in b["tasks"]
            if t.get("state") not in ("done", "dropped") and (t.get("fields") or {}).get("pr")]
    marks = {ledger: sent_bytes(ledger) for ledger in boards}  # before the PR read, checked under each lease
    read = prstate.states(urls + extra)
    who = untracked.cycle.who if untracked else None
    for ledger in boards:
        try:
            with open(Path(ledger) / "heartbeat.lock", "a+") as lease:
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: another heartbeat holds it; skipped", file=sys.stderr)
                    continue
                write_owner(lease, {"pid": os.getpid(), "ledger": ledger, "invoked_as": "cos heartbeat --once --all",
                                    "started_at": prstate.now_iso()})
                use_ledger(ledger)
                print(f"== {Path(ledger).name} {prstate.now_iso()}", flush=True)  # launchd's log has no times of its own
                # The board again, under the lease: another heartbeat may have acted since
                # the first read. PRs it now lists that were not read then read here. Marks
                # that changed since the PR read mean another heartbeat acted on this ledger
                # after it: the read may predate a wake, so this ledger reads its PRs again.
                fresh = sent_bytes(ledger) == marks[ledger]
                cycle = Cycle(who=who)
                found = run_cycle(cycle, None, read if fresh else None, live)
                # cos pace: a held alert (failed work it retries, a lead on a prompt, one kept
                # through a failed PR read) or a failed PR read makes the next run full too; a
                # human-wait the human was reminded of is done.
                if found is not None:
                    pace.ran(ledger, boards[ledger].get("head"), started, not cycle.unread and all(
                        cycle.was(k) == "-" for k in cycle.sent if k.startswith("alert:")))
        except OSError as exc:  # one bad ledger skips only itself
            print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: {exc}; skipped", file=sys.stderr)
    if untracked:
        try:
            untracked.act(read)
        except Exception:
            traceback.print_exc()
    return 0


def loop(once, handled):
    """Run cycles; --once runs one. Alerts are delivered (deliver), never an exit.
    A handled line from an older chief's re-arm counts its alerts as delivered."""
    interval = float(os.environ.get("COS_HEARTBEAT_INTERVAL") or 330)
    # SIGTERM (the lease owner's stop) unwinds, so the cycle saves what it sent.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    first = True
    while True:
        cycle = Cycle()
        if first and handled.split():
            for a in handled.split():
                if not a.endswith(":"):  # skip the decision: and ops: labels
                    cycle.mark(f"alert:{a}", cycle.was(f"alert:{a}") or "-")
                    cycle.mark(f"rang:{a}", 1)
        first = False
        untracked = Untracked.take()
        try:
            run_cycle(cycle, untracked=untracked)
        finally:
            if untracked:
                untracked.close()
        if once:
            return 0
        time.sleep(interval)


def lead_pane(t, live, reads, env=None):
    """(the live panes of t's lead launched by its owner, the records of its pane). A lead is live
    only on a pane of the conversation its task records as owner; its pane is read as act() reads
    it, only when one pane is the lead's, once per pane (reads keeps them by block). Records are
    None when it has not one pane or the read failed."""
    owner = owner_hash((t.get("fields") or {}).get("owner"))
    mine = [w for w in live if (w["name"], w["owner"]) == (t.get("lead") or t["id"], owner)]
    if len(mine) != 1:
        return mine, None
    if mine[0]["block"] not in reads:
        reads[mine[0]["block"]] = pane_records(mine[0], env)
    return mine, reads[mine[0]["block"]]


def show_board(ledger, live_read, env=None):
    """Print the board from the ledger's snapshot, refreshed first with live_read.
    For --all (env names the ledger), a ledger with no open task or no snapshot prints
    one line instead. 1 when a ledger or Rex read failed."""
    one_line = env is not None
    snap = Path(ledger) / "pr-state.json"
    board = read_board(env)
    if board is None:
        print("cos-heartbeat: ledger read failed", file=sys.stderr)
        return 1
    if live_read:
        try:
            prstate.refresh(snap, board)
        except OSError:
            print(f"cos-heartbeat: cannot write {snap}", file=sys.stderr)
            return 1
    paced = pace.board_line(ledger, time.time())
    if paced:
        print(paced)
    rows = open_rows(board)
    # A one-line ledger still names its pending asks: they outlive their tasks.
    pending = "\n" + prstate.inbox_line(board["inbox"]) if board.get("inbox") else ""
    if one_line and not rows:
        print("no open tasks" + pending)
        return 0
    if one_line and not snap.exists():
        print("no pr-state.json: its heartbeat is older than cos 0.2.0 or not running; cos board --all --live reads GitHub" + pending)
        return 0
    live = live_workers(env)
    if live is None:
        print("cos-heartbeat: Rex read failed", file=sys.stderr)
        return 1
    ids, activity, reads = [], {}, {}
    for r in rows:
        t, f = r[0], r[0].get("fields") or {}
        if f.get("kind") == "solo":
            # A solo task (cos watch) is live while its conversation's Reason session is.
            up = owner_hash(f.get("owner")) and isinstance(conversation_address(f["owner"]), str)
        else:
            mine, records = lead_pane(t, live, reads, env)
            up = bool(mine)
            if records is not None:
                state = classify(records)
                activity[t["id"]] = (f"working (no Rex status update for {HUNG_S // 60}+ min)" if state == "hung" else state,
                                     root(records).get("msg"))
        if up:
            ids.append(t["id"])
    print(prstate.board(snap, Path(ledger) / "heartbeat-sent.json", " ".join(ids), rows,
                         board.get("inbox"), activity))
    return 0


def show_all(live_read):
    """show_board for each ledger beside this one (ledgers()); 1 when any failed."""
    root, found = ledgers()
    status, sep = 0, ""
    for ledger in found:
        print(f"{sep}== {Path(ledger).name} ({ledger})")
        sep = "\n"
        status |= show_board(ledger, live_read, dict(os.environ, LEDGER_DIR=ledger))
    if not sep:
        print(f"no ledgers under {root}")
    return status


def main(argv):
    if argv[:1] == ["--board"]:
        if "--all" in argv:
            return show_all("--live" in argv)
        return show_board(LEDGER, "--live" in argv)
    if sorted(argv) == ["--all", "--once"]:
        return once_all()
    unknown = [a for a in argv if a.startswith("--") and a != "--once"]
    if unknown:
        print(f"cos heartbeat: unknown option {unknown[0]}; usage: cos heartbeat [--once] [<handled-line>] "
              "| --once --all | --owner | --board [--all] [--live]", file=sys.stderr)
        return 2
    once = argv[:1] == ["--once"]
    if once:
        argv = argv[1:]
    return loop(once, argv[0] if argv else "")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
