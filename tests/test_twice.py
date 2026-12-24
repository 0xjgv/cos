"""Every cos command is safe to run twice, and an install leaves nothing stale: each command here runs on a scratch machine
(lab.Lab), runs again, and some are killed at each change they make and run again, and what the machine then holds is
compared with one clean run."""
import contextlib
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab import ROOT, Lab, diff  # noqa: E402

PR = "https://github.com/o/repo/pull/1"
LEAD, SHELL = {"CLAUDE_CODE_SESSION_ID": "lead"}, {"CLAUDE_CODE_SESSION_ID": ""}
AS_LEAD = {**LEAD, "LEDGER_AS": "lead-a"}
START = ["cos", "start", "lead-a", "--repo", "{repo}", "--branch", "feat-a", "--title", "T", "--brief", "{home}/brief.md",
         "--done", "D"]
MAC = unittest.skipUnless(sys.platform == "darwin", "launchd is macOS only")


def node(conclusion="SUCCESS", **more):
    """PR as GitHub answers it."""
    check = {"name": "unit", "conclusion": conclusion, "detailsUrl": ""}
    return {"state": "OPEN", "number": 1, "title": "T", "url": PR, "headRefName": "feat", "headRefOid": "a1" * 20,
            "baseRefName": "main", "baseRefOid": "b0", "headRepository": {"nameWithOwner": "o/repo"},
            "author": {"login": "me"}, "mergeable": "MERGEABLE", "reviewDecision": None, "commits": {"nodes": [{"commit": {
                "statusCheckRollup": {"state": conclusion, "contexts": {"nodes": [check]}}}}]}, **more}


def hook(event, **more):
    return json.dumps({"session_id": "lead", "hook_event_name": event, "cwd": "/", **more})


def ok(got):
    if got.returncode:
        raise AssertionError(f"set-up: {got.args}: {got.stdout}{got.stderr}")
    return got


def started(lab):
    ok(lab.run(*[a.format(repo=lab.repo, home=lab.home) for a in START]))


def merged(lab):
    started(lab)
    lab.sh("ledger", "set", "lead-a", f"pr={PR}", "state=review")
    lab.put("pr", {"state": "MERGED", "headRefOid": "a1"})


def husk(lab):
    started(lab)
    lab.put("husk", 1)


def failing(lab):
    """A PR whose CI fails, watched by the live session lead, which its wake reached."""
    lab.put("pr", node("FAILURE"))
    lab.put("who-lead", "me/lead@m")
    ok(lab.run("cos", "watch", PR, **LEAD))
    ok(lab.run("cos", "wakes", **SOON))


SOON = {"COS_SETTLE_MAX_MIN": "0", "COS_POLL_S": "1", "COS_POLL_HOT_S": "1"}


def memories(lab):
    old = lab.home / ".claude/projects" / "".join(c if c.isalnum() else "-" for c in str(lab.repo)) / "memory"
    old.mkdir(parents=True)
    (old / "MEMORY.md").write_text("- [A](a.md)\n")
    (old / "a.md").write_text("a\n")


def leftovers(lab):
    (lab.state / ".sweeps").mkdir()
    (lab.state / ".sweeps/doctor").write_text("900 12.5\n")
    (lab.ledger / "heartbeat.lock").write_text("")


def older_job(lab):
    ok(lab.run("cos", "install-launchd", REX_SERVER="unix:///old"))


def retired_job(lab):
    """A machine of a cos that ran its host from a job of its own, before com.0xjgv.cos."""
    older_job(lab)
    agents, jobs = lab.home / "Library/LaunchAgents", lab.get("jobs")
    os.rename(agents / "com.0xjgv.cos.plist", agents / "com.0xjgv.cos-teammates.plist")
    old = agents / "com.0xjgv.cos-teammates.plist"
    old.write_text(jobs["com.0xjgv.cos"].replace("<string>com.0xjgv.cos</string>", "<string>com.0xjgv.cos-teammates</string>"))
    lab.put("jobs", {"com.0xjgv.cos-teammates": old.read_text()})


def nothing(lab):
    pass


# Each command that converges: how the machine stands before it, the command, its environment, and the exit code of a
# second run, which some refuse.
CONVERGE = {
    "machine --write": (nothing, ["cos", "machine", "--write"], {}, 0),
    "chief --version": (nothing, ["cos", "chief", "--version"], {}, 0),
    "memory migrate": (memories, ["cos", "memory", "migrate"], {}, 0),
    "start": (nothing, START, {}, 0),
    "teammate new": (nothing, ["cos", "teammate", "new", "helper", "--description", "answers"], {}, 1),
    "terms --hook": (nothing, ["cos", "terms", "--hook"], {"COS_ROLE": "chief", "COS_TERMS": "0123456789abcdef"}, 0),
    "set": (nothing, ["cos", "set", "*", "note", "hi", "--for", "2h"], LEAD, 0),
    "watch": (failing, ["cos", "watch", PR], LEAD, 0),
    "unwatch": (failing, ["cos", "unwatch", PR], LEAD, 0),
    "claim-hook, a session's end": (failing, ["cos", "claim-hook"], {"input": hook("SessionEnd", reason="clear")}, 0),
    "claim-hook, a session's start": (failing, ["cos", "claim-hook"], {"input": hook("SessionStart", source="startup")}, 0),
    "close": (merged, ["cos", "close", "lead-a"], {}, 0),
    "revive": (husk, ["cos", "revive"], {}, 0),
    "leftovers --remove": (leftovers, ["cos", "leftovers", "--remove"], {}, 0),
    "board --delta": (nothing, ["cos", "board", "--delta"], {}, 0),
}
CONVERGE_MAC = {
    "install-launchd": (nothing, ["cos", "install-launchd"], {}, 0),
    "install-launchd, older job": (older_job, ["cos", "install-launchd"], {}, 0),
    "install-launchd, a retired job alone": (retired_job, ["cos", "install-launchd", "--refresh"], {}, 0),
    "install-launchd --refresh": (older_job, ["cos", "install-launchd", "--refresh"], {}, 0),
}


# The outside calls that change something: a second run of a command that converges makes none.
CHANGES = {"launchctl": ("bootout", "bootstrap", "kickstart"), "rex-agents": ("launch", "resume"), "reason-network": ("send",)}


