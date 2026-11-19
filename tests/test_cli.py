"""Covers the cos command: the dispatcher and the old names reaching the same
packaged scripts with the same args and output, `cos prompt`, `cos pr` from one
GraphQL call, `cos doctor` on a healthy and a broken machine,
`cos install-launchd` (and its --heartbeat job), and `cos watch`."""

import fcntl
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import __version__, cli  # noqa: E402

ALIASES = {"cos-heartbeat": "heartbeat", "cos-close": "close", "cos-start": "start",
           "cos-evidence": "evidence", "retro": "retro", "distill": "distill"}


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return path


def cos(args, argv0="cos", env=None, cwd=None):
    """Run cos.cli in a fresh interpreter with sys.argv[0] set to argv0."""
    code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); sys.argv[0] = {str(argv0)!r}; "
            f"from cos import cli; sys.exit(cli.main({args!r}))")
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=cwd)


def alias(name, args, env=None):
    code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); sys.argv = [{name!r}, *{args!r}]; "
            f"from cos import cli; cli.{name.replace('-', '_')}()")
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)


class DispatchTests(unittest.TestCase):
    def execs(self, call):
        with mock.patch.object(cli.os, "execv", side_effect=SystemExit) as execv, \
                mock.patch.dict(os.environ):
            with self.assertRaises(SystemExit):
                call()
            return execv.call_args.args, os.environ["COS_INVOKED_AS"]

    def test_subcommands_and_old_names_exec_the_same_packaged_script(self):
        for old, sub in ALIASES.items():
            script = str(cli.PKG / "bin" / old)
            (path, argv), invoked = self.execs(lambda: cli.main([sub, "a b", "--x"]))
            self.assertEqual((path, argv, invoked), (cli.PKG / "bin" / old, [script, "a b", "--x"], f"cos {sub}"))
            with mock.patch.object(sys, "argv", [old, "a b", "--x"]):
                (path, argv), invoked = self.execs(getattr(cli, old.replace("-", "_")))
            self.assertEqual((path, argv, invoked), (cli.PKG / "bin" / old, [script, "a b", "--x"], old))

    def test_board_is_heartbeat_board(self):
        (path, argv), invoked = self.execs(lambda: cli.main(["board"]))
        self.assertEqual((path, argv[1:], invoked), (cli.PKG / "bin" / "cos-heartbeat", ["--board"], "cos board"))

    def test_old_names_print_what_the_subcommands_print(self):
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, COS_STATE=folder)
            for old, args in [("cos-evidence", []), ("cos-close", []), ("cos-start", ["--help"]),
                              ("retro", ["--bogus"]), ("retro", [])]:
                new = cos([ALIASES[old], *args], env=env)
                got = alias(old, args, env=env)
                self.assertEqual((got.returncode, got.stdout, got.stderr), (new.returncode, new.stdout, new.stderr))
            self.assertIn("usage: cos-evidence <task>", alias("cos-evidence", [], env=env).stderr)

    def test_version_help_and_unknown(self):
        self.assertEqual(cos(["version"]).stdout, __version__ + "\n")
        self.assertIn("prompt <cos|lead|lead-codemode|distill>", cos(["help"]).stdout)
        for args in ([], ["bogus"]):
            got = cos(args)
            self.assertEqual(got.returncode, 2)
            self.assertIn("usage: cos <command>", got.stderr)


class PromptTests(unittest.TestCase):
    def test_prompts_print_the_packaged_files(self):
        for name in ("cos", "lead", "lead-codemode", "distill"):
            got = cos(["prompt", name])
            self.assertEqual((got.returncode, got.stdout), (0, (ROOT / "cos/agents" / f"{name}.md").read_text()))

    def test_chief_is_substituted_like_the_old_sed(self):
        got = cos(["prompt", "lead", "--chief", "me/cos-x-2"])
        want = subprocess.run(["sed", "s#CHIEF#me/cos-x-2#g", str(ROOT / "cos/agents/lead.md")],
                              capture_output=True, text=True).stdout
        self.assertEqual(got.stdout, want)
        self.assertNotIn("CHIEF", got.stdout)
        self.assertIn("me/cos-x-2", got.stdout)

    def test_bad_args(self):
        for args in (["prompt"], ["prompt", "alpha"], ["prompt", "lead", "--chef", "x"], ["prompt", "lead", "--chief"]):
            got = cos(args)
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)
            self.assertIn("usage: cos prompt", got.stderr)


