"""cos heartbeat's cycle and board; cos-heartbeat documents what they do.

  heartbeat.py [--once] [<handled-line>]   the loop (run by cos-heartbeat under its lease)
  heartbeat.py --board [--all] [--live]    the board

One cycle reads the ledger board and inbox, the Rex worker panes, every open PR
(prstate.states: one GraphQL call per repo owner), `reason-network who` at most
once, and heartbeat-sent.json once. It saves heartbeat-sent.json atomically right
after each send or resume that marks it (a SIGKILL must not repeat a WAKE or a
pop-up), and once at the end for the marks of pure checks. Runs under the system
python3 (3.9); stdlib only.
"""

import json
import os
import re
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

import prstate

HERE = Path(__file__).resolve().parent
LEDGER = os.environ.get("LEDGER_DIR") or "."
REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


SILENT_S = minutes("COS_SILENT_MIN", 90)
STALLED_S = minutes("COS_STALLED_MIN", 120)
WAIT_S = minutes("COS_HUMAN_WAIT_MIN", 60)
RESUME_TEXT = ('Your pane ended and cos-heartbeat reopened this conversation. Check your worktree, your PR '
               '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
CHASE_TEXT = (f"cos-heartbeat: no ledger event from you for {SILENT_S // 60} minutes. Record where you are with "
              'ledger say "$LEDGER_AS" "<status>"; do not answer this message.')
NOT_FOUND = re.compile(r'session target "[^"]+" not found')


def run(*command, env=None):
    """(ok, stdout, stderr) of a command run with no stdin."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
    except OSError as exc:
        return False, "", str(exc)
    return done.returncode == 0, done.stdout, done.stderr


def read_json(check, *command, env=None):
    """The command's JSON output when it succeeds and check holds on it, else None."""
    ok, out, _ = run(*command, env=env)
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
    """{name} of every rex-agents worker pane, labeled rex-agents:<driver>:<name>[:group],
    in every Rex session; a session that closes mid-read is skipped, as rex-agents does.
    None when a Rex read fails.
    shortcut: any driver's pane with the lead's name counts, so two chiefs' leads sharing
    a name read as one; scope by driver if lead names ever collide."""
    sessions = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                         "rex", "--autostart=false", "ls", "--json", env=env)
    if sessions is None:
        return None
    names = set()
    for s in sessions["sessions"]:
        ok, out, err = run("rex", "--autostart=false", "block", "ls", "-s", str(s.get("session_id")), "--json", env=env)
        if not ok:
            if NOT_FOUND.search(out + err):
                continue
            return None
        try:
            labels = [b.get("label") or "" for b in json.loads(out)["blocks"]]
            names.update((label.split(":") + [""] * 3)[2] for label in labels if label.startswith("rex-agents:"))
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
    return names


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


def latest(sessions):
    """The session with the greatest since, the last of equals (jq max_by)."""
    return max(reversed(sessions), key=lambda s: s.get("since") or 0) if sessions else None


