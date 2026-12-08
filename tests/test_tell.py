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
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
        # The ledger: ledger show fails while show-fails exists.
        q = shlex.quote(str(t))
        stub(bin_, "ledger", f'[ "$1" = show ] && [ -e {q}/show-fails ] && {{ echo "show refused" >&2; exit 1; }}; '
                             f"PYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -c "
                             f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"")
        # `who` runs the script on-who first while it exists, answers from who-<conversation>, and fails for a
        # conversation listed in who-fails. A send records the session it ran in: Reason names that session as its
        # sender. Then it runs the script on-send while it exists, fails for an address listed in send-fails, and Reason
        # only queues it for one listed in queued, as for a session gone offline since `who`.
        stub(bin_, "reason-network", f'case $1 in who) [ ! -e {q}/on-who ] || sh {q}/on-who; '
                                     f'f={shlex.quote(str(t))}/who-$CLAUDE_CODE_SESSION_ID; '
                                     f'grep -qxF "$CLAUDE_CODE_SESSION_ID" {shlex.quote(str(t))}/who-fails '
                                     f'2>/dev/null && exit 1; '
                                     f'[ -e "$f" ] && cat "$f" || echo \'{{"person":"me","sessions":[]}}\' ;; '
                                     f'send) shift; echo "$CLAUDE_CODE_SESSION_ID $*" >>{shlex.quote(str(t))}/sent; '
                                     f'[ ! -e {q}/on-send ] || sh {q}/on-send; '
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

    def chief(self, conv="conv-chief", address="me/cos-x-2@m", stale=False):
        """A live chief on the ledger: this test's own process, whose session registry names conv, at a Reason address
        that is not the one the lead was launched with (a chief that restarted). stale: that registry is an earlier
        process's under the same pid, its startedAt a minute before this one started."""
        pid, config = os.getpid(), self.tmp / "claude"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        began = datetime.strptime(start, "%a %b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc).timestamp()
        (config / "sessions").mkdir(parents=True, exist_ok=True)
        (config / "sessions" / f"{pid}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": conv, "startedAt": int(((began - 60) if stale else time.time()) * 1000)}))
        rec = json.loads((self.ledger / "chief.json").read_text())
        (self.ledger / "chief.json").write_text(json.dumps(
            dict(rec, procs=[{"pid": pid, "start": start, "config": str(config)}], conv=conv)))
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
        self.assertEqual(got.stdout, "filed #3 in cos-x; no live chief reached, so the next cos watchdog --auto pass "
                                     "that reads this ledger rings its chief\n")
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
        self.assertEqual(got.stdout, "filed #3 in cos-x; its chief went offline as it was rung (queued), so the next "
                                     "cos watchdog --auto pass that reads this ledger rings its chief\n")
        self.assertEqual(len(self.sends()), 1)
        self.assertEqual([i["ring"] for i in self.items()], ["pending"])

    def test_a_send_reason_fails_or_a_who_that_fails_leaves_the_ring_pending_and_says_so(self):
        self.chief()
        for n, (fails, line, sent) in enumerate((
                ("send-fails", "Reason failed, so whether its chief got it is unknown", ["me/cos-x-2@m"]),
                ("who-fails", "Reason could not be read, so its chief was not reached", []))):
            with self.subTest(fails):
                (self.tmp / fails).write_text({"send-fails": "me/cos-x-2@m", "who-fails": "conv-chief"}[fails] + "\n")
                before = self.sends()
                got = self.tell("DONE: x")
                (self.tmp / fails).unlink()
                self.assertEqual((got.returncode, got.stderr), (0, ""))
                self.assertEqual(got.stdout, f"filed #{3 + n} in cos-x; {line}, so the next cos watchdog --auto pass "
                                             "that reads this ledger rings its chief\n")
                self.assertEqual([s.split()[1] for s in self.sends()[len(before):]], sent)
        self.assertEqual([i["ring"] for i in self.items()], ["pending", "pending"])

    def test_a_registry_its_chief_process_does_not_own_or_a_chief_on_another_harness_is_never_rung(self):
        # Each time the registry at the chief's pid names conv-chief, live at its address: first an earlier process's
        # under a reused pid, then one whose startedAt is past what a time holds, then this process's, for a Codex
        # chief whose own conversation has no address.
        no_chief = "no live chief reached, so the next cos watchdog --auto pass that reads this ledger rings its chief\n"
        self.chief(stale=True)
        self.assertEqual(self.tell("DONE: x").stdout, f"filed #3 in cos-x; {no_chief}")
        self.chief()
        registry = self.tmp / "claude/sessions" / f"{os.getpid()}.json"
        registry.write_text(json.dumps(dict(json.loads(registry.read_text()), startedAt=10 ** 330)))
        got = self.tell("DONE: y")
        self.assertEqual((got.returncode, got.stderr, got.stdout), (0, "", f"filed #4 in cos-x; {no_chief}"))
        self.chief()
        rec = json.loads((self.ledger / "chief.json").read_text())
        (self.ledger / "chief.json").write_text(json.dumps(dict(rec, harness="codex", conv="conv-codex")))
        self.assertEqual(self.tell("DONE: z").stdout, f"filed #5 in cos-x; {no_chief}")
        self.assertEqual(([i["ring"] for i in self.items()], self.sends()), (["pending"] * 3, []))

    def test_a_chief_that_moves_while_reason_looks_it_up_gets_no_send_and_its_ring_stays_pending(self):
        # Reason finds conv-chief live at its address, and meanwhile the chief moves: its registry comes to name
        # conv-new (a /clear), or chief.json comes to name another process, the test runner, whose own registry names
        # conv-chief too, so the address found may be the gone process's.
        runner, sessions = os.getppid(), self.tmp / "claude/sessions"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(runner)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        for n, move in enumerate((
                lambda reg, rec: ({**reg, "sessionId": "conv-new"}, rec),
                lambda reg, rec: ({**reg, "pid": runner}, dict(rec, procs=[dict(rec["procs"][0], pid=runner,
                                                                                 start=start)])))):
            with self.subTest(n):
                self.chief()
                reg, rec = move(json.loads((sessions / f"{os.getpid()}.json").read_text()),
                                json.loads((self.ledger / "chief.json").read_text()))
                script = ""
                for value, to in ((reg, sessions / f"{reg['pid']}.json"), (rec, self.ledger / "chief.json")):
                    (self.tmp / to.name).write_text(json.dumps(value))
                    script += f"cp {shlex.quote(str(self.tmp / to.name))} {shlex.quote(str(to))}\n"
                (self.tmp / "on-who").write_text(script)
                got = self.tell("DONE: x")
                (self.tmp / "on-who").unlink()
                self.assertEqual((got.returncode, got.stdout), (0, f"filed #{3 + n} in cos-x; its chief moved as it "
                                                                   "was rung, before any send, so the next cos watchdog "
                                                                   "--auto pass that reads this ledger rings its "
                                                                   "chief\n"))
                self.assertEqual(self.sends(), [])
        self.assertEqual([i["ring"] for i in self.items()], ["pending", "pending"])

    MOVED = ("its chief moved as it was rung, before any send, so the next cos watchdog --auto pass that reads this "
             "ledger rings its chief\n")

    def test_a_chief_replaced_while_the_check_after_the_lookup_reads_its_registry_gets_no_send(self):
        # Once Reason's lookup returns, the check that this process still runs conv-chief reads chief.json, asks ps
        # whether this process runs, then reads its registry, which still names conv-chief. As that ps runs, chief.json
        # comes to name the test runner instead (another chief replaced this one); the check reads chief.json once more
        # after the registry and finds this process no longer listed.
        self.chief()
        runner, q = os.getppid(), lambda p: shlex.quote(str(p))
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(runner)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        rec = json.loads((self.ledger / "chief.json").read_text())
        (self.tmp / "replaced.json").write_text(json.dumps(dict(rec, procs=[dict(rec["procs"][0], pid=runner,
                                                                                  start=start)])))
        # ps runs the script on-ps first while it exists, once; the lookup puts it there.
        hook = self.tmp / "on-ps"
        stub(self.tmp / "bin", "ps", f'[ ! -e {q(hook)} ] || {{ sh {q(hook)}; rm {q(hook)}; }}; '
                                     f'exec {q(shutil.which("ps"))} "$@"')
        (self.tmp / "ps-hook").write_text(f"cp {q(self.tmp / 'replaced.json')} {q(self.ledger / 'chief.json')}\n")
        (self.tmp / "on-who").write_text(f"cp {q(self.tmp / 'ps-hook')} {q(hook)}\n")
        got = self.tell("DONE: x")
        self.assertEqual((got.returncode, got.stdout), (0, f"filed #3 in cos-x; {self.MOVED}"))
        self.assertEqual(([i["ring"] for i in self.items()], self.sends()), (["pending"], []))

    def test_a_chief_json_whose_procs_is_no_list_after_the_lookup_gets_no_send_and_the_tell_exits_0(self):
        # During Reason's lookup chief.json comes to hold "procs": 7, for a Claude Code chief, then a Codex one: it lists
        # no process, so the chief moved, and the tell prints its filed line.
        for n, harness in enumerate(("claude", "codex")):
            with self.subTest(harness):
                self.chief()
                rec = json.loads((self.ledger / "chief.json").read_text())
                (self.tmp / "seven.json").write_text(json.dumps(dict(rec, procs=7, harness=harness)))
                (self.tmp / "on-who").write_text(f"cp {shlex.quote(str(self.tmp / 'seven.json'))} "
                                                 f"{shlex.quote(str(self.ledger / 'chief.json'))}\n")
                got = self.tell("DONE: x")
                (self.tmp / "on-who").unlink()
                self.assertEqual((got.returncode, got.stderr, got.stdout), (0, "", f"filed #{3 + n} in cos-x; "
                                                                                   f"{self.MOVED}"))
        self.assertEqual(([i["ring"] for i in self.items()], self.sends()), (["pending"] * 2, []))

    def test_a_link_in_ledger_dir_retargeted_right_after_the_send_moves_neither_the_item_nor_its_rung(self):
        # LEDGER_DIR names cos-x through alias, a link; cos-y holds a pending #3 of its own. Right after the send, alias
        # comes to name cos-y.
        self.chief()
        other, alias = self.tmp / "state" / "cos-y", self.tmp / "alias"
        other.mkdir()
        shutil.copy(self.ledger / "events.jsonl", other / "events.jsonl")
        subprocess.run(["ledger", "ask", "-", "cos-y's own", "--to", "driver", "--ring"], check=True,
                       capture_output=True, env=dict(self.env, LEDGER_DIR=str(other), LEDGER_AS="driver"))
        alias.symlink_to(self.ledger)
        (self.tmp / "on-send").write_text(f"ln -sfn {shlex.quote(str(other))} {shlex.quote(str(alias))}\n")
        got = self.tell("DONE: x", env=dict(self.env, LEDGER_DIR=str(alias)))
        self.assertEqual((got.returncode, got.stdout), (0, "filed #3 in cos-x; rang its chief\n"))
        self.assertEqual(os.readlink(alias), str(other))
        rings = [[(i["n"], i["text"], i["ring"]) for i in json.loads(subprocess.run(
            ["ledger", "inbox", "--all", "--json"], check=True, capture_output=True, text=True,
            env=dict(self.env, LEDGER_DIR=str(d), LEDGER_AS="driver")).stdout)] for d in (self.ledger, other)]
        self.assertEqual(rings, [[(3, "lead-a: DONE: x", "rung")], [(3, "cos-y's own", "pending")]])
        self.assertEqual(self.sends(), ["conv-lead me/cos-x-2@m lead-a: DONE: x (inbox #3)"])

    def test_a_deliver_lock_that_cannot_be_opened_files_the_item_and_rings_no_one(self):
        self.chief()
        (self.ledger / "deliver.lock").mkdir()
        got = self.tell("DONE: x")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertRegex(got.stdout, r"\Afiled #3 in cos-x; not rung: its deliver\.lock: \[Errno 21\] Is a directory: "
                                     r".*, so the next cos watchdog --auto pass that reads this ledger and can take "
                                     r"the lock rings its chief\n\Z")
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

    def test_a_ledger_dir_not_made_yet_files_its_item_in_the_folder_the_ledger_makes_and_rings_no_one(self):
        # Its deliver.lock cannot be opened in a folder not made yet: its ledger ask makes the folder and files the
        # item there, and no send runs without the lock, though cos-x's chief is live.
        self.chief()
        new = self.tmp / "state" / "cos-new"
        got = self.tell("DONE: x", env=dict(self.env, LEDGER_DIR=str(new)))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, f"filed #1 in cos-new; not rung: its deliver.lock: [Errno 2] No such file or "
                                     f"directory: {str(new / 'deliver.lock')!r}, so the next cos watchdog --auto pass "
                                     f"that reads this ledger and can take the lock rings its chief\n")
        items = json.loads(subprocess.run(["ledger", "inbox", "--all", "--json"], check=True, capture_output=True,
                                          text=True, env=dict(self.env, LEDGER_DIR=str(new))).stdout)
        self.assertEqual([(i["status"], i["ring"]) for i in items], [("open", "pending")])
        self.assertEqual((sorted(p.name for p in new.iterdir()), self.sends()), (["events.jsonl", "lock"], []))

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
        self.assertEqual((got.returncode, got.stdout), (0, "filed #3 in cos-x; no live chief reached, so the next cos "
                                                           "watchdog --auto pass that reads this ledger rings its "
                                                           "chief\n"))

    def test_a_ledger_show_that_fails_before_the_send_prints_the_line_the_lead_terms_name(self):
        self.chief()
        (self.tmp / "show-fails").touch()
        got = self.tell("DONE: x")
        self.assertEqual((got.returncode, got.stdout), (0, "filed #3 in cos-x; ledger show #3 failed: show refused, so "
                                                           "the next cos watchdog --auto pass that reads this "
                                                           "ledger rings its chief\n"))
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