class PrTests(unittest.TestCase):
    """cos pr: one gh api graphql call, read-only, printed as a few lines."""

    PR = {"state": "OPEN", "number": 2838, "title": "Fix it", "url": "https://github.com/o/r/pull/2838",
          "author": {"login": "me"}, "headRefName": "juan/cor-1838", "headRefOid": "03ffe30" + "a" * 33,
          "baseRefName": "main", "baseRefOid": "9c1d2e4" + "b" * 33, "updatedAt": "2026-11-19T10:00:00Z",
          "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY", "reviewDecision": "REVIEW_REQUIRED",
          "latestReviews": {"nodes": []},
          "reviewRequests": {"nodes": [{"requestedReviewer": {"login": "yhoztak"}},
                                       {"requestedReviewer": {"slug": "core"}}]},
          "reviewThreads": {"nodes": [
              {"id": "t1", "isResolved": False, "path": "a.py", "line": 3,
               "comments": {"nodes": [{"author": {"login": "bot"}, "body": "Nit: rename\nmore", "url": "u#1"}]}},
              {"id": "t2", "isResolved": True, "path": "b.py", "line": 1, "comments": {"nodes": []}}]},
          "commits": {"nodes": [{"commit": {"committedDate": "2026-11-19T09:00:00Z", "statusCheckRollup": {
              "state": "FAILURE", "contexts": {"nodes": [
                  {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"},
                  {"name": "unit", "status": "COMPLETED", "conclusion": "SKIPPED"},
                  {"name": "tests part 2", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "d"},
                  {"name": "e2e", "status": "IN_PROGRESS", "conclusion": None},
                  {"context": "ci/legacy", "state": "PENDING"}]}}}}]}}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.tmp)]))
        (self.tmp / "pr.json").write_text(json.dumps({"data": {"p0": {"pullRequest": self.PR}}}))
        task = {"id": "cor-1838", "lead": "cor-1838", "state": "review",
                "fields": {"pr": self.PR["url"], "sha": "03ffe30", "after": "cor-1837"}}
        (self.tmp / "board.json").write_text(json.dumps({"tasks": [task]}))
        stub(self.tmp, "ledger", f'[ "$1 $2 $3" = "board --all --json" ] && cat {self.tmp}/board.json')
        stub(self.tmp, "gh", f'echo "$*" >>{self.tmp}/gh.log; case "$1 $2" in "api graphql") cat {self.tmp}/pr.json ;; '
                             f'"auth token") exit 1 ;; *) exit 9 ;; esac')
        self.env = dict(os.environ, PATH=f"{self.tmp}:{os.environ['PATH']}", LEDGER_DIR=str(self.tmp))

    def test_prints_the_state_from_one_graphql_call(self):
        (self.tmp / "heartbeat-sent.json").write_text(json.dumps(
            {f"{self.PR['url']}:wake": f"{self.PR['headRefOid']}/conflict+ci-failed+review-threads/t1",
             f"{self.PR['url']}:woken-at": str(int(__import__("time").time()) - 720)}))
        for target in ("cor-1838", "2838", self.PR["url"]):
            got = cos(["pr", target], env=self.env)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertEqual(got.stdout, (
                "[#2838 Fix it](https://github.com/o/r/pull/2838) juan/cor-1838 @ 03ffe30 · open"
                " · mergeable: CONFLICTING (main @ 9c1d2e4)\n"
                "checks: 2 pass, 1 fail (tests part 2), 2 pending\n"
                "review: REVIEW_REQUIRED · requested: yhoztak, core · threads: 1 open\n"
                "  a.py:3 bot: Nit: rename u#1\n"
                "ledger: cor-1838 state=review sha=03ffe30 (matches head) · after=cor-1837\n"
                "state: conflict+ci-failed+review-threads → lead woken 12m ago, no push since\n"))
        # One gh call per run besides the token lookup; the query's own lines follow its first.
        calls = [c for c in (self.tmp / "gh.log").read_text().splitlines()
                 if c.split(" ")[0] in ("api", "pr", "run", "repo", "issue")]
        self.assertEqual([c.split(" -f query=")[0] for c in calls], ["api graphql -f o0=o -f r0=r -F n0=2838"] * 3)

    def test_unknown_target_and_failed_read(self):
        got = cos(["pr", "nope"], env=self.env)
        self.assertEqual((got.returncode, got.stderr.strip()),
                         (2, f"cos pr: no task nope with a PR in {self.tmp}; pass the PR URL"))
        (self.tmp / "pr.json").write_text("{}")
        got = cos(["pr", "cor-1838"], env=self.env)
        self.assertEqual((got.returncode, got.stderr.strip()), (1, f"cos pr: gh read of {self.PR['url']} failed"))