class Cycle:
    """One heartbeat cycle: what it read, what it sent, what it marks."""

    def __init__(self):
        self.sent_path = Path(LEDGER) / "heartbeat-sent.json"
        self.sent = prstate.load(self.sent_path)
        self.changed = False
        self.who = None
        self.alerts = set()
        self.inbox, self.live = [], set()

    def was(self, key):
        v = self.sent.get(key)
        return "" if v is None or v is False else str(v)

    def mark(self, key, value):
        if self.sent.get(key) != str(value):
            self.sent[key] = str(value)
            self.changed = True

    def woke(self, pr, key):
        """Record the wake, so the same (sha, flags, threads) never wakes twice."""
        self.mark(f"{pr}:wake", key)
        self.mark(f"{pr}:woken-at", int(time.time()))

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
        me = next((s.get("address") for s in self.sessions() or [] if s.get("is_me")), None)
        if not me:
            return False
        return run(REASON, "send", "--notify", me.split("/")[0], f"{Path(LEDGER).name or 'cos'} {text}")[0]

    def to_lead(self, lead, text):
        """Send text to the lead's live session on this machine, named <lead>, else
        <lead>-<n> (Reason renames a reopened session)."""
        sessions = self.sessions() or []
        here = next((s.get("machine") for s in sessions if s.get("is_me")), None)
        live = [s for s in sessions if here and s.get("machine") == here and s.get("status") != "offline"]
        to = latest([s for s in live if s.get("name") == lead]) or \
            latest([s for s in live if re.fullmatch(re.escape(lead) + r"-[0-9]+", str(s.get("name")))])
        return bool(to and to.get("address")) and run(REASON, "send", to["address"], text)[0]

    def remind(self, n):
        """Pop inbox item n up on the human's screen."""
        text = next((i.get("text") for i in self.inbox if i.get("n") == n), None)
        return text not in (None, False) and self.notify(f"#{n} waits on you: {text}")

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

    def check(self):
        """The cycle's alerts; None when a ledger, Rex or snapshot write failed."""
        board = read_board()
        if board is None:
            return None
        self.inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--for", "human", "--json")
        if self.inbox is None:
            return None
        self.live = live_workers()
        if self.live is None:
            return None
        snap_path = Path(LEDGER) / "pr-state.json"
        try:
            snap = prstate.refresh(snap_path, board)
        except OSError as exc:
            print(f"cos-heartbeat: cannot write {snap_path}: {exc}", file=sys.stderr)
            return None
        for i in self.inbox:
            try:
                if i.get("status") == "open" and i.get("to") == "human" and since(i.get("at")) >= WAIT_S:
                    self.alerts.add(f"human-wait:#{i.get('n')}")
            except ValueError as exc:
                self.bad(f"#{i.get('n')}", exc)
        released = []
        try:
            for t, after, wait_for, wait_status in open_rows(board):
                # Bad data in one task (a timestamp, a snapshot entry) skips only that task.
                try:
                    if self.act(t, after, wait_for, wait_status, snap):
                        released.append(t["id"])
                except Exception as exc:
                    self.bad(t.get("id"), exc)
        finally:
            # Each send saved its marks at once; this saves the checks', also on SIGTERM.
            saved = self.save()
        if not saved:
            # The release would repeat each cycle unmarked: tell the chief.
            self.alerts.update(f"dependency:{task}" for task in released)
        return self.alerts

    def bad(self, what, exc):
        print(f"cos-heartbeat: {what}: skipped, bad data: {exc!r}", file=sys.stderr)
        self.alerts.add(f"bad-data:{what}")

    def act(self, t, after, wait_for, wait_status, snap):
        """Act on one open task, adding its alerts. True when its dependency release went out."""
        task, lead, tstate = t["id"], t.get("lead") or t["id"], t.get("state")
        silent = tstate == "active" and since(t.get("updated")) >= SILENT_S
        pr = (t.get("fields") or {}).get("pr") or ""
        s = (snap["prs"].get(task) or {}) if pr else {}
        updated = prstate.epoch(s.get("updated_at") or "")
        if s.get("cycle") != snap["cycle"] or updated is None:
            s = {}  # its read failed this cycle
        state = s.get("state") or ""
        if state in ("MERGED", "CLOSED"):
            ok, out, _ = run("cos", "close", task)
            if ok:
                self.notify(out.rstrip("\n"))
            else:
                self.alerts.add(f"close-failed:{task}")
            return False
        gone = lead not in self.live
        if wait_status == "waiting":
            for key in (f"wait:{task}", f"resume:{task}"):
                if self.was(key):
                    self.mark(key, "")
            return False
        if wait_status == "invalid":
            self.alerts.add(f"dependency:{task}")
            return False
        flags = "+".join(s.get("flags") or [])
        if wait_status == "ready":
            if gone:
                if self.was(f"resume:{task}"):
                    self.alerts.add(f"no-worker:{task}")
                    return False
            else:
                if self.was(f"resume:{task}"):
                    self.mark(f"resume:{task}", "")
                if self.was(f"wait:{task}") == wait_for:
                    pending = int(self.was(f"wait-chase:{task}") or 1)
                    self.mark(f"wait-chase:{task}", pending + 1)
                    if pending >= 3:
                        self.alerts.add(f"dependency:{task}")
                    return False
            wake = (f"cos-heartbeat: dependency {wait_for} is done. Recheck your current wait and its evidence. "
                    f'If still waiting on {wait_for}, run ledger set "$LEDGER_AS" state=active wait_for=, '
                    'then check your worktree and your PR (cos pr "$LEDGER_AS").')
            if not (run("rex-agents", "resume", "--name", lead, "--task", wake)[0] if gone
                    else self.to_lead(lead, wake)):
                self.alerts.add(f"no-worker:{task}")
                return False
            self.mark(f"wait:{task}", wait_for)
            self.mark(f"wait-chase:{task}", 1)
            if gone:
                self.mark(f"resume:{task}", 1)
            # The release already asks the lead to check the PR; do not wake it
            # again for this same head and flags on the next cycle.
            if state == "OPEN" and flags:
                self.woke(pr, s["wake_key"])
            self.save()
            return True
        if self.was(f"wait:{task}"):
            self.mark(f"wait:{task}", "")
        # A wake is due when the PR has work for its lead it was not woken for.
        due = state == "OPEN" and bool(flags) and self.was(f"{pr}:wake") != s["wake_key"]
        if gone and tstate in ("active", "review", "blocked"):
            if self.was(f"resume:{task}"):
                self.alerts.add(f"no-worker:{task}")
            elif run("rex-agents", "resume", "--name", lead, "--task", self.packet(task, s) if due else RESUME_TEXT)[0]:
                self.mark(f"resume:{task}", 1)
                if due:
                    self.woke(pr, s["wake_key"])
                self.save()
            else:
                self.alerts.add(f"no-worker:{task}")
            due = False
        elif not gone and self.was(f"resume:{task}"):
            self.mark(f"resume:{task}", "")
        # chase:<task> counts the cycles since the chase, which counts as 1.
        chased = self.was(f"chase:{task}")
        if not silent:
            if chased:
                self.mark(f"chase:{task}", "")
        elif gone:
            pass
        elif not chased:
            if self.to_lead(lead, CHASE_TEXT):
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
            if self.to_lead(lead, self.packet(task, s)):
                self.woke(pr, s["wake_key"])
                self.save()
            else:
                self.alerts.add(f"no-worker:{task}")
        sha = s["sha"][:7]
        if s["ready"]:
            if after != "-" or self.was(f"{pr}:ready") == sha:
                pass
            elif self.notify(f"{task}: #{s['number']} {s['title']} {pr} is ready to merge "
                             f"(review {s['review']}, checks green)"):
                self.mark(f"{pr}:ready", sha)
                self.save()
            else:
                self.alerts.add(f"pr-ready:{task}")
        elif time.time() - updated >= STALLED_S and not flags and self.was(f"{pr}:stalled") != sha:
            if self.notify(f"PR {pr} has had no GitHub activity for {STALLED_S // 60} minutes: "
                           f"checks {s['checks']['rollup']}, review {s['review']}"):
                self.mark(f"{pr}:stalled", sha)
                self.save()
            else:
                self.alerts.add(f"stalled:{task}")
        return False

    @staticmethod
    def packet(task, s):
        """The WAKE message for the task's PR, with the work in it; a short one when
        the packet cannot be built."""
        try:
            return prstate.packet(s)
        except Exception:
            return (f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}\n"
                    'do: run cos pr "$LEDGER_AS" and fix what it shows; push once, then end your turn.')