class Twice(unittest.TestCase):
    """A case's run and rerun on a machine of its own."""

    def ready(self, before):
        lab = Lab()
        self.addCleanup(shutil.rmtree, lab.root, True)
        self.addCleanup(shutil.rmtree, f"{lab.root}-kept", True)
        before(lab)
        return lab

    def go(self, lab, argv, env, **kw):
        return lab.run(*[a.format(repo=lab.repo, home=lab.home) for a in argv], **kw, **env)

    def converges(self, cases):
        for name, (before, argv, env, code) in cases.items():
            with self.subTest(name):
                lab = self.ready(before)
                first = self.go(lab, argv, env)
                self.assertEqual(first.returncode, 0, first.stderr)
                once = lab.snap()
                second = self.go(lab, argv, env)
                self.assertEqual(second.returncode, code, second.stderr)
                changed = diff(once, lab.snap())
                self.assertFalse(changed, f"a second `{' '.join(argv)}` changed {changed[:1]}")
                calls = [c for name, verbs in CHANGES.items() for c in lab.calls(name) if c[1:2] and c[1] in verbs]
                self.assertEqual(calls, [], f"a second `{' '.join(argv)}` called {calls[:1]}")

    def survives(self, before, argv, env={}, skip=(), run=None, snap=Lab.snap, at=lambda lab, what: True):
        """Killed at each change it makes that at(lab, what) keeps, then run again, argv ends as one clean run does, less
        the paths that end with one of skip; run(lab, **kw) runs it."""
        run = run or (lambda lab, **kw: self.go(lab, argv, env, **kw))
        lab = self.ready(before)
        lab.save()
        ok(run(lab))
        events, clean = [e for e in lab.events() if at(lab, e[2])], snap(lab)
        self.assertTrue(events, "a clean run changes something")
        for n, kind, what in events:
            lab.restore()
            cut = run(lab, kill=n)
            self.assertEqual((cut.returncode, lab.events()[-1][:2]), (-signal.SIGKILL, [n, kind]), "killed where it should be")
            again = run(lab)
            changed = [d for d in diff(clean, snap(lab)) if not d.split(": ")[0].endswith(tuple(skip) or "\0")]
            case = f"`{' '.join(map(str, argv))}` killed at {n} of {len(events)}, {kind} {lab.norm(str(what))}, then run again"
            self.assertEqual(again.returncode, 0, f"{case}: {again.stdout}{again.stderr}")
            self.assertFalse(changed, f"{case}, differs from one clean run: {changed[:1]}")


class Converge(Twice):
    def test_a_second_run_changes_nothing(self):
        self.converges(CONVERGE)

    @MAC
    def test_a_second_launchd_install_changes_nothing(self):
        self.converges(CONVERGE_MAC)

    def test_a_second_chief_or_asker_is_refused_while_the_first_runs(self):
        for role in ("chief", "asker"):
            with self.subTest(role):
                lab = self.ready(lambda lab: lab.put("nest", 1))
                ok(lab.run("cos", role))
                code, err = lab.get("second")
                self.assertEqual((code, len(lab.get("convs"))), (1, 1), err)

    def test_chief_version_makes_no_folder(self):
        lab = self.ready(lambda lab: shutil.rmtree(lab.state))
        ok(lab.run("cos", "chief", "--version"))
        self.assertFalse(lab.state.exists())


class Killed(Twice):
    def test_start_leaves_a_task_no_launch_recorded(self):
        # A worker of the caller's that has the task's name, and a task nobody assigned.
        lab = self.ready(started)
        lab.sh("ledger", "new", "lead-b", "T")
        lab.put("panes", [dict(p, name="lead-b") for p in lab.get("panes")])
        got = ok(lab.run(*[a.format(repo=lab.repo, home=lab.home).replace("lead-a", "lead-b").replace("feat-a", "feat-b")
                           for a in START]))
        self.assertIn("already has a live worker", got.stdout)
        self.assertEqual(lab.task("lead-b")["state"], "todo")

    def test_start(self):
        # The ledger's events are left out, since a rerun records its fields again; the task they make is not.
        def snap(lab):
            t = lab.task("lead-a")
            return {**lab.snap(), "task": lab.norm(json.dumps([t["state"], t["fields"]], sort_keys=True))}
        self.survives(nothing, START, skip=["events.jsonl"], snap=snap)

    def test_start_retry_records_the_build_that_launched_the_live_worker(self):
        lab = self.ready(nothing)
        source = lab.root / "build"
        shutil.copytree(ROOT / "cos", source / "cos", ignore=shutil.ignore_patterns("__pycache__"))
        stamp = source / "cos/__init__.py"
        stamp.write_text('__version__ = "0.21.0"\n__commit__ = "a47ae11"\n')
        lab.runs(source)
        lab.save()
        ok(self.go(lab, START, {}))
        terms = lab.task("lead-a")["fields"]["terms_digest"]
        activated = max(n for n, kind, what in lab.events() if kind == "open" and what == str(lab.ledger / "events.jsonl"))
        lab.restore()
        cut = self.go(lab, START, {}, kill=activated)
        self.assertEqual(cut.returncode, -signal.SIGKILL, cut.stderr)
        self.assertEqual(lab.get("launches"), ["lead-a"])
        self.assertNotIn("cos_build", lab.task("lead-a")["fields"])

        stamp.write_text('__version__ = "0.21.0"\n__commit__ = "b51be22"\n')
        ok(self.go(lab, START, {}))
        task = lab.task("lead-a")
        self.assertEqual((task["state"], task["fields"]["cos_build"], task["fields"]["terms_digest"]),
                         ("active", "a47ae11", terms))
        self.assertEqual(lab.get("launches"), ["lead-a"])
        self.assertNotIn("launch_pending", task["fields"])

    def test_leftovers(self):
        self.survives(leftovers, ["cos", "leftovers", "--remove"])

    @MAC
    def test_install_launchd(self):
        for name, (before, argv, _, _) in CONVERGE_MAC.items():
            with self.subTest(name):
                self.survives(before, argv)


