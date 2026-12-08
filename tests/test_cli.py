"""Covers the cos command: the dispatcher reaching the packaged scripts, `cos`
and `ledger` as the installed commands, `cos ledger`, `cos prompt`, `cos profile`, `cos pr` from one GraphQL call,
`cos doctor` on a healthy and a broken machine, the orchestrator and another, `cos install-launchd` (each role's
jobs as LaunchAgents, or staged as LaunchDaemons for an admin, and the retired jobs removed), `cos doctor --alert`,
`cos durable` usage and status, and `cos update`."""

import ast
import concurrent.futures
import contextlib
import errno
import fcntl
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import plistlib
import pwd
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from cos import __commit__, __version__, cli  # noqa: E402
from cos.bin import waiting  # noqa: E402
import test_land  # noqa: E402
for _key in ("LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)

OLD_NAMES = ("cos-heartbeat", "cos-close", "cos-start", "cos-evidence", "retro", "distill")


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return path


class Admin(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(self.server.replies.get(self.path))

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        self.reply(self.server.replies.get(self.path))

    def reply(self, body):
        body = body() if callable(body) else body
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(200 if body is not None or self.path == "/health" else 404)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def admin(test, replies=None):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Admin)
    server.replies = replies or {}
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return f"http://127.0.0.1:{server.server_port}"


def closed_port():
    with ThreadingHTTPServer(("127.0.0.1", 0), Admin) as server:
        return f"http://127.0.0.1:{server.server_port}"


def cos(args, argv0="cos", env=None, cwd=None, daemons=None):
    """Run cos.cli in a fresh interpreter with sys.argv[0] set to argv0, and /Library/LaunchDaemons at daemons."""
    code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); sys.argv[0] = {str(argv0)!r}; from cos import cli; "
            + (f"cli.LAUNCH_DAEMONS = cli.Path({str(daemons)!r}); " if daemons else "")
            + f"sys.exit(cli.main({args!r}))")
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
            self.assertTrue(os.access(path, os.X_OK), path)

    def test_update_runs_the_bundled_installer(self):
        installer = cli.PKG / "install.sh"
        self.assertTrue(installer.is_file())
        for args, want in (([], None), (["v0.4.1"], "v0.4.1"), (["0.4.1"], "v0.4.1")):
            with mock.patch.object(cli.subprocess, "run", return_value=subprocess.CompletedProcess([], 3)) as run, \
                    mock.patch.dict(os.environ, COS_VERSION="v9.9.9"):
                self.assertEqual(cli.main(["update", *args]), 3)
            self.assertEqual(run.call_args.args[0], ["sh", str(installer)])
            self.assertEqual(run.call_args.kwargs["env"].get("COS_VERSION"), want)
        with mock.patch.object(cli.subprocess, "run") as run:
            for bad in (["latest"], ["v1.2"], ["v0.4.1", "v0.4.2"]):
                self.assertEqual(cli.main(["update", *bad]), 2, bad)
            run.assert_not_called()

    def test_cos_and_ledger_are_the_installed_commands(self):
        scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
        self.assertEqual(scripts, {"cos": "cos.cli:main", "ledger": "cos.ledger.cli:main"})
        for old in OLD_NAMES:
            self.assertFalse(hasattr(cli, old.replace("-", "_")), old)

    def test_ledger_runs_the_ledger_cli(self):
        self.assertEqual(cos(["ledger", "version"]).stdout, __version__ + "\n")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, LEDGER_DIR=str(Path(tmp) / "store"))
            self.assertEqual(cos(["ledger", "new", "t", "T"], env=env).returncode, 0)
            board = json.loads(cos(["ledger", "board", "--json"], env=env).stdout)
            self.assertEqual([t["id"] for t in board["tasks"]], ["t"])

    def test_board_runs_board_py(self):
        (path, argv), invoked = self.execs(lambda: cli.main(["board", "--all"]))
        self.assertEqual((path, argv[1:], invoked), (cli.PKG / "bin" / "board.py", ["--all"], "cos board"))
        self.assertTrue(os.access(path, os.X_OK), path)

    def test_restart_me_runs_restart_py_as_me(self):
        (path, argv), invoked = self.execs(lambda: cli.main(["restart-me", "--next"]))
        self.assertEqual((path, argv[1:], invoked), (cli.PKG / "bin" / "restart.py", ["--next"], "cos restart-me"))

    def test_restart_stale_never_reaches_restart_me(self):
        # No conversation and the pass off: a restart-me reached by mistake refuses before it reads anything.
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID")}
        env["COS_AUTO_RESTART"] = "0"
        stale, me = cos(["restart-stale", "--me"], env=env), cos(["restart-me", "a", "b"], env=env)
        self.assertEqual((stale.returncode, stale.stderr),
                         (2, "usage: cos restart-stale [--dry-run] [--name <worker>] | cos restart-stale --auto\n"))
        self.assertEqual((me.returncode, me.stderr),
                         (2, 'usage: cos restart-me [--force] ["<note>"] | cos restart-me --fresh "<handoff>"\n'))

    def test_version_help_and_unknown(self):
        self.assertEqual(cos(["version"]).stdout, __version__ + "\n")
        self.assertIn("prompt <cos|lead|lead-codemode>", cos(["help", "prompt"]).stdout)
        for args in ([], ["bogus"], ["distill"], ["improve"], ["cost"], ["retro"], ["side"], ["side", "--open"],
                     ["doorbell"]):
            got = cos(args)
            self.assertEqual(got.returncode, 2)
            self.assertIn("usage: cos <command>", got.stderr)


