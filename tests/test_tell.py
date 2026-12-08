"""`cos tell` (cos/bin/tell.py): a lead's message to its parent, as an open inbox item in its ledger and a ring to the
ledger's live chief at its address now. The ledger is the real one on a temp ledger; Reason and the chief's session
registry are faked."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEARED = "0c1ea4ed-1111-4222-8333-444444444444"  # a Claude Code conversation id, as chief.json's cleared holds
UPPER = "A1B2C3D4-0000-4000-8000-000000000001"  # one in upper case


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


class TellTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos tell ")
        self.addCleanup(folder.cleanup)
        t = self.tmp = Path(folder.name).resolve()
        bin_ = t / "bin"
        bin_.mkdir()
        # The ledger: ledger show fails while show-fails exists, and ledger ask first runs the shell in on-ask, which
        # stands for what another process does just before the ask.
        q = shlex.quote(str(t))
        stub(bin_, "ledger", f'[ "$1" = show ] && [ -e {q}/show-fails ] && {{ echo "show refused" >&2; exit 1; }}; '
                             f'[ "$1" = ask ] && [ -e {q}/on-ask ] && . {q}/on-ask; '
                             f"PYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -c "
                             f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"")
        # `who` answers from who-<conversation>, its name matched in its case on any disk, and fails for a conversation
        # listed in who-fails. A send records the session it ran in: Reason names that session as its sender. It fails
        # for an address listed in send-fails, and Reason only queues it for one listed in queued, as for a session gone
        # offline since `who`.
        stub(bin_, "reason-network", f'case $1 in who) f={shlex.quote(str(t))}/who-$CLAUDE_CODE_SESSION_ID; '
                                     f'grep -qxF "$CLAUDE_CODE_SESSION_ID" {shlex.quote(str(t))}/who-fails '
                                     f'2>/dev/null && exit 1; '
                                     f'ls {shlex.quote(str(t))} | grep -qxF "who-$CLAUDE_CODE_SESSION_ID" && cat "$f" '
                                     f'|| echo \'{{"person":"me","sessions":[]}}\' ;; '
                                     f'send) shift; echo "$CLAUDE_CODE_SESSION_ID $*" >>{shlex.quote(str(t))}/sent; '
                                     f'grep -qxF "$1" {shlex.quote(str(t))}/send-fails 2>/dev/null && exit 1; '
                                     f'if grep -qxF "$1" {shlex.quote(str(t))}/queued 2>/dev/null; then '
                                     f'echo "→ $1: queued: last seen 5s ago"; fi ;; esac')
        self.ledger = t / "state" / "cos-x"
        self.ledger.mkdir(parents=True)
        (self.ledger / "events.jsonl").write_text("")
        (self.ledger / "chief.json").write_text(json.dumps({"cwd": str(t), "procs": []}))
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID")}
        # The sender: lead-a of cos-x, in its own session, launched by a chief at me/cos-x@m.
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        REASON_NETWORK=str(bin_ / "reason-network"), LEDGER_DIR=str(self.ledger), LEDGER_AS="lead-a",
                        CLAUDE_CODE_SESSION_ID="conv-lead")
        self.ledger_cmd("new", "lead-a", "A")
        self.ledger_cmd("set", "lead-a", "parent=me/cos-x@m")

    def ledger_cmd(self, *args):
        return subprocess.run(["ledger", *args], check=True, capture_output=True, text=True,
                              env=dict(self.env, LEDGER_AS="driver")).stdout

    def chief(self, conv="conv-chief", address="me/cos-x-2@m"):
        """A live chief on the ledger: this test's own process, whose session registry names conv, at a Reason address
        that is not the one the lead was launched with (a chief that restarted); none for address None."""
        pid, config = os.getpid(), self.tmp / "claude"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (config / "sessions").mkdir(parents=True, exist_ok=True)
        (config / "sessions" / f"{pid}.json").write_text(json.dumps({"pid": pid, "sessionId": conv}))
        rec = json.loads((self.ledger / "chief.json").read_text())
        (self.ledger / "chief.json").write_text(json.dumps(
            dict(rec, procs=[{"pid": pid, "start": start, "config": str(config)}], conv=conv)))
        if address:
            (self.tmp / f"who-{conv}").write_text(json.dumps({"person": "me", "sessions": [
                {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def tell(self, *args, env=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({['tell', *args]!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=self.tmp,
                              env=env or self.env)

    def items(self):
        return json.loads(self.ledger_cmd("inbox", "--all", "--json"))

    def sends(self):
        sent = self.tmp / "sent"
        return sent.read_text().splitlines() if sent.exists() else []

    def test_a_message_files_an_open_item_from_the_lead_and_rings_the_live_chief_at_its_address_now(self):
        self.chief()
        got = self.tell("DONE: PR https://github.com/o/x/pull/7 @ abc1234, evidence .cos/evidence.json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed #3 in cos-x; rang its chief\n")
        [item] = self.items()
        self.assertEqual((item["n"], item["task"], item["to"], item["from"], item["status"], item["text"]),
                         (3, None, "driver", "lead-a", "open",
                          "lead-a: DONE: PR https://github.com/o/x/pull/7 @ abc1234, evidence .cos/evidence.json"))
        # From the lead's own session, to the address Reason lists for the chief now, not the one the lead started with.
        self.assertEqual(self.sends(), ["conv-lead me/cos-x-2@m lead-a: DONE: PR https://github.com/o/x/pull/7 @ "
                                        "abc1234, evidence .cos/evidence.json (inbox #3)"])
        # The item holds no task, so it stays open once the lead's task ends.
        self.ledger_cmd("set", "lead-a", "state=dropped")
        self.assertEqual([i["status"] for i in self.items()], ["open"])

    def test_with_no_live_chief_the_items_ring_stays_pending_and_the_output_says_what_rings_it(self):
        got = self.tell("QUESTION: merge or hold?")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed #3 in cos-x; no live chief reached, so cos watchdog --auto rings its chief "
                                     "again until one is reached\n")
        self.assertEqual([(i["text"], i["status"], i["ring"]) for i in self.items()],
                         [("lead-a: QUESTION: merge or hold?", "open", "pending")])
        self.assertEqual(self.sends(), [])

    def test_a_ring_that_reaches_the_chief_marks_it_rung(self):
        self.chief()
        self.assertEqual(self.tell("DONE: x").stdout, "filed #3 in cos-x; rang its chief\n")
        self.assertEqual([i["ring"] for i in self.items()], ["rung"])

    def test_a_send_reason_only_queues_for_a_chief_gone_offline_reaches_no_one(self):
        self.chief()
        (self.tmp / "queued").write_text("me/cos-x-2@m\n")
        got = self.tell("QUESTION: merge or hold?")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed #3 in cos-x; its chief went offline as it was rung (queued), so cos watchdog "
                                     "--auto rings its chief again until one is reached\n")
        self.assertEqual(len(self.sends()), 1)
        self.assertEqual([i["ring"] for i in self.items()], ["pending"])

    def cleared(self, address="me/cos-x-1@m", conv=CLEARED):
        """chief.json's cleared, the conversation the chief's process ran before its /clear, owned by that process (the
        record's first), at a live Reason address."""
        rec = json.loads((self.ledger / "chief.json").read_text())
        owner = rec["procs"][0]
        (self.ledger / "chief.json").write_text(json.dumps(dict(rec, cleared={
            "conv": conv, "pid": owner["pid"], "start": owner["start"]})))
        (self.tmp / f"who-{conv}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def test_a_claude_chiefs_conversation_before_clear_is_rung_only_while_the_process_that_left_it_runs(self):
        # Its registry names conv-new, which Reason has no address for yet; chief.json's cleared has one.
        self.chief(conv="conv-new", address=None)
        self.cleared(address="me/cos-x-3@m", conv=UPPER)  # looked up as recorded, at an address of its own
        self.cleared()
        rec = json.loads((self.ledger / "chief.json").read_text())
        own, cleared = rec["procs"][0], rec["cleared"]
        old = "Mon Jan  1 00:00:00 2001"
        # Another live process, this test's parent, with its own pid and start.
        other = {"pid": os.getppid(), "start": subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(os.getppid())], capture_output=True, text=True,
            env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()}
        self.assertNotEqual((other["pid"], other["start"]), (own["pid"], own["start"]))
        # previous alone names an earlier chief's conversation, which may run elsewhere: never rung. Nor is a cleared
        # whose owner exited (its pid listed with another start), one whose owner the record does not list though it
        # runs, nor a string, which names no owner; nor one in a record that lists another process, live or dead,
        # which cannot say which of them left it.
        for fields, to in (({"harness": "codex"}, None), ({"procs": [dict(own, start=old)]}, None),
                           ({"cleared": dict(cleared, start=old)}, None),
                           ({"cleared": dict(cleared, **other)}, None), ({"procs": [own, other]}, None),
                           ({"cleared": dict(cleared, conv="")}, None), ({"cleared": CLEARED}, None),
                           ({"cleared": None, "previous": CLEARED}, None),
                           ({"procs": [dict(other, start=old), own]}, None),
                           ({"harness": "claude"}, "me/cos-x-1@m"), ({}, "me/cos-x-1@m"),
                           ({"cleared": dict(cleared, conv=UPPER)}, "me/cos-x-3@m")):
            with self.subTest(fields):
                (self.ledger / "chief.json").write_text(json.dumps({**rec, **fields}))
                before = self.sends()
                got = self.tell("DONE: x")
                self.assertEqual(got.stdout.endswith("; rang its chief\n"), to is not None, got.stdout)
                self.assertEqual([s.split()[1] for s in self.sends()[len(before):]], [to] if to else [])

    def test_a_send_reason_fails_or_cannot_read_is_never_sent_again_to_the_conversation_before_clear(self):
        # Reason fails the send to conv-new's address, so it may have arrived, or cannot read conv-new's address:
        # cleared, live too, gets no copy.
        self.chief(conv="conv-new")
        self.cleared()
        for n, (fails, line, sent) in enumerate((
                ("send-fails", "Reason failed, so whether its chief got it is unknown", ["me/cos-x-2@m"]),
                ("who-fails", "Reason could not be read, so its chief was not reached", []))):
            with self.subTest(fails):
                (self.tmp / fails).write_text({"send-fails": "me/cos-x-2@m", "who-fails": "conv-new"}[fails] + "\n")
                before = self.sends()
                got = self.tell("DONE: x")
                (self.tmp / fails).unlink()
                self.assertEqual((got.returncode, got.stderr), (0, ""))
                self.assertEqual(got.stdout, f"filed #{3 + n} in cos-x; {line}, so cos watchdog --auto rings its chief "
                                             "again until one is reached\n")
                self.assertEqual([s.split()[1] for s in self.sends()[len(before):]], sent)
        self.assertEqual([i["ring"] for i in self.items()], ["pending", "pending"])

    def test_a_deliver_lock_that_cannot_be_opened_files_the_item_and_rings_no_one(self):
        self.chief()
        (self.ledger / "deliver.lock").mkdir()
        got = self.tell("DONE: x")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertRegex(got.stdout, r"\Afiled #3 in cos-x; not rung: its deliver\.lock: \[Errno 21\] Is a directory: "
                                     r".*, so cos watchdog --auto rings its chief once it can take the lock\n\Z")
        self.assertEqual(([(i["status"], i["ring"]) for i in self.items()], self.sends()), ([("open", "pending")], []))

    def test_a_ledger_dir_whose_parent_does_not_exist_is_refused_by_the_ledger_and_makes_no_folder(self):
        self.chief()
        got = self.tell("DONE: x", env=dict(self.env, LEDGER_DIR=str(self.tmp / "nowhere" / "cos-x")))
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn("cos tell: ledger ask failed", got.stderr)
        self.assertIn("LEDGER_DIR must be an absolute path whose parent exists", got.stderr)
        self.assertEqual((os.path.exists(self.tmp / "nowhere"), self.sends()), (False, []))

    def test_a_relative_ledger_dir_is_refused_by_the_ledger_and_leaves_no_folder_or_lock(self):
        # Run in the folder above the ledger: state/cos-x names it, cos-y a folder not made.
        self.chief()
        for ledger in ("state/cos-x", "cos-y"):
            with self.subTest(ledger):
                got = self.tell("DONE: x", env=dict(self.env, LEDGER_DIR=ledger))
                self.assertEqual((got.returncode, got.stdout), (1, ""))
                self.assertIn("LEDGER_DIR must be an absolute path whose parent exists", got.stderr)
        self.assertEqual((os.path.exists(self.ledger / "deliver.lock"), os.path.exists(self.tmp / "cos-y")),
                         (False, False))
        self.assertEqual((self.items(), self.sends()), ([], []))

    def tell_new(self, on_ask=""):
        """`cos tell "DONE: x"` into state/cos-new, a ledger folder not made yet, with on_ask run just before its
        ledger ask: (its output, the folder's files, its items' (status, ring))."""
        new = self.tmp / "state" / "cos-new"
        (self.tmp / "on-ask").write_text(on_ask)
        got = self.tell("DONE: x", env=dict(self.env, LEDGER_DIR=str(new)))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        items = json.loads(subprocess.run(["ledger", "inbox", "--all", "--json"], check=True, capture_output=True,
                                          text=True, env=dict(self.env, LEDGER_DIR=str(new))).stdout)
        return got.stdout, sorted(p.name for p in new.iterdir()), [(i["status"], i["ring"]) for i in items]

    def test_a_ledger_dir_not_made_yet_files_its_item_in_the_folder_the_ledger_makes_then_rings(self):
        # Its deliver.lock cannot be opened in a folder not made yet: the item is filed unlocked, in the folder the
        # ledger ask makes, and rung under the lock there; with no chief, its ring stays pending.
        self.assertEqual(self.tell_new(), (
            "filed #1 in cos-new; no live chief reached, so cos watchdog --auto rings its chief again until one is "
            "reached\n", ["deliver.lock", "events.jsonl", "lock"], [("open", "pending")]))

    def test_a_chief_that_starts_before_the_ask_in_a_ledger_dir_not_made_yet_is_rung(self):
        # Its cos chief makes the folder and records itself there between cos tell's failed lock and its ledger ask.
        self.chief()
        out, _, rings = self.tell_new(f'mkdir -p "$LEDGER_DIR" && cp {shlex.quote(str(self.ledger / "chief.json"))} '
                                      f'"$LEDGER_DIR/chief.json"\n')
        self.assertEqual((out, rings), ("filed #1 in cos-new; rang its chief\n", [("open", "rung")]))
        self.assertEqual(self.sends(), ["conv-lead me/cos-x-2@m lead-a: DONE: x (inbox #1)"])

    def test_a_ledger_dir_not_made_yet_whose_lock_still_fails_or_is_held_after_the_ask_is_not_rung(self):
        self.chief()
        lock = self.tmp / "state" / "cos-new" / "deliver.lock"
        # A directory at deliver.lock, made just before the ask.
        out, _, rings = self.tell_new('mkdir -p "$LEDGER_DIR/deliver.lock"\n')
        self.assertEqual((out, rings), (f"filed #1 in cos-new; not rung: its deliver.lock: [Errno 21] Is a directory: "
                                        f"{str(lock)!r}, so cos watchdog --auto rings its chief once it can take the "
                                        f"lock\n", [("open", "pending")]))
        shutil.rmtree(lock.parent)
        # Another run takes the lock just before the ask and holds it: never waited for.
        held, holder = self.tmp / "held", self.tmp / "holder"
        code = ("import fcntl, sys, time; f = open(sys.argv[1] + '/deliver.lock', 'a'); fcntl.flock(f, fcntl.LOCK_EX); "
                "open(sys.argv[2], 'w').close(); time.sleep(60)")
        out, _, rings = self.tell_new(
            f'mkdir -p "$LEDGER_DIR"; {shlex.quote(sys.executable)} -c {shlex.quote(code)} "$LEDGER_DIR" '
            f'{shlex.quote(str(held))} </dev/null >/dev/null 2>&1 & echo $! >{shlex.quote(str(holder))}\n'
            f'while [ ! -e {shlex.quote(str(held))} ]; do sleep 0.05; done\n')
        os.kill(int(holder.read_text()), 9)
        self.assertEqual((out, rings), ("filed #1 in cos-new; not rung: its deliver.lock: another run holds it, so cos "
                                        "watchdog --auto rings its chief once it can take the lock\n",
                                        [("open", "pending")]))
        self.assertEqual(self.sends(), [])

    def test_a_ledger_outside_the_state_root_waits_for_its_chiefs_next_start_and_one_linked_there_is_rung_again(self):
        # cos watchdog --auto reads the ledgers under the state root alone: elsewhere/cos-z is none of them.
        z = self.tmp / "elsewhere" / "cos-z"
        z.mkdir(parents=True)
        waits = "; it waits in the inbox for its chief's next start\n"
        got = self.tell("DONE: x", env=dict(self.env, LEDGER_DIR=str(z)))
        self.assertEqual((got.returncode, got.stdout), (0, "filed #1 in cos-z; no live chief reached" + waits))
        (z / "deliver.lock").unlink()
        (z / "deliver.lock").mkdir()
        got = self.tell("DONE: y", env=dict(self.env, LEDGER_DIR=str(z)))
        self.assertEqual((got.returncode, got.stdout), (0, f"filed #2 in cos-z; not rung: its deliver.lock: [Errno 21] "
                                                           f"Is a directory: {str(z / 'deliver.lock')!r}" + waits))
        # cos-x by a path through a link to the state root: the ledger the watchdog reads.
        (self.tmp / "link").symlink_to(self.tmp / "state")
        got = self.tell("DONE: z", env=dict(self.env, LEDGER_DIR=str(self.tmp / "link" / "cos-x")))
        self.assertEqual((got.returncode, got.stdout), (0, "filed #3 in cos-x; no live chief reached, so cos watchdog "
                                                           "--auto rings its chief again until one is reached\n"))

    def test_a_ledger_show_that_fails_before_the_send_prints_the_line_the_lead_terms_name(self):
        self.chief()
        (self.tmp / "show-fails").touch()
        got = self.tell("DONE: x")
        self.assertEqual((got.returncode, got.stdout), (0, "filed #3 in cos-x; ledger show #3 failed: show refused, so "
                                                           "cos watchdog --auto rings its chief again until one is "
                                                           "reached\n"))
        self.assertEqual(([i["ring"] for i in self.items()], self.sends()), (["pending"], []))
        # The lead terms tell the lead to tell its user on this line, by the phrase it prints.
        phrase = "ledger show #<n> failed"
        self.assertIn(f"`{phrase}`", (ROOT / "cos/agents/lead.md").read_text())
        self.assertIn(phrase.replace("<n>", "3"), got.stdout)

    def test_no_message_or_no_lead_identity_is_refused_and_writes_nothing(self):
        self.chief()
        before = (self.ledger / "events.jsonl").read_text()
        bare = {k: v for k, v in self.env.items() if k not in ("LEDGER_DIR", "LEDGER_AS")}
        for args, env in (((), None), (("  ",), None), (("a", "b"), None), (("DONE: x",), bare),
                          (("DONE: x",), dict(self.env, LEDGER_AS="")), (("DONE: x",), dict(self.env, LEDGER_DIR=""))):
            with self.subTest(args=args, env=env and {k: env.get(k) for k in ("LEDGER_DIR", "LEDGER_AS")}):
                got = self.tell(*args, env=env)
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertIn('usage: cos tell "<message>"', got.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_text(), before)
        self.assertEqual(self.sends(), [])

    def test_a_ledger_refusal_exits_1_with_its_reason_and_rings_no_one(self):
        self.chief()
        got = self.tell("DONE: x", env=dict(self.env, LEDGER_AS="bad name"))
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn("cos tell: ledger ask failed", got.stderr)
        self.assertIn("Bad name: bad name", got.stderr)
        self.assertEqual(self.sends(), [])


if __name__ == "__main__":
    unittest.main()
