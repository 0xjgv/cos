"""`cos watchdog` (cos/bin/watchdog.py): each open PR task's subscribe and the PR wakes it files and rings to the
chief, and its record. The ledger is the package's own; Rex, rex-agents and Reason are stub commands, Restate's ingress
is a local HTTP stub, the lead's transcript is a file in a temp config, and the clock is patched."""
import fcntl
import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import effects  # noqa: E402
import identities  # noqa: E402
import watchdog  # noqa: E402

CHIEF = "claude-code:c0c0c0c0-2222-4333-8444-555555555555"  # the task's owner, the chief that started the lead
SID = "1ead1ead-2222-4333-8444-555555555555"
LEAD = f"claude-code:{SID}"
LEAD_AT, CHIEF_AT = "me/lead-a@m", "me/chief@m"
# Two Claude Code conversations: a chief's own process's and its parent's, which Reason cannot read
# (two_conversation_chief), or a chief's now and before its /clear (claude_chief).
NATIVE, OTHER = "c41ef000-2222-4333-8444-555555555555", "07be4000-2222-4333-8444-555555555555"
MIN = 60
# Reason: each call's verb is logged to reason.log; who runs the script on-who first while it exists, answers per
# conversation (who-<native id>) and fails for a native id listed in who-fails; send logs "<to>\t<text>", takes a second while slow exists, fails for an address or text
# listed in send-fails, and says queued for one listed in queued, else accepted.
REASON = r"""#!/bin/sh
echo "$1" >>{t}/reason.log
case "$1" in
  who) [ ! -e {t}/on-who ] || sh {t}/on-who
       grep -qxF "$CLAUDE_CODE_SESSION_ID$CODEX_THREAD_ID" {t}/who-fails 2>/dev/null && exit 1
       f="{t}/who-$CLAUDE_CODE_SESSION_ID$CODEX_THREAD_ID"
       if [ -e "$f" ]; then cat "$f"; else echo '{{"person": "the-human", "sessions": []}}'; fi ;;
  send) [ ! -e {t}/slow ] || sleep 1
        printf '%s\t%s\n' "$2" "$3" >>{t}/sent
        grep -qxF -e "$2" -e "$3" {t}/send-fails 2>/dev/null && exit 1
        if grep -qxF -e "$2" -e "$3" {t}/queued 2>/dev/null; then
          echo "→ $2: queued: last seen 5s ago; unread mail is dropped after about 23h if it stays offline"
        else
          echo "→ $2: accepted by the delivery adapter; waiting for its handoff acknowledgment"
        fi ;;
  *) exit 1 ;;
esac
"""


