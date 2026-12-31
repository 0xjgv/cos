"""`cos watchdog` (cos/bin/watchdog.py): each open PR task's subscribe and the PR wakes it files and rings to the
chief, and its record. The ledger is the package's own; Rex, rex-agents and Reason are stub commands, wakes.db is the
test's own under its scratch state root, the lead's transcript is a file in a temp config, and the clock is patched."""
import fcntl
import hashlib
import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import effects  # noqa: E402
import identities  # noqa: E402
import rules  # noqa: E402
import stubs  # noqa: E402
import wakes  # noqa: E402
import watchdog  # noqa: E402

CHIEF = "claude-code:c0c0c0c0-2222-4333-8444-555555555555"  # the task's owner, the chief that started the lead
SID = "1ead1ead-2222-4333-8444-555555555555"
LEAD = f"claude-code:{SID}"
LEAD_AT, CHIEF_AT = "me/lead-a@m", "me/chief@m"
# A Claude Code chief's conversation now and before its /clear.
NATIVE, OTHER = "c41ef000-2222-4333-8444-555555555555", "07be4000-2222-4333-8444-555555555555"
MIN = 60
# Reason: each call's verb is logged to reason.log; who answers per conversation (who-<native id>) and fails for a
# native id listed in who-fails; send takes a second while slow exists, logs "<to>\t<text>", fails for an address
# listed in send-fails, and says queued for one listed in queued, else accepted.
REASON = r"""#!/bin/sh
t=${0%/bin/*}
echo "$1" >>"$t/reason.log"
case "$1" in
  who) grep -qxF "$CLAUDE_CODE_SESSION_ID$CODEX_THREAD_ID" "$t/who-fails" 2>/dev/null && exit 1
       f="$t/who-$CLAUDE_CODE_SESSION_ID$CODEX_THREAD_ID"
       if [ -e "$f" ]; then cat "$f"; else echo '{"person": "the-human", "sessions": []}'; fi ;;
  send) [ ! -e "$t/slow" ] || sleep 1
        printf '%s\t%s\n' "$2" "$3" >>"$t/sent"
        grep -qxF "$2" "$t/send-fails" 2>/dev/null && exit 1
        if grep -qxF "$2" "$t/queued" 2>/dev/null; then
          echo "→ $2: queued: last seen 5s ago; unread mail is dropped after about 23h if it stays offline"
        else
          echo "→ $2: accepted by the delivery adapter; waiting for its handoff acknowledgment"
        fi ;;
  *) exit 1 ;;
esac
"""