class Once(Twice):
    """A command that files a record or sends a message, retried with its key: one record, one send."""

    def counts(self, lab):
        return {**{k: len(lab.log(k)) for k in ("new", "ask", "answer", "fire", "rung", "decision")},
                "sent": len(lab.get("sent", []))}

    def due(lab):
        lab.chief()
        lab.sh("ledger", "request", "check the canary", "--when", "2026-01-01T00:00Z")

    def evidence(lab):
        lab.chief()
        (lab.ledger / "briefs/evidence/fix").mkdir(parents=True)
        (lab.ledger / "briefs/evidence/fix/run.txt").write_text("gap\n")
        shutil.copy(lab.home / "brief.md", lab.ledger / "briefs/fix.md")

    # The command, what one run adds, and whether the chief is rung for it.
    RINGS = {
        "tell": (Lab.chief, ["cos", "tell", "DONE: PR 7"], AS_LEAD, {"ask": 1}),
        "flag": (Lab.chief, ["cos", "flag", "cos-repo", "board drops a line"], AS_LEAD, {"ask": 1}),
        "handoff": (evidence, ["cos", "handoff", "{home}/.local/state/cos/cos-repo/briefs/fix.md"], AS_LEAD,
                    {"new": 1, "ask": 1}),
        "promises --auto": (due, ["cos", "promises", "--auto"], {}, {"ask": 1}),
    }

    def test_a_retry_adds_no_record_and_rings_no_one(self):
        for name, (before, argv, env, adds) in self.RINGS.items():
            with self.subTest(name):
                lab = self.ready(before)
                was = self.counts(lab)
                for _ in range(2):
                    got = self.go(lab, argv, env)
                    self.assertEqual(got.returncode, 0, got.stderr)
                ok(lab.run("cos", "watchdog", "--auto"))
                self.assertEqual(self.counts(lab), {k: n + {**adds, "rung": 1, "sent": 1}.get(k, 0) for k, n in was.items()})

    def test_a_ring_that_failed_goes_once_reason_is_back(self):
        for name, (before, argv, env, _) in self.RINGS.items():
            for retry in (True, False):
                with self.subTest(name, retry=retry):
                    lab = self.ready(before)
                    lab.put("down", 1)
                    self.go(lab, argv, env)
                    (lab.ext / "down").unlink()
                    if retry and name != "promises --auto":  # what fired is not fired again: the watchdog rings
                        self.assertIn("rang its chief", self.go(lab, argv, env).stdout)
                    for _ in range(2):
                        ok(lab.run("cos", "watchdog", "--auto"))
                    self.assertEqual(len(lab.get("sent", [])), 1)

    def test_killed_at_each_change_and_retried_it_files_once_and_rings(self):
        for name, (before, argv, env, adds) in self.RINGS.items():
            lab = self.ready(before)
            lab.save()
            was = self.counts(lab)
            ok(self.go(lab, argv, env))
            events = lab.events()
            for n, kind, what in events:
                with self.subTest(name, killed=f"{n}, {kind} {lab.norm(str(what))}"):
                    lab.restore()
                    self.assertEqual(self.go(lab, argv, env, kill=n).returncode, -signal.SIGKILL)
                    ok(self.go(lab, argv, env))
                    ok(lab.run("cos", "watchdog", "--auto"))
                    now = self.counts(lab)
                    self.assertEqual({k: now[k] - was[k] for k in ("new", "ask", "rung")}, {"new": 0, "rung": 1, **adds})
                    # One killed after Reason took its message and before the ledger says so sends it again.
                    self.assertIn(now["sent"], (1, 2) if kind != "call" or what[0] == "reason-network" else (1,))

    def test_tell_files_other_words_and_the_same_words_once_answered(self):
        lab = self.ready(Lab.chief)
        for words in ("DONE: PR 7", "DONE: PR 8"):
            ok(lab.run("cos", "tell", words, **AS_LEAD))
        lab.sh("ledger", "answer", "1", "seen")
        self.assertIn("filed #", ok(lab.run("cos", "tell", "DONE: PR 7", **AS_LEAD)).stdout)
        self.assertEqual(len(lab.log("ask")), 3)

    def test_a_flag_found_by_its_key_rings_with_what_it_says(self):
        lab = self.ready(Lab.chief)
        lab.put("down", 1)
        flag = ["cos", "flag", "cos-repo", "--key", "k"]
        ok(lab.run(*flag, "the board drops a line", LEDGER_AS="alice"))
        (lab.ext / "down").unlink()
        ok(lab.run(*flag, "something else", LEDGER_AS="bob"))
        [[*_, text]] = lab.get("sent")
        self.assertIn("the board drops a line", text)
        self.assertNotIn("something else", text)

    def test_a_handoff_its_chief_already_has_is_not_rung_again(self):
        # As main filed it, with no ring of its own: a lead works on it.
        lab = self.ready(Once.evidence)
        handoff = ["cos", "handoff", str(lab.ledger / "briefs/fix.md")]
        lab.sh("ledger", "request", "--as", "handoff", "--key", "handoff:fix", "--", "HANDOFF fix")
        lab.sh("ledger", "new", "fix", "Fix it")
        lab.sh("ledger", "set", "fix", "request=req-1")
        self.assertIn("its chief has it", ok(lab.run(*handoff)).stdout)
        self.assertEqual((lab.log("ask"), lab.get("sent")), ([], None))

    def test_a_handoff_rings_no_second_time_while_another_question_is_open_on_it(self):
        lab = self.ready(Once.evidence)
        handoff = ["cos", "handoff", str(lab.ledger / "briefs/fix.md")]
        ok(lab.run(*handoff))
        lab.sh("ledger", "answer", "2", "started")
        lab.sh("ledger", "ask", "req-1", "Which port?", "--to", "human")
        self.assertIn("not rung: #2 is answered", ok(lab.run(*handoff)).stdout)
        self.assertEqual((len(lab.log("ask")), len(lab.get("sent"))), (2, 1))

    def test_a_handoff_whose_board_cannot_be_read_says_so(self):
        lab = self.ready(Once.evidence)
        handoff = ["cos", "handoff", str(lab.ledger / "briefs/fix.md")]
        ok(lab.run(*handoff))
        (lab.bin / "real-ledger").write_text((lab.bin / "ledger").read_text())
        (lab.bin / "real-ledger").chmod(0o755)
        lab.stub("ledger", f"if a[:1] == ['board']: sys.exit('no board')\nos.execv({str(lab.bin / 'real-ledger')!r}, ['ledger', *a])")
        got = lab.run(*handoff)
        self.assertEqual(got.returncode, 1)
        self.assertIn("the board cannot be read", got.stderr)

    def test_other_retries_by_key_add_nothing(self):
        def orphan(lab):
            lab.chief()
            failing(lab)
            started(lab)
            lab.sh("ledger", "set", "lead-a", f"pr={PR}", "lead_conversation=claude-code:lead")
        def asked(lab):
            lab.sh("ledger", "ask", "-", "Which port?", "--to", "driver", "--key", "port")
        cases = {
            "ledger ask --key": (nothing, ["ledger", "ask", "-", "Which port?", "--to", "driver", "--key", "port"], {}, (0, 0)),
            "ledger request --key": (nothing, ["ledger", "request", "check it", "--key", "check"], {}, (0, 0)),
            "ledger answer": (asked, ["ledger", "answer", "1", "8080"], {}, (0, 1)),
            "ack": (failing, ["cos", "ack", PR, "main fails too"], LEAD, (0, 1)),
            "wakes": (failing, ["cos", "wakes"], SOON, (0, 0)),
            "watchdog --auto": (orphan, ["cos", "watchdog", "--auto"], {}, (0, 0)),
        }
        for name, (before, argv, env, codes) in cases.items():
            with self.subTest(name):
                lab = self.ready(before)
                first = self.go(lab, argv, env)
                once = self.counts(lab), lab.snap().get(".local/state/cos/cos-repo/events.jsonl")
                second = self.go(lab, argv, env)
                self.assertEqual((first.returncode, second.returncode), codes, first.stderr + second.stderr)
                self.assertEqual((self.counts(lab), lab.snap().get(".local/state/cos/cos-repo/events.jsonl")), once)


