"""Covers the cos command: the dispatcher reaching the packaged scripts, `cos`
as the only installed command, `cos prompt`, `cos pr` from one GraphQL call,
`cos doctor` on a healthy and a broken machine, and `cos install-launchd` (the distill and heartbeat jobs)."""

import fcntl
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import __version__, cli  # noqa: E402
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
for _key in ("COS_CHIEF_TOKEN", "LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)

OLD_NAMES = ("cos-heartbeat", "cos-close", "cos-start", "cos-evidence", "retro", "distill")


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


class DispatchTests(unittest.TestCase):
    def execs(self, call):
        with mock.patch.object(cli.os, "execv", side_effect=SystemExit) as execv, \
                mock.patch.dict(os.environ):
            with self.assertRaises(SystemExit):
                call()
            return execv.call_args.args, os.environ["COS_INVOKED_AS"]

    def test_subcommands_exec_the_packaged_script(self):
        for sub, script in cli.SCRIPTS.items():
            path = cli.PKG / "bin" / script
            (got, argv), invoked = self.execs(lambda: cli.main([sub, "a b", "--x"]))
            self.assertEqual((got, argv, invoked), (path, [str(path), "a b", "--x"], f"cos {sub}"))

    def test_cos_is_the_only_installed_command(self):
        scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
        self.assertEqual(scripts, {"cos": "cos.cli:main"})
        for old in OLD_NAMES:
            self.assertFalse(hasattr(cli, old.replace("-", "_")), old)

    def test_board_is_heartbeat_board(self):
        (path, argv), invoked = self.execs(lambda: cli.main(["board"]))
        self.assertEqual((path, argv[1:], invoked), (cli.PKG / "bin" / "cos-heartbeat", ["--board"], "cos board"))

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
        stub(self.tool, "cos", "exit 0")
        (self.bin / "cos").symlink_to(self.tool / "cos")
        stub(self.bin, "ledger", 'echo 0.4.0')
        stub(self.bin, "s1r", 'echo 0.3.0')
        stub(self.bin, "rex", 'exit 0')
        # launchctl print finds the heartbeat job unless unloaded exists.
        stub(self.bin, "launchctl", f'[ -e "{self.dir}/unloaded" ] && exit 113; echo loaded')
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
        # launchd's run holds cos-b's lease for its cycle, with no supervisor.
        self.lease("cos-b", {"pid": 15, "invoked_as": "cos heartbeat --once --all"})
        pkg = cli.PKG / "bin"
        self.ps.write_text(f"   11     1 python3 {pkg}/cos-heartbeat-owner.py {pkg}/cos-heartbeat\n"
                           f"   12    11 bash {pkg}/cos-heartbeat --owned\n"
                           f"   13    12 bash {pkg}/cos-heartbeat --owned\n"
                           f"   14     1 bash {pkg}/cos-heartbeat --board\n"
                           f"   15     1 bash {pkg}/cos-heartbeat --once --all\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        for want in (f"cos {__version__}", "ledger 0.4.0", "s1r 0.3.0",
                     "heartbeat cos-a: 1 (pid 11, started as cos heartbeat)",
                     "heartbeat cos-b: 1 (pid 15, started as cos heartbeat --once --all)",
                     "gh accounts: alice, bob", "launchd com.0xjgv.cos-heartbeat: loaded", "rex: ",
                     "reason-network: ", f"cos: {self.bin}/cos"):
            self.assertIn(want, got.stdout)
        self.assertNotIn("PROBLEM", got.stdout)
        self.assertNotIn("warning", got.stdout)

    def test_old_names_warn_without_failing(self):
        self.lease("cos-a", {"pid": 21})  # a lease from before invoked_as: the old name
        self.ps.write_text("   21     1 python3 /u/.utils/bin/cos-heartbeat-owner.py /u/.utils/bin/cos-heartbeat\n"
                           "   22    21 bash /u/.utils/bin/cos-heartbeat --owned\n"
                           "   23    22 bash /u/.utils/bin/cos-heartbeat --owned\n"
                           "   24     1 bash /u/.local/bin/cos-start a\n"
                           "   25     1 vim distill\n")
        stub(self.bin, "cos-close", "exit 0")  # left by an old install
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertIn("warning: heartbeat cos-a was started as cos-heartbeat; re-arm it as `cos heartbeat`", got.stdout)
        self.assertIn(f"warning: {self.bin}/cos-close is an old cos command; use `cos close`", got.stdout)
        for pid in (21, 22, 24):
            self.assertIn(f"warning: pid {pid} runs", got.stdout)
        for pid in (23, 25):  # a subshell of 22, an editor
            self.assertNotIn(f"warning: pid {pid}", got.stdout)

    def test_problems_fail(self):
        self.ps.write_text("   31     1 bash /u/.local/bin/cos-heartbeat\n"
                           "   32    31 bash /u/.local/bin/cos-heartbeat\n")
        other = self.dir / "other"
        other.mkdir()
        stub(other, "cos", "exit 0")  # first on PATH, not the installed one
        self.env["PATH"] = f"{other}:{self.env['PATH']}"
        (self.bin / "rex").unlink()
        (self.bin / "ledger").unlink()
        (self.home / ".reason/bin/reason-network").unlink()
        stub(self.bin, "gh", "exit 1")
        (self.dir / "unloaded").touch()
        got = self.doctor()
        self.assertEqual(got.returncode, 1)
        problems = [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]
        self.assertEqual(len(problems), 7, got.stdout)
        for want in ("ledger: not installed", "heartbeat pid 31 holds no ledger lease", "gh accounts: none",
                     "launchd com.0xjgv.cos-heartbeat: not loaded; run `cos install-launchd`",
                     "rex: not on PATH", "reason-network: missing",
                     f"cos: {other}/cos, not the installed cos {os.path.realpath(self.tool / 'cos')}"):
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
            env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin",
                       REX_SERVER="unix:///rex/server.sock")
            got = cos(["install-launchd"], argv0=root / "tools/cos", env=env)
            self.assertEqual(got.returncode, 0, got.stderr)
            agents = root / "home/Library/LaunchAgents"
            distill, beat = agents / "com.0xjgv.distill.plist", agents / "com.0xjgv.cos-heartbeat.plist"
            text = distill.read_text()
            self.assertIn(f"<string>exec '{root}/tools/cos' distill</string>", text)
            self.assertIn(f"<string>{root}/home/.local/state/cos/distill/launchd.log</string>", text)
            # The heartbeat: one cycle over every ledger every 5 minutes, with the installing
            # shell's PATH and REX_SERVER, so it finds rex and its tools where that shell does.
            beat_text = beat.read_text()
            self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>heartbeat</string>\n"
                          "    <string>--once</string>\n    <string>--all</string>", beat_text)
            self.assertIn("<key>StartInterval</key>\n  <integer>300</integer>", beat_text)
            self.assertIn(f"<key>PATH</key>\n    <string>{root / 'bin'}:/usr/bin:/bin</string>", beat_text)
            self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex/server.sock</string>", beat_text)
            for agent, body in ((distill, text), (beat, beat_text)):
                self.assertNotIn("__", body)
                self.assertNotIn("/Users/juan", body)
                self.assertEqual(subprocess.run(["plutil", "-lint", str(agent)], capture_output=True).returncode, 0)
            self.assertTrue((root / "home/.local/state/cos/distill").is_dir())
            uid = os.getuid()
            self.assertEqual((root / "launchctl.log").read_text(),
                             f"bootout gui/{uid} {distill}\nbootstrap gui/{uid} {distill}\n"
                             f"bootout gui/{uid} {beat}\nbootstrap gui/{uid} {beat}\n")
            self.assertEqual(cos(["install-launchd", "--bogus"], env=env).returncode, 2)

if __name__ == "__main__":
    unittest.main()