class HelpTests(unittest.TestCase):
    def test_the_index_groups_every_command_by_stage_with_its_tags(self):
        got = cos(["help"])
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        stages = ["SET UP", "RUN", "OBSERVE", "STEER", "FINISH", "RECORDS"]
        self.assertEqual([line for line in got.stdout.splitlines() if line in stages], stages)
        rows = []
        for line in got.stdout.splitlines():
            if line[:2] == "  " and line[2:3].strip():
                rows.append(line.split())
            elif rows and line.startswith("   "):
                rows[-1] += line.split()
        self.assertEqual(sorted(row[0] for row in rows), sorted(cli.COMMANDS))
        for row in rows:
            self.assertEqual(len({"[read]", "[writes]"} & set(row)), 1, row)
        tagged = {row[0] for row in rows if row[-1] == "[LEDGER_DIR]"}
        self.assertLessEqual({"start", "close"}, tagged)
        self.assertFalse({"queue", "watch", "doctor", "chief"} & tagged)
        self.assertEqual(cos(["--help"]).stdout, got.stdout)

    def test_the_index_fits_80_columns_and_keeps_every_summary_word(self):
        got = cos(["help"]).stdout
        self.assertLessEqual(max(map(len, got.splitlines())), 80)
        rows = {}
        for line in got.splitlines():
            if line[:2] == "  " and line[2:3].strip():
                name = line.split()[0]
                rows[name] = line.split()
            elif rows and line.startswith("   "):
                rows[name] += line.split()
        for name, _, summary, marks, *_ in cli.COMMANDS.values():
            self.assertEqual(rows[name], [name, *cli.tags(marks)[:1], *summary.split(), *cli.tags(marks)[1:]], name)

    def test_a_sole_help_flag_prints_the_commands_help_and_runs_nothing(self):
        # req-3749: `cos tell --help` sent "--help" to the chief as a message; tell is in the loop like every other.
        def ran(*args):
            raise AssertionError(f"ran {args}")

        def main(argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(argv)
            return code, out.getvalue()

        for name in set(cli.COMMANDS) - {"ledger"}:
            want = main(["help", name])
            self.assertEqual(want[0], 0, name)
            for argv in ([name, "-h"], [name, "--help"], (name, "--help")):
                with mock.patch.object(cli, "run", ran), mock.patch.dict(cli.HANDLERS, dict.fromkeys(cli.HANDLERS, ran)):
                    self.assertEqual(main(argv), want, argv)

    def test_a_help_flag_beside_other_arguments_or_to_ledger_reaches_the_command(self):
        # `cos ledger -h` lists ledger's verbs, as its hint says.
        calls = []

        def run(*args):  # the real run replaces the process
            calls.append(args)
            raise SystemExit(0)
        with mock.patch.object(cli, "run", run), mock.patch.dict(cli.HANDLERS, ledger=lambda rest: calls.append(rest)):
            with self.assertRaises(SystemExit):
                cli.main(["tell", "x", "--help"])
            for argv in (["ledger", "-h"], ["ledger", "--help"]):
                cli.main(argv)
        self.assertEqual(calls, [("tell.py", ["x", "--help"], "cos tell"), ["-h"], ["--help"]])

    def test_every_dispatched_command_has_help_and_no_other(self):
        self.assertEqual(set(cli.COMMANDS),
                         set(cli.SCRIPTS) | set(cli.HANDLERS)
                         | {"board", "queue", "decide", "watches", "restart-me", "version"})

    def test_help_for_a_command_prints_its_usage_and_hints(self):
        for name in cli.COMMANDS:
            got = cos(["help", name])
            self.assertEqual((got.returncode, got.stderr), (0, ""), name)
            self.assertTrue(got.stdout.startswith(f"usage: cos {name}"), name)
            self.assertGreaterEqual(sum(line.startswith("  - ") for line in got.stdout.splitlines()), 2, name)
        start = cos(["help", "start"]).stdout
        for flag in ("--repo", "--branch", "--title", "--brief", "--done", "--recover", "--dry-run"):
            self.assertIn(flag, start)

    def test_help_env_and_an_unknown_topic(self):
        env = cos(["help", "env"])
        self.assertEqual(env.returncode, 0)
        for name in ("LEDGER_DIR", "LEDGER_AS", "COS_STATE"):
            self.assertIn(name, env.stdout)
        for args in (["help", "bogus"], ["help", "start", "extra"]):
            bad = cos(args)
            self.assertEqual((bad.returncode, bad.stdout), (2, ""), args)
            self.assertIn("cos help", bad.stderr)

    def test_script_usage_matches_the_scripts_own(self):
        for name, script in cli.SCRIPTS.items():
            source = (cli.PKG / "bin" / script).read_text()
            first = cli.usage(name).splitlines()[0]
            self.assertIn(first, source, name)


class LandOptInTests(unittest.TestCase):
    """cos machine --write --land on a temp state root: the human's terminal (the fixture ps, no agent marker), a stub
    reason-network naming the machine, and git stubbed for ls-remote alone, which logs it and names main as HEAD."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cos land opt-in "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.dir)])
        bin_ = self.dir / "bin"
        bin_.mkdir()
        stub(bin_, "git", f'[ "$1" = ls-remote ] || exec {shutil.which("git")} "$@"\necho "$*" >>"{self.dir}/git.log"\n'
                          f'[ -e "{self.dir}/ls-fails" ] && {{ echo "fatal: could not read from remote" >&2; exit 128; }}\n'
                          "printf 'ref: refs/heads/main\\tHEAD\\n%s\\tHEAD\\n' " + "1" * 40)
        stub(bin_, "rex", "exit 1")
        reason = stub(bin_, "reason-network", '[ "$1" = who ] && echo \'{"machine": "mini", "person": "p"}\'')
        self.state = self.dir / "state"
        (self.state / "cos-cos").mkdir(parents=True)
        (self.dir / "elsewhere").mkdir()
        self.seed({"reason": "mini", "person": "p", "orchestrator": "p", "notify": "phone"})
        self.env = test_land.git_env({k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID")},
            self.dir / "gitconfig")
        self.env.update(PATH=f"{bin_}:{ROOT / 'tests/fixtures/bin'}:{os.environ['PATH']}", COS_STATE=str(self.state),
                        REASON_NETWORK=str(reason), HOME=str(self.dir / "home"))

    def seed(self, m):
        (self.state / "machine.json").write_text(json.dumps(m) + "\n")

    def written(self):
        return json.loads((self.state / "machine.json").read_text())

    def machine(self, *args, **env):
        return subprocess.run([str(ROOT / "cos/bin/machine.py"), *args], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=60)

    def land(self, remote="git@github.com:0xjgv/cos.git", ledger=None, key="0xjgv/cos", **env):
        return self.machine("--write", "--land", key, "--remote", remote, "--check", "make test",
                            "--ledger", str(ledger or self.state / "cos-cos"), **env)

    def test_the_human_enrolls_the_cos_repo_with_the_remotes_head_branch_from_each_github_remote_form(self):
        for remote in ("git@github.com:0xjgv/cos.git", "git@github.com:0xjgv/cos", "ssh://git@github.com/0xjgv/cos.git",
                       "ssh://git@github.com:22/0xjgv/cos", "ssh://git@github.com:22/0xjgv/cos.git",
                       "https://github.com/0xjgv/cos.git", "https://github.com/0xjgv/cos",
                       "https://github.com/0xJGV/Cos.git", "https://github.com:443/0xjgv/cos.git",
                       "https://github.com:443/0xjgv/cos", "https://github.com/0xjgv/cos/",
                       "https://github.com:443/0xjgv/cos.git/"):
            with self.subTest(remote=remote):
                got = self.land(remote)
                self.assertEqual((got.returncode, got.stderr), (0, ""))
                entry = {"remote": remote, "default": "main", "check": "make test",
                         "ledger": str(self.state / "cos-cos")}
                self.assertEqual(self.written(), {"reason": "mini", "person": "p", "rex": None, "orchestrator": "p",
                                                  "notify": "phone", "stop_gate": None, "auto_restart": None,
                                                  "auto_watchdog": None, "auto_promises": None,
                                                  "land_repos": {"0xjgv/cos": entry}})
                self.assertEqual((self.dir / "git.log").read_text().splitlines()[-1], f"ls-remote --symref {remote} HEAD")
                self.assertEqual(json.loads(self.machine().stdout)["land_repos"], {"0xjgv/cos": entry})

    def test_an_agent_another_repo_another_host_or_path_a_ledger_outside_the_state_root_or_no_head_is_refused(self):
        seeded = (self.state / "machine.json").read_text()
        (self.state / "link").symlink_to(self.dir / "elsewhere")
        (self.state / "cos-cos/nested").mkdir()
        cases = [({"LEDGER_AS": "lead"}, {}, "only the human enrolls a repo in cos land, and LEDGER_AS is set"),
                 ({"CLAUDECODE": "1"}, {}, "only the human enrolls a repo in cos land, and CLAUDECODE is set"),
                 ({"FAKE_PS_AGENT": "claude"}, {}, "only the human enrolls a repo in cos land, and claude (pid"),
                 ({"FAKE_PS_TTY": "??"}, {}, "only the human enrolls a repo in cos land, and it has no terminal"),
                 ({}, {"key": "0xjgv/other"}, "cos land lands on 0xjgv/cos alone, not 0xjgv/other"),
                 ({}, {"key": "o/r", "remote": "git@github.com:o/r.git"}, "cos land lands on 0xjgv/cos alone, not o/r")]
        for remote in ("git@github.com.example:0xjgv/cos.git", "https://github.com.evil/0xjgv/cos",
                       "https://gitlab.com/0xjgv/cos", "git@github.com:0xjgv/cos2", "git@github.com:0xjgv/cos/x",
                       "git@github.com:0xjgv/other.git", "file:///tmp/0xjgv/cos",
                       "ssh://git@github.com:2222/0xjgv/cos", "http://github.com/0xjgv/cos",
                       "https://user@github.com/0xjgv/cos", "https://github.com:8443/0xjgv/cos",
                       "https://github.com:22/0xjgv/cos", "ssh://git@github.com:443/0xjgv/cos",
                       "https://github.com:443@evil.example/0xjgv/cos", "https://github.com.evil:443/0xjgv/cos",
                       "https://github.com:443/0xjgv/cos/x", "https://github.com/0xjgv/cos//",
                       "ssh://user@github.com:22/0xjgv/cos", "user@github.com:0xjgv/cos",
                       "ssh://git@github.com/0xjgv/cos/", "git@github.com:0xjgv/cos.git/"):
            cases.append(({}, {"remote": remote}, f"{remote} is not 0xjgv/cos on github.com"))
        for ledger in (self.dir / "elsewhere", self.state / "missing", self.state / "cos-cos/nested",
                       self.state / "link", self.state / "machine.json"):
            cases.append(({}, {"ledger": ledger}, f"{ledger} is not a ledger directory in {self.state}"))
        for env, args, why in cases:
            with self.subTest(why=why, args=args):
                got = self.land(**args, **env)
                self.assertEqual(got.returncode, 1, got.stderr)
                self.assertIn(f"cos machine: {why}", got.stderr)
                self.assertEqual((self.state / "machine.json").read_text(), seeded, "a refusal writes nothing")
        self.assertFalse((self.dir / "git.log").exists(), "no refusal above reaches the remote")
        (self.dir / "ls-fails").touch()
        got = self.land()
        self.assertEqual(got.returncode, 1)
        self.assertIn("cannot read git@github.com:0xjgv/cos.git's HEAD branch: fatal: could not read from remote",
                      got.stderr)
        self.assertEqual((self.state / "machine.json").read_text(), seeded)

    def test_every_other_write_keeps_land_repos_as_the_file_holds_it_valid_or_not(self):
        entry = {"remote": "file:///r", "default": "main", "check": "true", "ledger": str(self.state / "cos-cos")}
        for repos in ({"0xjgv/cos": entry}, "junk", {"o/r": 1}, {"0xjgv/cos": dict(entry, extra=1)}, None):
            with self.subTest(repos=repos):
                self.seed({"reason": "mini", "person": "p", "land_repos": repos})
                for args, env in ((["--write", "--notify", "tablet"], {}), (["--write", "--stop-gate", "block"], {}),
                                  (["--write"], {"REASON_NETWORK": "/nonexistent/reason-network"})):
                    got = self.machine(*args, **env)
                    self.assertEqual(got.returncode, 0, got.stderr)
                    self.assertEqual(self.written()["land_repos"], repos, args)
                shown = json.loads(self.machine().stdout)
                self.assertEqual(shown.get("land_repos"), repos if repos == {"0xjgv/cos": entry} else None)
        self.seed({"reason": "mini", "person": "p"})
        self.assertEqual(self.machine("--write", "--notify", "tablet").returncode, 0)
        self.assertNotIn("land_repos", self.written(), "a file with none gets none")

    def test_a_write_keeps_land_repos_when_a_read_of_machine_json_after_the_first_fails(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import machine
        entry = {"remote": "file:///r", "default": "main", "check": "true", "ledger": str(self.state / "cos-cos")}
        self.seed({"reason": "mini", "person": "p", "land_repos": {"0xjgv/cos": entry}})
        real, opened = open, []

        def flaky(file, *args, **kwargs):
            if isinstance(file, (str, os.PathLike)) and os.path.basename(file) == "machine.json":
                opened.append(file)
                if len(opened) > 1:
                    raise OSError(errno.EIO, os.strerror(errno.EIO), os.fspath(file))
            return real(file, *args, **kwargs)
        with mock.patch.dict(os.environ, COS_STATE=str(self.state)), \
                mock.patch.object(machine, "probe", return_value={"reason": "mini", "person": "p", "rex": None}), \
                mock.patch("io.open", flaky), mock.patch("builtins.open", flaky), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = machine.main(["--write", "--notify", "tablet"])
        written = self.written()
        self.assertEqual((code, written["notify"], written.get("land_repos")), (0, "tablet", {"0xjgv/cos": entry}))

    def test_a_write_over_a_machine_json_it_cannot_read_is_refused_with_its_cause_and_writes_nothing(self):
        self.assertEqual(self.land().returncode, 0)
        target = self.state / "machine.json"
        enrolled = target.read_bytes()
        writes = (["--write", "--notify", "tablet"], ["--write", "--land", "0xjgv/cos", "--off"],
                  ["--write", "--land", "0xjgv/cos", "--remote", "git@github.com:0xjgv/cos.git", "--check",
                   "make test", "--ledger", str(self.state / "cos-cos")])
        # rmdir fails on a directory a write put a file in.
        unreadable = [("Is a directory", lambda: (target.unlink(), target.mkdir()),
                       lambda: (target.rmdir(), target.write_bytes(enrolled)))]
        if os.geteuid():  # root reads a file whatever its mode
            unreadable.append(("Permission denied", lambda: target.chmod(0), lambda: target.chmod(0o644)))
        for why, make, undo in unreadable:
            make()
            try:
                with self.subTest(why=why):
                    for args in writes:
                        got = self.machine(*args)
                        self.assertEqual((got.returncode, got.stderr),
                                         (1, f"cos machine: cannot read {target}: {why}; nothing written\n"), args)
                    self.assertEqual(list(self.state.glob(".machine.*")), [], "no write began")
                    shown = self.machine()
                    self.assertEqual((shown.returncode, json.loads(shown.stdout)["reason"]), (0, "mini"),
                                     "cos machine reads an unreadable file as none and prints the probe")
            finally:
                undo()
            self.assertEqual(target.read_bytes(), enrolled, why)
        target.write_text("not json\n")
        self.assertEqual(self.machine("--write", "--notify", "tablet").returncode, 0)
        self.assertEqual(self.written()["notify"], "tablet", "a file that is no JSON object is written over")

    def test_a_write_reads_machine_json_as_utf_8_in_any_locale_and_refuses_one_that_is_not(self):
        # An ASCII locale, with Python's UTF-8 mode and its locale coercion off, as a launchd job or a cron line has.
        ascii = {"LC_ALL": "C", "LANG": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}
        self.assertEqual(self.land().returncode, 0)
        target = self.state / "machine.json"
        enrolled = dict(json.loads(target.read_bytes()), notify="Zoë")
        target.write_bytes(json.dumps(enrolled, ensure_ascii=False).encode())
        got = self.machine("--write", "--stop-gate", "block", **ascii)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual((self.written()["notify"], self.written()["land_repos"]), ("Zoë", enrolled["land_repos"]))
        latin = json.dumps(enrolled, ensure_ascii=False).encode("latin-1")
        target.write_bytes(latin)
        try:
            latin.decode()
        except UnicodeDecodeError as exc:
            why = exc
        for env in ({}, ascii):
            got = self.machine("--write", "--notify", "tablet", **env)
            self.assertEqual((got.returncode, got.stderr), (1, f"cos machine: cannot read {target}: {why}; nothing written\n"))
            self.assertEqual(target.read_bytes(), latin)
        self.assertEqual(list(self.state.glob(".machine.*")), [], "no write began")

    def test_off_removes_land_repos_under_the_land_lock_and_is_refused_while_a_pass_holds_it(self):
        self.assertEqual(self.land().returncode, 0)
        enrolled = (self.state / "machine.json").read_text()
        lock = self.state / "land/0xjgv-cos/land.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        with open(lock, "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            got = self.machine("--write", "--land", "0xjgv/cos", "--off")
            self.assertEqual(got.returncode, 1)
            self.assertIn(f"a land pass holds {lock}; nothing written", got.stderr)
            self.assertEqual((self.state / "machine.json").read_text(), enrolled)
        for env, args in (({"LEDGER_AS": "lead"}, ["0xjgv/cos"]), ({}, ["o/r"])):
            self.assertEqual(self.machine("--write", "--land", *args, "--off", **env).returncode, 1)
        self.assertEqual((self.state / "machine.json").read_text(), enrolled)
        got = self.machine("--write", "--land", "0xjgv/cos", "--off")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        written = self.written()
        self.assertNotIn("land_repos", written)
        self.assertEqual((written["orchestrator"], written["notify"]), ("p", "phone"))

    def test_bad_land_usage_and_the_usage_line_cos_help_prints(self):
        for args in (["--write", "--land", "0xjgv/cos"], ["--write", "--land", "0xjgv/cos", "--remote", "x"],
                     ["--write", "--land", "0xjgv/cos", "--remote", "r", "--check", "c", "--ledger", "l", "--off"],
                     ["--write", "--land", "0xjgv/cos", "--remote", "r", "--remote", "r", "--ledger", "l"],
                     ["--write", "--land", "0xjgv/cos", "--remote", "", "--check", "c", "--ledger", "l"],
                     ["--write", "--notify", "x", "--land", "0xjgv/cos", "--off"], ["--land", "0xjgv/cos", "--off"]):
            got = self.machine(*args)
            self.assertEqual((got.returncode, got.stderr), (2, cli.usage("machine") + "\n"), args)
        land = subprocess.run([str(ROOT / "cos/bin/land.py"), "--bogus"], capture_output=True, text=True,
                              env=self.env)
        self.assertEqual((land.returncode, land.stderr), (2, cli.usage("land") + "\n"))


class PromptTests(unittest.TestCase):
    def test_prompts_print_the_packaged_files(self):
        for name in ("cos", "lead", "lead-codemode"):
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

class ProfileLaunchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        self.repo = self.tmp / "current repo"
        self.cwd = self.repo / "subdir"
        self.cwd.mkdir(parents=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.config = self.tmp / "config"
        self.claude_config = self.tmp / "claude config"
        self.claude_config.mkdir()
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin", XDG_CONFIG_HOME=str(self.config),
                        CLAUDE_CONFIG_DIR=str(self.tmp / "other config"),
                        COS_LEAD_CONFIG=str(self.claude_config), COS_STATE=str(self.tmp / "state"))

    def harness(self, name):
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n"
                        "import json, os, sys\n"
                        "if sys.argv[1:3] == ['plugin', 'list']:\n"
                        "    with open(os.environ['TEST_CODEX_PLUGINS']) as plugins:\n"
                        "        print(plugins.read())\n"
                        "    sys.exit(0)\n"
                        "keys = ('LEDGER_DIR', 'LEDGER_AS', 'REX_AGENTS_RECORD')\n"
                        "print(json.dumps({'cwd': os.getcwd(), 'args': sys.argv[1:],"
                        " 'claude_config': os.environ.get('CLAUDE_CONFIG_DIR'),"
                        " 'path': os.environ['PATH'], 'role': [os.environ.get(k) for k in ('COS_ROLE', 'COS_PROFILE')],"
                        " 'lead_env': [k for k in keys if k in os.environ]}))\n"
                        "sys.exit(7)\n")
        path.chmod(0o755)

    def launch(self, *args):
        return cos(["profile", *args], env=self.env, cwd=self.cwd)

    def test_claude_opens_the_poteto_lead_in_this_directory(self):
        self.harness("claude")
        plugin = self.tmp / "plugin path"
        for file, text in (("skills/poteto-mode/SKILL.md", "# Skill\nFollow it.\n"), ("docs/harness/claude-code.md", "Adapter.\n")):
            (plugin / file).parent.mkdir(parents=True, exist_ok=True)
            (plugin / file).write_text(text)
        (self.claude_config / "plugins").mkdir()
        (self.claude_config / "plugins/installed_plugins.json").write_text(json.dumps({
            "plugins": {"pstack@cursor-plugins": [{"scope": "user", "installPath": str(plugin)}],
                        "other@x": [{"scope": "user", "installPath": str(self.tmp)}]},
        }))
        for key in ("LEDGER_DIR", "LEDGER_AS", "REX_AGENTS_RECORD"):
            self.env[key] = "inherited"
        self.env["PATH"] = f"{ROOT / 'cos/shims'}:{self.env['PATH']}"

        got = self.launch()
        self.assertEqual(got.returncode, 7, got.stderr)
        run = json.loads(got.stdout)
        self.assertEqual(run["cwd"], str(self.cwd))
        self.assertEqual(run["claude_config"], str(self.claude_config))
        self.assertEqual(run["lead_env"], [])
        self.assertEqual(run["role"], ["profile", "lead"])
        self.assertNotIn(str(ROOT / "cos/shims"), run["path"].split(os.pathsep))
        args = run["args"]
        self.assertEqual(args[:7], ["--model", "claude-opus-5-5", "--effort", "medium",
                                    "--permission-mode", "bypassPermissions", "--settings"])
        # Only chiefs write memory: Claude Code's own is off, and nothing is made under the state root.
        state = (self.tmp / "state").resolve()
        self.assertEqual(json.loads(args[7]), {
            "skillOverrides": {"how": "on", "why": "on", "blast-radius": "on", "benchmark-checklist": "on"},
            "enabledPlugins": {"other@x": False, "pstack@cursor-plugins": True},
            "autoMemoryEnabled": False,
            "permissions": {"deny": [f"Edit(/{state}/memory/**)", f"Edit(/{state}/profiles/*/memory/**)"]},
        })
        self.assertEqual(len(args), 9)
        prompt = args[8].removeprefix("--append-system-prompt=")
        self.assertTrue(prompt.startswith(f"## Poteto lead\n\nYou work in poteto-mode, from the pstack plugin at `{plugin}`."))
        self.assertTrue(prompt.endswith("\n\n# Skill\nFollow it.\n\nAdapter.\n"), prompt[-100:])
        # No chief, no ledger: none of the lead-only terms.
        self.assertNotRegex(prompt, r"\b(CHIEF|LEDGER_AS|LEDGER_DIR|PLUGIN)\b")
        self.assertNotIn("## Lead terms", prompt)
        self.assertFalse(state.exists())
        got = self.launch("--harness", "claude:sonnet:high")
        self.assertEqual(json.loads(got.stdout)["args"][:4], ["--model", "claude-sonnet-5-5", "--effort", "high"])

    def test_the_lead_on_codex_inlines_the_codex_skill_and_adapter_in_the_standalone_prompt(self):
        self.harness("codex")
        codex_home = self.tmp / "codex settings"
        skill = codex_home / "plugins/cache/pstack-claude/pstack/0.9/skills/poteto-mode"
        (skill / "references").mkdir(parents=True)
        # Codex reads its developer instructions as a TOML string: quotes, emoji and DEL survive.
        (skill / "SKILL.md").write_text('Pstack skill: "the change" 🧪\x7f\n')
        (skill / "references/codex-tools.md").write_text("Codex adapter.\n")
        plugins = self.tmp / "codex-plugins.json"
        plugins.write_text(json.dumps({"installed": [
            {"pluginId": "pstack@pstack-claude", "version": "0.9", "enabled": True},
        ]}))
        self.env.update(CODEX_HOME=str(codex_home), TEST_CODEX_PLUGINS=str(plugins))
        got = self.launch("--harness", "codex:gpt-6.2-sol:high")
        self.assertEqual(got.returncode, 7, got.stderr)
        run = json.loads(got.stdout)
        self.assertEqual(run["role"], ["profile", "lead"])
        self.assertEqual(run["cwd"], str(self.cwd))
        args = run["args"]
        self.assertEqual(args[:2], ["--model", "gpt-6.2-sol"])
        self.assertEqual(args[2::2], ["-c", "-c"])
        config = tomllib.loads("\n".join(args[3::2]))
        instructions = config.pop("developer_instructions")
        self.assertEqual(config, {"model_reasoning_effort": "high"})
        self.assertIn(str(skill), instructions)
        self.assertIn('reasoning_effort: "medium"', instructions)
        self.assertTrue(instructions.startswith("## Poteto lead\n\nWork in poteto-mode from the pstack plugin"))
        self.assertTrue(instructions.endswith('\nPstack skill: "the change" 🧪\x7f\n\nCodex adapter.\n'))
        self.assertNotIn("## Lead terms", instructions)
        self.assertFalse((self.tmp / "state").exists())

    def test_refuses_a_name_and_a_harness_that_does_not_resolve(self):
        self.assertEqual(self.launch("--help").returncode, 0)
        for args in (["lead"], ["--harness"], ["--harness", ""], ["--model", "gpt-6.2-sol"],
                     ["--harness", "claude:opus", "x"]):
            got = self.launch(*args)
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)
            self.assertIn("usage: cos profile [--harness <spec>]", got.stderr)
        got = self.launch("--harness", "nope:x")
        self.assertEqual(got.returncode, 1)
        self.assertIn("cos profile: unknown harness 'nope'", got.stderr)
        self.assertFalse((self.tmp / "state").exists())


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
        self.env = dict(os.environ, PATH=f"{self.tmp}:{os.environ['PATH']}", LEDGER_DIR=str(self.tmp),
                        COS_RESTATE_ADMIN=closed_port())

    TEXT = ("[#2838 Fix it](https://github.com/o/r/pull/2838) juan/cor-1838 @ 03ffe30 · open"
            " · mergeable: CONFLICTING (main @ 9c1d2e4)\n"
            "checks: 2 pass, 1 fail (tests part 2), 2 pending\n"
            "review: REVIEW_REQUIRED · requested: yhoztak, core · threads: 1 open\n"
            "  a.py:3 bot: Nit: rename u#1\n"
            "ledger: cor-1838 state=review sha=03ffe30 (matches head) · after=cor-1837\n"
            "state: conflict+ci-failed+review-threads")

    def test_prints_the_state_from_one_graphql_call_and_no_restate_read(self):
        for target in ("cor-1838", "2838", self.PR["url"]):
            got = cos(["pr", target], env=self.env)
            self.assertEqual((got.returncode, got.stdout, got.stderr), (0, self.TEXT + "\n", ""))
        calls = [c for c in (self.tmp / "gh.log").read_text().splitlines()
                 if c.split(" ")[0] in ("api", "pr", "run", "repo", "issue")]
        self.assertEqual([c.split(" -f query=")[0] for c in calls], ["api graphql -f o0=o -f r0=r -F n0=2838"] * 3)
        env = dict(self.env)
        env.pop("LEDGER_DIR")
        got = cos(["pr", self.PR["url"]], env=env)
        no_task = self.TEXT.replace("ledger: cor-1838 state=review sha=03ffe30 (matches head) · after=cor-1837\n", "")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, no_task + "\n", ""))

    def test_unknown_target_and_failed_read(self):
        got = cos(["pr", "nope"], env=self.env)
        self.assertEqual((got.returncode, got.stderr.strip()),
                         (2, f"cos pr: no task nope with a PR in {self.tmp}; pass the PR URL"))
        (self.tmp / "pr.json").write_text("{}")
        got = cos(["pr", "cor-1838"], env=self.env)
        self.assertEqual((got.returncode, got.stderr.strip()), (1, f"cos pr: gh read of {self.PR['url']} failed"))
        # A node with a head but no lifecycle derives no state: the same refusal, no traceback.
        (self.tmp / "pr.json").write_text(json.dumps({"data": {"p0": {"pullRequest": {"headRefOid": "abc"}}}}))
        got = cos(["pr", "cor-1838"], env=self.env)
        self.assertEqual((got.returncode, got.stderr.splitlines()[-1]), (1, f"cos pr: gh read of {self.PR['url']} failed"))
        self.assertNotIn("Traceback", got.stderr)

    def test_a_target_is_read_by_its_kind_as_a_whole(self):
        # A compare key names no PR, whatever its branch holds; a PR URL in capitals, or without its scheme, is one.
        compare = "https://github.com/o/r/compare/main...x/github.com/o/r/pull/2838#l/t"
        got = cos(["pr", compare], env=self.env)
        self.assertEqual((got.returncode, got.stderr.strip()),
                         (2, f"cos pr: no task {compare} with a PR in {self.tmp}; pass the PR URL"))
        self.assertFalse((self.tmp / "gh.log").exists(), "nothing read")
        for target in ("HTTPS://GITHUB.COM/O/R/PULL/2838", "github.com/o/r/pull/2838", "GitHub.com/o/r/pull/2838/"):
            got = cos(["pr", target], env=self.env)
            self.assertEqual((got.returncode, got.stdout, got.stderr), (0, self.TEXT + "\n", ""), target)

    def test_a_url_the_parser_refuses_names_no_pr_whatever_it_holds(self):
        # A browser opens #2838 at /pull/2/../2838; a compare URL with no fragment is no key. A target is read whole,
        # https:// put before one that starts with github.com/: no PR URL is found inside another, nor a scheme the
        # parser refuses read as another.
        for target in ("https://github.com/o/r/pull/2/../2838", "HTTPS://github.com/o/r/pull/2/../2838",
                       "https://github.com/o/r/compare/main...x/github.com/o/r/pull/2838",
                       "http://github.com/o/r/pull/2838", "github.com/o/r/pull/2/../2838",
                       "github.com/a/b/compare/main...x/github.com/o/r/pull/2838",
                       "ftp://github.com/o/r/pull/2838", "see https://github.com/o/r/pull/2838",
                       "x.github.com/o/r/pull/2838", "www.github.com/o/r/pull/2838"):
            got = cos(["pr", target], env=self.env)
            self.assertEqual((got.returncode, got.stderr.strip()),
                             (2, f"cos pr: no task {target} with a PR in {self.tmp}; pass the PR URL"), target)
            for verb in (["unwatch", target], ["ack", target, "nothing to push"]):
                got = cos(verb, env=self.env)
                self.assertEqual((got.returncode, got.stderr), (2, cli.usage(verb[0]) + "\n"), verb)
        self.assertFalse((self.tmp / "gh.log").exists(), "nothing read")

    def test_the_packaged_cli_reads_with_its_own_keys_module(self):
        # As the installed cos runs it: change and its siblings are cos.bin's, whatever top-level keys is loaded.
        code = (f"import sys, types; sys.modules['keys'] = types.ModuleType('keys'); sys.path.insert(0, {str(ROOT)!r}); "
                f"from cos import cli; sys.exit(cli.main(['pr', {self.PR['url']!r}]))")
        env = {k: v for k, v in self.env.items() if k != "LEDGER_DIR"}
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
        no_task = self.TEXT.replace("ledger: cor-1838 state=review sha=03ffe30 (matches head) · after=cor-1837\n", "")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, no_task + "\n", ""))

    def test_a_url_finds_the_task_that_recorded_it_as_given_else_the_one_task_with_its_key(self):
        old = {"id": "old", "lead": "old", "state": "done", "fields": {"pr": "https://github.com/O/R/pull/2838"}}
        current = json.loads((self.tmp / "board.json").read_text())["tasks"]
        (self.tmp / "board.json").write_text(json.dumps({"tasks": [old, *current]}))
        got = cos(["pr", self.PR["url"]], env=self.env)
        self.assertEqual((got.returncode, got.stdout), (0, self.TEXT + "\n"))
        got = cos(["pr", self.PR["url"] + "/files"], env=self.env)
        self.assertNotIn("ledger:", got.stdout, "two tasks hold its key and neither recorded it so: no task")
        (self.tmp / "board.json").write_text(json.dumps({"tasks": [old]}))
        got = cos(["pr", self.PR["url"]], env=self.env)
        self.assertIn("ledger: old state=done", got.stdout, "the one task with its key")


class DoctorAdmin(Admin):
    def do_POST(self):
        if self.path != "/query":
            return super().do_POST()
        sql = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)))["query"]
        self.reply(self.server.replies.get(re.search(r"FROM (\w+)", sql).group(1), {"rows": []}))


def iso(ago_s):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago_s))


def pr_read(url, ago_s, **more):
    """A PR object's last read, ago_s seconds ago: open at head c*40, with no flags."""
    return {"url": url, "state": "OPEN", "number": int(url.rsplit("/", 1)[1]), "sha": "c" * 40, "base": "main",
            "flags": [], "read_at": iso(ago_s), **more}


PR212 = "https://github.com/0xjgv/cos/pull/212"
DOCTOR_JOB = "cos doctor --alert every 15 minutes, outside cos serve, so a hung or dead cos serve is seen"
MINI = '{"reason": "mini", "person": "mini-person", "orchestrator": "mini-person"}'
LAPTOP = '{"reason": "laptop", "person": "laptop-person", "orchestrator": "mini-person"}'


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
        stub(self.tool, "ledger", "exit 0")  # the wheel installs ledger beside cos
        (self.bin / "ledger").symlink_to(self.tool / "ledger")
        stub(self.bin, "s1r", 'echo 0.3.0')
        stub(self.bin, "rex", 'exit 0')
        stub(self.bin, "restate-server", 'exit 0')
        stub(self.bin, "launchctl", f'case $2 in */com.0xjgv.cos|*/com.0xjgv.cos-doctor|*/com.0xjgv.restate-server) [ -e "{self.dir}/unloaded" ] '
                                    f'&& exit 113;; *) [ -e "{self.dir}/${{2##*/}}-loaded" ] || exit 113;; esac; echo loaded')
        stub(self.bin, "gh", 'echo "  ✓ Logged in to github.com account alice (keyring)"\n'
                              'echo "  ✓ Logged in to github.com account bob (keyring)"')
        self.ps = self.dir / "ps.txt"
        self.ps.write_text("")
        # cos teammate host's deliver listener runs, and machine.json names the orchestrator, until a test says not.
        stub(self.bin, "ps", f'[ -e "{self.dir}/no-listener" ] || '
                             f'echo "    9 ?? /u/.reason/bin/reason-network listen --as cos-actions --wait 3600"\n'
                             f'cat "{self.ps}"')
        self.home = self.dir / "home"
        # The poteto lead's plugin, which every Claude `cos start` needs, and the claim hooks.
        self.pstack(self.home / ".claude")
        self.claim_hooks(self.home / ".claude")
        # Logs each call outside the machine; who answers from who.json, send fails while send-fails exists.
        self.logs = Path(tempfile.mkdtemp(prefix="cos doctor logs "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.logs)])
        (self.logs / "who.json").write_text('{"person": "the-human", "sessions": []}')
        reason = stub(self.dir, "reason-network", f'echo "$*" >>"{self.logs}/reason.log"\n'
                      f'case $1 in who) cat "{self.logs}/who.json";; send) [ -e "{self.logs}/slow-send" ] && sleep 2\n'
                      f'  [ ! -e "{self.logs}/send-fails" ];; esac')
        (self.home / ".reason/bin").mkdir(parents=True)
        (self.home / ".reason/bin/reason-network").symlink_to(reason)
        self.state = self.dir / "state"
        self.state.mkdir()
        (self.state / "machine.json").write_text(MINI)
        for ledger in ("cos-a", "cos-b"):
            (self.state / ledger).mkdir(parents=True)
            (self.state / ledger / "events.jsonl").write_text("")
        self.replies = {}
        server = ThreadingHTTPServer(("127.0.0.1", 0), DoctorAdmin)
        server.replies = self.replies
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.up = f"http://127.0.0.1:{server.server_port}"
        # The registered endpoint: the stub answers its /health too.
        self.replies["/deployments"] = {"deployments": [{"uri": self.up + "/", "id": "dp_1", "services": [{"name": "PR"}]}]}
        self.replies["/restate/health"] = {}
        self.replies["/restate/call/Cos/version"] = {"version": __version__, "commit": __commit__}
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin", HOME=str(self.home), COS_STATE=str(self.state),
                        COS_RESTATE_ADMIN=self.up, COS_RESTATE_INGRESS=self.up)
        for key in ("REASON_NETWORK", "CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG", "XDG_CONFIG_HOME", "CODEX_HOME"):
            self.env.pop(key, None)
        # A lead launch's tools log each call: --alert must make none.
        stub(self.bin, "rex-agents", f'echo "$*" >>"{self.logs}/rex-agents.log"\n'
                                     'echo "  --settings <json>  --append-system-prompt-file <file>"')
        stub(self.bin, "codex", f'echo "$*" >>"{self.logs}/codex.log"; exit 1')

    def doctor(self, *args):
        return cos(["doctor", *args], argv0=self.bin / "cos", env=self.env)

    def pstack(self, config):
        """The pstack plugin the poteto lead needs, installed in a Claude Code config."""
        plugin = self.dir / "pstack"
        for file in ("skills/poteto-mode/SKILL.md", "docs/harness/claude-code.md"):
            (plugin / file).parent.mkdir(parents=True, exist_ok=True)
            (plugin / file).touch()
        (config / "plugins").mkdir(parents=True, exist_ok=True)
        (config / "plugins/installed_plugins.json").write_text(json.dumps(
            {"plugins": {"pstack@cursor-plugins": [{"scope": "user", "installPath": str(plugin)}]}}))

    def pops(self):
        """The text of each pop-up sent to the human so far."""
        log = self.logs / "reason.log"
        return [line.removeprefix("send --notify the-human ") for line in log.read_text().splitlines()
                if line.startswith("send ")] if log.exists() else []

    def alerted(self):
        record = self.state / ".doctor-alerted.json"
        return json.loads(record.read_text()) if record.exists() else None

    def real_ledger(self):
        """The installed ledger, the real one, which `cos flag` writes through."""
        stub(self.tool, "ledger", f"PYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -m cos.cli "
                                  'ledger "$@"')

    def cos_chief(self):
        """The cos ledger, cos-cos, and cos-a, whose chiefs both work in the cos repo: `cos flag <repo>`
        refuses a repo two ledgers share, so only the ledger's name reaches the cos chief."""
        self.real_ledger()
        src = self.dir / "cos-src"
        subprocess.run(["git", "init", "-q", str(src)], check=True)
        (self.state / "cos-cos").mkdir()
        (self.state / "cos-cos/events.jsonl").write_text("")
        for ledger in ("cos-cos", "cos-a"):
            (self.state / ledger / "chief.json").write_text(json.dumps({"cwd": str(src), "procs": []}))

    def inbox(self, ledger="cos-cos"):
        got = cos(["ledger", "inbox", "--all", "--json"], env=dict(self.env, LEDGER_DIR=str(self.state / ledger)))
        return json.loads(got.stdout)

    def task(self, ledger, task, lead=None, **fields):
        """An open task in ledger holding fields, written by the real ledger, led by lead (none: the chief's own)."""
        env = dict(self.env, LEDGER_DIR=str(self.state / ledger))
        for args in (["new", *(["--lead", lead] if lead else []), task, f"Task {task}"], ["set", task, *(f"{k}={v}" for k, v in fields.items())]):
            got = cos(["ledger", *args], env=env)
            self.assertEqual(got.returncode, 0, got.stderr)

    def prs(self, objects):
        """Restate's state: each PR object, by its URL, holding its keys."""
        self.replies["state"] = {"rows": [
            {"service_name": "PR", "service_key": url, "key": key, "value_utf8": json.dumps(v)}
            for url, held in objects.items() for key, v in held.items()]}

    def test_an_open_tasks_pr_unread_for_two_polls_is_one_problem_filed_once_for_the_cos_chief(self):
        """Today's replay: PR.last read 22 minutes ago, the Poller's reads 330 s apart (COS_POLL_S's default)."""
        self.cos_chief()
        seven, never = "https://github.com/o/r/pull/7", "https://github.com/o/r/pull/9"
        self.task("cos-b", "t212", pr=PR212)
        self.task("cos-b", "t7", pr=seven)
        self.task("cos-a", "t9", pr=never)  # no PR object: not subscribed yet, which is no lag
        self.prs({PR212: {"last": pr_read(PR212, 5 * 60)}, seven: {"last": pr_read(seven, 60)}})
        self.assertEqual(self.doctor("--alert").stdout, "", "read 5 minutes ago: within two polls")
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}, seven: {"last": pr_read(seven, 12 * 60)}})
        lines = []
        for _ in range(2):  # the load in the line moves between runs; the key does not
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stderr), (1, ""))
            lines += got.stdout.splitlines()
        lag = (rf"^PROBLEM the Poller is behind: 2 open PRs unread for two of its reads \(11m: 2 × COS_POLL_S 330 s\) "
               rf"or more; the stalest, {re.escape(PR212)}, was read 22m ago; "
               r"(the machine is overloaded \(load [\d.]+ on \d+ cores\)|the Poller is not reading)")
        self.assertEqual(len(lines), 2)
        for line in lines + self.problems(self.doctor()):
            self.assertRegex(line, lag)
        [item] = self.inbox()
        self.assertEqual((item["key"], item["status"]), ("poller-lag", "open"))
        self.assertTrue(item["text"].startswith("FLAG from -/cos-doctor ")
                        and item["text"].endswith(": " + lines[0].removeprefix("PROBLEM ")), item["text"])
        self.assertEqual((self.pops(), self.alerted()), ([], ["poller-lag"]))
        (self.state / "machine.json").write_text(LAPTOP)
        self.assertEqual(self.doctor("--alert").stdout, "", "only the orchestrator reads Restate's PRs")

    def test_a_flag_that_finds_no_cos_ledger_is_one_line_and_no_record_so_the_next_run_files_it(self):
        self.cos_chief()
        (self.state / "cos-cos").rename(self.dir / "cos-cos")
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}})
        got = self.doctor("--alert")
        self.assertTrue(got.stdout.startswith("PROBLEM the Poller is behind: "), got.stdout)
        self.assertEqual(self.alerted(), None, "no cos ledger yet")
        self.assertTrue(got.stderr.startswith("cos doctor --alert: no inbox item for poller-lag (cos flag: "
                                              "no ledger for cos on this machine "), got.stderr)
        (self.dir / "cos-cos").rename(self.state / "cos-cos")
        for _ in range(2):
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stderr), (1, ""))
        [item] = self.inbox()
        self.assertEqual((item["key"], item["status"], item["from"]), ("poller-lag", "open", "flag"))
        self.assertEqual((self.pops(), self.alerted()), ([], ["poller-lag"]), "the chief's, not the human's")

    def test_an_item_is_filed_under_the_state_root_its_ledgers_were_read_from(self):
        """LEDGER_DIR names the state root the ledgers are read from (claim.state_root), over COS_STATE: cos flag
        files under that root too, not under COS_STATE's."""
        self.cos_chief()
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}})
        elsewhere = self.dir / "elsewhere"
        elsewhere.mkdir()
        self.env.update(LEDGER_DIR=str(self.state / "cos-b"), COS_STATE=str(elsewhere))
        got = self.doctor("--alert")
        self.assertEqual(got.stderr, "")
        self.env["COS_STATE"] = str(self.state)
        self.assertEqual([i["key"] for i in self.inbox()], ["poller-lag"])

    def test_the_poller_lag_problem_says_whether_the_load_explains_it(self):
        self.real_ledger()
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}})
        for load, why in ((84.0, "the machine is overloaded (load 84.0 on 12 cores): reads queue behind it; shed load "
                                 "(fewer leads or checks) first; reads still behind once load is under the cores are the "
                                 "Poller's: look for a paused or backing-off Poller invocation (`cos doctor`)"),
                          (3.0, "the Poller is not reading: look for a paused or backing-off Poller invocation (`cos "
                                "doctor`) and fix or kill it; with none, `cos install-launchd --refresh` restarts it "
                                "(load 3.0 on 12 cores)")):
            with mock.patch.dict(os.environ, self.env), mock.patch.object(cli.os, "cpu_count", return_value=12), \
                    mock.patch.object(cli.os, "getloadavg", return_value=(load, 90.0, 100.0)):
                [(key, (target, text))] = cli._pr_problems()[0].items()
            self.assertEqual((key, target), ("poller-lag", "cos"))
            self.assertTrue(text.endswith(f"was read 22m ago; {why}"), text)

    def test_a_prs_flags_standing_with_no_push_past_two_polls_and_its_check_are_filed_once_for_its_chief(self):
        """A #212-like PR: CONFLICTING with no push, its cos verify run at its head 1587 s."""
        self.real_ledger()
        wt = self.dir / "wt212"
        (self.state / "verify").mkdir(parents=True)
        (self.state / "verify" / ("b" * 40 + ".json")).write_text(json.dumps({"sha": "b" * 40, "wall_s": 9}))
        (self.state / "verify" / ("c" * 40 + ".json")).write_text(json.dumps({"sha": "c" * 40, "wall_s": 1587}))
        self.task("cos-b", "t212", lead="t212", pr=PR212, worktree=str(wt), owner="claude-code:lead212")
        stub(self.bin, "rex-agents", f'echo "$*" >>"{self.logs}/rex-agents.log"\ncase $1 in status) '
                                     """echo '{"workers": []}';; *) echo "  --settings <json>  """
                                     '--append-system-prompt-file <file>";; esac')

        def flagged(since_s, pushed_s=50 * 60, read_s=60):
            self.prs({PR212: {"last": pr_read(PR212, read_s, flags=["conflict"], flags_since=iso(since_s)),
                              "subscribers": [{"conv": "claude-code:lead212",
                                               "push": {"sha": "c" * 40, "at": int(time.time()) - pushed_s}}]}})
        flagged(33 * 60)
        self.assertEqual(self.doctor("--alert").stdout, "", "33 minutes is within 2 × 330 s + 1587 s")
        flagged(40 * 60, pushed_s=10 * 60)
        self.assertEqual(self.doctor("--alert").stdout, "", "a push 10 minutes ago")
        flagged(40 * 60, read_s=12 * 60)
        self.assertEqual([line.split(":")[0] for line in self.doctor("--alert").stdout.splitlines()],
                         ["PROBLEM the Poller is behind"], "a read 12 minutes old: the Poller's lag, not a stuck PR")
        flagged(40 * 60)
        want = (f"PROBLEM PR {PR212} (t212) is flagged conflict with no push for 40m, past its bound of 37m (2 Poller "
                f"reads of 330 s plus 1587 s, the `cos verify` run at ccccccc); lead t212's pane: gone (no Rex pane); "
                "do: resume the lead (`cos revive`) or reassign t212, then have it merge main in and resolve the "
                "conflicts")
        for _ in range(2):
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stdout, got.stderr), (1, want + "\n", ""))
        [item] = self.inbox("cos-b")
        self.assertEqual((item["key"], item["status"]), (cli._stuck_key(PR212, "c" * 40), "open"))
        self.assertTrue(item["text"].endswith(": " + want.removeprefix("PROBLEM ")), item["text"])
        self.assertEqual((self.pops(), self.alerted()), ([], [cli._stuck_key(PR212, "c" * 40)]))
        self.assertIn(want, self.problems(self.doctor()))
        cos(["ledger", "set", "t212", "lead="], env=dict(self.env, LEDGER_DIR=str(self.state / "cos-b")))
        chiefs = want.split("; lead t212's pane")[0] + "; no lead, the chief owns it; do: merge main in and resolve " \
            "the conflicts, then push"
        self.assertIn(chiefs, self.problems(self.doctor()))

    def test_prs_whose_ci_github_never_started_are_one_pop_up_per_owner_until_it_clears(self):
        """Thumper's billing block: every open PR of the owner reads CI BLOCKED; the human gets one alarm."""
        self.cos_chief()
        urls = [f"https://github.com/0xjgv/thumper-v0/pull/{n}" for n in (128, 129)] + [PR212]
        blocked = {"rollup": "BLOCKED", "pass": 0, "failed": [], "pending": [],
                   "blocked": [{"name": "Thumper CLI scan", "url": "", "why": "billing"}]}
        for n, url in enumerate(urls + urls[:1]):  # two tasks on one PR count it once
            self.task("cos-b", f"t{n}", pr=url)
        self.prs({url: {"last": pr_read(url, 60, checks=blocked)} for url in urls[:2]}
                 | {PR212: {"last": pr_read(PR212, 60)}})
        for _ in range(2):
            got = self.doctor("--alert")
            [line] = got.stdout.splitlines()
            self.assertTrue(line.startswith("PROBLEM GitHub Actions starts no job on 0xjgv's PRs (CI blocked: billing"),
                            line)
            self.assertIn(f"2 open PRs read it, first {urls[0]};", line)
        self.assertEqual(len(self.pops()), 1, "one pop-up for the owner, not one per PR or per run")
        self.assertEqual((self.alerted(), self.inbox()), (["ci-blocked:0xjgv"], []), "the human's, no chief's item")
        self.assertIn(line, self.doctor().stdout)
        self.prs({url: {"last": pr_read(url, 60)} for url in urls})
        self.assertEqual((self.doctor("--alert").stdout, self.alerted()), ("", []), "billing fixed: the alarm clears")

    def test_a_stuck_pr_whose_lead_waits_on_a_teammate_under_an_hour_is_not_filed(self):
        """login's lead, ana, sits in a `cos teammate ask` of the reviewer; the task ana, the chief's own, does not."""
        self.real_ledger()
        login, ana = PR212, "https://github.com/0xjgv/cos/pull/213"
        self.task("cos-b", "login", lead="ana", pr=login, owner="claude-code:ana")
        self.task("cos-b", "ana", pr=ana)
        stub(self.bin, "rex-agents", """echo '{"workers": []}'""")
        self.prs({url: {"last": pr_read(url, 60, flags=["conflict"], flags_since=iso(40 * 60))} for url in (login, ana)})
        for started_s, filed in ((50 * 60, [ana]), (61 * 60, [ana, login])):
            with self.subTest(started_s=started_s), contextlib.ExitStack() as ask:
                with mock.patch("time.time", return_value=time.time() - started_s):
                    ask.enter_context(waiting.hold(self.state / "cos-b", "reviewer", "ana"))
                got = self.doctor("--alert")
                self.assertEqual(got.stderr, "")
                self.assertEqual([i["key"] for i in self.inbox("cos-b")], [cli._stuck_key(u, "c" * 40) for u in filed])

    def test_a_failed_admin_read_keeps_the_poller_and_stuck_keys_so_an_answered_item_is_not_filed_again(self):
        """The chief answered the lag's item; Restate's admin is down for one run, then the lag still stands."""
        self.cos_chief()
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}})
        self.doctor("--alert")
        [item] = self.inbox()
        got = cos(["ledger", "answer", str(item["n"]), "shed load"],
                  env=dict(self.env, LEDGER_DIR=str(self.state / "cos-cos")))
        self.assertEqual(got.returncode, 0, got.stderr)
        up, self.env["COS_RESTATE_ADMIN"] = self.env["COS_RESTATE_ADMIN"], closed_port()
        self.assertRegex(self.doctor("--alert").stdout, r"\APROBLEM restate admin: [^\n]+\n\Z")
        self.assertIn("poller-lag", self.alerted(), "an unread lag is no cleared lag")
        self.env["COS_RESTATE_ADMIN"] = up
        got = self.doctor("--alert")
        self.assertTrue(got.stdout.startswith("PROBLEM the Poller is behind: ") and not got.stderr, got)
        self.assertEqual(self.inbox(), [], "no item open again: the inbox lists open items only")

    def test_healthy(self):
        pkg = cli.PKG / "bin"
        self.ps.write_text(f"   11 ?? bash {pkg}/cos-start a\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertNotIn("com.0xjgv.cos-heartbeat", got.stdout)
        for want in (f"cos {__version__}", f"ledger: {self.bin}/ledger", "s1r 0.3.0", "gh accounts: alice, bob",
                     "launchd com.0xjgv.restate-server: loaded", "launchd com.0xjgv.cos: loaded",
                     f"restate-server: {self.bin}/restate-server", f"restate admin {self.env['COS_RESTATE_ADMIN']}: up",
                     "rex: ", "reason-network: ", f"cos: {self.bin}/cos", "lead: resolves on claude:opus:medium",
                     "lead on codex: cannot read installed Codex plugins; check `codex plugin list --marketplace "
                     "pstack-claude` (unavailable here)\n", "rex-agents launch: --settings, --append-system-prompt-file"):
            self.assertIn(want, got.stdout)
        self.assertNotIn("PROBLEM", got.stdout)
        self.assertNotIn("warning", got.stdout)

    def test_a_lead_that_does_not_resolve_on_its_default_harness_is_a_problem(self):
        config = self.dir / "lead-config"
        (config / "skills/how").mkdir(parents=True)
        (config / "skills/how/SKILL.md").touch()
        (self.dir / "why").mkdir()
        (self.dir / "why/SKILL.md").touch()
        (config / "skills/why").symlink_to(self.dir / "why")
        self.claim_hooks(config)
        (config / ".claude.json").write_text('{"oauthAccount": {"emailAddress": "l@example.com"}, "mcpServers": {"reason-network": {}}}')
        self.env["COS_LEAD_CONFIG"] = str(config)
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (1, [
            "PROBLEM lead on claude:opus:medium: the lead needs the Claude Code plugin pstack@cursor-plugins: claude "
            "plugin install pstack@cursor-plugins; every `cos start` without --harness runs it, so each refuses",
            f"PROBLEM account {config}: no pstack@cursor-plugins plugin, so `cos start` refuses a Claude lead there; "
            f"run `CLAUDE_CONFIG_DIR={shlex.quote(str(config))} claude plugin install pstack@cursor-plugins`"]), got.stdout)
        self.assertRegex(got.stdout, r"(?m)^lead on codex: cannot read installed Codex plugins.* \(unavailable here\)$")
        self.pstack(config)
        got = self.doctor()
        self.assertEqual(self.problems(got), [])
        for want in ("lead: resolves on claude:opus:medium",
                     f"lead: skills_on names no skill in {config}/skills: blast-radius, benchmark-checklist"):
            self.assertIn(want, got.stdout)

    def test_a_missing_or_old_rex_agents_is_a_problem(self):
        stub(self.bin, "rex-agents", 'echo "  --model <m>"')
        self.assertEqual(self.problems(self.doctor()), [
            "PROBLEM rex-agents launch lacks --settings: a Claude lead keeps its own skills and plugins, not the "
            "poteto lead's, and writes its own memory; update rex-agents",
            "PROBLEM rex-agents launch lacks --append-system-prompt-file: a lead's terms go at the end of its brief, "
            "and a Codex lead refuses to start; update rex-agents"])
        (self.bin / "rex-agents").unlink()
        self.assertEqual(self.problems(self.doctor()),
                         ["PROBLEM rex-agents: not on PATH, so `cos start` cannot launch a lead"])

    def claim_hooks(self, config, *events):
        events = events or ("PostToolUse", "SessionStart", "SessionEnd", "Stop")
        config.mkdir(parents=True, exist_ok=True)
        hook = [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}]
        (config / "settings.json").write_text(json.dumps({"hooks": {event: hook for event in events}}))

    def test_a_claude_config_without_the_claim_hooks_is_a_problem(self):
        mine, leads = self.dir / "claude", self.dir / "leads"
        self.claim_hooks(mine, "PostToolUse", "SessionStart")
        self.env.update(CLAUDE_CONFIG_DIR=str(mine), COS_LEAD_CONFIG=str(self.dir / "none"))
        got = self.doctor()
        self.assertEqual(self.problems(got), [
            "PROBLEM lead on claude:opus:medium: the lead needs the Claude Code plugin pstack@cursor-plugins: claude "
            "plugin install pstack@cursor-plugins; every `cos start` without --harness runs it, so each refuses",
            f"PROBLEM claim hooks {mine}/settings.json: no `cos claim-hook` on SessionEnd, Stop, so cos does not see "
            "them from sessions there; README's hooks block lists them"], got.stdout)
        self.assertNotIn(str(self.dir / "none"), got.stdout)
        self.claim_hooks(mine)
        self.account(leads)
        self.env["COS_LEAD_CONFIG"] = str(leads)
        got = self.doctor()
        self.assertIn(f"claim hooks {mine}/settings.json: PostToolUse, SessionStart, SessionEnd, Stop\n", got.stdout)
        self.assertEqual([p.split(":")[0] for p in self.problems(got)], [f"PROBLEM claim hooks {leads}/settings.json"])
        self.assertIn("no `cos claim-hook` on PostToolUse, SessionStart, SessionEnd, Stop, so a push from a session "
                      "there subscribes it to nothing", got.stdout)

    def test_a_missing_stop_hook_is_a_problem_only_under_a_block_stop_gate(self):
        mine = self.dir / "claude"
        self.claim_hooks(mine, "PostToolUse", "SessionStart", "SessionEnd")
        self.pstack(mine)
        self.env["CLAUDE_CONFIG_DIR"] = str(mine)
        got = self.doctor()
        self.assertEqual(self.problems(got), [], got.stdout)
        self.assertIn(f"claim hooks {mine}/settings.json: PostToolUse, SessionStart, SessionEnd; none on Stop, so the "
                      "stop gate misses sessions there\n", got.stdout)
        (self.state / "machine.json").write_text(MINI[:-1] + ', "stop_gate": "block"}')
        self.assertEqual(self.problems(self.doctor()), [
            f"PROBLEM claim hooks {mine}/settings.json: no `cos claim-hook` on Stop, so cos does not see them from "
            "sessions there; README's hooks block lists them"])

    def test_doctor_prints_whether_cos_serve_restarts_watches_and_fires_promises_and_why(self):
        for key in ("COS_AUTO_RESTART", "COS_AUTO_WATCHDOG", "COS_AUTO_PROMISES"):
            self.env.pop(key, None)
        # Never the real /Library/LaunchDaemons job.
        got = cos(["doctor"], argv0=self.bin / "cos", env=self.env, daemons=self.dir / "daemons")
        self.assertIn("cos serve runs cos restart-stale --auto: on (default)\n", got.stdout)
        self.assertIn("cos serve runs cos watchdog --auto: on (default)\n", got.stdout)
        self.assertIn("cos serve runs cos promises --auto: on (default)\n", got.stdout)
        (self.state / "machine.json").write_text(MINI[:-1] + ', "auto_watchdog": "off", "auto_promises": "off"}')
        # cos serve's job sets COS_AUTO_RESTART=0; this shell's COS_AUTO_WATCHDOG=1 is not cos serve's.
        agents = self.home / "Library/LaunchAgents"
        agents.mkdir(parents=True)
        (agents / "com.0xjgv.cos.plist").write_bytes(plistlib.dumps(
            {"Label": "com.0xjgv.cos", "ProgramArguments": ["cos", "serve"],
             "EnvironmentVariables": {"PATH": "/bin", "COS_AUTO_RESTART": "0"}}))
        self.env["COS_AUTO_WATCHDOG"] = "1"
        got = cos(["doctor"], argv0=self.bin / "cos", env=self.env, daemons=self.dir / "daemons")
        self.assertIn("cos serve runs cos restart-stale --auto: off (COS_AUTO_RESTART=0)\n", got.stdout)
        self.assertIn("cos serve runs cos watchdog --auto: off (machine.json auto_watchdog)\n", got.stdout)
        self.assertIn("cos serve runs cos promises --auto: off (machine.json auto_promises)\n", got.stdout)
        self.assertEqual(self.problems(got), [], "off is a choice, not a problem")

    def test_a_gh_account_whose_token_is_invalid_is_a_problem(self):
        hosts = {"hosts": {"github.com": [{"login": "alice", "state": "error"}, {"login": "bob", "state": "success"}],
                           "ghe.example": [{"login": "alice", "state": "success"}]}}
        stub(self.bin, "gh", f"case \"$*\" in *--json*) echo '{json.dumps(hosts)}' ;; *) exit 1 ;; esac")
        got = self.doctor()
        self.assertIn("gh accounts: alice, bob\n", got.stdout)
        self.assertEqual(self.problems(got), [
            "PROBLEM gh account alice on github.com: gh reports its login as error; `gh auth status` says why, and "
            "`gh auth login` renews a dead token"], got.stdout)

    def test_claude_code_off_reason_network_is_a_problem(self):
        # A session whose config has no reason-network MCP server has no Reason address, so no WAKE reaches it.
        config = self.dir / "claude-work"
        self.claim_hooks(config)
        self.pstack(config)
        (config / ".claude.json").write_text('{"mcpServers": {"other": {}}}')
        self.env["CLAUDE_CONFIG_DIR"] = str(config)
        got = self.doctor()
        self.assertEqual(got.returncode, 1, got.stdout)
        self.assertEqual([line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")], [
            f"PROBLEM claude code {config}/.claude.json: no reason-network MCP server, so cos cannot wake its "
            "sessions; run `reason-network setup` from this shell"], got.stdout)
        (config / ".claude.json").write_text('{"mcpServers": {"reason-network": {"command": "reason-network"}}}')
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertIn(f"claude code {config}/.claude.json: on Reason Network", got.stdout)

    def account(self, config):
        """config as an account a lead can run on: logged in, on Reason, with pstack."""
        self.pstack(config)
        (config / ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": "w@example.com"},
                                                         "mcpServers": {"reason-network": {}}}))

    def test_each_account_a_lead_can_run_on_is_checked(self):
        # An account is a ~/.claude-<name> holding .claude.json (~/.claude-spare holds none, and ~/.claude-work.bak is a
        # copy: cos start --account takes no such name), or COS_LEAD_CONFIG.
        work, spare, bak = self.home / ".claude-work", self.home / ".claude-spare", self.home / ".claude-work.bak"
        work.mkdir(parents=True)
        spare.mkdir()
        bak.mkdir()
        (bak / ".claude.json").write_text('{"mcpServers": {"other": {}}}')
        (work / ".claude.json").write_text('{"mcpServers": {"other": {}}}')
        got = self.doctor()
        q = shlex.quote(str(work))
        self.assertEqual(self.problems(got), [
            f"PROBLEM account {work}: not logged in, so a lead there stops at its first turn; run "
            f"`CLAUDE_CONFIG_DIR={q} claude` and /login",
            f"PROBLEM account {work}: no reason-network MCP server, so cos cannot wake a lead there; run "
            f"`CLAUDE_CONFIG_DIR={q} reason-network setup`",
            f"PROBLEM account {work}: no pstack@cursor-plugins plugin, so `cos start` refuses a Claude lead there; "
            f"run `CLAUDE_CONFIG_DIR={q} claude plugin install pstack@cursor-plugins`",
            f"PROBLEM claim hooks {work}/settings.json: no `cos claim-hook` on PostToolUse, SessionStart, SessionEnd, "
            "Stop, so a push from a session there subscribes it to nothing; README's hooks block lists them"],
            got.stdout)
        self.assertNotIn(str(spare), got.stdout)
        self.assertNotIn(str(bak), got.stdout)
        leads = self.dir / "leads"
        for config in (work, leads):
            self.claim_hooks(config)
            self.account(config)
        self.env["COS_LEAD_CONFIG"] = str(leads)
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (0, []), got.stdout)
        for config in (work, leads):
            for want in ("logged in", "on Reason Network", "pstack@cursor-plugins installed"):
                self.assertIn(f"account {config}: {want}\n", got.stdout)
        (leads / ".claude.json").unlink()
        self.assertEqual(self.problems(self.doctor())[:1], [
            f"PROBLEM account {leads}: not logged in, so a lead there stops at its first turn; run "
            f"`CLAUDE_CONFIG_DIR={shlex.quote(str(leads))} claude` and /login"])

    def test_jobs_loaded_as_launch_daemons_count_and_a_retired_one_names_its_removal(self):
        stub(self.bin, "launchctl", 'case $2 in system/com.0xjgv.cos|system/com.0xjgv.cos-doctor|system/com.0xjgv.restate-server|'
                                    'system/com.0xjgv.cos-durable) echo loaded;; *) exit 113;; esac')
        got = self.doctor()
        self.assertEqual(got.returncode, 1, got.stdout)
        for label in ("restate-server", "cos", "cos-doctor"):
            self.assertIn(f"launchd com.0xjgv.{label}: loaded (system)", got.stdout)
        problems = [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]
        self.assertEqual(problems, ["PROBLEM launchd com.0xjgv.cos-durable: loaded as a LaunchDaemon, but cos no "
                                    "longer ships it; as an admin, run `sudo launchctl bootout "
                                    "system/com.0xjgv.cos-durable` and remove "
                                    "/Library/LaunchDaemons/com.0xjgv.cos-durable.plist"], got.stdout)

    def test_a_launch_daemon_that_differs_from_the_staged_one_is_a_problem(self):
        stub(self.bin, "launchctl", 'case $2 in system/com.0xjgv.cos|system/com.0xjgv.cos-doctor|system/com.0xjgv.restate-server) echo loaded;; '
                                    '*) exit 113;; esac')
        daemons, boot = self.dir / "daemons", self.state / "boot"
        daemons.mkdir()
        boot.mkdir()
        job = {"Label": "com.0xjgv.cos", "ProgramArguments": ["cos", "serve"], "EnvironmentVariables": {"PATH": "/bin"}}
        (daemons / "com.0xjgv.cos.plist").write_bytes(plistlib.dumps(job))
        # launchd treats an empty value as unset, so a staged job that only adds one is the installed one.
        (boot / "com.0xjgv.cos.plist").write_bytes(plistlib.dumps(dict(job, EnvironmentVariables={"PATH": "/bin",
                                                                                                "REX_SERVER": ""})))
        got = cos(["doctor"], argv0=self.bin / "cos", env=self.env, daemons=daemons)
        self.assertEqual(got.returncode, 0, got.stdout)
        (boot / "com.0xjgv.cos.plist").write_bytes(plistlib.dumps(dict(job, ProgramArguments=["cos", "serve", "-x"])))
        got = cos(["doctor"], argv0=self.bin / "cos", env=self.env, daemons=daemons)
        self.assertEqual(got.returncode, 1, got.stdout)
        self.assertEqual([line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")], [
            f"PROBLEM launchd com.0xjgv.cos: {daemons}/com.0xjgv.cos.plist differs from the job `cos install-launchd` "
            f"staged in {boot}; as an admin, run the commands `cos install-launchd` prints"], got.stdout)

    def test_a_machine_that_is_not_the_orchestrator_checks_no_restate(self):
        (self.state / "machine.json").write_text(LAPTOP)
        self.env["COS_RESTATE_ADMIN"] = closed_port()
        (self.bin / "restate-server").unlink()
        stub(self.bin, "launchctl", 'case $2 in */com.0xjgv.cos|*/com.0xjgv.cos-doctor) echo loaded;; *) exit 113;; esac')
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertIn("launchd com.0xjgv.cos: loaded\n", got.stdout)
        # The checkout and temp dir paths doctor prints may contain the word; no check line may.
        self.assertNotIn("restate", got.stdout.replace(str(ROOT), "").replace(str(self.dir), "").lower())
        got = self.doctor("--alert")
        self.assertEqual((got.returncode, got.stdout, self.pops()), (0, "", []))
        (self.dir / "com.0xjgv.cos-teammates-loaded").touch()
        stub(self.bin, "launchctl", f'case $2 in */com.0xjgv.cos|*/com.0xjgv.cos-doctor) echo loaded;; *) [ -e "{self.dir}/${{2##*/}}-loaded" ] '
                                    '|| exit 113; echo loaded;; esac')
        got = self.doctor()
        self.assertEqual([line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")],
                         ["PROBLEM launchd com.0xjgv.cos-teammates: loaded, but cos no longer ships it; "
                          "run `cos install-launchd --refresh`"])

    def test_another_machine_whose_orchestrator_ingress_does_not_answer_is_a_problem_popped_up_once(self):
        (self.state / "machine.json").write_text(LAPTOP)
        stub(self.bin, "launchctl", 'case $2 in */com.0xjgv.cos|*/com.0xjgv.cos-doctor) echo loaded;; *) exit 113;; esac')
        self.env["COS_RESTATE_INGRESS"] = url = closed_port()
        want = f"PROBLEM the orchestrator's Restate ingress does not answer (GET {url}/restate/health: "
        got = self.doctor()
        self.assertEqual(got.returncode, 1)
        [line] = [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]
        self.assertTrue(line.startswith(want), line)
        self.assertTrue(line.endswith("set COS_RESTATE_INGRESS to the orchestrator's ingress in the shell profile, "
                                      "then run `cos install-launchd`"), line)
        self.assertEqual((self.doctor("--alert").stdout, self.pops()), (line + "\n", ["cos doctor: " + line[8:]]))
        self.doctor("--alert")
        self.assertEqual((len(self.pops()), self.alerted()), (1, ["ingress"]))
        (self.state / "machine.json").write_text(MINI)
        self.assertNotIn("ingress does not answer", self.doctor().stdout)

    def problems(self, got):
        return [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]

    def test_a_machine_on_another_commit_than_the_orchestrator_is_a_problem_popped_up(self):
        (self.state / "machine.json").write_text(LAPTOP)
        stub(self.bin, "launchctl", 'case $2 in */com.0xjgv.cos|*/com.0xjgv.cos-doctor) echo loaded;; *) exit 113;; esac')
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (0, []), got.stdout)
        self.replies["/restate/call/Cos/version"] = {"version": __version__, "commit": "f0f0f0f"}
        here = cos(["version"]).stdout.strip()
        want = (f"PROBLEM this machine runs cos {here} and the orchestrator cos {__version__} (f0f0f0f): a deliver "
                "request or reply that changed between two builds can fail with no error, so wakes stop; install one "
                "build on both, the orchestrator first")
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (1, [want]), got.stdout)
        self.assertEqual((self.doctor("--alert").stdout, self.pops()), (want + "\n", ["cos doctor: " + want[8:]]))

    def test_an_orchestrator_whose_endpoint_runs_another_commit_than_the_installed_cos_is_a_problem(self):
        here = cos(["version"]).stdout.strip()
        tail = (f", but cos {here} is installed: cos serve kept the code it started with; run "
                "`cos install-launchd --refresh` and any admin commands it prints")
        self.replies["/restate/call/Cos/version"] = {"version": __version__, "commit": "f0f0f0f"}
        got = self.doctor()
        want = f"PROBLEM the Restate endpoint runs cos {__version__} (f0f0f0f)" + tail
        self.assertEqual((got.returncode, self.problems(got)), (1, [want]), got.stdout)
        self.assertEqual((self.doctor("--alert").stdout, self.pops()), (want + "\n", ["cos doctor: " + want[8:]]))
        del self.replies["/restate/call/Cos/version"]
        self.assertEqual(self.problems(self.doctor()),
                         ["PROBLEM the Restate endpoint runs a cos older than the version probe" + tail])

    def test_one_commit_abbreviated_to_two_lengths_is_no_skew(self):
        same = [("f8069d9", "f8069d9"), ("f8069d9", "f8069d9a1"), ("f8069d9a1-dirty", "f8069d9-dirty"), ("", "")]
        other = [("f8069d9", "f8069da"), ("f8069d9", "f8069d9-dirty"), ("f8069d9", ""), ("", "f8069d9")]
        self.assertEqual(([cli._same_commit(a, b) for a, b in same], [cli._same_commit(a, b) for a, b in other]),
                         ([True] * 4, [False] * 4))

    def test_a_probe_that_gets_no_build_back_is_no_skew(self):
        self.replies["/restate/call/Cos/version"] = "not a build"
        for machine in (MINI, LAPTOP):
            (self.state / "machine.json").write_text(machine)
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stdout), (0, ""), machine)
        self.env["COS_RESTATE_INGRESS"] = closed_port()
        (self.state / "machine.json").write_text(MINI)
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (0, []), got.stdout)

    def test_old_names_warn_without_failing(self):
        self.ps.write_text("   24 ?? bash /u/.local/bin/cos-start a\n"
                           "   25 ttys001 vim cos-start\n")
        stub(self.bin, "cos-close", "exit 0")  # left by an old install
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertIn(f"warning: {self.bin}/cos-close is an old cos command; use `cos close`", got.stdout)
        self.assertIn("warning: pid 24 runs", got.stdout)
        self.assertNotIn("warning: pid 25", got.stdout)  # an editor

    def test_problems_fail(self):
        (self.dir / "com.0xjgv.cos-heartbeat-loaded").touch()
        other = self.dir / "other"
        other.mkdir()
        stub(other, "cos", "exit 0")  # first on PATH, not the installed one
        self.env["PATH"] = f"{other}:{self.env['PATH']}"
        (self.bin / "rex").unlink()
        (self.bin / "restate-server").unlink()
        self.env["COS_RESTATE_ADMIN"] = closed_port()
        (self.bin / "ledger").unlink()
        (self.home / ".reason/bin/reason-network").unlink()
        stub(self.bin, "gh", "exit 1")
        (self.dir / "unloaded").touch()
        got = self.doctor()
        self.assertEqual(got.returncode, 1)
        problems = [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]
        self.assertEqual(len(problems), 11, got.stdout)
        for want in (f"ledger: not on PATH, not this install's {os.path.realpath(self.tool / 'ledger')}",
                     "gh accounts: none",
                     "launchd com.0xjgv.cos-heartbeat: loaded, but cos no longer ships it; "
                     "run `cos install-launchd --refresh`",
                     "launchd com.0xjgv.restate-server: not loaded", "launchd com.0xjgv.cos: not loaded",
                     "launchd com.0xjgv.cos-doctor: not loaded",
                     "restate-server: not on PATH; brew install restatedev/tap/restate-server",
                     f"restate admin: GET {self.env['COS_RESTATE_ADMIN']}/health: ",
                     "rex: not on PATH", "reason-network: missing",
                     f"cos: {other}/cos, not the installed cos {os.path.realpath(self.tool / 'cos')}"):
            self.assertTrue(any(want in p for p in problems), want)

    def test_stuck_invocations_are_a_problem_each(self):
        self.replies["sys_invocation"] = {"rows": [
            {"id": "inv_1a", "target": "PR/https://github.com/o/r/pull/1/observe", "status": "paused",
             "retry_count": 70, "last_failure": "[500] boom"},
            {"id": "inv_2b", "target": "Poller/o/tick", "status": "backing-off", "retry_count": 3, "last_failure": None}]}
        got = self.doctor()
        self.assertEqual(got.returncode, 1, got.stdout)
        inv = f"RESTATE_ADMIN_URL={self.env['COS_RESTATE_ADMIN']} restate inv"
        self.assertEqual([line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")], [
            "PROBLEM restate invocation inv_1a PR/https://github.com/o/r/pull/1/observe paused after 70 attempts "
            "([500] boom): later calls to its object wait behind it; fix the cause, then "
            f"`{inv} resume inv_1a`, or drop it with `{inv} kill inv_1a`",
            "PROBLEM restate invocation inv_2b Poller/o/tick backing-off after 3 attempts "
            "(no failure recorded): later calls to its object wait behind it; fix the cause, then "
            f"`{inv} resume inv_2b`, or drop it with `{inv} kill inv_2b`"])

    def test_reads_only(self):
        before = sorted(str(p) for p in self.dir.rglob("*"))
        self.doctor()
        self.assertEqual(sorted(str(p) for p in self.dir.rglob("*")), before)

    def test_alert_pops_up_a_down_endpoint_or_none_registered(self):
        down = closed_port()
        self.replies["/deployments"] = {"deployments": [{"uri": down + "/", "id": "dp_1", "services": [{"name": "PR"}]}]}
        kick = (f"`launchctl kickstart -k gui/{os.getuid()}/com.0xjgv.cos` "
                "(a LaunchDaemon: `sudo launchctl kickstart -k system/com.0xjgv.cos`)")
        for args in ((), ("--alert",)):
            got = self.doctor(*args)
            self.assertEqual(got.returncode, 1, got.stdout)
            self.assertIn(f"PROBLEM the Restate endpoint does not answer (GET {down}/health: ", got.stdout)
            self.assertIn(f"): no Restate handler runs: {kick}", got.stdout)
        self.assertEqual(len(self.pops()), 1)
        self.assertEqual(self.alerted(), ["endpoint"])
        self.replies["/deployments"] = {"deployments": [{"uri": "http://127.0.0.1:1/", "services": [{"name": "Other"}]}]}
        got = self.doctor("--alert")
        self.assertEqual(got.stdout, f"PROBLEM no deployment serves PR: run `cos durable register`, or {kick}\n")
        self.assertEqual(len(self.pops()), 1, "the same problem key pops up once")

    def test_alert_pops_up_a_down_admin_api_once_and_again_after_it_clears(self):
        down = closed_port()
        self.env["COS_RESTATE_ADMIN"] = down
        first = self.doctor("--alert")
        self.assertEqual(first.returncode, 1)
        self.assertRegex(first.stdout, rf"\APROBLEM restate admin: GET {re.escape(down)}/health: [^\n]+\n\Z")
        self.assertEqual(self.pops(), ["cos doctor: " + first.stdout.removeprefix("PROBLEM ").rstrip("\n")])
        self.assertEqual(self.alerted(), ["admin"])
        again = self.doctor("--alert")
        self.assertEqual((again.returncode, again.stdout, again.stderr), (1, first.stdout, ""))
        self.assertEqual(len(self.pops()), 1, "a problem that persists pops up once")
        self.env["COS_RESTATE_ADMIN"] = self.up
        cleared = self.doctor("--alert")
        self.assertEqual((cleared.returncode, cleared.stdout, cleared.stderr), (0, "", ""))
        self.assertEqual(self.alerted(), [])
        self.env["COS_RESTATE_ADMIN"] = down
        self.assertEqual(self.doctor("--alert").returncode, 1)
        self.assertEqual(len(self.pops()), 2, "a problem that cleared and came back pops up again")

    def test_alert_pops_up_each_paused_invocation_and_no_backing_off_one(self):
        backing_off = {"id": "inv_9", "target": "PR/k/observe", "status": "backing-off", "retry_count": 3,
                       "last_failure": None}
        self.replies["sys_invocation"] = {"rows": [backing_off]}
        got = self.doctor("--alert")
        self.assertEqual((got.returncode, got.stdout, self.pops()), (0, "", []))
        services = ("Poller", "PR", "Branch", "Ledger", "Owner")
        self.replies["sys_invocation"]["rows"] = [
            {"id": f"inv_{n}", "target": f"{name}/k/tick", "status": "paused", "retry_count": 70, "last_failure": "boom"}
            for n, name in enumerate(services)] + [backing_off]
        got = self.doctor("--alert")
        self.assertEqual(got.returncode, 1)
        lines = got.stdout.splitlines()
        self.assertEqual([line.split()[3:5] for line in lines], [[f"inv_{n}", f"{name}/k/tick"]
                                                                 for n, name in enumerate(services)])
        self.assertEqual(self.pops(), [f"cos doctor: {line.removeprefix('PROBLEM ')}" for line in lines])
        self.assertEqual(self.alerted(), [f"invocation:inv_{n}" for n in range(5)])

    def test_alert_sends_a_failed_pop_up_again_next_run(self):
        self.env["COS_RESTATE_ADMIN"] = closed_port()
        (self.logs / "send-fails").touch()
        got = self.doctor("--alert")
        self.assertEqual(got.returncode, 1)
        self.assertEqual(got.stderr, "cos doctor --alert: no pop-up for admin; the next run tries again\n")
        self.assertIsNone(self.alerted())
        (self.logs / "send-fails").unlink()
        who = (self.logs / "who.json").read_text()
        (self.logs / "who.json").unlink()  # who fails, so there is nobody to send to
        self.assertIn("no pop-up for admin", self.doctor("--alert").stderr)
        self.assertIsNone(self.alerted())
        (self.logs / "who.json").write_text(who)
        self.assertEqual(self.doctor("--alert").stderr, "")
        self.assertEqual(self.alerted(), ["admin"])
        calls = (self.logs / "reason.log").read_text().splitlines()
        self.assertEqual([call.split()[0] for call in calls], ["who", "send", "who", "who", "send"])

    def test_alert_pops_up_to_the_person_machine_json_names_as_notify(self):
        (self.state / "machine.json").write_text('{"reason": "mini", "person": "mini-person", '
                                                 '"orchestrator": "mini-person", "notify": "the-phone"}')
        self.env["COS_RESTATE_ADMIN"] = closed_port()
        self.assertEqual(self.doctor("--alert").returncode, 1)
        calls = (self.logs / "reason.log").read_text().splitlines()
        self.assertEqual([call.split()[:3] for call in calls], [["send", "--notify", "the-phone/cos-actions"]])

    def test_alert_writes_only_its_record_and_calls_no_gh_or_launchctl(self):
        stub(self.bin, "gh", f'echo "$*" >>"{self.logs}/gh.log"')
        stub(self.bin, "launchctl", f'echo "$*" >>"{self.logs}/launchctl.log"')
        self.replies["sys_invocation"] = {"rows": [{"id": "inv_1a", "target": "PR/https://github.com/o/r/pull/1/observe",
                                                    "status": "paused", "retry_count": 70, "last_failure": "boom"}]}

        def files():
            return {p: p.read_bytes() if p.is_file() else None for p in self.dir.rglob("*")}

        before = files()
        self.assertEqual(self.doctor("--alert").returncode, 1)
        after, record, lock = files(), self.state / ".doctor-alerted.json", self.state / ".doctor-alerted.lock"
        self.assertEqual(set(after) - set(before), {record, lock})
        self.assertEqual({p: body for p, body in after.items() if p not in (record, lock)}, before)
        self.assertEqual(sorted(p.name for p in self.logs.iterdir()), ["reason.log", "who.json"])

    def test_two_alert_runs_at_once_pop_a_problem_up_once(self):
        self.env["COS_RESTATE_ADMIN"] = closed_port()
        (self.logs / "slow-send").touch()  # without the lock, both read the record before either writes it
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            got = list(pool.map(lambda _: self.doctor("--alert"), range(2)))
        self.assertEqual([g.returncode for g in got], [1, 1])
        self.assertEqual((len(self.pops()), self.alerted()), (1, ["admin"]))

    def sweep(self, name, age, deadline="900", asleep=0):
        """A cos serve loop's stamp, .sweeps/<name>, holding deadline and the uptime age seconds ago, its mtime
        age + asleep seconds ago: the uptime clock stops in sleep."""
        stamp = self.state / ".sweeps" / name
        stamp.parent.mkdir(exist_ok=True)
        stamp.write_text(f"{deadline} {cli.serve_loop.uptime() - age}\n")
        then = time.time() - age - asleep
        os.utime(stamp, (then, then))

    def test_late_sweeps_are_one_problem_popped_up_once(self):
        self.sweep("restart-stale", 1000)
        self.sweep("watchdog", 10)
        self.sweep("doctor", 3000, "2700")
        got = self.doctor("--alert")
        self.assertEqual(got.returncode, 1, got.stdout)
        [line] = got.stdout.splitlines()
        kick = (f"`launchctl kickstart -k gui/{os.getuid()}/com.0xjgv.cos` "
                "(a LaunchDaemon: `sudo launchctl kickstart -k system/com.0xjgv.cos`)")
        when = {n: time.strftime("%Y-%m-%d %H:%M", time.localtime((self.state / ".sweeps" / n).stat().st_mtime))
                for n in ("doctor", "restart-stale")}
        self.assertTrue(line.startswith("PROBLEM cos serve is hung or down here: its loops doctor (last pass "
                                        f"{when['doctor']}, deadline 2700 s) and restart-stale (last pass "
                                        f"{when['restart-stale']}, deadline 900 s) are late; "), line)
        for want in ("~/.local/state/cos/cos-launchd.log", kick):
            self.assertIn(want, line)
        self.assertNotIn("watchdog", line)
        self.assertEqual((self.pops(), self.alerted()), (["cos doctor: " + line[8:]], ["sweep"]))
        self.sweep("watchdog", 1000)  # a third loop late too: the same hung serve, no second pop-up
        self.assertEqual(len(self.doctor("--alert").stdout.splitlines()), 1)
        self.assertEqual(len(self.pops()), 1, "one hung cos serve pops up once")
        line = self.doctor("--alert").stdout.splitlines()[0]
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (1, [line]), got.stdout)

    def test_a_fresh_sweep_one_late_only_in_sleep_a_malformed_one_or_none_is_no_problem(self):
        def old(name, text):
            """A stamp written long ago, holding text."""
            stamp = self.state / ".sweeps" / name
            stamp.write_text(text)
            os.utime(stamp, (0, 0))

        for setup in (lambda: None,
                      lambda: self.sweep("watchdog", 10),
                      lambda: self.sweep("restart-stale", 100, asleep=5000),
                      lambda: self.sweep("doctor", 1000, "soon"),
                      lambda: old("doctor", "2700\n"),  # a stamp from before the uptime
                      lambda: old("doctor", "2700 1 2\n")):
            setup()
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stdout), (0, ""))
        self.assertEqual(self.pops(), [])

    def test_a_stamp_from_before_the_boot_counts_from_the_boot(self):
        """An uptime past the clock's means a boot since the stamp: the loop is late once the boot is past its
        deadline."""
        (self.state / ".sweeps").mkdir()
        (self.state / ".sweeps/watchdog").write_text("900 5000\n")
        for up, want in ((100, []), (1000, ["sweep"])):
            with mock.patch.dict(os.environ, COS_STATE=str(self.state)), \
                    mock.patch.object(cli.serve_loop, "uptime", return_value=up):
                self.assertEqual(list(cli._sweep_problems()), want, up)

    def test_alert_with_an_unwritable_state_root_prints_and_pops_up_unlocked(self):
        self.env["COS_RESTATE_ADMIN"] = closed_port()
        self.state.chmod(0o555)
        self.addCleanup(self.state.chmod, 0o755)
        got = self.doctor("--alert")
        self.assertEqual(got.returncode, 1, got.stderr)
        self.assertRegex(got.stdout, r"\APROBLEM restate admin: [^\n]+\n\Z")
        self.assertNotIn("Traceback", got.stderr)
        self.assertTrue(got.stderr.startswith("cos doctor --alert: no lock ("), got.stderr)
        self.assertEqual(len(self.pops()), 1)

    def sessions(self, *agents, machine="mini", me=True):
        """who.json listing one session per agent kind on this machine, the first as is_me, and one elsewhere."""
        rows = [{"agent": kind, "machine": machine, "is_me": me and n == 0} for n, kind in enumerate(agents)]
        (self.logs / "who.json").write_text(json.dumps({"person": "the-human", "machine": machine, "sessions": [
            *rows, {"agent": "claude-code", "machine": "air", "is_me": False}]}))

    MISSING = ("agent sessions here missing from Reason Network ({}): cos sends every WAKE over Reason, so they cannot "
               "be woken; in each session run `/mcp` and reconnect reason-network, or restart the session; "
               "`reason-network doctor` checks the daemon")

    def test_as_many_sessions_on_reason_as_run_is_healthy_and_one_more_is_a_problem(self):
        self.ps.write_text("  31 ttys001 /u/.local/bin/claude --resume a\n  32 ttys002 codex\n")
        self.sessions("claude-code", "codex", me=False)  # outside a session: the top-level machine
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertNotIn("PROBLEM", got.stdout)
        with self.ps.open("a") as ps:
            ps.write("  33 ttys003 claude\n  34 ttys004 codex resume\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 1, got.stdout)
        self.assertIn("PROBLEM " + self.MISSING.format("2 claude-code running, 1 on Reason; 2 codex running, 1 on Reason"),
                      got.stdout.splitlines())

    def test_non_interactive_agent_runs_are_not_sessions(self):
        self.ps.write_text("  41 ttys001 claude -p hi --output-format json\n  42 ttys001 claude --print hi\n"
                           "  43 ttys001 claude mcp serve\n  44 ttys001 codex exec hi\n"
                           "  45 ?? /u/.codex/bin/codex app-server --listen unix://\n  46 ?? claude --resume a\n"
                           "  47 ttys001 vim claude\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertFalse((self.logs / "reason.log").exists(), "no session runs, so who is not read")
        with self.ps.open("a") as ps:
            ps.write("  48 ttys002 claude --resume b\n  49 ttys003 codex -p work\n")
        got = self.doctor()
        self.assertIn("PROBLEM " + self.MISSING.format("1 claude-code running, 0 on Reason; 1 codex running, 0 on Reason"),
                      got.stdout.splitlines())

    def test_a_failed_who_read_is_a_problem(self):
        self.ps.write_text("  31 ttys001 claude\n")
        (self.logs / "who.json").unlink()
        got = self.doctor()
        self.assertEqual(got.returncode, 1, got.stdout)
        self.assertIn("PROBLEM reason-network who --json failed, so no agent session here is known to be on Reason "
                      "Network; `reason-network doctor` checks the daemon", got.stdout.splitlines())

    def test_alert_pops_up_missing_sessions_once_and_again_after_they_clear(self):
        self.ps.write_text("  31 ttys001 claude\n")
        self.sessions()
        want = "PROBLEM " + self.MISSING.format("1 claude-code running, 0 on Reason") + "\n"
        for _ in range(2):
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stdout, got.stderr), (1, want, ""))
        self.assertEqual(self.pops(), ["cos doctor: " + want.removeprefix("PROBLEM ").rstrip("\n")])
        self.assertEqual(self.alerted(), ["reason-sessions"])
        self.sessions("claude-code")
        self.assertEqual(self.doctor("--alert").stdout, "")
        self.assertEqual(self.alerted(), [])
        self.sessions()
        self.doctor("--alert")
        self.assertEqual(len(self.pops()), 2)

    def test_no_orchestrator_or_no_cos_actions_listener_is_a_problem_and_pops_up(self):
        no_boss = ("PROBLEM machine.json names no orchestrator, so this machine's sessions get no WAKE: run `cos machine "
                   "--write --orchestrator <the orchestrator machine's Reason person>`")
        no_listener = ("PROBLEM no `reason-network listen --as cos-actions` runs here, so this machine's sessions get "
                       "no WAKE: `cos serve` runs it; `cos install-launchd` loads its job, and `launchctl "
                       f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos` restarts it")
        for setup in (lambda: (self.state / "machine.json").unlink(),
                      lambda: (self.state / "machine.json").write_text('{"reason": "mini", "orchestrator": null}')):
            setup()
            (self.dir / "no-listener").touch()
            got = self.doctor()
            self.assertEqual(got.returncode, 1, got.stdout)
            self.assertEqual([line for line in got.stdout.splitlines() if line.startswith("PROBLEM")],
                             [no_boss, no_listener])
        got = self.doctor("--alert")
        self.assertEqual((got.returncode, got.stdout), (1, f"{no_boss}\n{no_listener}\n"))
        self.assertEqual(self.pops(), ["cos doctor: " + p.removeprefix("PROBLEM ") for p in (no_boss, no_listener)])
        (self.state / "machine.json").write_text(MINI)
        (self.dir / "no-listener").unlink()
        self.assertEqual(self.doctor("--alert").stdout, "")

    def test_bad_options_print_the_usage(self):
        for args in (["--bogus"], ["--alert", "x"]):
            got = self.doctor(*args)
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)
            self.assertIn("usage: cos doctor [--alert]", got.stderr)


class DurableCommandTests(unittest.TestCase):
    DEPLOYED = {"deployments": [{"uri": "http://127.0.0.1:19080/", "id": "dp_1", "services": [{"name": "PR"}]}]}

    def durable(self, args, url):
        return cos(["durable", *args], env=dict(os.environ, COS_RESTATE_ADMIN=url))

    def test_bad_args_print_the_usage(self):
        for args in ([], ["bogus"], ["serve", "--port"], ["serve", "--port", "x"], ["serve", "--port", "0"],
                     ["register", "--port", "65536"], ["register", "5"], ["status", "x"], ["ui", "x"],
                     ["migrate"]):
            got = cos(["durable", *args])
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)
            self.assertIn("usage: cos durable serve [--port N]", got.stderr)

    def test_status_reports_the_server_deployment_and_object_counts(self):
        url = admin(self, {"/deployments": self.DEPLOYED,
                           "/query": {"rows": [{"service_name": "PR", "n": 2}, {"service_name": "Branch", "n": 1}]}})
        got = self.durable(["status"], url)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        head = (f"restate admin {url}: up\ndeployment http://127.0.0.1:19080/: dp_1\n"
                "PR objects: 2\nBranch objects: 1\nPoller objects: 0\n")
        self.assertEqual(got.stdout[:len(head)], head)
        self.assertEqual([re.fullmatch(r"stale (.+): (\d+) \(.+\)", line).groups()
                          for line in got.stdout[len(head):].splitlines()],
                         [(rule, "0") for rule in ("subscriber owner", "subscriber person", "subscriber cwd",
                                                   "subscriber dropped", "PR popped", "PR rerequested", "pending phase",
                                                   "pending tried", "pending to")])

    def test_status_problems_exit_1(self):
        got = self.durable(["status"], admin(self, {"/deployments": {"deployments": []}, "/query": {"rows": []}}))
        self.assertEqual(got.returncode, 1)
        self.assertIn("PROBLEM no deployment serves PR: run `cos durable register`", got.stdout)
        down = closed_port()
        got = self.durable(["status"], down)
        self.assertEqual(got.returncode, 1)
        self.assertTrue(got.stdout.startswith(f"PROBLEM GET {down}/health: "), got.stdout)

    def ui(self, url, opened=True):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, COS_RESTATE_ADMIN=url), mock.patch("webbrowser.open", return_value=opened) as browser, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.durable(["ui"])
        return code, out.getvalue(), err.getvalue(), browser

    def test_ui_opens_the_admin_url_and_prints_it(self):
        url = admin(self)
        code, out, err, browser = self.ui(url)
        self.assertEqual((code, out, err), (0, url + "\n", ""))
        browser.assert_called_once_with(url)

    def test_ui_opens_nothing_when_the_admin_api_is_down_or_no_browser_opens(self):
        down = closed_port()
        code, out, err, browser = self.ui(down)
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith(f"cos durable ui: GET {down}/health: "), err)
        browser.assert_not_called()
        code, out, err, browser = self.ui(admin(self), opened=False)
        self.assertEqual((code, err), (1, "cos durable ui: no browser opened\n"))

    def test_register(self):
        got = self.durable(["register", "--port", "5"], admin(self, {"/deployments": {"id": "dp_1"}}))
        self.assertEqual((got.returncode, got.stdout), (0, "registered http://127.0.0.1:5\n"), got.stderr)
        got = self.durable(["register"], closed_port())
        self.assertEqual(got.returncode, 1)
        self.assertIn("cos durable register: POST ", got.stderr)


@unittest.skipUnless(platform.system() == "Darwin", "launchd is macOS only")
class LaunchdTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="cos launchd "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.root)])
        root = self.root
        (root / "bin").mkdir()
        (root / "daemons").mkdir()
        (root / "state").mkdir()
        (root / "gui").touch()
        stub(root / "bin", "launchctl",
             f'echo "$*" >>"{root}/launchctl.log"\n'
             f'[ "$1" = print-disabled ] && {{ cat "{root}/disabled.txt" 2>/dev/null; exit 0; }}\n'
             f'[ "$1" = bootstrap ] && [ -e "{root}/bootstrap-fails" ] && case $3 in *restate*) exit 5;; esac\n'
             f'[ "$1" = print ] || exit 0\n'
             f'case $2 in gui/*/*|system/*) ;; *) [ -e "{root}/gui" ]; exit;; esac\n'
             f'grep -qx "${{2##*/}}" "{root}/loaded.txt" 2>/dev/null || exit 113\n'
             f'cat "{root}/pid-${{2##*/}}" 2>/dev/null; exit 0')
        stub(root / "bin", "restate-server", "exit 0")
        self.invocations, self.kicked = [[]], []
        self.env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin",
                        REX_SERVER="unix:///rex/server.sock", COS_RESTATE_INGRESS="http://mini.ts.net:18080",
                        COS_STATE=str(root / "state"), COS_RESTATE_ADMIN=admin(self, {"/query": self.answer}))
        self.agents, self.daemons, self.boot = root / "home/Library/LaunchAgents", root / "daemons", root / "state/boot"
        self.role(MINI)

    def role(self, machine):
        (self.root / "state/machine.json").write_text(machine)

    def answer(self):
        self.kicked.append(any(c.startswith("kickstart") for c in self.calls()))
        return {"rows": self.invocations.pop(0) if len(self.invocations) > 1 else self.invocations[0]}

    def install(self, *args, argv0=None, env=None):
        (self.root / "launchctl.log").unlink(missing_ok=True)
        return cos(["install-launchd", *args], argv0=argv0 or self.root / "tools/cos", env=env or self.env,
                   daemons=self.daemons)

    def calls(self):
        log = self.root / "launchctl.log"
        return log.read_text().splitlines() if log.exists() else []

    def loaded(self, *labels):
        (self.root / "loaded.txt").write_text("".join(f"com.0xjgv.{label}\n" for label in labels))

    def old_job(self, folder, label, argv, env=None):
        job = folder / f"com.0xjgv.{label}.plist"
        job.parent.mkdir(parents=True, exist_ok=True)
        job.write_bytes(plistlib.dumps({"Label": f"com.0xjgv.{label}", "ProgramArguments": argv,
                                        **({"EnvironmentVariables": env} if env else {})}))
        return job

    def assert_job(self, body, path):
        self.assertNotRegex(body, r"__[A-Z]+(_[A-Z]+)*__")
        self.assertNotIn("/Users/juan", body)
        self.assertEqual(subprocess.run(["plutil", "-lint", str(path)], capture_output=True).returncode, 0)

    def test_the_orchestrator_gets_restate_server_and_cos_serve(self):
        root, uid = self.root, os.getuid()
        got = self.install()
        self.assertEqual(got.returncode, 0, got.stderr)
        server, serve = self.agents / "com.0xjgv.restate-server.plist", self.agents / "com.0xjgv.cos.plist"
        doctor = self.agents / "com.0xjgv.cos-doctor.plist"
        self.assertEqual(sorted(p.name for p in self.agents.iterdir()), [doctor.name, serve.name, server.name])
        server_text, serve_text, doctor_text = server.read_text(), serve.read_text(), doctor.read_text()
        self.assertIn(f"<string>{root}/bin/restate-server</string>\n    <string>--no-logo</string>", server_text)
        for key, value in (("RESTATE_NODE_NAME", "cos"), ("RESTATE_BASE_DIR", f"{root}/state/.restate"), ("RESTATE_BIND_IP", "127.0.0.1"),
                           ("RESTATE_INGRESS__BIND_PORT", "18080"), ("RESTATE_ADMIN__BIND_PORT", "19070"),
                           ("RESTATE_BIND_PORT", "15122"), ("RESTATE_ROCKSDB_TOTAL_MEMORY_SIZE", "256 MiB")):
            self.assertIn(f"<key>{key}</key>\n    <string>{value}</string>", server_text)
        self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>serve</string>\n  </array>", serve_text)
        self.assertIn(f"<key>PATH</key>\n    <string>{root / 'bin'}:/usr/bin:/bin</string>", serve_text)
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex/server.sock</string>", serve_text)
        self.assertIn("<key>COS_RESTATE_INGRESS</key>\n    <string>http://mini.ts.net:18080</string>", serve_text)
        self.assertEqual(serve_text.count(f"<string>{root}/home/.local/state/cos/cos-launchd.log</string>"), 2)
        for path, body in ((server, server_text), (serve, serve_text)):
            self.assertIn("<key>KeepAlive</key>\n  <true/>", body)
            self.assert_job(body, path)
        # The observer: a fresh process each 15 minutes, never kept alive, so a hung cos serve cannot hang it too.
        self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>doctor</string>\n    <string>--alert</string>\n"
                      "  </array>", doctor_text)
        self.assertIn("<key>StartInterval</key>\n  <integer>900</integer>", doctor_text)
        self.assertNotIn("<key>KeepAlive</key>", doctor_text)
        self.assertNotIn("<key>RunAtLoad</key>", doctor_text)
        for key, value in (("PATH", f"{root / 'bin'}:/usr/bin:/bin"), ("REX_SERVER", "unix:///rex/server.sock"),
                           ("COS_RESTATE_INGRESS", "http://mini.ts.net:18080")):
            self.assertIn(f"<key>{key}</key>\n    <string>{value}</string>", doctor_text)
        self.assertEqual(doctor_text.count(f"<string>{root}/home/.local/state/cos/doctor-launchd.log</string>"), 2)
        self.assert_job(doctor_text, doctor)
        self.assertTrue((root / "state/.restate").is_dir())
        self.assertTrue((root / "home/.local/state/cos").is_dir())
        self.assertEqual(self.calls(), [f"print gui/{uid}",
                                        f"print-disabled gui/{uid}", f"print gui/{uid}/com.0xjgv.restate-server",
                                        f"bootout gui/{uid} {server}", f"bootstrap gui/{uid} {server}",
                                        f"print-disabled gui/{uid}", f"print gui/{uid}/com.0xjgv.cos-doctor",
                                        f"bootout gui/{uid} {doctor}", f"bootstrap gui/{uid} {doctor}",
                                        f"print-disabled gui/{uid}", f"print gui/{uid}/com.0xjgv.cos",
                                        f"bootout gui/{uid} {serve}", f"bootstrap gui/{uid} {serve}"])
        self.assertEqual(self.install("--bogus").returncode, 2)

    def test_every_other_machine_gets_cos_serve_host_only(self):
        for machine in (LAPTOP, '{"reason": "air"}'):
            self.role(machine)
            got = self.install()
            self.assertEqual(got.returncode, 0, got.stderr)
            serve, doctor = self.agents / "com.0xjgv.cos.plist", self.agents / "com.0xjgv.cos-doctor.plist"
            self.assertEqual(sorted(p.name for p in self.agents.iterdir()), [doctor.name, serve.name])
            self.assertIn(f"<string>{self.root}/tools/cos</string>\n    <string>serve</string>\n"
                          "    <string>--host-only</string>\n  </array>", serve.read_text())
            self.assertIn("<string>doctor</string>\n    <string>--alert</string>\n  </array>", doctor.read_text())
            for job in (serve, doctor):
                self.assert_job(job.read_text(), job)
            self.assertIn("cos serve --host-only: the host, doctor and minute loops", got.stdout)
            self.assertIn(f"Loaded {doctor} ({DOCTOR_JOB})", got.stdout)

    def test_restate_server_missing_fails_only_its_job(self):
        (self.root / "bin/restate-server").unlink()
        got = self.install()
        self.assertEqual(got.returncode, 1)
        self.assertIn("restate-server is not on PATH: brew install restatedev/tap/restate-server", got.stderr)
        self.assertFalse((self.agents / "com.0xjgv.restate-server.plist").exists())
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)

    def test_a_loaded_job_with_the_same_file_keeps_running(self):
        self.assertEqual(self.install().returncode, 0)
        self.loaded("restate-server", "cos-doctor", "cos")
        for args, unchanged in (([], 3), (["--refresh"], 2)):
            got = self.install(*args)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertEqual(got.stdout.count("Unchanged "), unchanged, got.stdout)
        self.assertIn(f"Restarted {self.agents}/com.0xjgv.cos.plist", got.stdout)
        self.assertEqual([c for c in self.calls() if "boot" in c or "kickstart" in c],
                         [f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos"])
        self.loaded("restate-server", "cos-doctor")
        got = self.install("--refresh")
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)
        self.assertIn(f"Unchanged {self.agents}/com.0xjgv.restate-server.plist", got.stdout)

    def test_refresh_waits_for_the_restate_invocations_in_flight_before_it_restarts_cos_serve(self):
        self.assertEqual(self.install().returncode, 0)
        self.loaded("restate-server", "cos-doctor", "cos")
        offer = {"id": "inv_1", "target": "Owner/claude-code:a/offer", "status": "running"}
        paused = {"id": "inv_2", "target": "PR/https://github.com/o/r/pull/1/observe", "status": "paused"}
        waited_for = [[dict(offer, status=status), paused] for status in ("running", "suspended", "backing-off")]
        self.invocations, self.kicked = waited_for + [[paused]], []
        got = self.install("--refresh")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertRegex(got.stdout, r"\nWaited \d+ s for the Restate invocations in flight to finish\nRestarted ")
        self.assertEqual(got.stderr, f"cos install-launchd: Restate invocation inv_2 {paused['target']} is paused and "
                                     "never drains; `cos doctor` names its resume and kill commands\n")
        self.assertEqual((self.kicked, self.calls()[-1]), ([False] * 4, f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos"))
        self.role(LAPTOP)
        self.invocations, self.kicked = [[offer]], []
        got = self.install("--refresh")
        self.assertEqual((got.returncode, self.kicked), (0, []), "only the orchestrator runs the endpoint")

    def test_refresh_restarts_cos_serve_at_the_cap_and_names_what_is_still_in_flight(self):
        self.assertEqual(self.install().returncode, 0)
        self.loaded("restate-server", "cos-doctor", "cos")
        self.invocations, self.kicked = [[{"id": "inv_1", "target": "Owner/claude-code:a/offer", "status": "running"}]], []
        kick, start = f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos", time.monotonic()
        got = self.install("--refresh", env=dict(self.env, COS_DELIVER_S="1"))
        self.assertGreaterEqual(time.monotonic() - start, 2)
        self.assertEqual((got.returncode, got.stderr), (0, "cos install-launchd: after 2 s, still in flight: inv_1 "
                                                           "Owner/claude-code:a/offer running; restarting cos serve, "
                                                           "which replays them on the new code\n"))
        self.assertEqual((set(self.kicked), self.calls()[-1]), ({False}, kick))
        down = closed_port()
        got = self.install("--refresh", env=dict(self.env, COS_DELIVER_S="1", COS_RESTATE_ADMIN=down))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertRegex(got.stderr, rf"^cos install-launchd: POST {down}/query: .+ for 2 s; restarting cos serve "
                                     r"with no drain\n$")
        self.assertEqual(self.calls()[-1], kick)

    def test_a_disabled_job_is_skipped_and_a_failed_one_does_not_stop_the_next(self):
        (self.root / "disabled.txt").write_text('\t\t"com.0xjgv.restate-server" => disabled\n')
        got = self.install()
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("Skipped com.0xjgv.restate-server: disabled in launchd", got.stdout)
        self.assertFalse(any("bootstrap" in c and "restate" in c for c in self.calls()))
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)
        (self.root / "disabled.txt").unlink()
        (self.root / "bootstrap-fails").touch()
        (self.agents / "com.0xjgv.cos.plist").write_text("changed")
        got = self.install()
        self.assertEqual(got.returncode, 1)
        self.assertIn("com.0xjgv.restate-server.plist failed", got.stderr)
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)

    def test_refresh_moves_a_laptop_from_the_retired_jobs_to_cos_serve(self):
        self.role(LAPTOP)
        cos_path, uid = str(self.root / "tools/cos"), os.getuid()
        shell_env = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "REX_SERVER": "unix:///rex",
                     "COS_RESTATE_INGRESS": "http://mini:18080"}
        retired = [self.old_job(self.agents, "distill", ["/bin/bash", "-lc", f"exec '{cos_path}' distill"],
                                {"PATH": "/usr/bin:/bin"}),
                   self.old_job(self.agents, "cos-heartbeat", [cos_path, "heartbeat", "--once", "--all"]),
                   self.old_job(self.agents, "cos-teammates", [cos_path, "teammate", "host"], shell_env),
                   self.old_job(self.agents, "cos-durable", [cos_path, "durable", "serve"], {"PATH": shell_env["PATH"]}),
                   self.old_job(self.agents, "cos-old", [cos_path, "old"])]
        server = self.old_job(self.agents, "restate-server", ["/opt/homebrew/bin/restate-server"],
                              {"RESTATE_BASE_DIR": f"{self.root}/state/.restate"})
        other = self.old_job(self.agents, "ssh-keys", ["/usr/bin/ssh-add"])
        doctor = self.old_job(self.agents, "cos-doctor", [cos_path, "doctor", "--alert"], shell_env)
        shell = dict(self.env, PATH=f"{self.root / 'bin'}:/usr/bin:/bin:/lead/shims", REX_SERVER="unix:///elsewhere",
                     COS_RESTATE_INGRESS="http://127.0.0.1:18080")
        got = self.install("--refresh", env=shell)
        self.assertEqual(got.returncode, 0, got.stderr)
        for job in retired:
            self.assertFalse(job.exists(), job)
            self.assertIn(f"Removed {job}: cos no longer ships it", got.stdout)
        self.assertTrue(server.exists() and other.exists())
        self.assertNotIn(f"Removed {doctor}", got.stdout)
        self.assertIn("<string>doctor</string>\n    <string>--alert</string>", doctor.read_text())
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex</string>", doctor.read_text())
        serve = (self.agents / "com.0xjgv.cos.plist").read_text()
        self.assertIn(f"<string>{self.root / 'bin'}:/usr/bin:/bin</string>", serve)
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex</string>", serve)
        self.assertIn("<key>COS_RESTATE_INGRESS</key>\n    <string>http://mini:18080</string>", serve)
        self.assertIn("<string>--host-only</string>", serve)
        self.assertNotIn("No screen login", got.stdout)
        self.assertEqual([c for c in self.calls() if c.startswith("boot")],
                         [f"bootout gui/{uid} {job}" for job in sorted(retired)]
                         + [f"bootout gui/{uid} {doctor}", f"bootstrap gui/{uid} {doctor}",
                            f"bootout gui/{uid} {self.agents}/com.0xjgv.cos.plist",
                            f"bootstrap gui/{uid} {self.agents}/com.0xjgv.cos.plist"])
        got = self.install("--refresh", argv0=self.root / "trial/cos", env=shell)
        self.assertEqual((got.returncode, got.stdout, self.calls()), (0, "", []), got.stderr)

    def test_with_no_screen_login_it_stages_daemons_and_prints_the_admin_commands(self):
        (self.root / "gui").unlink()
        cos_path = str(self.root / "tools/cos")
        self.boot.mkdir()
        (self.boot / "com.0xjgv.cos-teammates.plist").write_text("staged")
        for label, argv in (("cos-durable", [cos_path, "durable", "serve"]), ("cos-doctor", [cos_path, "doctor", "--alert"]),
                            ("distill", ["/bin/bash", "-lc", f"exec '{cos_path}' distill"])):
            self.old_job(self.daemons, label, argv)
        self.old_job(self.daemons, "restate-server", ["/opt/homebrew/bin/restate-server"],
                     {"RESTATE_BASE_DIR": f"{self.root}/kept/.restate"})
        self.loaded("restate-server", "cos-durable", "cos-doctor", "distill")
        before = {p: p.read_bytes() for p in self.daemons.iterdir()}
        got = self.install(env=dict(self.env, SSH_AUTH_SOCK="/agent.sock"))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual({p: p.read_bytes() for p in self.daemons.iterdir()}, before)
        self.assertFalse(self.agents.exists())
        self.assertEqual(sorted(p.name for p in self.boot.iterdir()),
                         ["com.0xjgv.cos-doctor.plist", "com.0xjgv.cos.plist", "com.0xjgv.restate-server.plist"])
        user = pwd.getpwuid(os.getuid()).pw_name
        for name in ("com.0xjgv.cos-doctor.plist", "com.0xjgv.cos.plist", "com.0xjgv.restate-server.plist"):
            job = plistlib.loads((self.boot / name).read_bytes())
            self.assertEqual(job["UserName"], user)
            self.assertEqual({k: job["EnvironmentVariables"][k] for k in ("HOME", "USER", "LOGNAME")},
                             {"HOME": str(self.root / "home"), "USER": user, "LOGNAME": user})
        serve = plistlib.loads((self.boot / "com.0xjgv.cos.plist").read_bytes())
        self.assertEqual(serve["ProgramArguments"], [cos_path, "serve"])
        self.assertEqual(serve["EnvironmentVariables"]["SSH_AUTH_SOCK"], "/agent.sock")
        self.assertEqual(serve["EnvironmentVariables"]["COS_RESTATE_INGRESS"], "http://mini.ts.net:18080")
        for name in ("com.0xjgv.cos-doctor.plist", "com.0xjgv.restate-server.plist"):
            self.assertNotIn("SSH_AUTH_SOCK", plistlib.loads((self.boot / name).read_bytes())["EnvironmentVariables"])
        doctor = plistlib.loads((self.boot / "com.0xjgv.cos-doctor.plist").read_bytes())
        self.assertEqual((doctor["ProgramArguments"], doctor["StartInterval"]), ([cos_path, "doctor", "--alert"], 900))
        server = plistlib.loads((self.boot / "com.0xjgv.restate-server.plist").read_bytes())
        self.assertEqual(server["EnvironmentVariables"]["RESTATE_BASE_DIR"], f"{self.root}/kept/.restate")
        d, b = (lambda name: shlex.quote(f"{self.daemons}/{name}")), (lambda name: shlex.quote(f"{self.boot}/{name}"))
        self.assertEqual(got.stdout.splitlines()[-14:], [
            "No screen login here, so the jobs are LaunchDaemons; as an admin, run once:",
            "  sudo launchctl bootout system/com.0xjgv.cos-durable", f"  sudo rm {d('com.0xjgv.cos-durable.plist')}",
            "  sudo launchctl bootout system/com.0xjgv.distill", f"  sudo rm {d('com.0xjgv.distill.plist')}",
            "  sudo launchctl bootout system/com.0xjgv.restate-server",
            f"  sudo install -m 644 -o root -g wheel {b('com.0xjgv.restate-server.plist')} "
            f"{d('com.0xjgv.restate-server.plist')}",
            f"  sudo launchctl bootstrap system {d('com.0xjgv.restate-server.plist')}",
            "  sudo launchctl bootout system/com.0xjgv.cos-doctor",
            f"  sudo install -m 644 -o root -g wheel {b('com.0xjgv.cos-doctor.plist')} {d('com.0xjgv.cos-doctor.plist')}",
            f"  sudo launchctl bootstrap system {d('com.0xjgv.cos-doctor.plist')}",
            f"  sudo install -m 644 -o root -g wheel {b('com.0xjgv.cos.plist')} {d('com.0xjgv.cos.plist')}",
            f"  sudo launchctl bootstrap system {d('com.0xjgv.cos.plist')}"])
        self.assertEqual([c for c in self.calls() if not c.startswith("print")], [])

    def test_refresh_restarts_an_unchanged_cos_daemon_with_no_sudo(self):
        (self.root / "gui").unlink()
        self.role(LAPTOP)
        self.assertEqual(self.install(env=dict(self.env, COS_RESTATE_INGRESS="")).returncode, 0)
        staged = plistlib.loads((self.boot / "com.0xjgv.cos.plist").read_bytes())
        empty = {k for k, v in staged["EnvironmentVariables"].items() if v == ""}
        self.assertTrue(empty)
        # An admin's earlier install lacks a variable this cos stages empty: launchd treats both as unset.
        self.daemons.mkdir(parents=True, exist_ok=True)
        (self.daemons / "com.0xjgv.cos.plist").write_bytes(plistlib.dumps(dict(staged, EnvironmentVariables={
            k: v for k, v in staged["EnvironmentVariables"].items() if k not in empty})))
        (self.daemons / "com.0xjgv.cos-doctor.plist").write_bytes((self.boot / "com.0xjgv.cos-doctor.plist").read_bytes())
        (self.root / "gui").touch()  # someone logged in at the screen: the daemon stays the job
        serving = subprocess.Popen(["sleep", "600"])
        self.addCleanup(serving.kill)
        (self.root / "pid-com.0xjgv.cos").write_text(f"\tstate = running\n\tpid = {serving.pid}\n")
        self.loaded("cos-doctor", "cos")
        got = self.install("--refresh", env=dict(self.env, COS_RESTATE_INGRESS=""))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout, f"Unchanged {self.daemons}/com.0xjgv.cos-doctor.plist ({DOCTOR_JOB})\n"
                                     f"Restarted {self.daemons}/com.0xjgv.cos.plist (cos serve --host-only: the host, "
                                     f"doctor and minute loops): stopped pid {serving.pid}\n")
        self.assertEqual(serving.wait(timeout=5), -signal.SIGTERM)
        self.assertFalse(self.agents.exists())
        got = self.install(env=dict(self.env, REX_SERVER="unix:///elsewhere"))
        want = []
        for label in ("com.0xjgv.cos-doctor", "com.0xjgv.cos"):
            staged, daemon = (shlex.quote(str(folder / f"{label}.plist")) for folder in (self.boot, self.daemons))
            want += [f"  sudo launchctl bootout system/{label}",
                     f"  sudo install -m 644 -o root -g wheel {staged} {daemon}",
                     f"  sudo launchctl bootstrap system {daemon}"]
        self.assertEqual(got.stdout.splitlines()[1:], want)
        self.assertEqual([c for c in self.calls() if not c.startswith("print")], [])

    def test_a_shell_lacking_a_variable_keeps_the_installed_daemons_value(self):
        (self.root / "gui").unlink()
        self.role(LAPTOP)
        shell = {k: v for k, v in self.env.items() if k != "SSH_AUTH_SOCK"}
        self.assertEqual(self.install(env=dict(shell, SSH_AUTH_SOCK="/agent.sock")).returncode, 0)
        self.daemons.mkdir(parents=True, exist_ok=True)
        for label in ("com.0xjgv.cos-doctor", "com.0xjgv.cos"):
            (self.daemons / f"{label}.plist").write_bytes((self.boot / f"{label}.plist").read_bytes())
        self.loaded("cos-doctor", "cos")
        got = self.install(env=shell)
        self.assertEqual((got.returncode, got.stdout), (0, f"Unchanged {self.daemons}/com.0xjgv.cos-doctor.plist "
                                                           f"({DOCTOR_JOB})\nUnchanged {self.daemons}/com.0xjgv.cos.plist "
                                                           "(cos serve --host-only: the host, doctor and minute loops)\n"),
                         got.stderr)
        staged = plistlib.loads((self.boot / "com.0xjgv.cos.plist").read_bytes())
        self.assertEqual(staged["EnvironmentVariables"]["SSH_AUTH_SOCK"], "/agent.sock")
        self.assertEqual([c for c in self.calls() if not c.startswith("print")], [])


class StaleProcessTests(unittest.TestCase):
    def test_stops_this_installs_retired_commands_and_heartbeat_loops(self):
        def orphan():
            # Reparented to init, which reaps it: a stopped process does not linger as our zombie.
            return int(subprocess.run(["sh", "-c", "sleep 600 >/dev/null 2>&1 & echo $!"],
                                      capture_output=True, text=True).stdout)

        bin_dir = ROOT / "cos/bin"
        rows = {
            "stop serve": f"{sys.executable} -m cos.cli teammate serve product-manager",
            "stop entry serve": f"{sys.executable} /x/.local/bin/cos teammate serve pm",
            "stop loop": f"python3 {bin_dir}/cos-heartbeat-owner.py {bin_dir}/cos-heartbeat",
            "stop old loop": f"bash {bin_dir}/cos-heartbeat",
            "keep ask": f"{sys.executable} -m cos.cli teammate ask pm hi",
            "keep other install": "/other/python -m cos.cli teammate serve pm",
            "keep once": f"python3 {bin_dir}/cos-heartbeat-owner.py {bin_dir}/cos-heartbeat --once",
            "keep launchd": f"bash {bin_dir}/cos-heartbeat --once --all",
            "keep worker": f"bash {bin_dir}/cos-heartbeat --owned",
            "keep checkout": "python3 /src/cos/cos/bin/cos-heartbeat-owner.py /src/cos/cos/bin/cos-heartbeat",
        }
        pids = {name: orphan() for name in rows}
        self.addCleanup(lambda: [os.kill(p, signal.SIGKILL) for p in pids.values() if alive(p)])

        def alive(pid):
            try:
                os.kill(pid, 0)
                return True
            except ProcessLookupError:
                return False

        with tempfile.TemporaryDirectory(prefix="cos stale ") as folder:
            stub(folder, "ps", "cat <<'EOF'\n" + "".join(f"{pids[n]} ?? {c}\n" for n, c in rows.items()) + "EOF")
            env = dict(os.environ, HOME=folder, PATH=f"{folder}:/usr/bin:/bin")
            got = cos(["install-launchd", "--refresh"], argv0=Path(folder) / "cos", env=env)
        self.assertEqual(got.returncode, 0, got.stderr)
        for name, pid in pids.items():
            self.assertEqual(alive(pid), name.startswith("keep"), name)
            self.assertEqual(f"Stopping pid {pid}:" in got.stdout, name.startswith("stop"), name)


class Ingress(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        handler = self.path.rsplit("/", 1)[1]
        self.server.seen.append((self.path.rsplit("/", 2)[1], handler, self.headers.get("idempotency-key"),
                                 json.loads(body) if body else None))
        status, reply = self.server.replies[handler].pop(0)
        data = json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class WatchTests(unittest.TestCase):
    URL = "https://github.com/o/r/pull/7"
    KEY = "https%3A%2F%2Fgithub.com%2Fo%2Fr%2Fpull%2F7"
    ME = {"conv": "claude-code:conv-1", "status": "active", "address": "me/fix-login"}
    OTHER = {"conv": "codex:t-9", "status": "active", "address": "me/other"}

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos watch ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        # An Antigravity shell is is_me only when Reason is told its agent and conversation.
        self.reason = stub(bin_dir, "reason-network", """echo 'reason-network: a newer version is out' >&2
[ -n "$ANTIGRAVITY_CONVERSATION_ID" ] && [ "$REASON_NETWORK_AGENT $REASON_NETWORK_SESSION" != "antigravity $ANTIGRAVITY_CONVERSATION_ID" ] &&
  { echo '{"person": "me", "sessions": []}'; exit 0; }
[ "$1 $2" = "who --json" ] && echo '{"person": "me",
  "sessions": [{"address": "me/other", "is_me": false}, {"address": "me/fix-login", "is_me": true}]}'""")
        stub(bin_dir, "gh", f'case "$1 $2" in "api graphql") cat "{self.root}/pr.json" ;; *) exit 1 ;; esac')
        pr = dict(PrTests.PR, url=self.URL, number=7, headRefName="Feat/7", headRepository={"nameWithOwner": "o/r"})
        (self.root / "pr.json").write_text(json.dumps({"data": {"p0": {"pullRequest": pr}}}))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Ingress)
        self.server.seen, self.server.replies = [], {}
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", COS_STATE=str(self.root / "state"),
                        REASON_NETWORK=str(self.reason), CLAUDE_CODE_SESSION_ID="conv-1", REX_BLOCK="block:w-1",
                        COS_RESTATE_INGRESS=f"http://127.0.0.1:{self.server.server_port}")
        for key in ("LEDGER_DIR", "LEDGER_AS", "CODEX_THREAD_ID"):
            self.env.pop(key, None)

    def run_cos(self, *args, replies, env=None):
        self.server.seen.clear()
        self.server.replies = replies
        return cos(list(args), env=env or self.env, cwd=self.root)

    def key(self, n, prefix):
        idem = self.server.seen[n][2]
        self.assertRegex(idem, "^" + re.escape(prefix) + ":[0-9a-f]{12}$")
        return idem

    def test_watch_subscribes_this_session_and_names_who_gets_the_wakes(self):
        sub = {"conv": "claude-code:conv-1", "address": "me/fix-login", "worktree": os.path.realpath(self.root),
               "via": "watch", "person": "me", "pane": "block:w-1", "cwd": os.path.realpath(self.root)}
        got = self.run_cos("watch", "https://github.com/O/R/pull/7/files", replies={
            "get": [(200, {"subscribers": [self.ME]})], "subscribe": [(200, {"changed": True})]})
        self.assertEqual((got.returncode, got.stdout), (0, f"watching {self.URL}: this session gets its wakes\n"), got.stderr)
        self.assertEqual([(k, h, b) for k, h, _, b in self.server.seen],
                         [(self.KEY, "subscribe", {"sub": sub, "take": False}), (self.KEY, "get", None)])
        first = self.key(0, f"watch:{self.URL}:claude-code:conv-1:false")
        got = self.run_cos("watch", self.URL, replies={
            "get": [(200, {"subscribers": [self.OTHER, self.ME]})], "subscribe": [(200, {"changed": False})]})
        self.assertEqual(got.stdout, f"watching {self.URL}: me/other gets its wakes first, this session when it does "
                                     "not answer; --take puts this session first\n")
        self.assertNotEqual(self.key(0, f"watch:{self.URL}:claude-code:conv-1:false"), first)
        got = self.run_cos("watch", self.URL, "--take", replies={
            "get": [(200, {"subscribers": [self.ME, self.OTHER], "owner": "claude-code:conv-1"})],
            "subscribe": [(200, {"changed": True})]})
        self.assertEqual(got.stdout, f"watching {self.URL}: this session gets its wakes\n")
        self.key(0, f"watch:{self.URL}:claude-code:conv-1:true")
        self.assertEqual(self.server.seen[0][3], {"sub": sub, "take": True})

    def test_watch_from_an_agy_session_subscribes_its_antigravity_conversation(self):
        env = dict(self.env, ANTIGRAVITY_CONVERSATION_ID="g-1")
        del env["CLAUDE_CODE_SESSION_ID"]
        got = self.run_cos("watch", self.URL, env=env, replies={
            "get": [(200, {"subscribers": []})], "subscribe": [(200, {"changed": True})]})
        self.assertEqual(got.returncode, 0, got.stderr)
        sub = self.server.seen[0][3]["sub"]
        self.assertEqual((sub["conv"], sub["address"]), ("antigravity:g-1", "me/fix-login"))

    def test_watch_refuses_a_session_that_declined_and_exits_1_when_restate_fails(self):
        declined = dict(self.ME, status="declined")
        got = self.run_cos("watch", self.URL, replies={
            "get": [(200, {"subscribers": [declined]})], "subscribe": [(200, {"changed": False})]})
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn(f"cos watch: this session declined {self.URL} with cos unwatch; cos watch {self.URL} --take "
                      "watches it again", got.stderr)
        got = self.run_cos("watch", self.URL, replies={"subscribe": [(500, {"message": "boom"})]})
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn(f"cos watch: POST {self.env['COS_RESTATE_INGRESS']}/restate/call/PR/{self.KEY}/subscribe: "
                      'HTTP 500: {"message": "boom"}', got.stderr)

    def test_unwatch_declines_this_session_or_everyone(self):
        got = self.run_cos("unwatch", self.URL, replies={"decline": [(200, {"changed": True})]})
        self.assertEqual((got.returncode, got.stdout), (0, f"declined {self.URL} for this session: later pushes and "
                                                           f"watches stay declined until cos watch {self.URL} --take\n"))
        self.key(0, f"decline:{self.URL}:claude-code:conv-1")
        self.assertEqual(self.server.seen[0][3], {"conv": "claude-code:conv-1"})
        got = self.run_cos("unwatch", self.URL, replies={"decline": [(200, {"changed": False})]})
        self.assertEqual(got.stdout, f"cos unwatch: this session already declined {self.URL}\n")
        outside = dict(self.env, CLAUDE_CODE_SESSION_ID="")
        got = self.run_cos("unwatch", self.URL, env=outside, replies={
            "get": [(200, {"subscribers": [self.OTHER]})], "decline": [(200, {"changed": True}), (200, {"changed": False})]})
        self.assertEqual((got.returncode, got.stdout), (0, f"declined {self.URL} for every subscriber: later pushes "
                                                           f"and watches stay declined until cos watch {self.URL} --take\n"))
        self.assertEqual([(k, h, b) for k, h, _, b in self.server.seen],
                         [("o%2Fr%20Feat%2F7", "get", None), (self.KEY, "decline", {"conv": "codex:t-9"}),
                          (self.KEY, "decline", {"conv": None})])
        run = self.key(1, f"decline:{self.URL}:codex:t-9").rsplit(":", 1)[1]
        self.assertEqual(self.key(2, f"decline:{self.URL}:*"), f"decline:{self.URL}:*:{run}")
        got = self.run_cos("unwatch", self.URL, env=outside, replies={
            "get": [(200, {})], "decline": [(200, {"changed": False})]})
        self.assertEqual(got.stdout, f"cos unwatch: {self.URL} has no active subscriber to decline\n")
        (self.root / "pr.json").write_text("{}")
        got = self.run_cos("unwatch", self.URL, env=outside, replies={})
        self.assertEqual((got.returncode, got.stdout, self.server.seen), (1, "", []))
        self.assertIn(f"cos unwatch: gh read of {self.URL} failed, so its pushed branch's subscribers stay; "
                      "nothing declined", got.stderr)
        got = self.run_cos("unwatch", self.URL, replies={"decline": [(500, {"message": "down"})]})
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn(f"cos unwatch: POST {self.env['COS_RESTATE_INGRESS']}/restate/call/PR/{self.KEY}/decline: HTTP 500",
                      got.stderr)

    def test_ack_answers_this_sessions_wake_and_asks_the_human_with_ask(self):
        acked = f"acked the wake on {self.URL}: the same state does not wake this session again"
        why = "the bot's review found nothing to fix"
        got = self.run_cos("ack", self.URL, why, replies={"ack": [(200, {"acked": True, "key": "k", "popped": None})]})
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, acked + "\n", ""))
        self.assertEqual([(k, h, b) for k, h, _, b in self.server.seen],
                         [(self.KEY, "ack", {"conv": "claude-code:conv-1", "reason": why, "ask": False})])
        first = self.key(0, f"ack:{self.URL}:claude-code:conv-1")
        got = self.run_cos("ack", "--ask", "https://github.com/O/R/pull/7/files", "merge", "now?",
                           replies={"ack": [(200, {"acked": True, "key": "k", "popped": True})]})
        self.assertEqual((got.returncode, got.stdout), (0, acked + "; your human got the question\n"))
        self.assertEqual(self.server.seen[0][3], {"conv": "claude-code:conv-1", "reason": "merge now?", "ask": True})
        self.assertNotEqual(self.key(0, f"ack:{self.URL}:claude-code:conv-1"), first)
        got = self.run_cos("ack", self.URL, "merge now?", "--ask",
                           replies={"ack": [(200, {"acked": True, "key": "k", "popped": False})]})
        self.assertEqual((got.returncode, got.stdout),
                         (0, acked + "; the pop-up to your human failed, so ask them another way\n"))
        self.assertEqual(self.server.seen[0][3]["ask"], True)

    def test_ack_exits_1_when_nothing_is_acked_restate_fails_or_no_session_runs_it(self):
        got = self.run_cos("ack", self.URL, "why", replies={"ack": [(200, {"acked": False})]})
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn(f"cos ack: this session holds no delivered wake on {self.URL}, so nothing was acked; most often a "
                      "newer state of the PR replaced that wake, and a new WAKE follows if it needs this session",
                      got.stderr)
        got = self.run_cos("ack", self.URL, "why", replies={"ack": [(500, {"message": "down"})]})
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn(f"cos ack: POST {self.env['COS_RESTATE_INGRESS']}/restate/call/PR/{self.KEY}/ack: HTTP 500",
                      got.stderr)
        got = self.run_cos("ack", self.URL, "why", env=dict(self.env, CLAUDE_CODE_SESSION_ID=""), replies={})
        self.assertEqual((got.returncode, got.stdout, self.server.seen), (1, "", []))
        self.assertIn("cos ack: no conversation id for this shell", got.stderr)

    def test_refusals(self):
        bad = cos(["watch", "https://github.com/o/r/issues/7"], env=self.env)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("usage: cos watch <PR url>", bad.stderr)
        self.assertEqual(cos(["watch", self.URL, "--bogus"], env=self.env).returncode, 2)
        self.assertEqual(cos(["unwatch"], env=self.env).returncode, 2)
        for args in ([], [self.URL], [self.URL, " "], ["--ask", self.URL], ["https://github.com/o/r/issues/7", "why"]):
            bad = cos(["ack", *args], env=self.env)
            self.assertEqual(bad.returncode, 2, args)
            self.assertIn("usage: cos ack [--ask] <PR url> <reason>", bad.stderr)
        lost = cos(["watch", self.URL], env=dict(self.env, CLAUDE_CODE_SESSION_ID=""))
        self.assertEqual(lost.returncode, 1)
        self.assertIn("no Reason session or conversation id", lost.stderr)
        stub(self.root / "bin", "reason-network", """echo '{"sessions": [{"address": "me/x", "is_me": false}]}'""")
        lost = cos(["watch", self.URL], env=self.env)
        self.assertEqual(lost.returncode, 1)
        self.assertIn("no Reason session", lost.stderr)
        self.assertEqual(self.server.seen, [])


class SystemPythonTests(unittest.TestCase):
    def test_tools_parse_as_python_3_9(self):
        # shortcut: catches syntax newer than 3.9, not a newer stdlib call, an `X | None`
        # annotation or parenthesized with-items; import the tools under 3.9 in CI if one slips through.
        tools = sorted((ROOT / "cos" / "bin").glob("*.py"))
        self.assertTrue(tools)
        for tool in tools:
            with self.subTest(tool=tool.name):
                ast.parse(tool.read_text(), feature_version=(3, 9))


if __name__ == "__main__":
    unittest.main()