def loop(once, handled):
    """Run cycles until an alert outside the handled line; print it and return."""
    interval = float(os.environ.get("COS_HEARTBEAT_INTERVAL") or 300)
    handled = set(handled.split())
    # SIGTERM (the lease owner's stop) unwinds, so the cycle saves what it sent.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    while True:
        cycle = Cycle()
        try:
            found = cycle.check()
        except Exception:  # a bug or odd data skips the cycle, as a failed read does
            traceback.print_exc()
            found = None
        if found is not None:
            kept, new = set(), False
            for alert in sorted(found):
                if alert in handled:
                    kept.add(alert)
                elif alert.startswith("human-wait:#") and alert[12:].isdigit() and cycle.remind(int(alert[12:])):
                    kept.add(alert)
                else:
                    new = True
            if new:
                decision = [a for a in sorted(found) if a.startswith(("pr-ready:", "human-wait:"))]
                ops = [a for a in sorted(found) if a not in decision]
                print(" ".join(([f"decision: {' '.join(decision)}"] if decision else [])
                               + ([f"ops: {' '.join(ops)}"] if ops else [])))
                return 0
            handled = kept
        if once:
            return 0
        time.sleep(interval)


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
    rows = open_rows(board)
    if one_line and not rows:
        print("no open tasks")
        return 0
    if one_line and not snap.exists():
        print("no pr-state.json: its heartbeat is older than cos 0.2.0 or not running; cos board --all --live reads GitHub")
        return 0
    live = live_workers(env)
    if live is None:
        print("cos-heartbeat: Rex read failed", file=sys.stderr)
        return 1
    print(prstate.board(snap, Path(ledger) / "heartbeat-sent.json", " ".join(sorted(live)), rows))
    return 0


def show_all(live_read):
    """show_board for each ledger (a directory with events.jsonl) beside this one; 1 when any failed."""
    root = os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")
    if os.environ.get("LEDGER_DIR"):
        root = os.path.dirname(os.path.realpath(os.environ["LEDGER_DIR"]))
    dirs = sorted(d for d in Path(root).iterdir() if d.is_dir() and not d.name.startswith(".")) \
        if Path(root).is_dir() else []
    status, sep = 0, ""
    for d in dirs:
        if not (d / "events.jsonl").exists():
            continue
        ledger = f"{root}/{d.name}"
        print(f"{sep}== {d.name} ({ledger})")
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
    once = argv[:1] == ["--once"]
    if once:
        argv = argv[1:]
    return loop(once, argv[0] if argv else "")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
