"""`cos handoff` (cos/bin/handoff.py): a thread's brief filed as one keyed request on its repo's ledger, and a ring to
that ledger's live chief. The ledger is the real one on temp ledgers and git repos; Reason and the chief's session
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
sys.path.insert(0, str(ROOT / "cos/bin"))
import spec  # noqa: E402
GIT = ("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")
BRIEF = ("## Goal\nShip it.\n\n## Done criteria\n- It works. proof: a test.\n\n## Open choices\n(none)\n\n"
         "## Scope\nThis repo.\nfiles: src/a.py docs/\n")


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def git(where, *args):
    return subprocess.run([*GIT, "-C", str(where), *args], check=True, capture_output=True, text=True).stdout.strip()


class HandoffTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos handoff ")
        self.addCleanup(folder.cleanup)
        t = self.tmp = Path(folder.name).resolve()
        self.bin = t / "bin"
        self.bin.mkdir()
        stub(self.bin, "ledger", f"PYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -c "
                                 f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"")
        stub(self.bin, "reason-network", f'case $1 in who) f={shlex.quote(str(t))}/who-$CLAUDE_CODE_SESSION_ID; '
                                         f'[ -e "$f" ] && cat "$f" || echo \'{{"person":"me","sessions":[]}}\' ;; '
                                         f'send) shift; echo "$*" >>{shlex.quote(str(t))}/sent ;; esac')
        self.state = t / "state"
        self.x = self.repo("x")
        self.cos_x = self.ledger("cos-x", self.x)
        self.me = self.ledger("cos-me", self.repo("me"))
        # The thread: a session outside any lead, in a worktree of x.
        self.thread = t / "x-thread"
        git(self.x, "worktree", "add", "-q", "-b", "feat/thread", str(self.thread))
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID")}
        self.env.update(PATH=f"{self.bin}:{os.environ['PATH']}", COS_STATE=str(self.state),
                        XDG_STATE_HOME=str(t / "xdg"), REASON_NETWORK=str(self.bin / "reason-network"),
                        CLAUDE_CODE_SESSION_ID="conv-thread")
        self.briefs = self.cos_x / "briefs"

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

    def brief(self, name="probe", text=BRIEF, evidence=True):
        """A brief under cos-x's briefs/, with its evidence folder beside it unless not evidence."""
        if evidence:
            (self.briefs / "evidence" / name).mkdir(parents=True)
            (self.briefs / "evidence" / name / "run.log").write_text("the gap\n")
        self.briefs.mkdir(exist_ok=True)
        (self.briefs / f"{name}.md").write_text(text)
        return self.briefs / f"{name}.md"

    def handoff(self, *args, cwd=None, env=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({['handoff', *args]!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, errors="surrogateescape",
                              cwd=cwd or self.thread, env=env or self.env)

    def ledger_run(self, *args, ledger=None):
        return subprocess.run(["ledger", *args], check=True, capture_output=True, text=True,
                              env=dict(self.env, LEDGER_DIR=str(ledger or self.cos_x))).stdout

    def requests(self, ledger=None):
        """Each request on the ledger, as `ledger show` gives it: id, state and fields (text, key)."""
        board = json.loads(self.ledger_run("board", "--all", "--json", ledger=ledger))
        return [json.loads(self.ledger_run("show", r["id"], "--json", ledger=ledger)) for r in board["requests"]]

    def sends(self):
        sent = self.tmp / "sent"
        return sent.read_text().splitlines() if sent.exists() else []

    def events(self):
        return {p.parent.name: p.read_text() for p in self.state.glob("*/events.jsonl")}

    def test_a_handoff_files_one_request_naming_brief_evidence_sender_and_overlap_and_rings_the_live_chief(self):
        self.chief(self.cos_x)
        brief = self.brief()
        got = self.handoff(str(brief))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed req-1 in cos-x; rang its chief\n")
        [req] = self.requests()
        sha = git(self.thread, "rev-parse", "--short=7", "HEAD")
        self.assertEqual(req["fields"]["text"],
                         f"HANDOFF probe from -/- (claude-code:conv-thread) in {self.thread} @ feat/thread {sha}: "
                         f"start a lead from the brief {shlex.quote(str(brief))}\n"
                         f"evidence: {shlex.quote(str(self.briefs / 'evidence' / 'probe'))}\n"  # the folder has a space
                         f"overlap: none")
        self.assertEqual(req["fields"]["key"], "handoff:probe")
        self.assertEqual(self.requests(self.me), [])
        # The address Reason lists for the chief's conversation now, never the ledger's name.
        self.assertEqual(self.sends(), [f"me/cos-x-2@m HANDOFF req-1 in cos-x: start a lead from the brief {shlex.quote(str(brief))}. "
                                        f"Read it with `ledger show req-1`. (inbox #2)"])

    def test_a_chief_registered_before_its_ledgers_first_write_takes_the_handoff(self):
        # `cos chief` writes chief.json; events.jsonl comes with the ledger's first write.
        (self.cos_x / "events.jsonl").unlink()
        self.assertEqual(self.handoff("--where", "probe").returncode, 0)
        got = self.handoff(str(self.brief()))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed req-1 in cos-x; no live chief reached, so the next cos watchdog --auto "
                                     "pass that reads this ledger rings its chief\n")
        self.assertEqual([r["fields"]["key"] for r in self.requests()], ["handoff:probe"])

    def test_a_second_run_finds_the_request_and_rings_no_one(self):
        self.chief(self.cos_x)
        brief = self.brief()
        self.assertEqual(self.handoff(str(brief)).returncode, 0)
        # Another evidence path, from the repo's main checkout: the brief's name keys the request.
        (self.briefs / "more").mkdir()
        again = self.handoff(str(brief), "--evidence", str(self.briefs / "more"), cwd=self.x)
        self.assertEqual((again.returncode, again.stderr), (0, ""))
        self.assertEqual(again.stdout, "req-1 already open in cos-x (key handoff:probe); its chief was rung with it "
                                       "already\n")
        self.assertEqual((len(self.requests()), len(self.sends())), (1, 1))
        # Once the chief closes it, the name still finds it, and says so.
        self.ledger_run("set", "req-1", "state=done")
        done = self.handoff(str(brief))
        self.assertEqual((done.returncode, done.stdout), (0, "req-1 already filed in cos-x (key handoff:probe) and done; "
                                                             "not filed or rung again: a brief for new work needs a name "
                                                             "of its own\n"))
        self.assertEqual((len(self.requests()), len(self.sends())), (1, 1))

    def test_a_brief_name_no_key_can_hold_is_keyed_by_its_hash(self):
        for name in ("two words", "n" * 113):
            with self.subTest(name=name[:20]):
                brief = self.brief(name)
                first, again = self.handoff(str(brief)), self.handoff(str(brief))
                self.assertEqual(first.returncode, 0, first.stderr)
                key = self.requests()[-1]["fields"]["key"]
                self.assertRegex(key, r"^handoff#[0-9a-f]{16}$")
                self.assertIn(f"already open in cos-x (key {key})", again.stdout)
        self.assertEqual(len({r["fields"]["key"] for r in self.requests()}), 2)

    def test_a_caller_in_another_encoding_files_the_brief_path_as_it_is(self):
        brief = self.brief("café")
        got = self.handoff(str(brief), env=dict(self.env, PYTHONIOENCODING="latin-1"))
        self.assertEqual(got.returncode, 0, got.stderr)
        [req] = self.requests()
        self.assertIn(f"start a lead from the brief {shlex.quote(str(brief))}\n", req["fields"]["text"])

    def test_with_no_live_chief_the_request_is_filed_and_its_ring_stays_pending(self):
        got = self.handoff(str(self.brief()))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "filed req-1 in cos-x; no live chief reached, so the next cos watchdog --auto "
                                     "pass that reads this ledger rings its chief\n")
        self.assertEqual([r["state"] for r in self.requests()], ["todo"])
        self.assertEqual(self.sends(), [])

    def test_a_brief_out_of_the_spec_is_refused_with_its_lines_and_writes_nothing(self):
        self.chief(self.cos_x)
        brief = self.brief(text=BRIEF.replace("## Open choices\n(none)\n", "").replace(" proof: a test", ""))
        before = self.events()
        got = self.handoff(str(brief))
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertEqual(got.stderr, f"{brief}: no \"## Open choices\" heading\n"
                                     f"{brief}: done criterion 1 has no \"proof:\" text: It works..\n"
                                     f"{spec.TEMPLATE}\n")
        self.assertEqual((self.events(), self.sends()), (before, []))

    def test_a_repo_with_no_ledger_exits_3_and_writes_nothing(self):
        lone = self.repo("lone")
        brief = self.brief()
        before = self.events()
        line = (f"no ledger for {lone} on this machine ({self.state}), so no chief takes a hand-off for it: build the "
                f"change in this session\n")
        for args, cwd in (((str(brief),), lone), ((str(brief), "--repo", str(lone)), None), (("--where", "probe"), lone)):
            with self.subTest(args=args, cwd=cwd):
                got = self.handoff(*args, cwd=cwd)
                self.assertEqual((got.returncode, got.stdout, got.stderr), (3, line, ""))
        self.assertEqual((self.events(), self.sends()), (before, []))

    def test_a_ledger_folder_the_scan_cannot_read_refuses_rather_than_reads_as_no_ledger(self):
        brief = self.brief()
        self.cos_x.chmod(0o600)
        self.addCleanup(self.cos_x.chmod, 0o755)
        if os.access(self.cos_x / "chief.json", os.F_OK):
            self.skipTest("this runner enters a folder without search permission")
        got = self.handoff("--where", "fresh")
        self.cos_x.chmod(0o755)
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertIn(f"cos handoff: cannot read the state root, so whether a chief works in {self.thread} is unknown: ",
                      got.stderr)
        self.assertIn(str(self.cos_x), got.stderr)
        self.assertEqual(brief.read_text(), BRIEF)

    def test_a_repo_two_ledgers_share_or_a_folder_git_cannot_read_is_refused_and_writes_nothing(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        brief = self.brief()
        got = self.handoff(str(brief), "--repo", str(plain))
        self.assertEqual((got.returncode, got.stdout, got.stderr), (2, "", f"cos handoff: not a git repo: {plain}\n"))
        self.chief(self.cos_x)
        self.ledger("cos-x.codex", self.x)
        before = self.events()
        for args in ((str(brief),), ("--where", "probe")):
            with self.subTest(args=args):
                got = self.handoff(*args)
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertEqual(got.stderr, f"cos handoff: {self.thread} is the repo of 2 ledgers, cos-x, cos-x.codex: "
                                             f"name one\n")
        self.assertEqual((self.events(), self.sends()), (before, []))

    def test_a_brief_or_evidence_outside_the_ledgers_briefs_is_refused_naming_that_folder(self):
        self.chief(self.cos_x)
        brief, briefs = self.brief(), f"{self.cos_x}/briefs"
        loose, scratch = self.tmp / "loose.md", self.tmp / "scratchpad"
        loose.write_text(BRIEF)
        scratch.mkdir()
        (self.briefs / "linked").symlink_to(scratch)
        bare = self.brief("bare", evidence=False)
        (self.briefs / "more.log").write_text("more\n")
        nested = self.briefs / "tell" / "probe.md"
        nested.parent.mkdir()
        nested.write_text(BRIEF)
        # Its stem keys the request, so api.txt would take the key of api.md.
        text = self.briefs / "api.txt"
        text.write_text(BRIEF)
        (self.briefs / "evidence" / "api").mkdir()
        no_folder = (f"no evidence folder: save the run that shows the gap, and later answers, in "
                     f"{briefs}/evidence/bare/, or name a folder under {briefs}/ with --evidence")
        before = self.events()
        for args, why in (
                ((str(loose),), f"{loose} lies outside {briefs}/"),
                # Its stem keys the request, so a brief in a subfolder could take another's.
                ((str(nested), "--evidence", str(self.briefs / "evidence" / "probe")),
                 f"{nested} is not directly in {briefs}/"),
                ((str(text),), f"{text} is not a .md file"),
                ((str(brief), "--evidence", str(scratch)), f"{scratch} lies outside {briefs}/"),
                # A link under briefs/ to a scratchpad is the scratchpad, which is cleared.
                ((str(brief), "--evidence", str(self.briefs / "linked")), f"{scratch} lies outside {briefs}/"),
                ((str(bare),), no_folder),
                # The chief and the thread write answers into a folder, so a file alone is not enough.
                ((str(bare), "--evidence", str(self.briefs / "more.log")), no_folder),
                ((str(self.briefs / "gone.md"),), f"no brief file at {self.briefs / 'gone.md'}"),
                ((str(brief), "--evidence", str(self.briefs / "gone.log")), f"no such evidence: {self.briefs / 'gone.log'}")):
            with self.subTest(args=args):
                got = self.handoff(*args)
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertIn(f"cos handoff: {why}\n", got.stderr)
                self.assertTrue(got.stderr.endswith(f"cos handoff: write the brief and its evidence under {briefs}/ "
                                                    f"(cos handoff --where <name> prints where)\n"), got.stderr)
        self.assertEqual((self.events(), self.sends()), (before, []))

    def test_where_prints_the_paths_and_the_template_and_writes_nothing(self):
        got = self.handoff("--where", "probe")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, f"brief: {self.briefs}/probe.md\nevidence: {self.briefs}/evidence/probe/\n"
                                     f"{spec.TEMPLATE}\n")
        self.assertFalse(self.briefs.exists())
        for args in (("--where", ""), ("--where", ".probe"), ("--where", "a/b"), ("--where", "probe", "x.md"),
                     ("--where", "probe", "--evidence", "x"), ()):
            with self.subTest(args=args):
                got = self.handoff(*args)
                self.assertEqual((got.returncode, got.stdout), (2, ""))
                self.assertIn("cos handoff", got.stderr)
        self.assertEqual(self.events(), {"cos-x": "", "cos-me": ""})

    def test_where_refuses_a_taken_name_and_an_evidence_folder_outside_briefs(self):
        brief, scratch = self.brief(), self.tmp / "scratchpad"
        scratch.mkdir()
        (self.briefs / "evidence" / "linked").symlink_to(scratch)
        # Another thread's brief keeps its name; a link to a scratchpad would lose the evidence when it is cleared.
        for name, why in (("probe", f"{brief} exists: pick another name, or send it with "
                                    f"`cos handoff {shlex.quote(str(brief))}`"),
                          ("linked", f"{scratch} lies outside {self.briefs}/: make {self.briefs}/evidence/linked/ a "
                                     f"folder, not a link")):
            with self.subTest(name=name):
                got = self.handoff("--where", name)
                self.assertEqual((got.returncode, got.stdout, got.stderr), (2, "", f"cos handoff: {why}\n"))
        self.assertEqual(brief.read_text(), BRIEF)
        # The folder's real path counts before it exists, so a linked parent is outside too; a file in its place is no
        # folder to save into.
        (self.briefs / "evidence" / "afile").write_text("x")
        evidence = self.briefs / "evidence"
        for setup, name, why in (
                (lambda: None, "afile", f"{evidence}/afile exists and is no folder: move it, or pick another name"),
                (lambda: (shutil.move(str(evidence), str(self.tmp / "moved")), evidence.symlink_to(scratch)), "fresh",
                 f"{scratch}/fresh lies outside {self.briefs}/: make {evidence}/fresh/ a folder, not a link"),
                (lambda: (evidence.unlink(), evidence.write_text("x")), "fresh",
                 f"{evidence} exists and is no folder: move it")):
            with self.subTest(name=name, why=why):
                setup()
                got = self.handoff("--where", name)
                self.assertEqual((got.returncode, got.stdout, got.stderr), (2, "", f"cos handoff: {why}\n"))
        evidence.unlink()
        shutil.move(str(self.tmp / "moved"), str(evidence))
        # A file at briefs/ blocks every name.
        shutil.move(str(self.briefs), str(self.tmp / "briefs-aside"))
        self.briefs.write_text("x")
        got = self.handoff("--where", "fresh")
        self.assertEqual((got.returncode, got.stdout, got.stderr),
                         (2, "", f"cos handoff: {self.briefs} exists and is no folder: move it\n"))
        self.briefs.unlink()
        shutil.move(str(self.tmp / "briefs-aside"), str(self.briefs))
        # A name whose evidence is saved and whose brief is not yet written still prints.
        (self.briefs / "evidence" / "early").mkdir()
        got = self.handoff("--where", "early")
        self.assertEqual((got.returncode, got.stdout.splitlines()[0]), (0, f"brief: {self.briefs}/early.md"))

    def test_an_open_task_sharing_a_path_prints_its_line_and_lands_in_the_request(self):
        brief = self.brief()
        other = self.tmp / "brief other.md"
        other.write_text(BRIEF.replace("files: src/a.py docs/", "files: src/a.py"))
        for task, fields in (("other", [f"brief={other}"]),
                             # A thread is no task, so the open task started from this very brief counts too.
                             ("same", [f"brief={brief}"]),
                             ("ended", [f"brief={other}", "state=active", "state=done"])):
            self.ledger_run("new", "--lead", task, "--", task, f"Task {task}")
            self.ledger_run("set", task, f"repo={self.x}", f"branch=feat/{task}", *fields[:1])
            for state in fields[1:] or ["state=active"]:
                self.ledger_run("set", task, state)
        got = self.handoff(str(brief))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        [req] = self.requests()
        hits = "overlap: other: src/a.py (declared)\noverlap: same: docs (declared), src/a.py (declared)"
        self.assertEqual(got.stdout, f"{hits}\nfiled {req['id']} in cos-x; no live chief reached, so the next "
                                     f"cos watchdog --auto pass that reads this ledger rings its chief\n")
        self.assertTrue(req["fields"]["text"].endswith(f"\n{hits}"), req["fields"]["text"])

    def test_a_request_past_the_argv_limit_is_filed(self):
        # 120 paths of 10,000 characters: one overlap line of 1.2 MB, past macOS's 1 MiB for all of argv and Linux's
        # 128 KiB for one argument.
        paths = " ".join(f"src/{i:03d}/{'x' * 10_000}" for i in range(120))
        brief = self.brief(text=BRIEF.replace("files: src/a.py docs/", f"files: {paths}"))
        other = self.tmp / "other.md"
        other.write_text(brief.read_text())
        self.ledger_run("new", "--lead", "other", "--", "other", "Task other")
        self.ledger_run("set", "other", f"repo={self.x}", "branch=feat/other", f"brief={other}", "state=active")
        got = self.handoff(str(brief))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        [req] = self.requests()
        self.assertGreater(len(req["fields"]["text"]), 1 << 20)
        self.assertTrue(req["fields"]["text"].endswith(" (declared)"), req["fields"]["text"][-100:])

    def test_an_overlap_path_in_bytes_no_utf8_reads_prints_as_those_bytes_and_lands_escaped(self):
        # A commit of branch feat/bytes adds docs/<0xff>.md, which no APFS folder can hold, so through a temp index.
        env = dict(os.environ, GIT_INDEX_FILE=str(self.tmp / "index"))

        def run(*args, data=None):
            return subprocess.run([*GIT, "-C", str(self.x), *args], input=data, env=env, check=True,
                                  capture_output=True).stdout.strip()
        blob = run("hash-object", "-w", "--stdin", data=b"x\n")
        run("update-index", "--add", "--cacheinfo", b"100644," + blob + b",docs/\xff.md")
        run("update-ref", "refs/heads/feat/bytes", run("commit-tree", run("write-tree"), "-p", "main", "-m", "bytes"))
        self.ledger_run("new", "--lead", "bytes", "--", "bytes", "Task bytes")
        self.ledger_run("set", "bytes", f"repo={self.x}", "branch=feat/bytes", "state=active")
        got = self.handoff(str(self.brief()))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertTrue(got.stdout.startswith("overlap: bytes: docs/\udcff.md (committed)\nfiled req-"), got.stdout)
        [req] = self.requests()
        self.assertTrue(req["fields"]["text"].endswith("\noverlap: bytes: docs/\\udcff.md (committed)"),
                        req["fields"]["text"])

    def test_an_overlap_lookup_that_fails_goes_into_the_request_and_refuses_nothing(self):
        lost = self.tmp / "x-lost"
        git(self.x, "worktree", "add", "-q", "-b", "lost", str(lost))
        (lost / ".git").write_text("gitdir: /nonexistent\n")
        self.ledger_run("new", "--lead", "lost", "--", "lost", "Task lost")
        self.ledger_run("set", "lost", f"repo={self.x}", "branch=lost", f"worktree={lost}")
        got = self.handoff(str(self.brief()))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertTrue(got.stderr.startswith("cos handoff: overlap lookup failed: task lost: git rev-parse "),
                        got.stderr)
        [req] = self.requests()
        self.assertTrue(got.stdout.startswith(f"filed {req['id']} in cos-x;"), got.stdout)
        last = req["fields"]["text"].splitlines()[-1]
        self.assertTrue(last.startswith("overlap: lookup failed: task lost: git rev-parse "), last)

    def test_a_ledger_refusal_exits_1_with_its_reason(self):
        real = self.tmp / "real-bin"
        real.mkdir()
        (self.bin / "ledger").rename(real / "ledger")
        stub(self.bin, "ledger", f'[ "$1" = request ] && {{ echo "Disk full." >&2; exit 1; }}; '
                                 f'exec {shlex.quote(str(real / "ledger"))} "$@"')
        got = self.handoff(str(self.brief()))
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertEqual(got.stderr, "cos handoff: ledger request in cos-x failed: Disk full.\n")
        self.assertEqual(self.events(), {"cos-x": "", "cos-me": ""})


class SkillTests(unittest.TestCase):
    def test_the_handoff_skill_ships_names_the_command_and_leaves_the_brief_shape_to_it(self):
        text = (ROOT / "cos/skills/handoff/SKILL.md").read_text()
        self.assertIn("name: handoff", text)
        self.assertIn("cos handoff --where", text)
        self.assertIn("cos handoff <brief path>", text)
        for heading in ("Goal", "Done criteria", "Open choices", "Scope"):
            self.assertNotIn(f"## {heading}", text)


if __name__ == "__main__":
    unittest.main()