def stub(folder, name, body):
    stubs.link(Path(folder) / name, body if body.startswith("#!") else "#!/bin/sh\n" + body + "\n")


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Watchdog(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t)
        bin_ = t / "bin"
        bin_.mkdir()
        # Each call's arguments are logged to ledger.log; ledger show fails while show-fails exists, ledger rung
        # fails once while rung-fails exists, and answers its item first while rung-closes exists.
        stub(bin_, "ledger", f't=${{0%/bin/*}}; echo "$*" >>"$t/ledger.log"; '
                             f'[ "$1" = show ] && [ -e "$t/show-fails" ] && {{ echo "show refused" >&2; exit 1; }}; '
                             f'[ "$1" = rung ] && [ -e "$t/rung-fails" ] && {{ rm "$t/rung-fails"; '
                             f'echo "rung refused" >&2; exit 1; }}; '
                             f'[ "$1" = rung ] && [ -e "$t/rung-closes" ] && "$0" answer "$2" "read meanwhile" >/dev/null; '
                             f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "rex-agents", 't=${0%/bin/*}; cat "$t/workers.json"')
        # rex --autostart=false block call -s <session> -b <block> <method>: that block's <method> file.
        stub(bin_, "rex", 't=${0%/bin/*}; [ -e "$t/$7.$8" ] && exec cat "$t/$7.$8"; exit 1')
        stub(bin_, "reason-network", REASON)
        # The watchdog calls neither: a call is logged and fails.
        for name in ("gh", "claude"):
            stub(bin_, name, f't=${{0%/bin/*}}; echo "$*" >>"$t/{name}.log"; exit 1')
        env = mock.patch.dict(os.environ, {"COS_STATE": str(t / "state"), "PATH": f"{bin_}:{os.environ['PATH']}",
                                           "CLAUDE_CONFIG_DIR": str(t / "claude"), "HOME": str(t / "home"),
                                           "XDG_STATE_HOME": str(t / "xdg")})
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

    # Open tasks with a PR: each one's PR doc lists its lead, and a wake no live session takes reaches the chief.

    PR = "https://github.com/o/r/pull/7"

    def pr_task(self, **state):
        """Task a holding PR 7, whose PR doc holds state (none at all by default)."""
        self.ledger(("a", {"pr": self.PR, "worktree": str(self.tmp / "wt")}))
        self.put(**state)

    def put(self, url=PR, **state):
        """url's PR doc in wakes.db holds state alone (no row when state is empty)."""
        with wakes.write() as tx:
            tx.put("PR", url, state)

    def docs(self):
        return wakes.read()

    def read(self, state="OPEN", flags=(), sha="a" * 40):
        """The PR doc's last: the loop's last read of PR 7, a minute ago."""
        return {"url": self.PR, "state": state, "sha": sha, "flags": list(flags),
                "wake_key": f"{sha}/{'+'.join(flags)}/", "read_at": iso(self.t - MIN)}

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
        doc = self.docs()[("PR", self.PR)]
        entry, = doc["subscribers"]
        self.assertEqual(entry, dict(wakes.DEFAULTS, conv=LEAD, address=LEAD_AT, worktree=wt, via="ledger", pane="b-a",
                                     cwd=os.path.realpath(wt), since=entry["since"]))
        self.assertEqual(doc["due"], 0, "the loop reads the PR at its next pass")
        self.assertIn(f"cos-x/a: {self.PR} lists no entry for its lead: subscribed it", out)
        listed = [dict(wakes.DEFAULTS, conv="claude-code:other"), dict(wakes.DEFAULTS, conv=LEAD)]
        self.put(subscribers=listed)
        self.assertNotIn("subscribed it", self.tick(MIN))
        self.assertEqual(self.docs()[("PR", self.PR)], {"subscribers": listed}, "listed now: nothing more")
        self.assertEqual((self.sent(), self.items()), ([], []))

    def pushed(self, conv=LEAD, branch="feat", **state):
        """Task a on branch feat, whose PR 7's doc holds state, and conv's push of branch on that branch's doc."""
        self.ledger(("a", {"pr": self.PR, "branch": "feat", "worktree": str(self.tmp / "wt")}))
        self.put(**state)
        wakes.push("o/r", branch, {"conv": conv, "via": "push", "push": {"sha": "a" * 40, "at": int(self.t)}}, now=self.t)

    def vias(self):
        return {s["conv"]: s["via"] for s in wakes.subscribers(self.docs().get(("PR", self.PR), {}))}

    def test_a_lead_whose_push_is_on_its_branchs_doc_is_left_to_the_wakes_pass(self):
        other = dict(wakes.DEFAULTS, conv="claude-code:other", status="offline")
        missed = {"key": "b" * 40 + "/conflict/", "packet": "WAKE conflict"}
        flagged = dict(self.read(flags=("conflict",), sha="b" * 40), branch="read")
        # The PR never read (the task names its branch), then read on another branch than the task's and flagged, its
        # wake missed.
        for branch, state in (("feat", {}), ("read", {"last": flagged, "missed": missed, "subscribers": [other]})):
            with self.subTest(branch):
                self.pushed(branch=branch, **state)
                before = self.docs()
                self.assertEqual((self.tick(argv=()), self.tick()), ("", ""))
                self.assertEqual((self.docs(), self.items(), self.sent()), (before, [], []))
        self.pushed()
        facts = {"state": "OPEN", "number": 7, "url": self.PR, "branch": "feat", "sha": "a" * 40, "head_repo": "o/r"}
        self.assertTrue(wakes.tick(lambda: self.t, github=lambda keys: ({wakes.tree("o/r feat"): facts}, {})))
        self.assertEqual(self.vias(), {LEAD: "push"})
        self.assertEqual(self.tick(MIN), "")

    def test_a_lead_no_read_moves_off_its_branchs_doc_is_subscribed_after_two_reads(self):
        self.pushed()  # its PR merged before any read, say: a branch's read finds open PRs alone
        self.tick()
        self.tick(watchdog.WAIT_S - 1)
        self.assertEqual(self.vias(), {})
        self.assertIn(f"{self.PR} lists no entry for its lead: subscribed it", self.tick(1))
        self.assertEqual(self.vias(), {LEAD: "ledger"})

    def test_a_push_of_another_conversation_or_another_branch_leaves_the_lead_to_be_subscribed(self):
        for push in ({"conv": "claude-code:other"}, {"branch": "other"}):
            with self.subTest(push):
                self.pushed(**push)
                self.assertIn(f"{self.PR} lists no entry for its lead: subscribed it", self.tick())
                self.assertEqual(self.vias(), {LEAD: "ledger"})
                with wakes.write() as tx:
                    tx.put("Branch", "o/r feat", {})
                    tx.put("Branch", "o/r other", {})

    def test_a_task_whose_pr_is_a_compare_key_gets_no_subscribe(self):
        # Nothing reads a compare key yet: its Poller would keep it, and tick, with no read to end it.
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "person": "me"}))
        self.ledger(("a", {"pr": "https://github.com/o/r/compare/main...feat#cos-x/a", "worktree": str(self.tmp / "wt")}))
        self.tick()
        self.assertEqual((self.docs(), self.sent(), self.items()), ({}, [], []))

    def test_a_lead_listed_in_any_status_an_ended_pr_or_an_ended_task_gets_no_subscribe(self):
        for state in ({"subscribers": [{"conv": LEAD, "status": "declined"}]},
                      {"subscribers": [{"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}]},
                      {"last": self.read(state="MERGED")}, {"last": self.read(state="CLOSED")}):
            with self.subTest(state):
                self.pr_task(**state)
                self.tick(MIN)
                self.assertEqual(self.docs(), {("PR", self.PR): state})
        self.ledger(("a", {"pr": self.PR, "state": "done"}))
        self.put()
        self.tick(MIN)
        self.assertEqual((self.docs(), self.sent(), self.items()), ({}, [], []))

    def test_a_missed_wake_files_one_item_for_the_chief_and_rings_it_once_per_wake_key(self):
        missed = "b" * 40 + "/conflict/"
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[gone],
                     missed={"key": missed, "packet": "WAKE conflict"})
        self.tick()
        self.assertEqual(self.items(), [("driver", self.orphan(missed), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])
        text = self.sent()[0][1]
        self.assertEqual(text, f"cos watchdog: {self.PR} needs conflict and no session can take its wake (task cos-x/a, wake "
                               f"{missed}). Steer or reopen its lead (cos revive; by hand: cd {shlex.quote(str(self.tmp / 'wt'))} && claude "
                               f"--resume {SID}), or take it: cos watch <url> --take.")
        self.tick(MIN)
        n = self.item_numbers()[0]
        subprocess.run(["ledger", "answer", str(n), "on it"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([], [CHIEF_AT]), "answered, that key is not filed or rung again")
        again = "c" * 40 + "/conflict/"
        state = dict(last=self.read(flags=("conflict",), sha="c" * 40), subscribers=[gone],
                     missed={"key": again, "packet": "WAKE conflict"})
        self.put(**state)
        self.tick(MIN)
        self.assertEqual(self.items()[-1], ("driver", self.orphan(again), "open"))
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])
        self.assertEqual(self.docs(), {("PR", self.PR): state}, "an offline lead is listed: no subscribe")

    def test_a_missed_wake_on_offer_to_a_session_is_filed_only_once_the_offer_is_over(self):
        missed = {"key": "b" * 40 + "/conflict/", "packet": "WAKE conflict"}
        doc = dict(last=self.read(flags=("conflict",), sha="b" * 40), missed=missed,
                   subscribers=[{"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}},
                                {"conv": CHIEF, "status": "active", "via": "watch"}])
        self.pr_task(**doc, pending={"key": missed["key"], "to": CHIEF, "at": iso(self.t), "gen": "g", "phase": "offered",
                                     "tried": []})
        self.tick()
        self.assertEqual((self.items(), self.sent()), ([], []))
        self.put(**doc)
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed["key"]), "open")], [CHIEF_AT]))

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
        self.put(last=self.read(flags=("conflict",), sha="b" * 40),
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
        self.put(last=self.read(sha="d" * 40), subscribers=[{"conv": LEAD}])
        self.tick(MIN)
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT]), "told once; a PR with no flags needs no one")

    def test_a_kind_a_rule_drops_files_nothing_and_the_kinds_left_are_filed_alone(self):
        wake_key = "{}/conflict+review-threads/T1/{}".format("a" * 40, "b" * 40)
        last = dict(self.read(flags=("conflict", "review-threads")), threads=[{"id": "T1", "seen": ""}], comments=[],
                    base_sha="b" * 40, wake_key=wake_key)
        self.pr_task(last=last, subscribers=[{"conv": LEAD}], missed={"key": wake_key, "packet": "WAKE"})
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))

        def rule(kinds):
            with wakes.editing(*rules.ROW) as doc:
                rules.put(doc, "o/r", "kinds", {"value": kinds, "expires": iso(self.t + 60 * MIN), "by": "shell",
                                                "at": iso(self.t)}, self.t)
        rule("-conflict,-review-threads")
        self.tick()
        self.assertEqual((self.items(), self.sent()), ([], []))
        rule("-review-threads")
        self.tick(MIN)
        left = "{}/conflict//{}".format("a" * 40, "b" * 40)
        self.assertEqual(self.items(), [("driver", self.orphan(left), "open")])
        self.assertIn("needs conflict and its lead has no live pane", self.sent()[0][1])
        self.tick(60 * MIN)
        self.assertEqual([key for _, key, _ in self.items()], [self.orphan(left), self.orphan(wake_key)],
                         "the rule's end files the missed wake")

    def test_a_paused_pr_files_and_rings_nothing_and_goes_to_the_chief_once_after_the_pause(self):
        last = self.read(flags=("conflict",))
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))

        def pause(value, seconds=None):
            with wakes.editing(*rules.ROW) as doc:
                rules.put(doc, "o/r", "pause", {"value": value, "expires": iso(self.t + seconds) if seconds else None,
                                                "by": "shell", "at": iso(self.t)} if value else None, self.t)
        pause("on", 10 * MIN)
        self.pr_task(last=last)
        self.assertIn("lists no entry for its lead: subscribed it", self.tick())
        self.assertNotIn("would file it", self.tick(MIN, argv=()))
        self.tick(MIN)
        self.assertEqual((self.items(), self.sent()), ([], []))
        self.tick(8 * MIN)
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(last["wake_key"]), "open")], [CHIEF_AT]))

    def test_a_pause_set_while_the_ledger_is_read_files_and_rings_nothing(self):
        self.pr_task(last=self.read(flags=("conflict",)), subscribers=[{"conv": LEAD}])
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))

        def paused(check, *command, read=effects.read_json, **more):
            if command[:2] == ("ledger", "show"):
                with wakes.editing(*rules.ROW) as doc:
                    rules.put(doc, "*", "pause", {"value": "on", "expires": None, "by": "shell", "at": iso(self.t)}, self.t)
            return read(check, *command, **more)
        with mock.patch.object(effects, "read_json", paused):
            self.tick()
        self.assertEqual((self.items(), self.sent()), ([], []))

    def lead_pane_gone(self, last):
        """A pass over PR 7 read as last, its lead subscribed with no live pane: (its items, the rings it sent)."""
        self.pr_task(last=last, subscribers=[{"conv": LEAD}])
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        self.tick()
        return self.items(), self.to()

    def test_a_pr_only_ready_to_merge_whose_lead_has_no_live_pane_files_and_rings_nothing(self):
        # It waits in cos queue for the human.
        self.assertEqual(self.lead_pane_gone(dict(self.read(), ready=True)), ([], []))

    def test_a_flagged_pr_not_ready_whose_lead_has_no_live_pane_files_one_item_and_rings(self):
        last = dict(self.read(flags=("conflict",)), ready=False)
        self.assertEqual(self.lead_pane_gone(last), ([("driver", self.orphan(last["wake_key"]), "open")], [CHIEF_AT]))

    def missed_older_head(self, last):
        """A pass over PR 7 read as last with a missed conflict wake of an older head: (its items, the rings it sent)."""
        missed = "b" * 40 + "/conflict/"
        self.pr_task(last=last, subscribers=[{"conv": LEAD}], missed={"key": missed, "packet": "WAKE conflict"})
        self.tick()
        return self.items(), self.to()

    def test_a_missed_wake_of_a_pr_now_read_only_ready_to_merge_files_and_rings_nothing(self):
        # PR.observe sets the new read before it clears the old head's missed wake.
        self.assertEqual(self.missed_older_head(dict(self.read(), ready=True)), ([], []))

    def test_a_missed_wake_beside_a_read_that_says_nothing_of_ready_still_files_and_rings(self):
        # An older read holds no ready field, so it does not show the PR waits in cos queue.
        self.assertEqual(self.missed_older_head(self.read()),
                         ([("driver", self.orphan("b" * 40 + "/conflict/"), "open")], [CHIEF_AT]))

    def test_a_missed_wake_of_a_kind_the_last_read_no_longer_shows_files_and_rings_nothing(self):
        for flags, files in ((("review-threads",), 0), (("conflict", "review-threads"), 1)):
            self.assertEqual([len(got) for got in self.missed_older_head(self.read(flags=flags))], [files] * 2, flags)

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
        self.put(last=dict(self.read(), ready=True), subscribers=[watch])
        self.tick(MIN)
        self.assertEqual((self.items(), self.sent(), self.docs()[("PR", self.PR)]["subscribers"]), ([], [], [watch]),
                         "ready: no lead to be gone, and none to subscribe")
        missed = "b" * 40 + "/conflict/"
        self.put(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[dict(watch, status="offline")],
                 missed={"key": missed, "packet": "WAKE conflict"})
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))
        self.assertEqual(self.sent()[0][1], f"cos watchdog: {self.PR} needs conflict and no session can take its wake "
                                            f"(task cos-x/a, wake {missed}). Take it: cos watch <url> --take.")

    def test_a_wake_another_active_subscriber_owns_is_no_orphan(self):
        last, other = self.read(flags=("conflict",)), {"conv": "codex:other", "status": "active"}
        self.pr_task(last=last, owner="codex:other", subscribers=[{"conv": LEAD}, other])
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))  # its lead's pane is gone
        self.tick()
        self.assertEqual((self.sent(), self.items()), ([], []), "another session holds the wake")
        self.put(last=last, owner="codex:other", subscribers=[{"conv": LEAD}, dict(other, status="offline")])
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(last["wake_key"]), "open")], [CHIEF_AT]))

    def test_two_wake_keys_on_one_head_file_one_item_each(self):
        sha, gone = "b" * 40, {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        threads = sha + "/review-threads/" + ",".join(f"thread-{i}" for i in range(20))  # past 128 characters
        self.pr_task()
        for wake in (threads + ",x", threads + ",y"):
            self.put(last=self.read(flags=("review-threads",), sha=sha), subscribers=[gone],
                     missed={"key": wake, "packet": "WAKE review-threads"})
            self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(threads + ",x"), "open"),
                                        ("driver", self.orphan(threads + ",y"), "open")])
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])
        self.assertIn(f"wake {threads},y", self.sent()[1][1])

    def test_a_ring_reason_fails_is_tried_again_while_its_item_is_open(self):
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}

        def missed(sha):
            self.put(last=self.read(flags=("conflict",), sha=sha), subscribers=[gone],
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
        native = "c41ef000-2222-4333-8444-555555555555"  # a Claude Code chief in this process too, read first
        (self.tmp / "claude/sessions").mkdir(parents=True)
        (self.tmp / f"claude/sessions/{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(),
                                                                                  "sessionId": native}))
        (self.tmp / "who-fails").write_text(native + "\n")
        (self.tmp / "queued").write_text(CHIEF_AT + "\n")
        wake = self.missed()
        self.assertIn("its chief unknown, tried again next pass", self.tick())
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(wake), "open")], [CHIEF_AT]))
        self.assertNotIn("told", self.record().get("cos-x/a", {}), "one unknown, the other queued: rung again")
        (self.tmp / "queued").unlink()
        self.assertIn("told its chief", self.tick(MIN))
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT, CHIEF_AT]))
        self.assertEqual(self.record()["cos-x/a"], {"told": self.orphan(wake)})

    def test_a_subscribe_that_fails_prints_one_line_and_the_other_tasks_run(self):
        missed, other = "b" * 40 + "/conflict/", "https://github.com/o/r/pull/8"
        self.ledger(("p", {"pr": other}), ("a", {"pr": self.PR}))
        self.put(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[{"conv": LEAD}],
                 missed={"key": missed, "packet": "WAKE conflict"})
        # Another writer (a pass of the loop, say) holds wakes.db's write lock past the subscribe's 5 s: the read
        # goes on, and only p's subscribe fails.
        held = sqlite3.connect(str(wakes.db_path()), isolation_level=None)
        self.addCleanup(held.close)
        held.execute("BEGIN IMMEDIATE")
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        held.execute("ROLLBACK")
        lines = [line for line in out.getvalue().splitlines() if "failed" in line]
        self.assertEqual(lines, [f"cos-x/p: PR check failed: Error: {wakes.db_path()}: database is locked"],
                         out.getvalue())
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))
        self.assertNotIn(("PR", other), self.docs())

    def test_an_unreadable_wakes_db_skips_the_ledgers_pr_tasks_with_one_line(self):
        wakes.db_path().parent.mkdir(parents=True, exist_ok=True)
        wakes.db_path().write_text("not a database\n" * 100)
        self.ledger(("a", {}), ("p", {"pr": self.PR}))
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        lines = [line for line in out.getvalue().splitlines() if "failed" in line]
        self.assertEqual(lines, [f"cos-x: PR checks failed: {wakes.db_path()}: file is not a database"], out.getvalue())
        self.assertEqual(self.to(), [], "a task with no PR gets nothing")

    def test_cos_watchdog_prints_the_pr_follow_up_and_writes_and_sends_nothing(self):
        self.pr_task()
        out = self.tick(argv=())
        self.assertIn(f"cos-x/a: {self.PR} lists no entry for its lead: would subscribe it", out)
        self.assertEqual(self.docs(), {}, "would subscribe: wrote nothing")
        state = dict(last=self.read(flags=("conflict",)), subscribers=[{"conv": LEAD}],
                     missed={"key": "k/conflict/", "packet": "WAKE conflict"})
        self.pr_task(**state)
        out = self.tick(argv=())
        self.assertIn(f"cos-x/a: {self.PR} needs conflict and no session can take its wake: "
                      "would file it for its chief and ring it", out)
        self.assertEqual((self.docs(), self.sent(), self.items()), ({("PR", self.PR): state}, [], []))

    # Pending rings: an item filed with --ring (cos tell's) whose ring reached no chief is rung again, once.

    def cos(self, *args):
        """`cos <args>` from lead a's shell, in cos-x, outside any repo: its output."""
        code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; "
                f"sys.exit(cli.main({list(args)!r}))")
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=self.tmp, env=dict(
            os.environ, LEDGER_DIR=str(self.dir), LEDGER_AS="a", CLAUDE_CODE_SESSION_ID=SID,
            REASON_NETWORK=str(self.tmp / "bin/reason-network")))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        return got.stdout

    def tell(self, message):
        """`cos tell` from lead a's shell, in cos-x: its output."""
        return self.cos("tell", message)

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

    def told_later(self):
        """A tell, #3, filed while cos-x's chief is offline, which then comes back at CHIEF_AT."""
        (self.tmp / "who-chief-1").unlink()
        self.tell("DONE: x")
        self.online("chief-1", CHIEF_AT)

    def pass_out(self):
        """The output of one cos watchdog --auto pass, which may say failed, unlike tick's."""
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        return out.getvalue()

    def waits_while_its_chief_has_no_address(self, file_item):
        """Runs file_item, a cos tell or cos flag that files #3 in cos-x while cos-x's chief, a Claude Code one in this
        test's own process whose registry names NATIVE, has no Reason address, its conversation before a /clear
        (OTHER, chief.json's previous) and cos-y's chief live at addresses of their own: no pass marks it rung or sends
        anything. Then NATIVE comes online at an address of its own, and the next pass sends it once, there; its
        text."""
        other = self.tmp / "state/cos-y"
        other.mkdir()
        (other / "events.jsonl").write_text("")
        rec = json.loads((self.dir / "chief.json").read_text())
        (other / "chief.json").write_text(json.dumps(dict(rec, conv="chief-y")))
        (self.tmp / "claude/sessions").mkdir(parents=True)
        (self.tmp / f"claude/sessions/{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(),
                                                                                  "sessionId": NATIVE}))
        (self.dir / "chief.json").write_text(json.dumps(dict(rec, harness="claude", conv=NATIVE, previous=OTHER)))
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
        self.assertEqual(watchdog.review_queue.ring_item(str(self.dir), 5), (False, "not rung: #5 is answered"))
        self.assertEqual(self.sent(), [(CHIEF_AT, "a: DONE: x (inbox #3)")])

    def test_two_rings_of_one_item_at_once_send_it_once(self):
        self.told_later()
        (self.tmp / "slow").touch()  # a second per send: with no lock both rings would read the ring pending
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import review_queue; "
                f"print(review_queue.ring_item({str(self.dir)!r}, 3)[1])")
        env = dict(os.environ, REASON_NETWORK=str(self.tmp / "bin/reason-network"))
        both = [subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env)
                for _ in range(2)]
        self.assertEqual(sorted(p.communicate(timeout=60)[0] for p in both),
                         ["its chief was rung with it already\n", "rang its chief\n"])
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_ring_reason_fails_says_so_and_the_next_pass_rings_again(self):
        (self.tmp / "who-fails").write_text("chief-1\n")
        self.assertEqual(self.tell("DONE: x"), "filed #3 in cos-x; Reason failed, so the next cos watchdog --auto pass "
                                               "that reads this ledger rings its chief\n")
        self.assertEqual(self.pass_out(), "cos-x: inbox #3: Reason failed, rung again next pass\n")
        self.assertEqual((self.sent(), self.rings()), ([], [(3, "pending")]))
        (self.tmp / "who-fails").unlink()
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_ring_whose_ledger_read_or_rung_fails_says_so_with_its_cause_and_the_next_pass_rings_again(self):
        self.told_later()
        (self.tmp / "show-fails").touch()
        self.assertEqual(self.pass_out(), "cos-x: inbox #3: ledger show #3 failed: show refused, rung again next pass\n")
        self.assertEqual(self.sent(), [])
        (self.tmp / "show-fails").unlink()
        (self.tmp / "rung-fails").touch()
        self.assertEqual(self.pass_out(), "cos-x: inbox #3: rang its chief, but ledger rung 3 failed: rung refused, "
                                          "rung again next pass\n")
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\n")
        self.assertEqual(self.tick(MIN), "")
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])

    def test_an_item_answered_between_its_send_and_its_rung_counts_as_rung(self):
        self.told_later()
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
        self.told_later()
        self.assertEqual(self.tick(argv=()), "cos-x: inbox #3: its ring is pending: would ring its chief\n")
        self.assertEqual((self.sent(), self.rings()), ([], [(3, "pending")]))

    def test_a_pass_never_waits_for_a_deliver_lock_another_run_holds(self):
        self.told_later()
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
        self.assertEqual((out, self.sent()), ("cos-x: inbox #3: its ledger's deliver.lock is held, rung again next "
                                              "pass\n", []))
        fcntl.flock(held, fcntl.LOCK_UN)
        self.assertEqual(self.tick(MIN), "cos-x: inbox #3: rang its chief\n")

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
