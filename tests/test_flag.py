"""`cos flag` (cos/bin/flag.py): a deduped inbox item in another chief's ledger, and a ring to that chief at its live
Reason address. The ledger is the real one on temp ledgers; Reason and the chief's session registry are faked."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GIT = ("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def git(where, *args):
    return subprocess.run([*GIT, "-C", str(where), *args], check=True, capture_output=True, text=True).stdout.strip()


class FlagTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos flag ")
        self.addCleanup(folder.cleanup)
        t = self.tmp = Path(folder.name).resolve()
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f"PYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -c "
                             f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"")
        stub(bin_, "reason-network", f'case $1 in who) f={shlex.quote(str(t))}/who-$CLAUDE_CODE_SESSION_ID; '
                                     f'[ -e "$f" ] && cat "$f" || echo \'{{"person":"me","sessions":[]}}\' ;; '
                                     f'send) shift; echo "$*" >>{shlex.quote(str(t))}/sent ;; esac')
        self.state = t / "state"
        self.x = self.repo("x")
        self.cos_x = self.ledger("cos-x", self.x)
        self.me = self.ledger("cos-me", self.repo("me"))
        self.src = self.repo("src", branch="feat/probe")
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID")}
        # The sender: a lead of cos-me, in a session, in its own repo.
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(self.state), XDG_STATE_HOME=str(t / "xdg"),
                        REASON_NETWORK=str(bin_ / "reason-network"), LEDGER_DIR=str(self.me), LEDGER_AS="me-probe",
                        CLAUDE_CODE_SESSION_ID="conv-me")

    def repo(self, name, branch="main"):
        where = self.tmp / name
        where.mkdir()
        git(where, "init", "-q", "-b", branch)
        git(where, "commit", "-q", "--allow-empty", "-m", "init")
        git(where, "remote", "add", "origin", f"git@github.com:o/{name}.git")
        return where

    def ledger(self, name, cwd):
        where = self.state / name
        where.mkdir(parents=True)
        (where / "events.jsonl").write_text("")
        (where / "chief.json").write_text(json.dumps({"cwd": str(cwd), "procs": []}))
        return where

    def chief(self, ledger, conv="conv-chief", address="me/cos-x-2@m"):
        """A live chief on the ledger: this test's own process, whose session registry names conv, at a Reason address
        that is not the ledger's name (a chief that restarted)."""
        pid, config = os.getpid(), self.tmp / "claude"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (config / "sessions").mkdir(parents=True, exist_ok=True)
        (config / "sessions" / f"{pid}.json").write_text(json.dumps({"pid": pid, "sessionId": conv}))
        rec = json.loads((ledger / "chief.json").read_text())
        (ledger / "chief.json").write_text(json.dumps(
            dict(rec, procs=[{"pid": pid, "start": start, "config": str(config)}], conv="conv-before-clear")))
        (self.tmp / f"who-{conv}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def flag(self, *args, cwd=None, env=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({['flag', *args]!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=cwd or self.src,
                              env=env or self.env)

    def items(self, ledger):
        got = subprocess.run(["ledger", "inbox", "--all", "--json"], capture_output=True, text=True,
                             env=dict(self.env, LEDGER_DIR=str(ledger)))
        return json.loads(got.stdout)

    def sends(self):
        sent = self.tmp / "sent"
        return sent.read_text().splitlines() if sent.exists() else []

    def events(self):
        return {p.parent.name: p.read_text() for p in self.state.glob("*/events.jsonl")}

    def test_a_flag_files_one_item_naming_its_sender_and_rings_the_live_chief_at_its_address(self):
        self.chief(self.cos_x)
        (self.src / "ev.log").write_text("boom\n")
        got = self.flag("x", "cos board drops the queue line", "--evidence", "ev.log")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed #1 in cos-x; rang its chief\n")
        [item] = self.items(self.cos_x)
        sha = git(self.src, "rev-parse", "--short=7", "HEAD")
        self.assertEqual((item["n"], item["task"], item["to"], item["from"], item["status"]),
                         (1, None, "driver", "flag", "open"))
        self.assertEqual(item["text"], f"FLAG from cos-me/me-probe (claude-code:conv-me) in {self.src} @ feat/probe "
                                       f"{sha}: cos board drops the queue line\n"
                                       f"evidence: {shlex.quote(str(self.src / 'ev.log'))}")  # the folder has a space
        self.assertTrue(item["key"].startswith("flag:"), item)
        self.assertEqual(self.items(self.me), [])
        # The address Reason lists for the chief's conversation now, never the ledger's name.
        self.assertEqual(self.sends(), ["me/cos-x-2@m FLAG #1 in cos-x from cos-me/me-probe: cos board drops the queue "
                                        "line. Read it with `ledger show #1`; triage, then "
                                        "`ledger answer 1 \"<what you did>\"`."])

    def test_a_sender_outside_a_ledger_a_session_and_a_repo_is_named_by_dashes(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        env = {k: v for k, v in self.env.items() if k not in ("LEDGER_DIR", "LEDGER_AS", "CLAUDE_CODE_SESSION_ID")}
        got = self.flag("cos-x", "x breaks", cwd=plain, env=env)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual([i["text"] for i in self.items(self.cos_x)], [f"FLAG from -/- (-) in {plain} @ - -: x breaks"])

    def test_with_no_live_chief_the_item_waits_in_its_inbox(self):
        got = self.flag("cos-x", "x breaks")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed #1 in cos-x; no live chief reached, so it waits in cos-x's inbox, which "
                                     "its chief reads at its next start\n")
        self.assertEqual([i["status"] for i in self.items(self.cos_x)], ["open"])
        self.assertEqual(self.sends(), [])

    def test_the_same_issue_flagged_again_finds_its_open_item_and_rings_once(self):
        self.chief(self.cos_x)
        self.assertEqual(self.flag("x", "Board drops a line").returncode, 0)
        # Another agent, its own words' case and spacing.
        other = dict(self.env, LEDGER_AS="other", CLAUDE_CODE_SESSION_ID="conv-other")
        again = self.flag("x", "  board  drops a LINE ", env=other)
        self.assertEqual((again.returncode, again.stderr), (0, ""))
        key = self.items(self.cos_x)[0]["key"]
        self.assertEqual(again.stdout, f"#1 already open in cos-x (key {key}); not rung again\n")
        self.assertEqual((len(self.items(self.cos_x)), len(self.sends())), (1, 1))
        # Once the chief answers it, the same issue is a new item and rings again.
        subprocess.run(["ledger", "answer", "1", "fixed"], check=True, capture_output=True,
                       env=dict(self.env, LEDGER_DIR=str(self.cos_x), LEDGER_AS="driver"))
        self.assertEqual(self.flag("x", "board drops a line").stdout, "filed #3 in cos-x; rang its chief\n")
        self.assertEqual(len(self.sends()), 2)
        # --key names the item: another issue under it is the same one.
        self.assertEqual(self.flag("x", "one", "--key", "k-1").stdout, "filed #4 in cos-x; rang its chief\n")
        self.assertEqual(self.flag("x", "two", "--key", "k-1").stdout, "#4 already open in cos-x (key k-1); not rung again\n")

    def test_a_target_is_a_ledger_its_repo_name_a_repo_directory_or_its_github_repo(self):
        worktree = self.tmp / "x-wt"
        git(self.x, "worktree", "add", "-q", "-b", "wt", str(worktree))
        targets = ("cos-x", "x", str(worktree), os.path.relpath(self.x, self.src), "O/X", "https://github.com/o/x.git")
        for n, target in enumerate(targets, 1):
            with self.subTest(target):
                got = self.flag(target, f"issue {n}")
                self.assertEqual((got.returncode, got.stderr, got.stdout), (0, "", f"filed #{n} in cos-x; no live chief "
                                 "reached, so it waits in cos-x's inbox, which its chief reads at its next start\n"))
        self.assertEqual(len(self.items(self.cos_x)), len(targets))
        self.assertEqual(self.items(self.me), [])

    def test_a_directory_on_disk_comes_before_a_ledger_it_shares_a_name_with(self):
        named_x = self.ledger("x", self.src)
        self.assertIn("filed #1 in cos-x;", self.flag("x", "x breaks", cwd=self.tmp).stdout)
        self.assertIn("filed #1 in x;", self.flag("x", "x breaks").stdout)
        self.assertEqual((len(self.items(self.cos_x)), len(self.items(named_x))), (1, 1))
        before = self.events()
        self.repo("cos-me")  # a repo on disk no chief works in, sharing the name of the ledger cos-me
        got = self.flag("cos-me", "y breaks", cwd=self.tmp)
        self.assertEqual(got.returncode, 2)
        self.assertIn("no ledger for cos-me", got.stderr)
        self.assertEqual(self.events(), before)

    def test_a_repo_with_two_ledgers_is_refused_naming_both(self):
        self.ledger("cos-x.codex", self.x)
        before = self.events()
        for target in (str(self.x), "o/x"):
            with self.subTest(target):
                got = self.flag(target, "x breaks")
                self.assertEqual(got.returncode, 2)
                self.assertIn("cos-x, cos-x.codex", got.stderr)
        self.assertEqual(self.events(), before)
        self.assertEqual(self.flag("cos-x.codex", "x breaks").returncode, 0)

    def test_a_target_with_no_ledger_here_is_refused_and_writes_nothing(self):
        before = self.events()
        for target in ("nope", "o/nope", str(self.src)):
            with self.subTest(target):
                got = self.flag(target, "x breaks")
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertIn(f"no ledger for {target} on this machine ({self.state})", got.stderr)
                self.assertIn("run cos flag there or message its chief over Reason", got.stderr)
                self.assertIn("cos-me, cos-x", got.stderr)
        self.assertEqual(self.events(), before)
        self.assertEqual(self.sends(), [])

    def test_an_empty_issue_or_a_missing_evidence_path_is_refused_and_writes_nothing(self):
        self.chief(self.cos_x)
        before = self.events()
        for args, why in ((("x", "  "), "no issue"), (("x", "x breaks", "--evidence", "gone.log"), "gone.log")):
            with self.subTest(args):
                got = self.flag(*args)
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertIn(why, got.stderr)
        self.assertEqual(self.events(), before)
        self.assertEqual(self.sends(), [])

    def owed(self, ledger):
        """What claim.owed says waits on ledger's chief."""
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import claim; "
                f"print(claim.owed({str(ledger)!r}, 'claude-code:conv-chief'))")
        env = {k: v for k, v in self.env.items() if k not in ("LEDGER_DIR", "LEDGER_AS")}
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env).stdout.strip()

    def test_an_idea_goes_in_the_box_and_rings_no_one(self):
        self.chief(self.cos_x)
        (self.src / "ev.log").write_text("boom\n")
        got = self.flag("x", "cache the board", "--idea", "--problem", "board took 9s", "--evidence", "ev.log")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed idea #1 in cos-x; no ring: the weekly triage (cos distill) reads it\n")
        [item] = self.items(self.cos_x)
        sha = git(self.src, "rev-parse", "--short=7", "HEAD")
        self.assertEqual((item["to"], item["from"], item["status"]), ("ideas", "flag", "open"))
        self.assertEqual(item["text"], f"IDEA from cos-me/me-probe (claude-code:conv-me) in {self.src} @ feat/probe "
                                       f"{sha}: cache the board\nproblem: board took 9s\n"
                                       f"evidence: {shlex.quote(str(self.src / 'ev.log'))}")
        self.assertTrue(item["key"].startswith("idea:"), item)
        again = self.flag("x", "Cache  the BOARD", "--idea", "--problem", "still slow", "--evidence", "ev.log")
        self.assertEqual(again.stdout, f"#1 already in cos-x's suggestion box (key {item['key']})\n")
        self.assertEqual(self.sends(), [])
        # Nothing nags the chief about it: claim.owed reads only its own items, which a flag is.
        self.assertEqual(self.owed(self.cos_x), "None")
        self.assertEqual(self.flag("x", "board drops a line").stdout, "filed #2 in cos-x; rang its chief\n")
        self.assertEqual(self.owed(self.cos_x), "1 open item in ledger inbox")
        # The same idea from another source is an item of its own: the triage counts that source.
        other = self.flag("x", "cache the board", "--idea", "--problem", "board took 9s",
                          env=dict(self.env, LEDGER_AS="me-other"))
        self.assertEqual(other.stdout, "filed idea #3 in cos-x; no ring: the weekly triage (cos distill) reads it\n")
        self.assertTrue(self.items(self.cos_x)[-1]["text"].startswith("IDEA from cos-me/me-other "))

    def test_an_idea_with_new_evidence_is_an_item_of_its_own(self):
        for name in ("one.log", "two.log"):
            (self.src / name).write_text("boom\n")
        first = self.flag("x", "cache the board", "--idea", "--evidence", "one.log")
        self.assertEqual(first.stdout, "filed idea #1 in cos-x; no ring: the weekly triage (cos distill) reads it\n")
        # The same idea from the same sender with an evidence path it did not have is new: the triage reads the path.
        more = self.flag("x", "cache the board", "--idea", "--evidence", "two.log", "--evidence", "one.log")
        self.assertEqual(more.stdout, "filed idea #2 in cos-x; no ring: the weekly triage (cos distill) reads it\n")
        # The same paths in another order, one given twice, are the same evidence.
        same = self.flag("x", "Cache the board", "--idea", "--evidence", str(self.src / "one.log"),
                         "--evidence", "two.log", "--evidence", "one.log")
        self.assertEqual((same.returncode, same.stdout.split(" (key")[0]), (0, "#2 already in cos-x's suggestion box"))
        self.assertEqual([i["n"] for i in self.items(self.cos_x)], [1, 2])

    def test_an_evidence_path_with_a_newline_is_refused(self):
        odd = self.src / "a\nevidence: snapshot"
        odd.write_text("boom\n")
        # A relative path that holds none, in a folder whose name does.
        folder = self.src / "b\nevidence: marker"
        folder.mkdir()
        (folder / "ev.log").write_text("boom\n")
        before = self.events()
        for args, cwd in ((("x", "cache it", "--idea", "--evidence", str(odd)), None),
                          (("x", "x breaks", "--evidence", str(odd)), None),
                          (("x", "cache it", "--idea", "--evidence", "ev.log"), folder),
                          (("x", "x breaks", "--evidence", "ev.log"), folder)):
            with self.subTest(args=args, cwd=cwd):
                got = self.flag(*args, cwd=cwd)
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertIn("an evidence path may not hold a newline", got.stderr)
        self.assertEqual(self.events(), before)

    def test_an_idea_the_triage_would_not_read_back_is_refused(self):
        # A sender in no repo, whose folder, its repo in the header, holds a newline.
        odd = self.tmp / "c\nd"
        odd.mkdir()
        before = self.events()
        got = self.flag("x", "cache it", "--idea", "--problem", "slow", cwd=odd)
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertIn("the triage would not read this idea back as written", got.stderr)
        self.assertEqual(self.events(), before)
        # A plain flag, which a chief reads, is filed.
        self.assertEqual(self.flag("x", "x breaks", cwd=odd).returncode, 0)

    def test_an_idea_with_no_observation_or_a_problem_with_no_idea_is_refused(self):
        before = self.events()
        for args, why in ((("x", "cache it", "--idea"), "an idea needs --problem or --evidence"),
                          (("x", "cache it", "--idea", "--problem", " "), "an idea needs --problem or --evidence"),
                          (("x", "x breaks", "--problem", "slow"), "--problem goes with --idea"),
                          # A line its parser would read as the problem or the evidence.
                          (("x", "cache it", "--idea", "--problem", "slow\nso slow"), "--problem takes one line"),
                          (("x", "cache it\nevidence: /etc/hosts", "--idea", "--problem", "slow"),
                           "no line of an idea may start with problem: or evidence: "),
                          (("x", "cache it\nproblem: none", "--idea", "--problem", "slow"),
                           "no line of an idea may start with problem: or evidence: "),
                          (("x", "evidence: none", "--idea", "--problem", "slow"),
                           "no line of an idea may start with problem: or evidence: "),
                          # A key of its own would hide a later filing's evidence and source from the triage.
                          (("x", "cache it", "--idea", "--problem", "slow", "--key", "k-1"),
                           "--key goes with a flag, not --idea")):
            with self.subTest(args):
                got = self.flag(*args)
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertIn(why, got.stderr)
        self.assertEqual(self.events(), before)

    def test_a_ledger_refusal_exits_1_with_its_reason(self):
        got = self.flag("x", "x breaks", "--key", "bad key")
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn("Bad key", got.stderr)
        self.assertEqual(self.items(self.cos_x), [])


if __name__ == "__main__":
    unittest.main()
