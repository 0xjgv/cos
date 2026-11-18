"""Covers the cos command: the dispatcher and the old names reaching the same
packaged scripts with the same args and output, `cos prompt`, `cos doctor` on a
healthy and a broken machine, and `cos install-launchd`."""

import fcntl
import json
import os
from pathlib import Path
import platform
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


if __name__ == "__main__":
    unittest.main()