class Restate(BaseHTTPRequestHandler):
    """restate-server's ingress alone, as every machine but the orchestrator reaches it: PR.get answers the PR's state
    from prs (set per test, {} for one never touched) or HTTP 500 for a PR in fail; each other call is kept as
    (path, body)."""

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"null")
        path, status, data = unquote(self.path), 200, b"{}"
        url = path[len("/restate/call/PR/"):-len("/get")]
        if not (path.startswith("/restate/call/PR/") and path.endswith("/get")):
            self.server.sent.append((path, body))
        elif url in self.server.fail:
            status, data = 500, b"boom"
        else:
            data = json.dumps(self.server.prs.get(url, {})).encode()
        self.send_response(status)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text(body if body.startswith("#!") else "#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Watchdog(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t)
        bin_ = t / "bin"
        bin_.mkdir()
        # Each call's arguments are logged to ledger.log; a ledger <verb> takes 5 s first while <verb>-hangs exists;
        # ledger show fails while show-fails exists, ledger rung as many times as rung-fails holds, and ledger rung
        # answers its item first while rung-closes exists.
        stub(bin_, "ledger", f'echo "$*" >>{t}/ledger.log; [ -e {t}/"$1"-hangs ] && sleep 5; '
                             f'[ "$1" = show ] && [ -e {t}/show-fails ] && {{ echo "show refused" >&2; exit 1; }}; '
                             f'if [ "$1" = rung ] && [ -e {t}/rung-fails ]; then n=$(cat {t}/rung-fails); '
                             f'if [ "$n" -gt 1 ]; then echo $((n - 1)) >{t}/rung-fails; else rm {t}/rung-fails; fi; '
                             f'echo "rung refused" >&2; exit 1; fi; '
                             f'[ "$1" = rung ] && [ -e {t}/rung-closes ] && "$0" answer "$2" "read meanwhile" >/dev/null; '
                             f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "rex-agents", f'cat {t}/workers.json')
        # rex --autostart=false block call -s <session> -b <block> <method>: that block's <method> file.
        stub(bin_, "rex", f'[ -e {t}/$7.$8 ] && exec cat {t}/$7.$8; exit 1')
        stub(bin_, "reason-network", REASON.format(t=t))
        # The watchdog calls neither: a call is logged and fails.
        for name in ("gh", "claude"):
            stub(bin_, name, f'echo "$*" >>{t}/{name}.log; exit 1')
        self.restate = ThreadingHTTPServer(("127.0.0.1", 0), Restate)
        self.restate.prs, self.restate.sent, self.restate.fail = {}, [], set()
        threading.Thread(target=self.restate.serve_forever, daemon=True).start()
        self.addCleanup(self.restate.server_close)
        self.addCleanup(self.restate.shutdown)
        at = f"http://127.0.0.1:{self.restate.server_port}"
        env = mock.patch.dict(os.environ, {"COS_STATE": str(t / "state"), "PATH": f"{bin_}:{os.environ['PATH']}",
                                           "CLAUDE_CONFIG_DIR": str(t / "claude"), "HOME": str(t / "home"),
                                           "XDG_STATE_HOME": str(t / "xdg"),
                                           "COS_RESTATE_ADMIN": "http://127.0.0.1:9", "COS_RESTATE_INGRESS": at})
        env.start()
        self.addCleanup(env.stop)
        for k in ("LEDGER_DIR", "LEDGER_AS", "COS_LEAD_CONFIG", "CLAUDECODE", "REASON_NETWORK_AGENT",
                  "REASON_NETWORK_SESSION", *(h["env"] for h in identities.HARNESSES.values())):
            os.environ.pop(k, None)
        self.t = 1_000_000.0
        for p in (mock.patch.object(watchdog, "now", lambda: self.t),
                  mock.patch.object(effects, "REASON", str(bin_ / "reason-network"))):
            p.start()
            self.addCleanup(p.stop)
        self.dir = t / "state" / "cos-x"
        self.dir.mkdir(parents=True)
        self.ledger(("a", {}))
        (t / "workers.json").write_text(json.dumps({"workers": [
            {"name": "a", "owner": identities.owner_hash(CHIEF), "session": "s", "block": "b-a"}]}))
        self.online(SID, LEAD_AT)
        self.online("chief-1", CHIEF_AT)
        # The ledger's live chief: a Codex session in this test's own process, as its SessionStart hook records it.
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(os.getpid())], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (self.dir / "chief.json").write_text(json.dumps({"procs": [{"pid": os.getpid(), "start": start}],
                                                         "conv": "chief-1", "harness": "codex", "config": None}))
        self.log = t / "claude/projects/-wt" / f"{SID}.jsonl"
        self.log.parent.mkdir(parents=True)
        self.log.write_text("{}\n")

    def ledger(self, *tasks, asks=(), leads=None):
        """The ledger's tasks, each led by its namesake unless leads names another."""
        events = []

        def ev(kind, actor="driver", **f):
            events.append({"seq": len(events) + 1, "v": 3, "at": "2026-12-01T10:00:00Z", "actor": actor,
                           "kind": kind, **f})
        for task, fields in tasks:
            ev("new", task=task, title=f"Task {task}", lead=(leads or {}).get(task, task))
            ev("set", task=task, fields=dict({"state": "active", "owner": CHIEF, "lead_conversation": LEAD}, **fields))
        for a in asks:
            ev("ask", options=[], **a)
        (self.dir / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))

    def online(self, native, address):
        (self.tmp / f"who-{native}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def tick(self, seconds=0, argv=("--auto",)):
        self.t += seconds
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(list(argv)), 0)
        self.assertNotIn("failed", out.getvalue())
        return out.getvalue()

    def sent(self):
        f = self.tmp / "sent"
        return [tuple(line.split("\t", 1)) for line in f.read_text().splitlines()] if f.exists() else []

    def to(self):
        return [to for to, _ in self.sent()]

    def record(self):
        f = self.tmp / "state/.sessions/watchdog.json"
        return json.loads(f.read_text()) if f.exists() else {}

    def teammate_ask(self, since, lead="a"):
        """lead's `cos teammate ask` of reviewer, in flight since since in a process of its own: killing that process
        is the ask dying."""
        code = (f"import sys, time; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import waiting\n"
                f"time.time = lambda: {since!r}\n"
                f"with waiting.hold({str(self.dir)!r}, 'reviewer', {lead!r}):\n"
                "    print('held', flush=True); time.sleep(600)")
        ask = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.addCleanup(ask.stdout.close)
        self.addCleanup(ask.wait)
        self.addCleanup(ask.kill)
        self.assertEqual(ask.stdout.readline(), "held\n")
        return ask

    # Open tasks with a PR: each one's PR object lists its lead, and a wake no live session takes reaches the chief.

    PR = "https://github.com/o/r/pull/7"

    def pr_task(self, **state):
        """Task a holding PR 7, whose PR object holds state (none at all by default)."""
        self.ledger(("a", {"pr": self.PR, "worktree": str(self.tmp / "wt")}))
        self.restate.prs[self.PR] = state

    def read(self, state="OPEN", flags=(), sha="a" * 40):
        """PR.last: the poller's last read of PR 7, a minute ago."""
        return {"url": self.PR, "state": state, "sha": sha, "flags": list(flags),
                "wake_key": f"{sha}/{'+'.join(flags)}/", "read_at": iso(self.t - MIN)}

    def subscribes(self):
        return [(path, body) for path, body in self.restate.sent if path.endswith("/subscribe")]

    def inbox(self):
        out = subprocess.run(["ledger", "inbox", "--all", "--json"], capture_output=True, text=True, check=True,
                             env=dict(os.environ, LEDGER_DIR=str(self.dir))).stdout
        return [i for i in json.loads(out) if i.get("key")]

    def items(self):
        """The ledger's open inbox items that carry a key: (to, key, status)."""
        return [(i["to"], i["key"], i["status"]) for i in self.inbox()]

    def item_numbers(self):
        return [i["n"] for i in self.inbox()]

    def orphan(self, wake):
        """The key of PR 7's orphan item for wake."""
        return "orphan:" + hashlib.sha256(f"{self.PR}\n{wake}".encode()).hexdigest()[:16]

    def test_a_pr_its_pr_object_does_not_list_the_lead_of_gets_one_subscribe(self):
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "person": "me"}))
        self.pr_task()  # never read: its lead's push was not seen
        out = self.tick()
        wt = str(self.tmp / "wt")
        self.assertEqual(self.subscribes(), [(f"/restate/send/PR/{self.PR}/subscribe", {"sub": {
            "conv": LEAD, "address": LEAD_AT, "worktree": wt, "via": "ledger", "person": "me", "pane": "b-a",
            "cwd": os.path.realpath(wt)}, "take": False})])
        self.assertIn(f"cos-x/a: {self.PR} lists no entry for its lead: subscribed it", out)
        self.restate.prs[self.PR] = dict(subscribers=[{"conv": "claude-code:other"}, {"conv": LEAD}])
        self.tick(MIN)
        self.assertEqual(len(self.subscribes()), 1, "listed now: nothing more")
        self.assertEqual((self.sent(), self.items()), ([], []))

    def test_a_task_whose_pr_is_a_compare_key_gets_no_subscribe(self):
        # Nothing reads a compare key yet: its Poller would keep it, and tick, with no read to end it.
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "person": "me"}))
        self.ledger(("a", {"pr": "https://github.com/o/r/compare/main...feat#cos-x/a", "worktree": str(self.tmp / "wt")}))
        self.tick()
        self.assertEqual((self.restate.sent, self.sent(), self.items()), ([], [], []))

    def test_a_lead_listed_in_any_status_an_ended_pr_or_an_ended_task_gets_no_subscribe(self):
        for state in ({"subscribers": [{"conv": LEAD, "status": "declined"}]},
                      {"subscribers": [{"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}]},
                      {"last": self.read(state="MERGED")}, {"last": self.read(state="CLOSED")}):
            with self.subTest(state):
                self.pr_task(**state)
                self.tick(MIN)
        self.ledger(("a", {"pr": self.PR, "state": "done"}))
        self.restate.prs.clear()
        self.tick(MIN)
        self.assertEqual((self.restate.sent, self.sent(), self.items()), ([], [], []))

    def test_a_missed_wake_files_one_item_for_the_chief_and_rings_it_once_per_wake_key(self):
        missed = "b" * 40 + "/conflict/"
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[gone],
                     missed={"key": missed, "packet": "WAKE conflict"})
        self.tick()
        self.assertEqual(self.items(), [("driver", self.orphan(missed), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])
        text = self.sent()[0][1]
        for part in (self.PR, "needs conflict", f"wake {missed}", "cos-x/a", f"claude --resume {SID}", f"cos watch {self.PR} --take"):
            self.assertIn(part, text)
        self.tick(MIN)
        n = self.item_numbers()[0]
        subprocess.run(["ledger", "answer", str(n), "on it"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([], [CHIEF_AT]), "answered, that key is not filed or rung again")
        again = "c" * 40 + "/conflict/"
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="c" * 40), subscribers=[gone],
                                         missed={"key": again, "packet": "WAKE conflict"})
        self.tick(MIN)
        self.assertEqual(self.items()[-1], ("driver", self.orphan(again), "open"))
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])
        self.assertEqual(self.restate.sent, [])

    def test_a_missed_wake_is_not_filed_while_its_lead_waits_on_a_teammate(self):
        missed = "b" * 40 + "/conflict/"
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[gone],
                     missed={"key": missed, "packet": "WAKE conflict"})
        ask = self.teammate_ask(self.t - 10 * MIN)
        self.tick()
        self.assertEqual((self.items(), self.sent()), ([], []))
        ask.send_signal(signal.SIGKILL)
        ask.wait()
        self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(missed), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_task_with_no_lead_is_not_silenced_by_the_wait_of_a_lead_named_like_it(self):
        # The task a is the chief's own; a, login's lead, asks the reviewer.
        missed = "b" * 40 + "/conflict/"
        self.ledger(("login", {}), ("a", {"lead": "", "lead_conversation": "", "pr": self.PR}), leads={"login": "a"})
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="b" * 40),
                                         subscribers=[{"conv": CHIEF, "status": "offline", "via": "watch"}],
                                         missed={"key": missed, "packet": "WAKE conflict"})
        self.teammate_ask(self.t - 10 * MIN)
        dry = self.tick(argv=())
        self.assertIn(f"cos-x/a: {self.PR} needs conflict and no session can take its wake: would file it", dry)
        self.tick()
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))

    def test_a_flagged_pr_whose_lead_has_no_live_pane_goes_to_the_chief(self):
        last = self.read(flags=("review-threads",))
        # Delivered to its lead before it died: the key stays delivered, so the PR never sets missed.
        self.pr_task(last=last, subscribers=[{"conv": LEAD}], delivered={last["wake_key"]: LEAD})
        self.tick()
        self.assertEqual(self.sent(), [], "its lead's pane is live")
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(last["wake_key"]), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn("needs review-threads", self.sent()[0][1])
        self.tick(MIN)
        self.restate.prs[self.PR] = dict(last=self.read(sha="d" * 40), subscribers=[{"conv": LEAD}])
        self.tick(MIN)
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT]), "told once; a PR with no flags needs no one")

    def test_a_ready_pr_whose_lead_has_no_live_pane_goes_to_the_chief_once_per_head(self):
        ready = dict(self.read(), ready=True)
        self.pr_task(last=ready, subscribers=[{"conv": LEAD}])
        self.tick()
        self.assertEqual(self.sent(), [], "its lead's pane is live")
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(ready["wake_key"]), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn(f"{self.PR} is ready to merge and its lead has no live pane", self.sent()[0][1])
        self.tick(MIN)
        self.assertEqual(self.to(), [CHIEF_AT], "once per head")

    def test_a_task_with_no_lead_is_the_chiefs_and_never_reads_as_a_gone_lead(self):
        # The chief's own task (ledger new with no --lead): no lead, no lead conversation, no pane of its own. The
        # rex-agents record of a former lead named after it stays, and is not its lead.
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        former = self.tmp / "xdg/rex-agents/workers" / identities.owner_hash(CHIEF) / "a.json"
        former.parent.mkdir(parents=True)
        former.write_text(json.dumps({"kind": "claude", "id": SID}))
        mine = {"lead": "", "lead_conversation": ""}
        self.ledger(("a", mine))
        self.assertEqual((self.tick(), self.sent()), ("", []), "no PR: no lead to watch")
        self.ledger(("a", dict(mine, pr=self.PR)))
        watch = {"conv": CHIEF, "status": "active", "via": "watch"}
        self.restate.prs[self.PR] = dict(last=dict(self.read(), ready=True), subscribers=[watch])
        self.tick(MIN)
        self.assertEqual((self.items(), self.sent(), self.subscribes()), ([], [], []), "ready: no lead to be gone")
        missed = "b" * 40 + "/conflict/"
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="b" * 40),
                                         subscribers=[dict(watch, status="offline")],
                                         missed={"key": missed, "packet": "WAKE conflict"})
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))
        self.assertEqual(self.sent()[0][1], f"cos watchdog: {self.PR} needs conflict and no session can take its wake "
                                            f"(task cos-x/a, wake {missed}). Take the PR: cos watch {self.PR} --take.")

    def test_a_wake_another_active_subscriber_owns_is_no_orphan(self):
        last, other = self.read(flags=("conflict",)), {"conv": "codex:other", "status": "active"}
        self.pr_task(last=last, owner="codex:other", subscribers=[{"conv": LEAD}, other])
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))  # its lead's pane is gone
        self.tick()
        self.assertEqual((self.sent(), self.items()), ([], []), "another session holds the wake")
        self.restate.prs[self.PR] = dict(last=last, owner="codex:other",
                                         subscribers=[{"conv": LEAD}, dict(other, status="offline")])
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(last["wake_key"]), "open")], [CHIEF_AT]))

    def test_two_wake_keys_on_one_head_file_one_item_each(self):
        sha, gone = "b" * 40, {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        threads = sha + "/review-threads/" + ",".join(f"thread-{i}" for i in range(20))  # past 128 characters
        self.pr_task()
        for wake in (threads + ",x", threads + ",y"):
            self.restate.prs[self.PR] = dict(last=self.read(flags=("review-threads",), sha=sha),
                                             subscribers=[gone], missed={"key": wake, "packet": "WAKE review-threads"})
            self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(threads + ",x"), "open"),
                                        ("driver", self.orphan(threads + ",y"), "open")])
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])
        self.assertIn(f"wake {threads},y", self.sent()[1][1])

    def test_a_ring_reason_fails_is_tried_again_while_its_item_is_open(self):
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}

        def missed(sha):
            self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha=sha), subscribers=[gone],
                                             missed={"key": f"{sha}/conflict/", "packet": "WAKE conflict"})
        self.pr_task()
        missed("b" * 40)
        (self.tmp / "send-fails").write_text(CHIEF_AT + "\n")
        self.assertIn("its chief unknown, tried again next pass", self.tick())
        (self.tmp / "send-fails").unlink()
        self.assertIn("told its chief", self.tick(MIN))
        self.tick(MIN)
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT, CHIEF_AT]), "one item; rung until delivered")
        missed("c" * 40)
        (self.tmp / "send-fails").write_text(CHIEF_AT + "\n")
        self.tick(MIN)
        n = self.item_numbers()[-1]
        subprocess.run(["ledger", "answer", str(n), "on it"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        (self.tmp / "send-fails").unlink()
        self.tick(MIN)
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT] * 3), "answered: not filed or rung again")

    def test_a_ring_is_unreachable_only_when_each_chief_conversation_is(self):
        self.two_conversation_chief()  # NATIVE first, then OTHER, which Reason cannot read
        self.online(NATIVE, CHIEF_AT)
        (self.tmp / "queued").write_text(CHIEF_AT + "\n")
        wake = self.missed()
        self.assertIn("its chief unknown, tried again next pass", self.tick())
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(wake), "open")], [CHIEF_AT]))
        self.assertNotIn("told", self.record().get("cos-x/a", {}), "one unknown, the other queued: rung again")
        (self.tmp / "queued").unlink()
        self.assertIn("told its chief", self.tick(MIN))
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT, CHIEF_AT]))
        self.assertEqual(self.record()["cos-x/a"], {"told": self.orphan(wake)})

    def test_an_orphan_ring_to_a_conversation_the_chief_leaves_during_its_lookup_is_unknown_and_rung_again(self):
        # Reason finds chief-1 live, and meanwhile chief.json comes to name chief-2, at an address of its own.
        self.chief_moves_on_who()
        wake = self.missed()
        self.assertIn("its chief unknown, tried again next pass", self.tick())
        self.assertEqual((self.items(), self.sent()), ([("driver", self.orphan(wake), "open")], []))
        self.assertNotIn("told", self.record().get("cos-x/a", {}))
        self.assertIn("told its chief", self.tick(MIN))
        self.assertEqual((self.to(), self.record()["cos-x/a"]), (["me/chief-2@m"], {"told": self.orphan(wake)}))

    def test_an_orphan_ring_whose_chief_moves_during_a_lookup_that_finds_no_address_is_unknown_and_rung_again(self):
        # Reason finds no address for chief-1, and meanwhile chief.json comes to name chief-2, at an address of its own.
        self.chief_moves_on_who()
        (self.tmp / "who-chief-1").unlink()
        wake = self.missed()
        self.assertIn("its chief unknown, tried again next pass", self.tick())
        self.assertEqual((self.items(), self.sent()), ([("driver", self.orphan(wake), "open")], []))
        self.assertNotIn("told", self.record().get("cos-x/a", {}))
        self.assertIn("told its chief", self.tick(MIN))
        self.assertEqual((self.to(), self.record()["cos-x/a"]), (["me/chief-2@m"], {"told": self.orphan(wake)}))

    def chief_moves_on_who(self, once=False):
        """chief.json comes to name chief-2, at an address of its own, at each Reason who, or with once at the first
        only."""
        rec = json.loads((self.dir / "chief.json").read_text())
        moved = self.tmp / "moved.json"
        moved.write_text(json.dumps(dict(rec, conv="chief-2")))
        move = f"cp '{moved}' '{self.dir / 'chief.json'}'"
        (self.tmp / "on-who").write_text(f"[ -e '{self.tmp}/moved' ] || {{ {move}; touch '{self.tmp}/moved'; }}\n"
                                         if once else move + "\n")
        self.online("chief-2", "me/chief-2@m")

    def test_the_pr_pass_needs_only_the_ingress(self):
        # Every machine but the orchestrator: no admin API (COS_RESTATE_ADMIN is a closed port here), only the ingress.
        missed = "b" * 40 + "/conflict/"
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[{"conv": LEAD}],
                     missed={"key": missed, "packet": "WAKE conflict"})
        self.tick()
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))

    def test_a_pr_read_that_fails_prints_one_line_and_the_other_tasks_run(self):
        missed, other = "b" * 40 + "/conflict/", "https://github.com/o/r/pull/8"
        self.ledger(("p", {"pr": other}), ("a", {"pr": self.PR}))
        self.restate.fail.add(other)
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[{"conv": LEAD}],
                                         missed={"key": missed, "packet": "WAKE conflict"})
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        lines = [line for line in out.getvalue().splitlines() if "failed" in line]
        self.assertEqual(len(lines), 1, out.getvalue())
        self.assertTrue(lines[0].startswith("cos-x/p: PR check failed: Error: POST "), lines[0])
        self.assertIn("HTTP 500", lines[0])
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))

    def test_an_unreachable_restate_skips_each_pr_task_with_one_line(self):
        self.restate.shutdown()
        self.restate.server_close()
        self.ledger(("a", {}), ("p", {"pr": self.PR}))
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        lines = [line for line in out.getvalue().splitlines() if "failed" in line]
        self.assertEqual(len(lines), 1, out.getvalue())
        self.assertTrue(lines[0].startswith("cos-x/p: PR check failed: Error: POST "), lines[0])
        self.assertEqual(self.to(), [], "a task with no PR gets nothing")

    def test_cos_watchdog_prints_the_pr_follow_up_and_writes_and_sends_nothing(self):
        self.pr_task()
        out = self.tick(argv=())
        self.assertIn(f"cos-x/a: {self.PR} lists no entry for its lead: would subscribe it", out)
        self.pr_task(last=self.read(flags=("conflict",)), subscribers=[{"conv": LEAD}],
                     missed={"key": "k/conflict/", "packet": "WAKE conflict"})
        out = self.tick(argv=())
        self.assertIn(f"cos-x/a: {self.PR} needs conflict and no session can take its wake: "
                      "would file it for its chief and ring it", out)
        self.assertEqual((self.restate.sent, self.sent(), self.items()), ([], [], []))

    # Pending rings: an item filed with --ring (cos tell's) whose ring reached no chief is rung again, once.

    def cos(self, *args, ledger=None):
        """`cos <args>` from lead a's shell, in ledger (cos-x by default), outside any repo: its output."""
        code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; "
                f"sys.exit(cli.main({list(args)!r}))")
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=self.tmp, env=dict(
            os.environ, LEDGER_DIR=str(ledger or self.dir), LEDGER_AS="a", CLAUDE_CODE_SESSION_ID=SID,
            REASON_NETWORK=str(self.tmp / "bin/reason-network")))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        return got.stdout

    def tell(self, message, ledger=None):
        """`cos tell` from lead a's shell, in ledger (cos-x by default): its output."""
        return self.cos("tell", message, ledger=ledger)

    def rings(self):
        """(n, ring) of each open inbox item."""
        out = subprocess.run(["ledger", "inbox", "--all", "--json"], capture_output=True, text=True, check=True,
                             env=dict(os.environ, LEDGER_DIR=str(self.dir))).stdout
        return [(i["n"], i["ring"]) for i in json.loads(out)]

    def answer(self, n):
        subprocess.run(["ledger", "answer", str(n), "read it"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(self.dir)))

    def calls(self, name):
        f = self.tmp / name
        return f.read_text().splitlines() if f.exists() else []

    def waits_while_its_chief_has_no_address(self, file_item):
        """Runs file_item, a cos tell or cos flag that files #3 in cos-x while cos-x's chief, a Claude Code one whose
        registry names NATIVE, has no Reason address, its conversation before a /clear (OTHER, chief.json's previous)
        and cos-y's chief live at addresses of their own: no pass marks it rung or sends anything. Then NATIVE comes
        online at an address of its own, and the next pass sends it once, there; its text."""
        other = self.tmp / "state/cos-y"
        other.mkdir()
        (other / "events.jsonl").write_text("")
        (other / "chief.json").write_text(json.dumps(dict(json.loads((self.dir / "chief.json").read_text()),
                                                          conv="chief-y")))
        self.claude_chief(NATIVE, previous=OTHER)
        self.online(OTHER, "me/chief-0@m")
        self.online("chief-y", "me/chief-y@m")
        self.assertEqual(file_item(), "filed #3 in cos-x; no live chief reached, so the next cos watchdog --auto pass "
                                      "that reads this ledger rings its chief\n")
        for _ in range(2):
            self.assertEqual(self.tick(MIN), "cos-x: inbox #3: no live chief reached, rung again next pass\n")
        self.assertEqual((self.sent(), self.rings()), ([], [(3, "pending")]))
        self.online(NATIVE, "me/chief-2@m")
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual(self.tick(MIN), "")
        self.assertEqual((self.to(), self.rings()), (["me/chief-2@m"], [(3, "rung")]))
        return self.sent()[0][1]

    def test_a_tell_is_never_rung_or_sent_while_its_chief_has_no_address_and_is_rung_once_at_its_new_one(self):
        self.assertEqual(self.waits_while_its_chief_has_no_address(lambda: self.tell("DONE: x")),
                         "a: DONE: x (inbox #3)")

    def test_a_flag_is_never_rung_or_sent_while_its_chief_has_no_address_and_is_rung_once_at_its_new_one(self):
        text = self.waits_while_its_chief_has_no_address(lambda: self.cos("flag", "cos-x", "x breaks"))
        self.assertTrue(text.startswith("FLAG from ") and text.endswith(": x breaks (inbox #3)"), text)

    def test_an_item_rung_at_tell_time_or_answered_before_a_chief_is_reached_is_never_rung_again(self):
        self.assertEqual(self.tell("DONE: x"), "filed #3 in cos-x; rang its chief\n")
        (self.tmp / "who-chief-1").unlink()
        self.assertIn("filed #5 in cos-x; no live chief reached", self.tell("QUESTION: y?"))
        self.answer(5)
        self.online("chief-1", CHIEF_AT)
        self.assertEqual(self.tick() + self.tick(MIN), "")
        # A ring that read the inbox before the answer finds the item closed under its lock.
        self.assertEqual(watchdog.review_queue.ring_item(str(self.dir), 5),
                         ("skipped", "not rung: #5 is answered"))
        self.assertEqual(self.sent(), [(CHIEF_AT, "a: DONE: x (inbox #3)")])

    def test_a_ring_sends_the_text_its_read_under_the_lock_gives_not_the_passs_earlier_read(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        real = watchdog.open_items
        with mock.patch.object(watchdog, "open_items", lambda ledger: [dict(i, text="read before the lock")
                                                                        for i in real(ledger)]):
            self.assertEqual(self.tick(), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual((self.sent(), self.rings()), ([(CHIEF_AT, "a: DONE: x (inbox #3)")], [(3, "rung")]))

    def test_two_rings_of_one_item_at_once_send_it_once(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        (self.tmp / "slow").touch()  # a second per send: with no lock both rings would read the ring pending
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import review_queue; "
                f"print(review_queue.ring_item({str(self.dir)!r}, 3)[0])")
        env = dict(os.environ, REASON_NETWORK=str(self.tmp / "bin/reason-network"))
        both = [subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env)
                for _ in range(2)]
        self.assertEqual(sorted(p.communicate(timeout=60)[0] for p in both), ["rung\n", "skipped\n"])
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_ring_whose_ledger_read_or_rung_fails_says_so_with_its_cause_and_the_next_pass_rings_again(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)

        def tick():
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(watchdog.main(["--auto"]), 0)
            return out.getvalue()
        (self.tmp / "show-fails").touch()
        self.assertEqual(tick(), "cos-x: inbox #3: ledger show #3 failed: show refused, rung again next pass\n")
        self.assertEqual(self.sent(), [])
        (self.tmp / "show-fails").unlink()
        (self.tmp / "rung-fails").write_text("2\n")  # its retry fails too
        self.assertEqual(tick(), "cos-x: inbox #3: rang its chief, but ledger rung 3 failed: rung refused, rung again "
                                 "next pass\n")
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual(self.tick(MIN), "")
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])

    def test_a_ledger_rung_that_fails_once_runs_again_and_the_item_is_rung_with_one_send(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        (self.tmp / "rung-fails").write_text("1\n")
        self.assertEqual(self.tick(), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual((self.tick(MIN), self.to(), self.rings()), ("", [CHIEF_AT], [(3, "rung")]))
        self.assertEqual([c for c in self.calls("ledger.log") if c.startswith("rung")], ["rung 3 --as cos --json"] * 2)

    def test_an_undelivered_answer_is_never_rung_here_whatever_its_ring(self):
        # cos decide and cos queue deliver a decision: item to its asker; the chief is live, so a ring would reach it.
        subprocess.run(["ledger", "ask", "-", "reply", "--as", "human", "--to", "driver", "--key", "decision:r",
                        "--ring"], check=True, capture_output=True, env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        self.assertEqual(self.rings(), [(3, "pending")])
        self.assertEqual((self.tick(), self.sent(), self.rings()), ("", [], [(3, "pending")]))

    def test_an_item_its_ring_reads_under_the_lock_as_an_undelivered_answer_is_never_sent(self):
        # The pass read #3 as lead a's tell; under the lock it reads as the human's decision: item for lead a, which
        # cos decide delivers (the ledger's name came to reach another ledger between the two reads, say).
        subprocess.run(["ledger", "ask", "-", "your answer", "--as", "human", "--to", "a", "--key", "decision:r",
                        "--ring"], check=True, capture_output=True, env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        real = watchdog.open_items
        with mock.patch.object(watchdog, "open_items", lambda ledger: [dict(i, key=None, text="a: DONE: x", **{
                "from": "a", "to": "driver"}) for i in real(ledger)]):
            self.assertEqual(self.tick(), "cos-x: inbox #3: not rung: it is an answer cos decide delivers to its asker\n")
        self.assertEqual((self.sent(), self.rings()), ([], [(3, "pending")]))

    def test_a_flag_keyed_decision_is_rung_once_its_chief_is_reachable(self):
        # Only the human files cos decide's decision: items; another's key that starts so is its own.
        (self.tmp / "who-chief-1").unlink()
        self.assertIn("filed #3 in cos-x; no live chief reached",
                      self.cos("flag", "cos-x", "ship it", "--key", "decision:ship"))
        self.online("chief-1", CHIEF_AT)
        self.assertEqual(self.tick(), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual((self.to(), self.rings()), ([CHIEF_AT], [(3, "rung")]))

    def test_an_item_answered_between_its_send_and_its_rung_counts_as_rung(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        (self.tmp / "rung-closes").touch()
        self.assertEqual(self.tick(), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual((self.tick(MIN), self.to(), self.rings()), ("", [CHIEF_AT], []))

    def test_a_pass_over_open_items_with_no_ring_pending_makes_no_call_for_them(self):
        self.tell("DONE: x")  # rung at once
        subprocess.run(["ledger", "ask", "-", "plain", "--to", "driver"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        (self.tmp / "who-chief-1").unlink()
        self.tell("QUESTION: y?")
        self.answer(6)
        self.assertEqual([ring for _, ring in self.rings()], ["rung", None])
        for name in ("ledger.log", "reason.log"):
            (self.tmp / name).unlink()
        self.assertEqual(self.tick(), "")
        self.assertEqual([self.calls(name) for name in ("ledger.log", "reason.log", "gh.log", "claude.log")],
                         [["board --all --json", "inbox --all --json"], [], [], []])

    def test_cos_watchdog_prints_each_pending_ring_and_sends_nothing(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        self.assertEqual(self.tick(argv=()), "cos-x: inbox #3: its ring is pending: would ring its chief\n")
        self.assertEqual((self.sent(), self.rings()), ([], [(3, "pending")]))

    def test_an_offline_chief_costs_one_reason_lookup_per_ledger_per_pass(self):
        (self.tmp / "who-chief-1").unlink()
        for message in ("DONE: x", "QUESTION: y?", "DONE: z"):
            self.tell(message)
        (self.tmp / "reason.log").unlink()
        self.assertEqual(self.tick(), "cos-x: inbox #3: no live chief reached, rung again next pass\n"
                                      "cos-x: inbox #4, #5: rung next pass, as #3 is\n")
        self.assertEqual(self.calls("reason.log"), ["who"])
        self.assertEqual(self.rings(), [(3, "pending"), (4, "pending"), (5, "pending")])
        self.online("chief-1", CHIEF_AT)
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\ncos-x: inbox #4: rang its chief\n"
                                         "cos-x: inbox #5: rang its chief\n")
        self.assertEqual(self.to(), [CHIEF_AT] * 3)
        self.assertEqual(watchdog.review_queue.ring_item(str(self.dir), 3),
                         ("skipped", "its chief was rung with it already"))

    def test_a_ledger_whose_deliver_lock_is_held_waits_for_the_next_pass_and_holds_up_no_other_ledger(self):
        (self.tmp / "who-chief-1").unlink()
        other = self.tmp / "state/cos-y"  # after cos-x, so a pass that waited on cos-x would hold it up
        other.mkdir()
        # cos-y's own chief, at its own address.
        (other / "chief.json").write_text(json.dumps(dict(json.loads((self.dir / "chief.json").read_text()),
                                                          conv="chief-y")))
        self.tell("DONE: x")
        self.tell("QUESTION: y?")
        self.tell("DONE: z", ledger=other)
        self.online("chief-1", CHIEF_AT)
        self.online("chief-y", "me/chief-y@m")
        held = open(self.dir / "deliver.lock", "a")  # its own open file, so flock refuses this process's next one
        self.addCleanup(held.close)
        fcntl.flock(held, fcntl.LOCK_EX)
        # Let go in any case, so a pass that waits on the lock ends and fails the test rather than hang it.
        release = threading.Timer(15, fcntl.flock, (held, fcntl.LOCK_UN))
        release.start()
        self.addCleanup(release.cancel)
        began = time.monotonic()
        out = self.tick()
        self.assertLess(time.monotonic() - began, 10, out)
        self.assertEqual(out, "cos-x: inbox #3: its ledger's deliver.lock is held, rung again next pass\n"
                              "cos-x: inbox #4: rung next pass, as #3 is\n"
                              "cos-y: inbox #1: rang its chief\n")
        self.assertEqual(self.sent(), [("me/chief-y@m", "a: DONE: z (inbox #1)")])
        fcntl.flock(held, fcntl.LOCK_UN)
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\ncos-x: inbox #4: rang its chief\n")
        self.assertEqual(self.to(), ["me/chief-y@m", CHIEF_AT, CHIEF_AT])

    def test_a_chief_reason_cannot_read_costs_one_lookup_per_pass_and_its_ledgers_other_items_wait(self):
        (self.tmp / "who-fails").write_text("chief-1\n")
        self.assertEqual(self.tell("DONE: x"), "filed #3 in cos-x; Reason could not be read, so its chief was not "
                                               "reached, so the next cos watchdog --auto pass that reads this "
                                               "ledger rings its chief\n")
        self.tell("QUESTION: y?")
        self.tell("DONE: z")
        (self.tmp / "reason.log").unlink()
        self.assertEqual(self.tick(), "cos-x: inbox #3: Reason could not be read, so its chief was not reached, rung "
                                      "again next pass\ncos-x: inbox #4, #5: rung next pass, as #3 is\n")
        self.assertEqual(self.calls("reason.log"), ["who"])
        self.assertEqual((self.sent(), self.rings()), ([], [(3, "pending"), (4, "pending"), (5, "pending")]))
        (self.tmp / "who-fails").unlink()
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\ncos-x: inbox #4: rang its chief\n"
                                         "cos-x: inbox #5: rang its chief\n")
        self.assertEqual(self.to(), [CHIEF_AT] * 3)

    def one_send_misses(self, fails, line):
        """Reason's send of #3 alone fails (send-fails) or is only queued (queued): it prints line, and #4 still rings
        in that pass."""
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.tell("QUESTION: y?")
        self.online("chief-1", CHIEF_AT)
        (self.tmp / fails).write_text("a: DONE: x (inbox #3)\n")
        with redirect_stdout(io.StringIO()) as out:  # not tick, which refuses any line that says failed
            self.assertEqual(watchdog.main(["--auto"]), 0)
        self.assertEqual(out.getvalue(), f"cos-x: inbox #3: {line}, rung again next pass\n"
                                         "cos-x: inbox #4: rang its chief\n")
        self.assertEqual((self.to(), self.rings()), ([CHIEF_AT] * 2, [(3, "pending"), (4, "rung")]))
        (self.tmp / fails).unlink()
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\n")

    def test_a_send_reason_fails_for_one_item_holds_up_no_other(self):
        self.one_send_misses("send-fails", "Reason failed, so whether its chief got it is unknown")

    def test_a_send_reason_only_queues_for_one_item_holds_up_no_other(self):
        self.one_send_misses("queued", "its chief went offline as it was rung (queued)")

    def test_a_chief_that_moves_during_one_items_lookup_holds_up_no_other(self):
        # During #3's lookup chief.json comes to name chief-2, already live at its own address: #3 is not sent, and #4
        # rings chief-2 in the same pass.
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.tell("QUESTION: y?")
        self.online("chief-1", CHIEF_AT)
        self.chief_moves_on_who(once=True)
        self.assertEqual(self.tick(), "cos-x: inbox #3: its chief moved as it was rung, before any send, rung again "
                                      "next pass\ncos-x: inbox #4: rang its chief\n")
        self.assertEqual((self.sent(), self.rings()), ([("me/chief-2@m", "a: QUESTION: y? (inbox #4)")],
                                                       [(3, "pending"), (4, "rung")]))
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual(self.to(), ["me/chief-2@m"] * 2)

    def proc(self, pid):
        """pid as a chief.json process: its pid and the start ps gives it."""
        return {"pid": pid, "start": subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True,
                                                    text=True, env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()}

    def registry(self, pid, conv):
        """Claude Code's registry entry for its process pid, which runs conv, started now (after pid's process)."""
        (self.tmp / "claude/sessions").mkdir(parents=True, exist_ok=True)
        (self.tmp / f"claude/sessions/{pid}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": conv, "startedAt": int(time.time() * 1000)}))

    def claude_chief(self, conv, previous):
        """The ledger's chief as a Claude Code one in this test's own process, whose registry names conv, and whose
        chief.json keeps previous, its conversation before a /clear."""
        self.registry(os.getpid(), conv)
        rec = json.loads((self.dir / "chief.json").read_text())
        (self.dir / "chief.json").write_text(json.dumps(dict(rec, harness="claude", conv=conv, previous=previous,
                                                             procs=[self.proc(os.getpid())])))

    def two_conversation_chief(self):
        """The ledger's chief as a Claude Code one of two processes: this test's own, whose registry names NATIVE, then
        its parent, whose registry names OTHER, which Reason cannot read (who-fails)."""
        procs = [self.proc(os.getpid()), self.proc(os.getppid())]
        for p, conv in zip(procs, (NATIVE, OTHER)):
            self.registry(p["pid"], conv)
        rec = json.loads((self.dir / "chief.json").read_text())
        (self.dir / "chief.json").write_text(json.dumps(dict(rec, harness="claude", conv=NATIVE, procs=procs)))
        (self.tmp / "who-fails").write_text(OTHER + "\n")

    def test_a_send_reason_queued_beside_a_conversation_it_cannot_read_holds_up_no_other_item(self):
        self.two_conversation_chief()
        self.tell("DONE: x")
        self.tell("QUESTION: y?")
        self.online(NATIVE, CHIEF_AT)
        (self.tmp / "queued").write_text("a: DONE: x (inbox #3)\n")
        self.assertEqual(self.tick(), "cos-x: inbox #3: its chief went offline as it was rung (queued), rung again "
                                      "next pass\ncos-x: inbox #4: rang its chief\n")
        self.assertEqual((self.to(), self.rings()), ([CHIEF_AT] * 2, [(3, "pending"), (4, "rung")]))

    def test_a_ledger_call_of_a_ring_that_hangs_is_cut_off_and_rung_again(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        real = subprocess.run

        def run(command, **kw):  # a ring's bound on its ledger calls, cut here to half a second
            if tuple(command[:2]) in (("ledger", "show"), ("ledger", "rung")) and kw.get("timeout"):
                kw["timeout"] = 0.5
            return real(command, **kw)
        with mock.patch.object(subprocess, "run", run):
            for verb, line, sent in (
                    ("show", "ledger show #3 failed: Command '('ledger', 'show', '#3', '--json', '--as', 'cos')' timed "
                             "out after 0.5 seconds", []),
                    ("rung", "rang its chief, but ledger rung 3 failed: Command '('ledger', 'rung', '3', '--as', "
                             "'cos', '--json')' timed out after 0.5 seconds", [CHIEF_AT])):
                with self.subTest(verb):
                    (self.tmp / f"{verb}-hangs").touch()
                    self.assertEqual(watchdog.review_queue.ring_item(str(self.dir), 3),
                                     ("failed", line))
                    (self.tmp / f"{verb}-hangs").unlink()
                    self.assertEqual((self.to(), self.rings()), (sent, [(3, "pending")]))
        self.assertEqual(self.tick(), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual(self.to(), [CHIEF_AT] * 2)

    def test_an_orphan_ring_reason_only_queued_is_unreachable_and_not_rung_again(self):
        (self.tmp / "queued").write_text(CHIEF_AT + "\n")
        wake = self.missed()
        self.assertIn("its chief not reached", self.tick())
        self.assertEqual(self.record()["cos-x/a"], {"told": self.orphan(wake)})
        (self.tmp / "queued").unlink()
        self.assertEqual((self.tick(MIN), self.to()), ("", [CHIEF_AT]))

    def test_a_ring_that_raises_costs_its_item_a_line_and_the_next_item_still_rings(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.tell("QUESTION: y?")
        self.online("chief-1", CHIEF_AT)
        real = watchdog.review_queue.ring_item

        def boom(ledger, n, wait=True):
            if n == 3:
                raise OSError("no lock")
            return real(ledger, n, wait)
        with mock.patch.object(watchdog.review_queue, "ring_item", boom), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        self.assertEqual(out.getvalue(), "cos-x: inbox #3: ring failed, rung again next pass: OSError: no lock\n"
                                         "cos-x: inbox #4: rang its chief\n")
        self.assertEqual(self.rings(), [(3, "pending"), (4, "rung")])

    def rex_down(self, argv):
        """(exit, stdout, last stderr line) of a pass whose rex-agents status fails."""
        (self.tmp / "workers.json").unlink(missing_ok=True)  # the rex-agents stub's cat fails
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = watchdog.main(argv)
        return code, out.getvalue(), err.getvalue().splitlines()[-1]

    def test_pending_rings_still_run_from_the_inbox_alone_when_rex_agents_cannot_be_read(self):
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        # A record a full pass would prune: its task is on no board.
        record = self.tmp / "state/.sessions/watchdog.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"cos-x/gone": {"told": "orphan:0"}}))
        before = record.read_bytes()
        (self.tmp / "ledger.log").unlink()
        failed = "cos watchdog: rex-agents status --all failed"
        self.assertEqual(self.rex_down([]), (1, "cos-x: inbox #3: its ring is pending: would ring its chief\n", failed))
        self.assertEqual(self.rex_down(["--auto"]), (1, "cos-x: inbox #3: rang its chief\n", failed))
        # No board read: each pass reads the inbox, and the ring its item.
        self.assertEqual(self.calls("ledger.log"), ["inbox --all --json", "inbox --all --json",
                                                    "show #3 --json --as cos", "rung 3 --as cos --json"])
        self.assertEqual((self.rings(), record.read_bytes()), ([(3, "rung")], before))

    def test_a_ledger_whose_rings_raise_while_rex_agents_cannot_be_read_holds_up_no_other(self):
        other = self.tmp / "state/cos-y"
        other.mkdir()
        # cos-y's own chief, offline when its lead tells it, then at its own address.
        (other / "chief.json").write_text(json.dumps(dict(json.loads((self.dir / "chief.json").read_text()),
                                                          conv="chief-y")))
        self.tell("DONE: z", ledger=other)
        self.online("chief-y", "me/chief-y@m")
        real = watchdog.open_items

        def items(ledger):
            if Path(ledger).name == "cos-x":
                raise OSError("boom")
            return real(ledger)
        with mock.patch.object(watchdog, "open_items", items):
            self.assertEqual(self.rex_down(["--auto"])[:2], (1, "cos-x: cos watchdog's rings failed: OSError: boom\n"
                                                                "cos-y: inbox #1: rang its chief\n"))
        self.assertEqual(self.sent(), [("me/chief-y@m", "a: DONE: z (inbox #1)")])

    def test_an_entry_gone_while_the_state_root_is_scanned_holds_up_no_ledger(self):
        # cos-a, before cos-x, goes once the scan's is_dir has read it as a folder and before it is read again.
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        gone, real = self.tmp / "state/cos-a", Path.is_dir
        gone.mkdir()

        def is_dir(path, *args, **kw):
            found = real(path, *args, **kw)
            if found and path == gone:
                gone.rmdir()
            return found
        with mock.patch.object(Path, "is_dir", is_dir):
            self.assertEqual(self.tick(), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual((gone.exists(), self.to(), self.rings()), (False, [CHIEF_AT], [(3, "rung")]))

    def test_a_link_to_a_ledger_retargeted_right_after_a_rings_send_moves_neither_the_item_nor_its_rung(self):
        # cos-x is a link to disk/a, the ledger; disk/b holds a pending #3 of its own. Right after the send, cos-x comes
        # to name disk/b.
        a, b = self.tmp / "disk/a", self.tmp / "disk/b"
        b.mkdir(parents=True)
        self.dir.rename(a)
        self.dir.symlink_to(a)
        shutil.copy(a / "events.jsonl", b / "events.jsonl")
        subprocess.run(["ledger", "ask", "-", "b's own", "--to", "driver", "--ring"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(b)))
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)
        real = effects.run

        def run(*command, **kw):
            got = real(*command, **kw)
            if command[1:2] == ("send",):
                self.dir.unlink()
                self.dir.symlink_to(b)
            return got
        with mock.patch.object(effects, "run", run):
            self.assertEqual(self.tick(), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual(os.readlink(self.dir), str(b))
        rings = [[(i["n"], i["text"], i["ring"]) for i in json.loads(subprocess.run(
            ["ledger", "inbox", "--all", "--json"], check=True, capture_output=True, text=True,
            env=dict(os.environ, LEDGER_DIR=str(d))).stdout)] for d in (a, b)]
        self.assertEqual(rings, [[(3, "a: DONE: x", "rung")], [(3, "b's own", "pending")]])
        self.assertEqual(self.sent(), [(CHIEF_AT, "a: DONE: x (inbox #3)")])

    # Its record: a told mark goes with its task or its ledger, and an older cos's entry loads.

    def missed(self):
        """Task a's PR 7 holding a missed conflict wake, which the pass files and rings."""
        wake = "b" * 40 + "/conflict/"
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[{"conv": LEAD}],
                     missed={"key": wake, "packet": "WAKE conflict"})
        return wake

    def test_an_ended_task_drops_its_record(self):
        wake = self.missed()
        self.tick()
        self.assertEqual(self.record()["cos-x/a"], {"told": self.orphan(wake)})
        self.ledger(("a", {"pr": self.PR, "state": "done"}))
        self.tick(MIN)
        self.assertNotIn("cos-x/a", self.record())

    def test_a_ledger_that_is_gone_drops_its_records(self):
        self.missed()
        self.tick()
        self.assertIn("cos-x/a", self.record())
        shutil.rmtree(self.dir)
        self.tick(MIN)
        self.assertEqual(self.record(), {})

    def test_a_record_holding_an_older_cos_quiet_lead_entry_loads_and_its_told_mark_works(self):
        old = {"gen": LEAD, "nudged": True, "incident": {"kind": "quiet", "rung": "chief", "opened": self.t - MIN,
                                                         "delivered": self.t - MIN, "evidence": "has read busy"}}
        (self.tmp / "state/.sessions").mkdir(parents=True)
        (self.tmp / "state/.sessions/watchdog.json").write_text(json.dumps({"cos-x/a": old}))
        wake = self.missed()
        self.tick()
        self.assertEqual(self.record()["cos-x/a"], dict(old, told=self.orphan(wake)))
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(wake), "open")], [CHIEF_AT]))
        self.tick(MIN)
        self.assertEqual(self.to(), [CHIEF_AT], "rung once per wake key")

    def test_bad_usage(self):
        for argv in (["--bogus"], ["--auto", "--auto"], ["x"]):
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(watchdog.main(argv), 2, argv)
            self.assertEqual(err.getvalue(), "usage: cos watchdog [--auto]\n")
        self.assertEqual(self.sent(), [])


if __name__ == "__main__":
    unittest.main()