class Launchd(Twice):
    """cos install-launchd against a launchd that will not let a job go, and one whose cos serve runs this build."""

    def installed(self):
        lab = self.ready(lambda lab: None)
        ok(lab.run("cos", "install-launchd"))
        return lab, lab.home / "Library/LaunchAgents"

    @MAC
    def test_a_job_that_will_not_stop_keeps_its_file_and_is_reported(self):
        for label in ("com.0xjgv.cos", "com.0xjgv.cos-doctor"):
            with self.subTest(label):
                lab, agents = self.installed()
                job = agents / f"{label}.plist"
                old = (agents / "com.0xjgv.cos.plist").read_text().replace("unix:///r", "unix:///old").replace(
                    "<string>com.0xjgv.cos</string>", f"<string>{label}</string>")
                job.write_text(old)
                lab.put("jobs", {"com.0xjgv.cos": old, label: old})
                lab.put("stuck", [label])
                for _ in range(2):
                    got = lab.run("cos", "install-launchd", REX_SERVER="unix:///r")
                    self.assertEqual(got.returncode, 1)
                    self.assertIn(f"kept {job}: `launchctl bootout gui/{os.getuid()}/{label}` left it loaded", got.stderr)
                    self.assertEqual(job.read_text(), old)
                    self.assertEqual([p.name for p in agents.glob(".*")], [], "the file it did not put in place is gone")
                lab.put("stuck", [])
                ok(lab.run("cos", "install-launchd", REX_SERVER="unix:///r"))
                self.assertEqual(list(lab.get("jobs")), ["com.0xjgv.cos"])
                self.assertEqual([p.name for p in agents.iterdir()], ["com.0xjgv.cos.plist"])

    @MAC
    def test_an_install_that_cannot_write_its_file_leaves_the_job_running(self):
        lab, agents = self.installed()
        agents.chmod(0o500)
        self.addCleanup(agents.chmod, 0o700)
        self.assertNotEqual(lab.run("cos", "install-launchd", REX_SERVER="unix:///new").returncode, 0)
        self.assertEqual(list(lab.get("jobs")), ["com.0xjgv.cos"])

    @MAC
    def test_a_file_that_is_a_link_is_written_where_it_points(self):
        lab, agents = self.installed()
        job, real = agents / "com.0xjgv.cos.plist", lab.home / "dotfiles.plist"
        os.rename(job, real)
        job.symlink_to(real)
        ok(lab.run("cos", "install-launchd", REX_SERVER="unix:///new"))
        self.assertTrue(job.is_symlink())
        self.assertIn("unix:///new", real.read_text())
        # With the link in a folder it may not write, the job still loads.
        agents.chmod(0o500)
        self.addCleanup(agents.chmod, 0o700)
        ok(lab.run("cos", "install-launchd", REX_SERVER="unix:///locked"))
        self.assertIn("unix:///locked", lab.get("jobs")["com.0xjgv.cos"])
        agents.chmod(0o700)
        # One whose folder is gone is not written anywhere else.
        job.unlink()
        job.symlink_to(lab.home / "gone/../serve.plist")
        (lab.home / "serve.plist").write_text("mine")
        self.assertNotEqual(lab.run("cos", "install-launchd", REX_SERVER="unix:///newer").returncode, 0)
        self.assertEqual((lab.home / "serve.plist").read_text(), "mine")
        self.assertEqual(list(lab.get("jobs")), ["com.0xjgv.cos"])

    @MAC
    def test_a_job_file_in_another_case_is_the_job_not_a_retired_one(self):
        lab, agents = self.installed()
        job = agents / "com.0xjgv.cos.plist"
        os.rename(job, agents / "Com.0xjgv.cos.plist")
        if not job.exists():
            self.skipTest("this disk tells case apart")
        for argv, server in ((["--refresh"], "unix:///r"), ([], "unix:///new")):
            got = ok(lab.run("cos", "install-launchd", *argv, REX_SERVER=server))
            self.assertNotIn("Removed", got.stdout)
            self.assertIn(server, job.read_text())
            self.assertEqual(lab.get("jobs"), {"com.0xjgv.cos": job.read_text()})

    @MAC
    def test_a_retired_job_is_stopped_by_the_label_its_file_names(self):
        lab, agents = self.installed()
        text = (agents / "com.0xjgv.cos.plist").read_text().replace("<string>com.0xjgv.cos</string>", "<string>com.0xjgv.cos-doctor</string>")
        (agents / "renamed.plist").write_text(text)
        lab.put("jobs", {**lab.get("jobs"), "com.0xjgv.cos-doctor": text})
        ok(lab.run("cos", "install-launchd"))
        self.assertEqual(list(lab.get("jobs")), ["com.0xjgv.cos"])
        self.assertFalse((agents / "renamed.plist").exists())

    @MAC
    def test_installs_at_once_leave_one_whole_file_and_its_job(self):
        lab, agents = self.installed()
        runs = [subprocess.Popen(["cos", "install-launchd"], env={**lab.env, "REX_SERVER": "unix:///" + "x" * 900 * n},
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for n in range(6)]
        for run in runs:
            out, err = run.communicate(timeout=120)
            self.assertEqual((run.returncode, err), (0, ""), out)
        self.assertEqual([p.name for p in agents.iterdir()], ["com.0xjgv.cos.plist"])
        self.assertEqual((agents / "com.0xjgv.cos.plist").read_text(), lab.get("jobs")["com.0xjgv.cos"])

    @MAC
    def test_a_refresh_restarts_cos_serve_only_when_it_runs_another_build(self):
        lab, _ = self.installed()
        lab.put("pid", 123)
        for build, restarts in (("123 0.0.0 \n", 0), ("122 0.0.0 \n", 1), ("123 0.19.0 b99f768\n", 1), ("", 1), (None, 1)):
            with self.subTest(build):
                lab.put("pid", 123)
                (lab.state / "serve.lock").unlink(missing_ok=True)
                if build is not None:
                    (lab.state / "serve.lock").write_text(build)
                got = ok(lab.run("cos", "install-launchd", "--refresh"))
                self.assertEqual(sum(c[1] == "kickstart" for c in lab.calls("launchctl")), restarts, got.stdout)


class Leftovers(Twice):
    """cos leftovers: what it lists, what --remove deletes, and what neither touches."""
    # What older versions wrote, by path under the state root.
    OURS = {
        ".doctor-alerted.json": '["stuck:0123"]', ".doctor-alerted.lock": "", ".sweeps/doctor": "900 757280.547217916\n",
        ".sessions/stops-0123456789abcdef.lock": "", ".sessions/failover.json": '{"caps": {}, "moved": {}}',
        ".sessions/failover.lock": "", ".sessions/revives.json": "{}", ".sessions/revives.lock": "",
        ".sessions/chief-revives.json": "{}", ".sessions/chief-revives.lock": "", ".sessions/asker-revives.json": "{}",
        ".sessions/asker-revives.lock": "", ".sessions/revive-since": "", ".sessions/revive-all-leads-since": "",
        ".sessions/claims/0123456789abcdef.json": '{"at": 1}', "cos-repo/heartbeat.lock": "", "cos-repo/pr-state.json": "{}",
        "cos-repo/chief-address.json": '{"address": "a"}', "cos-repo/chief-address.json.lock": "",
        "cos-repo/chief.lock": '{"pid": 7, "token": "secret"}'}
    # Beside them: another hand's file under a name like cos's (each passes for a sibling of another kind), a record, what
    # cos uses today, and folders that are no ledger.
    NOT_OURS = {
        ".sessions/stops-tutorial.lock": "", ".sessions/stops-0123.lock": "", ".sweeps/plan.json": "{}", ".sweeps/doctor.txt": "1 2\n",
        ".sweeps/notes.zip": "PK\x03\x04", ".sessions/claims/preferences.json": '{"at": 1}',
        ".sessions/stops-fedcba9876543210.lock": "why it stopped\n"}
    STAY = {
        **NOT_OURS, "cos-repo/deliver.lock": "", "teammates/agy/PROFILE.md": "x\n",
        ".sessions/restarts.json": "{}", "notes/chief.lock": "", "notes/pr-state.json": "{}",
        "distill/outcomes.jsonl": "{}\n", ".sessions/stops.jsonl": "{}\n", "doctor-launchd.log": "x\n",
        "profiles/lead/memory/a.md": "a\n", "verify/a1.json": "{}"}

    def put(self, root, files):
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)

    def machine(self):
        lab = self.ready(lambda lab: None)
        self.put(lab.state, {**self.OURS, **self.STAY})
        self.releases = lab.home / ".local/share/cos/releases"
        # This cos is 0.10.0, so 0.9.0 is older and 0.11.0 a newer one, whose install is under way.
        self.put(self.releases, {f"cos-{v}-py3-none-any.whl": "PK\x03\x04" for v in ("0.10.0", "0.2.0", "0.9.0", "0.11.0")})
        self.put(self.releases, {"cos-7-draft-py3-none-any.whl": "PK\x03\x04", "cos-0.8.0-py3-none-any.whl": "{}"})
        shutil.copytree(ROOT / "cos", lab.root / "src/cos", ignore=shutil.ignore_patterns("__pycache__"))
        init = lab.root / "src/cos/__init__.py"
        init.write_text(init.read_text().replace("0.0.0", "0.10.0"))
        lab.runs(lab.root / "src")
        return lab

    def files(self, lab):
        return {str(p.relative_to(lab.home)): p.lstat().st_mtime_ns for p in lab.home.rglob("*")}

    def test_the_listing_writes_nothing(self):
        lab = self.machine()
        was = self.files(lab)
        got = ok(lab.run("cos", "leftovers"))
        self.assertEqual(self.files(lab), was)
        self.assertEqual([e for e in lab.events() if e[1] != "call"], [])
        self.assertIn(f"remove 1: {lab.state}/*/heartbeat.lock\n", got.stdout)
        self.assertIn(f"remove 2: {self.releases}/cos-", got.stdout)
        self.assertNotIn("secret", got.stdout + got.stderr)

    def test_remove_deletes_what_cos_made_and_nothing_else(self):
        lab = self.machine()
        was = set(self.files(lab))
        got = ok(lab.run("cos", "leftovers", "--remove"))
        state = ".local/state/cos/"
        gone = {state + name for name in self.OURS} | {
            f".local/share/cos/releases/cos-{v}-py3-none-any.whl" for v in ("0.2.0", "0.9.0")}
        self.assertEqual(was - set(self.files(lab)), gone)
        for name in (".sessions/stops-tutorial.lock", ".sessions/stops-0123.lock", ".sweeps", ".sessions/claims"):
            self.assertIn(f"kept {lab.state / name}: cos never removes it", got.stdout)
        self.assertIn(f"kept {lab.state}/.sessions/stops-fedcba9876543210.lock: not what cos wrote there\n", got.stdout)
        self.assertIn(f"kept {self.releases}/cos-0.8.0-py3-none-any.whl: not what cos wrote there\n", got.stdout)
        self.assertNotIn("teammates/agy", got.stdout)
        for name in ("distill", ".sessions/stops.jsonl", "doctor-launchd.log", "profiles/lead/memory"):
            self.assertIn(f"kept {lab.state / name}: cos never removes it; it is yours to keep or delete\n", got.stdout)
        self.assertIn("cos keeps 1 files of verify records, 1 ledgers, and 0 worktrees and 0 branches", got.stdout)
        self.assertNotRegex(ok(lab.run("cos", "leftovers")).stdout, "(?m)^remove", "nothing is left to remove")

    def test_a_file_that_is_not_yours_to_judge_stays(self):
        # A link at a name of cos's, to a file that would pass; a folder there; and a file a process holds locked.
        lab = self.ready(lambda lab: None)
        self.put(lab.state, {"target.json": "{}", ".doctor-alerted.json/x": "", "cos-repo/chief.lock": "{}"})
        (lab.state / ".sessions").mkdir()
        (lab.state / ".sessions/revives.json").symlink_to(lab.state / "target.json")
        with open(lab.ledger / "chief.lock") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            got = ok(lab.run("cos", "leftovers", "--remove"))
        for name, why in ((".doctor-alerted.json", "not a file of yours"), (".sessions/revives.json", "not a file of yours"),
                          ("cos-repo/chief.lock", "a process holds its lock")):
            self.assertIn(f"kept {lab.state / name}: {why}\n", got.stdout)
            self.assertTrue(os.path.lexists(lab.state / name))

    def test_a_file_in_a_linked_folder_stays(self):
        # ~/.local/state/cos itself may be a link; a folder in it that leads elsewhere holds another's files.
        lab = self.ready(lambda lab: None)
        self.put(lab.state, {"verify/0123456789abcdef.json": "{}", ".sessions/x": ""})
        (lab.state / ".sessions/claims").symlink_to(lab.state / "verify")
        self.put(lab.ledger, {"heartbeat.lock": ""})
        (lab.state / "cos-alias").symlink_to(lab.ledger)
        os.rename(lab.state, lab.home / "real")
        lab.state.symlink_to(lab.home / "real")
        got = ok(lab.run("cos", "leftovers", "--remove"))
        self.assertTrue((lab.state / "verify/0123456789abcdef.json").exists())
        self.assertIn(f"kept {lab.state}/.sessions/claims/0123456789abcdef.json: its folder is a link\n", got.stdout)
        self.assertIn(f"removed 1: {lab.state}/*/heartbeat.lock\n", got.stdout)

    def test_a_file_stays_while_its_writer_holds_the_lock_beside_it(self):
        pairs = {".doctor-alerted.json": ".doctor-alerted.lock", ".sessions/failover.json": ".sessions/failover.lock",
                 "cos-repo/chief-address.json": "cos-repo/chief-address.json.lock"}
        lab = self.machine()
        with contextlib.ExitStack() as held:
            for lock in pairs.values():
                fcntl.flock(held.enter_context(open(lab.state / lock)), fcntl.LOCK_EX)
            got = ok(lab.run("cos", "leftovers", "--remove"))
        for name in (*pairs, *pairs.values()):
            self.assertIn(f"kept {lab.state / name}: a process holds its lock\n", got.stdout)
            self.assertTrue((lab.state / name).exists())

    def test_old_wheels_stay_while_this_coss_own_is_not_among_them(self):
        lab = self.machine()
        (self.releases / "cos-0.10.0-py3-none-any.whl").unlink()
        was = sorted(self.releases.iterdir())
        ok(lab.run("cos", "leftovers", "--remove"))
        self.assertEqual(sorted(self.releases.iterdir()), was)

    def test_it_reads_the_machines_state_root_not_the_folder_of_the_ledger_it_is_given(self):
        lab = self.machine()
        self.put(lab.home / "other", {"ledger/events.jsonl": "", ".doctor-alerted.lock": ""})
        ok(lab.run("cos", "leftovers", "--remove", LEDGER_DIR=str(lab.home / "other/ledger")))
        self.assertTrue((lab.home / "other/.doctor-alerted.lock").exists())
        self.assertFalse((lab.state / ".doctor-alerted.lock").exists())

    def test_a_dead_skill_link_goes_only_when_it_points_into_an_installed_cos(self):
        lab = self.ready(lambda lab: None)
        live = lab.root / "tools/site-packages/cos/skills/live"
        live.mkdir(parents=True)
        links = {"dropped": "/gone/site-packages/cos/skills/dropped", "other": "/gone/site-packages/cos/skills/dropped",
                 "mine": "/gone/skills/mine", "live": live}
        for config in (".claude", ".agents"):
            (lab.home / config / "skills").mkdir(parents=True)
            for name, target in links.items():
                (lab.home / config / "skills" / name).symlink_to(target)
        got = ok(lab.run("cos", "leftovers", "--remove"))
        for config in (".claude", ".agents"):
            self.assertEqual({p.name for p in (lab.home / config / "skills").iterdir()}, {"other", "mine", "live"})
            self.assertIn(f"kept {lab.home / config}/skills/mine: not a link cos made\n", got.stdout)

    def test_a_path_is_the_bytes_it_holds_and_prints_escaped(self):
        lab = self.ready(lambda lab: None)
        names = [b"cos-a\nb", b'cos-"q\'', "cos-\x1b[2J\u061c".encode(), b"cos-c\xff"]
        for name in names:
            folder = os.fsencode(lab.state) + b"/" + name
            try:
                os.mkdir(folder)
            except OSError:  # APFS takes no name that is not UTF-8
                self.assertEqual((name, sys.platform), (b"cos-c\xff", "darwin"))
                continue
            for file, text in ((b"events.jsonl", b""), (b"heartbeat.lock", b""), (b"pr-state.json", b"not json")):
                with open(folder + b"/" + file, "wb") as f:
                    f.write(text)
        skills = os.fsencode(lab.home) + b"/.claude/skills/"
        os.mkdir(skills)
        os.symlink(b"/gone\xff/site-packages/cos/skills/a\nb", skills + b"a\nb")
        os.symlink(b"/gone\xff", skills + b"c\nd")
        for env in ({}, {"LANG": "C", "LC_ALL": "C"}):
            got = ok(lab.run("cos", "leftovers", "--remove", **env))
            self.assertEqual([c for c in got.stdout if not c.isprintable() and c != "\n"], [])
            self.assertIn("/cos-a\\x0ab/pr-state.json: not what cos wrote there\n", got.stdout)
            self.assertIn("/cos-\\x1b[2J\\u061c/pr-state.json: not what cos wrote there\n", got.stdout)
            self.assertIn("/skills/c\\x0ad: not a link cos made\n", got.stdout)
        self.assertEqual(os.listdir(skills), [b"c\nd"])
        for name in names:
            folder = os.fsencode(lab.state) + b"/" + name
            if os.path.isdir(folder):
                self.assertEqual(sorted(os.listdir(folder))[-2:], [b"events.jsonl", b"pr-state.json"], name)

    def test_a_removal_that_fails_is_named_with_its_cause_and_the_rest_go(self):
        lab = self.machine()
        lab.ledger.chmod(0o500)
        self.addCleanup(lab.ledger.chmod, 0o700)
        (lab.state / ".doctor-alerted.json").chmod(0)
        got = lab.run("cos", "leftovers", "--remove")
        self.assertEqual(got.returncode, 1, got.stdout)
        for path in (lab.ledger / "heartbeat.lock", lab.state / ".doctor-alerted.json"):
            self.assertIn(f"kept {path}: failed: Permission denied\n", got.stderr)
            self.assertTrue(path.exists())
        self.assertFalse((lab.state / ".sessions/failover.json").exists())
        self.assertEqual(lab.run("cos", "leftovers").returncode, 1, "the listing cannot read .doctor-alerted.json")

    def test_a_ledger_that_cannot_be_read_is_named_not_counted_as_empty(self):
        lab = self.ready(lambda lab: (lab.ledger / "events.jsonl").write_text("not json\n"))
        self.assertIn(f"{lab.ledger}: ledger read failed, so its tasks are not counted", ok(lab.run("cos", "leftovers")).stderr)

    def test_it_counts_the_worktree_and_branch_a_closed_task_left(self):
        lab = self.ready(started)
        self.assertIn("and 0 worktrees and 0 branches of closed", ok(lab.run("cos", "leftovers")).stdout)
        lab.sh("ledger", "set", "lead-a", "state=dropped")
        self.assertIn("and 1 worktrees and 1 branches of closed", ok(lab.run("cos", "leftovers", "--remove")).stdout)
        self.assertTrue((lab.repo / ".worktrees/feat-a").is_dir())

    def test_runs_at_once_leave_what_one_run_leaves(self):
        one = self.machine()
        ok(one.run("cos", "leftovers", "--remove"))
        for _ in range(3):
            lab = self.machine()
            runs = [subprocess.Popen(["cos", "leftovers", "--remove"], env=lab.env, cwd=lab.repo, text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(6)]
            for run in runs:
                out, err = run.communicate(timeout=120)
                self.assertEqual((run.returncode, err), (0, ""), out)
            self.assertEqual(diff(one.snap(), lab.snap()), [])


def sh(*argv, **kw):
    return subprocess.run(argv, check=True, stdout=subprocess.PIPE, **kw).stdout


class Installs(Twice):
    """A machine where the real uv installs cos, in folders of its own, from the builds a subclass's setUpClass puts in dist."""

    @classmethod
    def setUpClass(cls):
        cls.dist = Path(os.path.realpath(tempfile.mkdtemp()))
        cls.addClassCleanup(shutil.rmtree, cls.dist)
        cls.uv = {name: sh("uv", *argv, "--color", "never").decode().strip() for name, argv in (
            ("UV_CACHE_DIR", ["cache", "dir"]), ("UV_PYTHON_INSTALL_DIR", ["python", "dir"]))}

    def blank(self, lab):
        """A machine with no cos installed, where each step of install.sh is a change the kill counts."""
        for name in ("cos", "ledger"):
            (lab.bin / name).unlink()
        for name in ("cp", "mkdir", "ln", "uv"):
            lab.stub(name, "os.environ['PATH'] = ':'.join(p for p in os.environ['PATH'].split(':') if p != str(E.parent / 'bin'))\n"
                           f"os.execvp({name!r}, [{name!r}, *a])")
        lab.env.update(self.uv, UV_TOOL_DIR=str(lab.home / "tools"), UV_TOOL_BIN_DIR=str(lab.home / "bin"),
                       PYTHONPATH=str(lab.root / "hook"), PATH=f"{lab.home / 'bin'}:{lab.env['PATH']}")

    def shape(self, lab):
        """snap, less each log, a pass's time, cos serve's pid, the pop-ups sent, and the tool's own files: which build
        it is instead."""
        got = {k: "a pass" if "/.sweeps/" in k else v.partition(" ")[2] if k.endswith("/serve.lock") else v
               for k, v in lab.snap().items()
               if not k.startswith("tools/cos/") and not k.endswith(".log") and k not in ("outside: sent", "outside: pid")}
        got["cos version"] = ok(lab.run("cos", "version")).stdout
        return got


@unittest.skipUnless(shutil.which("uv"), "the installer needs uv")
class Upgrade(Installs):
    """v0.19.0, installed and used by its own code, with this tree's install.sh run over it: the installer is the one a
    release ships, uv is the real one in folders of its own, and curl serves the two wheels built here."""
    OLD = "b99f7681a403b8e1696e6ab48768c94ed84c2acc"  # v0.19.0

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        sh("sh", str(ROOT / "scripts/package.sh"), str(cls.dist / "new"))
        src = cls.dist / "src"
        src.mkdir()
        sh("tar", "-x", "-C", str(src), input=sh("git", "-C", str(ROOT), "archive", cls.OLD))
        init = src / "cos/__init__.py"
        init.write_text(init.read_text().replace("0.0.0", "0.19.0"))
        sh("uv", "build", "--quiet", "--wheel", "--out-dir", str(cls.dist / "old"), str(src))
        shutil.copy(src / "install.sh", cls.dist / "old")
        wheel = "cos-0.19.0-py3-none-any.whl"
        digest = sh("shasum", "-a", "256", wheel, cwd=cls.dist / "old").decode()
        (cls.dist / "old/checksums.txt").write_text(digest)

    def blank(self, lab):
        super().blank(lab)
        lab.stub("curl", f"shutil.copy({str(self.dist)!r} + '/' + os.environ['LAB_DIST'] + '/' + a[1].rsplit('/', 1)[1], a[3])")

    def install(self, lab, dist="new", **kw):
        return lab.run("sh", str(self.dist / dist / "install.sh"), LAB_DIST=dist, **kw)

    def used(self, lab):
        """What a machine's cos serve and its sessions' hooks run, each a command of the cos installed there."""
        if sys.platform == "darwin":
            ok(lab.run("cos", "install-launchd"))
        for argv in (["doctor", "--alert"], ["failover", "--auto"], ["revive", "--auto"], ["restart-stale", "--auto"],
                     ["watchdog", "--auto"], ["promises", "--auto"]):
            lab.run("cos", *argv)  # one a version has not exits 2
        for event in ("Stop", "SessionEnd"):
            ok(lab.run("cos", "claim-hook", input=hook(event, reason="clear")))

    def old(self, lab):
        self.blank(lab)
        ok(self.install(lab, "old"))
        self.used(lab)
        ok(lab.run(str(lab.home / "tools/cos/bin/python"), "-c",
                   "from cos import serve\nfor n in ('doctor', 'revive', 'failover'): serve.stamp(n, 900)"))

    def test_v0_19_0_installed_over_ends_as_a_fresh_install(self):
        new, old = self.ready(self.blank), self.ready(self.old)
        left = set(self.shape(old))
        ok(self.install(new))
        self.used(new)
        first = ok(self.install(old))
        self.used(old)
        fresh = self.shape(new)
        kept = {d.split(": ")[0] for d in diff(fresh, self.shape(old))}
        self.assertIn("remove 1: ", first.stdout)
        self.assertTrue({".local/state/cos/.sweeps/doctor", ".local/state/cos/.doctor-alerted.lock",
                         ".local/share/cos/releases/cos-0.19.0-py3-none-any.whl"} <= kept <= left, kept)
        ok(old.run("cos", "leftovers", "--remove"))
        stays = [".local/state/cos/.sweeps: "]  # the folder, named kept
        self.assertEqual([d for d in diff(fresh, self.shape(old)) if not d.startswith(tuple(stays))], [])
        self.assertIn(f"kept {old.state}/.sweeps: ", ok(old.run("cos", "leftovers")).stdout)

    def test_a_second_install_changes_nothing(self):
        lab = self.ready(self.old)
        ok(self.install(lab))
        once = self.shape(lab)
        self.assertIn("already up to date", ok(self.install(lab)).stdout)
        if "-dirty" not in once["cos version"]:  # a build of uncommitted changes is always restarted
            self.assertEqual([c for c in lab.calls("launchctl") if c[1] in CHANGES["launchctl"]], [])
        self.assertEqual(diff(once, self.shape(lab)), [])

    def test_killed_at_each_change_and_run_again_the_install_finishes(self):
        self.survives(self.old, ["sh", "install.sh"], run=self.install, snap=self.shape)


class FromMain(Installs):
    """cos update main on a machine at v9.1.0, the first commit of a local repo made of this tree, whose main is one
    commit on. Its cos looks for LaunchDaemons in the lab's own folder, never /Library's."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.src = cls.dist / "src"
        for name in ("cos", "scripts"):
            shutil.copytree(ROOT / name, cls.src / name, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("install.sh", "pyproject.toml"):
            shutil.copy(ROOT / name, cls.src)
        cli, real = cls.src / "cos/cli.py", 'Path("/Library/LaunchDaemons")'
        if cli.read_text().count(real) != 1:
            raise AssertionError(f"cli.py names {real} elsewhere")
        cli.write_text(cli.read_text().replace(real, 'Path(os.environ["LAB_ROOT"], "daemons")'))
        cls.git("init", "-q", "-b", "main")
        cls.git("add", ".")
        cls.git("commit", "-qm", "one")
        cls.git("tag", "v9.1.0")
        sh("sh", str(cls.src / "scripts/package.sh"), str(cls.dist / "one"))
        cls.git("commit", "-q", "--allow-empty", "-m", "two")
        cls.head = f"9.1.0 ({cls.git('describe', '--always', '--exclude', '*')})\n"

    @classmethod
    def git(cls, *argv):
        return sh("git", "-C", str(cls.src), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                  "commit.gpgsign=false", *argv).decode().strip()

    def one(self, lab):
        """The machine at commit one, its cos serve's job loaded."""
        self.blank(lab)
        lab.env.update(COS_SOURCE=str(self.src), SOURCE_DATE_EPOCH="1700000000")  # two builds of a commit: the same bytes
        ok(lab.run("sh", str(self.dist / "one/install.sh"), COS_DOWNLOAD_BASE=str(self.dist / "one")))
        if sys.platform == "darwin":
            ok(lab.run("cos", "install-launchd"))

    def update(self, lab, **kw):
        """cos update main, run in a directory that is no checkout; it leaves no clone behind unless it is killed."""
        def clones():
            return list((lab.root / "tmp").glob("*/cos"))
        before = clones()
        got = lab.run("cos", "update", "main", cwd=lab.home, **kw)
        if not kw.get("kill"):
            self.assertEqual(clones(), before)
        return got


@unittest.skipUnless(shutil.which("uv"), "the installer needs uv")
class UpdateMain(FromMain):
    def uv_changes(self, lab):
        return [c[1:3] for c in lab.calls("uv") if c[1] == "build" or c[1:3] == ["tool", "install"]]

    def test_it_installs_the_head_of_main_and_a_second_run_only_refreshes(self):
        lab = self.ready(self.one)
        self.assertNotEqual(ok(lab.run("cos", "version")).stdout, self.head)
        got = ok(self.update(lab))
        self.assertEqual(ok(lab.run("cos", "version")).stdout, self.head)
        self.assertIn(f"\ncos version: {self.head}", got.stdout)
        self.assertIn("\ncos keeps ", got.stdout)
        self.assertTrue(got.stdout.endswith("runs `cos restart-me`\n"), got.stdout)
        if sys.platform == "darwin":
            self.assertIn("\nRestarted ", got.stdout)
            self.assertEqual((lab.state / "serve.lock").read_text().split(" ", 1)[1], self.head.replace("(", "").replace(")", ""))
        once = self.shape(lab)
        (lab.home / ".agents/skills/teammates").unlink()
        got = ok(self.update(lab))
        self.assertIn("/cos is already at main's head: nothing to build or install\n", got.stdout)
        self.assertIn("\ncos keeps ", got.stdout)
        self.assertIn(f"\ncos version: {self.head}", got.stdout)
        self.assertEqual("Unchanged " in got.stdout, sys.platform == "darwin")
        self.assertEqual((self.uv_changes(lab), [c for c in lab.calls("launchctl") if c[1] in CHANGES["launchctl"]]), ([], []))
        self.assertEqual(diff(once, self.shape(lab)), [])

    def fails(self, lab, step, cause, **env):
        got = self.update(lab, **env)
        self.assertEqual(got.returncode, 1, got.stdout)
        self.assertIn(f"cos update: {step}: {cause}", lab.norm(got.stderr))
        self.assertNotIn("Left to you", got.stdout)
        return got

    def test_a_clone_or_a_build_that_fails_names_itself_and_changes_nothing(self):
        untagged = self.dist / "untagged"
        sh("git", "clone", "-q", "--no-tags", str(self.src), str(untagged))
        lab = self.ready(self.one)
        before = self.shape(lab)
        self.fails(lab, "clone", "fatal: repository '/nonexistent/cos' does not exist", COS_SOURCE="/nonexistent/cos")
        self.fails(lab, "build", "package: no v* tag reachable from HEAD", COS_SOURCE=str(untagged))
        self.assertEqual(diff(before, self.shape(lab)), [])

    def test_an_install_that_fails_names_itself_and_keeps_the_cos_that_was_there(self):
        lab = self.ready(self.one)
        before = ok(lab.run("cos", "version")).stdout
        uv = (lab.bin / "uv").read_text()
        (lab.bin / "uv").write_text(uv.replace("os.environ['PATH'] =", "if a[:2] == ['tool', 'install']: sys.exit('uv: no space')\nos.environ['PATH'] =", 1))
        self.fails(lab, "install", "uv: no space\ncos install: uv tool install failed for cos-9.1.0-py3-none-any.whl\n")
        self.assertEqual(ok(lab.run("cos", "version")).stdout, before)

    @MAC
    def test_a_refresh_that_fails_names_itself_after_an_install_and_at_the_head(self):
        lab = self.ready(self.one)
        job = lab.home / "Library/LaunchAgents/com.0xjgv.cos-doctor.plist"
        job.write_text(job.with_name("com.0xjgv.cos.plist").read_text().replace("<string>com.0xjgv.cos<", "<string>com.0xjgv.cos-doctor<"))
        lab.put("jobs", {**lab.get("jobs"), "com.0xjgv.cos-doctor": job.read_text()})
        lab.put("stuck", ["com.0xjgv.cos-doctor"])
        for installs in (True, False):
            self.fails(lab, "refresh", f"cos install-launchd: kept {lab.norm(str(job))}: ")
            self.assertEqual(bool(self.uv_changes(lab)), installs)
            self.assertEqual(ok(lab.run("cos", "version")).stdout, self.head)

    @MAC
    def test_from_a_pane_it_restarts_a_launch_daemon_with_no_admin_and_not_the_panes_ssh_agent(self):
        lab = self.ready(self.blank)
        lab.env["COS_SOURCE"] = str(self.src)
        lab.put("no-screen", 1)
        ok(lab.run("sh", str(self.dist / "one/install.sh"), COS_DOWNLOAD_BASE=str(self.dist / "one")))
        self.assertIn("sudo launchctl bootstrap", ok(lab.run("cos", "install-launchd")).stdout)
        staged, daemon = lab.state / "boot/com.0xjgv.cos.plist", lab.root / "daemons/com.0xjgv.cos.plist"
        daemon.parent.mkdir()
        shutil.copy(staged, daemon)
        lab.put("jobs", {"com.0xjgv.cos": daemon.read_text()})
        serving = subprocess.Popen(["sleep", "600"])
        self.addCleanup(serving.kill)
        lab.put("pid", serving.pid)
        got = ok(self.update(lab, SSH_AUTH_SOCK="/pane.sock"))
        self.assertIn(f"\nRestarted {daemon} ", got.stdout)
        self.assertNotIn("sudo", got.stdout + got.stderr)
        self.assertEqual(serving.wait(timeout=5), -signal.SIGTERM)
        self.assertNotIn("/pane.sock", staged.read_text())

    def test_it_prints_the_asker_line_of_a_ledger_whose_chief_runs_without_one(self):
        lab = self.ready(self.one)
        lab.chief()
        rec = json.loads((lab.ledger / "chief.json").read_text())
        dead = [dict(rec["procs"][0], start="Thu Jan  1 00:00:00 1970")]
        config, odd = lab.home / ".claude-work", lab.home / "a\nb\x1b[2J\u061c'\\"
        odd.mkdir()
        for name, procs, asker, cwd in (("cos-repo", rec["procs"], dead, lab.repo), ("cos-new", rec["procs"], None, odd),
                                        ("cos-asked", rec["procs"], rec["procs"], odd), ("cos-gone", dead, None, odd)):
            (lab.state / name).mkdir(exist_ok=True)
            (lab.state / name / "chief.json").write_text(json.dumps(dict(rec, procs=procs, config=str(config), cwd=str(cwd))))
            if asker:
                (lab.state / name / "asker.json").write_text(json.dumps({"procs": asker, "conv": "c", "config": None}))
        for _ in range(2):
            got = ok(self.update(lab))
            lines = [line.strip() for line in got.stdout.splitlines() if line.endswith(" cos asker")]
            self.assertEqual(lines, [f"cd {cwd} && env CLAUDE_CONFIG_DIR={config} COS_STATE={lab.state} LEDGER_DIR={lab.state / name} cos asker"
                                     for name, cwd in (("cos-new", rf"$'{lab.home}/a\x0ab\x1b[2J\xd8\x9c\x27\x5c'"),
                                                       ("cos-repo", lab.repo))])
            self.assertEqual([c for name in ("rex", "rex-agents", "claude", "reason-network") for c in lab.calls(name)], [])
        for shell, line, name, cwd in (("bash", lines[0], "cos-new", odd), ("sh", lines[1], "cos-repo", lab.repo)):
            ok(lab.run(shell, "-c", line))
            started = json.loads((lab.state / name / "asker.json").read_text())
            self.assertEqual((started["config"], started["cwd"]), (str(config), str(cwd)))


@unittest.skipUnless(shutil.which("uv"), "the installer needs uv")
class UpdateMainKilled(FromMain):
    @staticmethod
    def changes_the_machine(lab, what):
        """Whether a change or call is one of the build, or to the machine: not one that only reads, or writes in the clone."""
        return what[:2] in (["uv", "build"], ["launchctl", "kickstart"]) or str(lab.home) in str(what)

    def test_run_again_it_finishes(self):
        self.survives(self.one, ["cos", "update", "main"], run=self.update, snap=self.shape,
                      at=self.changes_the_machine)


if __name__ == "__main__":
    unittest.main()