class DoctorTests(unittest.TestCase):
    """A fake machine: tool/ holds the installed commands, bin/ is PATH."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cos doctor "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.dir)])
        self.tool, self.bin = self.dir / "tool", self.dir / "bin"
        self.tool.mkdir()
        self.bin.mkdir()
        for name in ("cos", *ALIASES):
            stub(self.tool, name, "exit 0")
            (self.bin / name).symlink_to(self.tool / name)
        stub(self.bin, "ledger", 'echo 0.4.0')
        stub(self.bin, "s1r", 'echo 0.3.0')
        stub(self.bin, "rex", 'exit 0')
        stub(self.bin, "gh", 'echo "  ✓ Logged in to github.com account alice (keyring)"\n'
                              'echo "  ✓ Logged in to github.com account bob (keyring)"')
        self.ps = self.dir / "ps.txt"
        self.ps.write_text("")
        stub(self.bin, "ps", f'cat "{self.ps}"')
        self.home = self.dir / "home"
        reason = stub(self.dir, "reason-network", "exit 0")
        (self.home / ".reason/bin").mkdir(parents=True)
        (self.home / ".reason/bin/reason-network").symlink_to(reason)
        self.state = self.dir / "state"
        for ledger in ("cos-a", "cos-b"):
            (self.state / ledger).mkdir(parents=True)
            (self.state / ledger / "events.jsonl").write_text("")
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin", HOME=str(self.home), COS_STATE=str(self.state))

    def lease(self, ledger, owner):
        """Holds ledger's heartbeat lease, as a running heartbeat does."""
        f = (self.state / ledger / "heartbeat.lock").open("a+")
        self.addCleanup(f.close)
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        json.dump(owner, f)
        f.flush()

    def doctor(self):
        return cos(["doctor"], argv0=self.bin / "cos", env=self.env)

    def test_healthy(self):
        self.lease("cos-a", {"pid": 11, "invoked_as": "cos heartbeat"})
        pkg = cli.PKG / "bin"
        self.ps.write_text(f"   11     1 python3 {pkg}/cos-heartbeat-owner.py {pkg}/cos-heartbeat\n"
                           f"   12    11 bash {pkg}/cos-heartbeat --owned\n"
                           f"   13    12 bash {pkg}/cos-heartbeat --owned\n"
                           f"   14     1 bash {pkg}/cos-heartbeat --board\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        for want in (f"cos {__version__}", "ledger 0.4.0", "s1r 0.3.0",
                     "heartbeat cos-a: 1 (pid 11, started as cos heartbeat)", "heartbeat cos-b: 0",
                     "gh accounts: alice, bob", "rex: ", "reason-network: ", f"cos-heartbeat: {self.bin}/cos-heartbeat"):
            self.assertIn(want, got.stdout)
        self.assertNotIn("PROBLEM", got.stdout)
        self.assertNotIn("warning", got.stdout)

    def test_old_names_warn_without_failing(self):
        self.lease("cos-a", {"pid": 21})  # a lease from before invoked_as: the old name
        self.ps.write_text("   21     1 python3 /u/.utils/bin/cos-heartbeat-owner.py /u/.utils/bin/cos-heartbeat\n"
                           "   22    21 bash /u/.utils/bin/cos-heartbeat --owned\n"
                           "   23    22 bash /u/.utils/bin/cos-heartbeat --owned\n"
                           "   24     1 bash /u/.local/bin/cos-start a\n"
                           "   25     1 vim distill\n"
                           f"   26     1 python3 {self.tool}/retro\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertIn("warning: heartbeat cos-a was started as cos-heartbeat; re-arm it as `cos heartbeat`", got.stdout)
        for pid in (21, 22, 24):
            self.assertIn(f"warning: pid {pid} runs", got.stdout)
        for pid in (23, 25, 26):  # a subshell of 22, an editor, this install's alias before its exec
            self.assertNotIn(f"warning: pid {pid}", got.stdout)

    def test_problems_fail(self):
        self.ps.write_text("   31     1 bash /u/.local/bin/cos-heartbeat\n"
                           "   32    31 bash /u/.local/bin/cos-heartbeat\n")
        (self.bin / "cos-close").unlink()
        stub(self.bin, "cos-close", "exit 0")  # not the installed one
        (self.bin / "rex").unlink()
        (self.bin / "ledger").unlink()
        (self.home / ".reason/bin/reason-network").unlink()
        stub(self.bin, "gh", "exit 1")
        got = self.doctor()
        self.assertEqual(got.returncode, 1)
        problems = [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]
        self.assertEqual(len(problems), 6, got.stdout)
        for want in ("ledger: not installed", "heartbeat pid 31 holds no ledger lease", "gh accounts: none",
                     "rex: not on PATH", "reason-network: missing", f"cos-close: {self.bin}/cos-close, not the installed cos"):
            self.assertTrue(any(want in p for p in problems), want)

    def test_reads_only(self):
        before = sorted(str(p) for p in self.dir.rglob("*"))
        self.doctor()
        self.assertEqual(sorted(str(p) for p in self.dir.rglob("*")), before)


@unittest.skipUnless(platform.system() == "Darwin", "launchd is macOS only")
class LaunchdTests(unittest.TestCase):
    def test_install_launchd_points_at_the_installed_cos(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            (root / "bin").mkdir()
            stub(root / "bin", "launchctl", f'echo "$*" >>"{root}/launchctl.log"')
            env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin")
            got = cos(["install-launchd"], argv0=root / "tools/cos", env=env)
            self.assertEqual(got.returncode, 0, got.stderr)
            agent = root / "home/Library/LaunchAgents/com.0xjgv.distill.plist"
            text = agent.read_text()
            self.assertIn(f"<string>exec '{root}/tools/cos' distill</string>", text)
            self.assertIn(f"<string>{root}/home/.local/state/cos/distill/launchd.log</string>", text)
            self.assertNotIn("__", text)
            self.assertNotIn("/Users/juan", text)
            self.assertEqual(subprocess.run(["plutil", "-lint", str(agent)], capture_output=True).returncode, 0)
            self.assertTrue((root / "home/.local/state/cos/distill").is_dir())
            uid = os.getuid()
            self.assertEqual((root / "launchctl.log").read_text(),
                             f"bootout gui/{uid} {agent}\nbootstrap gui/{uid} {agent}\n")

    def test_install_launchd_heartbeat_ensures_every_ledger(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            (root / "bin").mkdir()
            stub(root / "bin", "launchctl", f'echo "$*" >>"{root}/launchctl.log"')
            env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin")
            got = cos(["install-launchd", "--heartbeat"], argv0=root / "tools/cos", env=env)
            self.assertEqual(got.returncode, 0, got.stderr)
            agent = root / "home/Library/LaunchAgents/com.0xjgv.cos-heartbeat.plist"
            text = agent.read_text()
            self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>heartbeat</string>\n"
                          "    <string>--ensure</string>\n    <string>--all</string>", text)
            # The installing shell's PATH, so the job finds rex where that shell does.
            self.assertIn(f"<string>{root / 'bin'}:/usr/bin:/bin</string>", text)
            self.assertNotIn("__", text)
            self.assertEqual(subprocess.run(["plutil", "-lint", str(agent)], capture_output=True).returncode, 0)
            self.assertFalse((root / "home/Library/LaunchAgents/com.0xjgv.distill.plist").exists())
            uid = os.getuid()
            self.assertEqual((root / "launchctl.log").read_text(),
                             f"bootout gui/{uid} {agent}\nbootstrap gui/{uid} {agent}\n")
            self.assertEqual(cos(["install-launchd", "--bogus"], env=env).returncode, 2)


# A file-backed ledger: new, show --json, set (fields, lead, state), say and board --all --json.
LEDGER = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
d = Path(os.environ["LEDGER_DIR"]); d.mkdir(parents=True, exist_ok=True)
(d / "events.jsonl").touch()
with (d / "calls").open("a") as log:
    log.write(" ".join(sys.argv[1:]) + " as " + os.environ.get("LEDGER_AS", "") + "\\n")
cmd, args = sys.argv[1], sys.argv[2:]
def path(t): return d / (t + ".json")
if cmd == "board":
    print(json.dumps({{"tasks": [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))]}})); sys.exit(0)
if cmd == "say": sys.exit(0)
if cmd == "show":
    p = path(args[-1])
    if not p.exists():
        print('{{"error": "unknown_task"}}'); sys.exit(1)
    print(p.read_text()); sys.exit(0)
if cmd == "new":
    task, title = args[-2:]
    if path(task).exists(): sys.exit(1)
    path(task).write_text(json.dumps({{"id": task, "title": title, "lead": args[1], "state": "todo", "fields": {{}}}}))
    sys.exit(0)
if cmd == "set":
    t = json.loads(path(args[0]).read_text())
    for kv in args[1:]:
        k, _, v = kv.partition("=")
        if k in ("state", "lead"): t[k] = v
        else: t["fields"][k] = v
    path(args[0]).write_text(json.dumps(t)); sys.exit(0)
sys.exit(1)
"""


class WatchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos watch ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.addCleanup(self.kill_heartbeats)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        (bin_dir / "ledger").write_text(LEDGER)
        (bin_dir / "ledger").chmod(0o755)
        stub(bin_dir, "rex-agents", "exit 1")
        # A warning on stderr must not hide the JSON on stdout.
        self.reason = stub(bin_dir, "reason-network", """echo 'reason-network: a newer version is out' >&2
[ "$1 $2" = "who --json" ] && echo '{"person": "me",
  "sessions": [{"name": "other", "is_me": false}, {"name": "fix-login", "is_me": true}]}'""")
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", COS_STATE=str(self.root / "state"),
                        REASON_NETWORK=str(self.reason), CLAUDE_CODE_SESSION_ID="conv-1",
                        COS_HEARTBEAT_INTERVAL="300")
        for key in ("LEDGER_DIR", "LEDGER_AS", "CODEX_THREAD_ID"):
            self.env.pop(key, None)
        self.solo = self.root / "state" / "solo"

    def kill_heartbeats(self):
        for lock in self.root.rglob("heartbeat.lock"):
            try:
                owner = json.loads(lock.read_text())
            except ValueError:
                continue
            for pid, kill in ((owner.get("worker"), os.killpg), (owner.get("pid"), os.kill)):
                try:
                    kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, TypeError):
                    pass

    def task(self, task_id="o-r-7"):
        return json.loads((self.solo / f"{task_id}.json").read_text())

    def test_adds_the_pr_to_the_solo_ledger_and_ensures_its_heartbeat(self):
        url = "https://github.com/o/r/pull/7"
        got = cos(["watch", "https://github.com/O/R/pull/7/files"], env=self.env, cwd=self.root)
        self.assertEqual(got.returncode, 0, got.stderr)
        task = self.task()
        self.assertEqual((task["state"], task["lead"]), ("review", "fix-login"))
        self.assertEqual(task["fields"], {"pr": url, "kind": "solo",
                                          "cwd": str(self.root.resolve()), "owner": "claude-code:conv-1"})
        self.assertIn(f"heartbeat {self.solo.resolve()}: started, pid", got.stdout)
        owner = json.loads((self.solo / "heartbeat.lock").read_text())
        # The same conversation again: nothing changes, no second heartbeat.
        again = cos(["watch", url], env=self.env, cwd=self.root)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn("ledger ", again.stdout)
        self.assertIn(f"running, pid {owner['pid']}", again.stdout)
        # Another conversation is refused, then takes it over with --take.
        other = dict(self.env, CLAUDE_CODE_SESSION_ID="conv-2")
        refused = cos(["watch", url], env=other, cwd=self.root)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("watched by fix-login (claude-code:conv-1) as o-r-7; rerun with --take", refused.stderr)
        self.assertEqual(self.task()["fields"]["owner"], "claude-code:conv-1")
        taken = cos(["watch", url, "--take"], env=dict(other, CLAUDE_CODE_SESSION_ID="", CODEX_THREAD_ID="t-9"),
                    cwd=self.root)
        self.assertEqual(taken.returncode, 0, taken.stderr)
        self.assertEqual((self.task()["state"], self.task()["fields"]["owner"]), ("review", "codex:t-9"))
        calls = (self.solo / "calls").read_text()
        self.assertEqual(calls.count("new "), 1, calls)
        self.assertIn("say o-r-7 taken over by fix-login (codex:t-9)", calls)

    def test_unwatch_then_watch_again_opens_a_new_task(self):
        url = "https://github.com/o/r/pull/7"
        self.assertEqual(cos(["watch", url], env=self.env).returncode, 0)
        gone = cos(["unwatch", url], env=self.env)
        self.assertEqual(gone.returncode, 0, gone.stderr)
        self.assertEqual(self.task()["state"], "dropped")
        self.assertIn("is not watched", cos(["unwatch", url], env=self.env).stdout)
        again = cos(["watch", url], env=self.env)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(self.task("o-r-7-2")["state"], "review")

    def test_refusals(self):
        bad = cos(["watch", "https://github.com/o/r/issues/7"], env=self.env)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("usage: cos watch <PR url>", bad.stderr)
        self.assertEqual(cos(["watch", "https://github.com/o/r/pull/7", "--bogus"], env=self.env).returncode, 2)
        self.assertEqual(cos(["unwatch"], env=self.env).returncode, 2)
        no_conv = dict(self.env, CLAUDE_CODE_SESSION_ID="")
        lost = cos(["watch", "https://github.com/o/r/pull/7"], env=no_conv)
        self.assertEqual(lost.returncode, 1)
        self.assertIn("no Reason session or conversation id", lost.stderr)
        stub(self.root / "bin", "reason-network", """echo '{"sessions": [{"name": "x", "is_me": false}]}'""")
        lost = cos(["watch", "https://github.com/o/r/pull/7"], env=self.env)
        self.assertEqual(lost.returncode, 1)
        self.assertIn("no Reason session", lost.stderr)
        self.assertFalse((self.solo / "o-r-7.json").exists())

if __name__ == "__main__":
    unittest.main()
