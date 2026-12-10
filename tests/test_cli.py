"""Covers the cos command: the dispatcher reaching the packaged scripts, `cos wakes` among them, `cos` and `ledger` as
the installed commands, `cos ledger`, `cos prompt`, `cos profile`, `cos pr` from one GraphQL call and its stored read,
`cos watch`, `cos unwatch` and `cos ack` on a scratch wakes.db, `cos doctor` on a healthy and a broken machine with its
wakes loop lines, `cos doctor --alert`, `cos install-launchd` (the jobs as LaunchAgents, or staged as LaunchDaemons for
an admin, and the retired jobs removed, restate-server's among them), and `cos update`."""

import ast
import hashlib
import concurrent.futures
import contextlib
import io
import json
import os
from pathlib import Path
import platform
import plistlib
import pwd
import re
import shlex
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import __version__, cli  # noqa: E402
from cos.bin import profiles, waiting  # noqa: E402
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import wakes  # noqa: E402
from wake_harness import seed  # noqa: E402
for _key in ("LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)

OLD_NAMES = ("cos-heartbeat", "cos-close", "cos-start", "cos-evidence", "retro", "distill")
KICK = (f"`launchctl kickstart -k gui/{os.getuid()}/com.0xjgv.cos` "
        "(a LaunchDaemon: `sudo launchctl kickstart -k system/com.0xjgv.cos`)")


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return path


@contextlib.contextmanager
def state_root(state):
    """wakes reads and writes <state>/wakes.db inside the block, as a cos command run with COS_STATE=state does."""
    with mock.patch.dict(os.environ, COS_STATE=str(state)):
        os.environ.pop("LEDGER_DIR", None)
        yield


def stored(state):
    """<state>/wakes.db's rows, {(kind, key): doc}."""
    with state_root(state):
        return wakes.read()


@contextlib.contextmanager
def locked(db):
    """Another writer holding the wakes.db at db mid-write, as a pass or a hook does."""
    held = sqlite3.connect(str(db), isolation_level=None)
    try:
        held.execute("BEGIN IMMEDIATE")
        yield
    finally:
        held.close()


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

    def test_wakes_runs_wakes_py_whose_usage_is_its_help(self):
        (path, argv), invoked = self.execs(lambda: cli.main(["wakes"]))
        self.assertEqual((path, argv[1:], invoked), (cli.PKG / "bin" / "wakes.py", [], "cos wakes"))
        got = cos(["wakes", "x"])
        self.assertEqual((got.returncode, got.stdout, got.stderr), (2, "", cli.usage("wakes") + "\n"))
        self.assertEqual(cli.usage("wakes"), "usage: cos wakes")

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
        self.assertIn("prompt <cos|brief|lead|lead-codemode>", cos(["help", "prompt"]).stdout)
        for args in ([], ["bogus"], ["distill"], ["improve"], ["cost"], ["retro"], ["side"], ["side", "--open"],
                     ["doorbell"], ["durable"], ["durable", "status"]):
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

    def test_no_help_still_names_restate_or_what_ran_on_it(self):
        # The wakes live in this machine's wakes.db and their loop in cos serve; com.0xjgv.restate-server is named
        # only as a retired job.
        gone = re.compile(r"\bRestate\b|restate:|COS_RESTATE|\bingress\b|admin SQL API|orchestrator|cos durable|"
                          r"\b(?:PR|Branch|Owner|Poller|Cos)\.[a-z]\w*")
        found = {}
        for topic in (*cli.COMMANDS, "env"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["help", topic]), 0, topic)
            text = " ".join(out.getvalue().split())  # a phrase may wrap across two lines
            hits = [text[max(0, m.start() - 40):m.end() + 40] for m in gone.finditer(text)]
            if hits:
                found[topic] = hits
        self.assertEqual(found, {})


class PromptTests(unittest.TestCase):
    def test_prompts_print_the_packaged_files(self):
        for name in ("cos", "brief", "lead", "lead-codemode"):
            got = cos(["prompt", name])
            self.assertEqual((got.returncode, got.stdout), (0, (ROOT / "cos/agents" / f"{name}.md").read_text()))

    def test_brief_holds_the_chiefs_brief_rules_and_the_chiefs_terms_point_at_it(self):
        out = cos(["prompt", "brief"]).stdout
        lines = out.splitlines()
        self.assertEqual([lines[0], *(line.split(".**")[0] for line in lines[1:])],
                         ["# Writing a brief", "- **Brief", "- **Sharpen", "- **Start", "- **Overlap"])
        # The four bullets word for word: cos.md's lines 42-45 at 075a2c40, with the Brief bullet's files: sentence and
        # the Start bullet's usage-cap sentence since.
        self.assertEqual(hashlib.sha256(out.partition("\n")[2].encode()).hexdigest(),
                         "d64ca41f5467673a929d53c92d48bc51a8f53327b071380b07fa20472db287e0")
        chief = (ROOT / "cos/agents/cos.md").read_text().splitlines()
        self.assertEqual([line for line in lines[1:] if line in chief], [])
        self.assertIn("- **Brief.** Run `cos prompt brief` and follow it before you draft a brief, run `cos start` or "
                      "handle a lead at its usage cap.", chief)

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
            self.assertEqual(got.stderr, "usage: cos prompt <cos|brief|lead|lead-codemode> [--chief ADDR]\n")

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
        self.assertEqual(args[:7], ["--model", "claude-opus-5-5", "--effort", "high",
                                    "--permission-mode", "bypassPermissions", "--settings"])
        # Only chiefs write memory: Claude Code's own is off, and nothing is made under the state root.
        state = (self.tmp / "state").resolve()
        skills_off = profiles.parse(ROOT / "cos/agents/poteto/on-claude.md")[0]["skills_off"]
        self.assertEqual(json.loads(args[7]), {
            "skillOverrides": {**{s: "off" for s in sorted(skills_off)},
                               "how": "on", "why": "on", "blast-radius": "on", "benchmark-checklist": "on", "deslop": "on"},
            "enabledPlugins": {"other@x": False, "pstack@cursor-plugins": True},
            "disableClaudeAiConnectors": True,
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
        # The ledgers' state root is tmp with LEDGER_DIR set (its parent) or not (COS_STATE); wakes.db is COS_STATE's.
        self.ledger = self.tmp / "cos-x"
        self.env = dict(os.environ, PATH=f"{self.tmp}:{os.environ['PATH']}", LEDGER_DIR=str(self.ledger),
                        COS_STATE=str(self.tmp))

    TEXT = ("[#2838 Fix it](https://github.com/o/r/pull/2838) juan/cor-1838 @ 03ffe30 · open"
            " · mergeable: CONFLICTING (main @ 9c1d2e4)\n"
            "checks: 2 pass, 1 fail (tests part 2), 2 pending\n"
            "review: REVIEW_REQUIRED · requested: yhoztak, core · threads: 1 open\n"
            "  a.py:3 bot: Nit: rename u#1\n"
            "ledger: cor-1838 state=review sha=03ffe30 (matches head) · after=cor-1837\n"
            "state: conflict+ci-failed+review-threads")

    def test_prints_the_state_from_one_graphql_call_and_its_stored_read(self):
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

    def test_its_stored_acks_answer_the_comments_they_name_and_a_wakes_db_that_does_not_read_answers_none(self):
        # The lead acked the wake that named alice's review at this head; bob's comment came after it.
        pr = dict(self.PR, reviews={"nodes": [
            {"id": "IR1", "author": {"__typename": "User", "login": "alice"}, "state": "COMMENTED", "body": "why?",
             "url": "r#1", "submittedAt": "2026-11-19T09:30:00Z"}]}, comments={"nodes": [
            {"id": "IC2", "author": {"__typename": "User", "login": "bob"}, "body": "and this?", "url": "c#2",
             "createdAt": "2026-11-19T09:40:00Z"}]})
        (self.tmp / "pr.json").write_text(json.dumps({"data": {"p0": {"pullRequest": pr}}}))
        head = self.PR["headRefOid"]
        seed(self.tmp, {("PR", self.PR["url"]): {"acks": [{
            "key": f"{head}/pr-comments//r:IR1", "conv": "claude-code:x", "reason": "answered", "ask": False,
            "popped": None, "at": "t"}]}})
        got = cos(["pr", self.PR["url"]], env=self.env)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertIn("\n  comment: bob: and this? c#2\ncomments acked: answered\n", got.stdout)
        self.assertNotIn("alice", got.stdout)
        self.assertTrue(got.stdout.endswith("state: conflict+ci-failed+review-threads+pr-comments\n"), got.stdout)
        (self.tmp / "pr.json").write_text(json.dumps({"data": {"p0": {"pullRequest": dict(pr, comments={"nodes": []})}}}))
        self.assertTrue(cos(["pr", self.PR["url"]], env=self.env).stdout.endswith(
            "state: conflict+ci-failed+review-threads\n"), "alice's review alone, acked: no pr-comments")
        db = self.tmp / "wakes.db"
        db.rename(self.tmp / "aside.db")
        for broken, cause in ((db.mkdir, "unable to open database file"),
                              (lambda: db.write_text("not a database\n" * 40), "file is not a database")):
            broken()
            got = cos(["pr", self.PR["url"]], env=self.env)
            self.assertEqual((got.returncode, got.stderr),
                             (0, f"cos pr: no stored read, so no ack or no-checks wait applies: {db}: {cause}\n"))
            self.assertTrue(got.stdout.endswith("state: conflict+ci-failed+review-threads+pr-comments\n"), got.stdout)
            subprocess.run(["rm", "-rf", str(db)], check=True)

    def test_unknown_target_and_failed_read(self):
        got = cos(["pr", "nope"], env=self.env)
        self.assertEqual((got.returncode, got.stderr.strip()),
                         (2, f"cos pr: no task nope with a PR in {self.ledger}; pass the PR URL"))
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
                         (2, f"cos pr: no task {compare} with a PR in {self.ledger}; pass the PR URL"))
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
                             (2, f"cos pr: no task {target} with a PR in {self.ledger}; pass the PR URL"), target)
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


def iso(ago_s):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago_s))


def pr_read(url, ago_s, **more):
    """A PR doc's last read, ago_s seconds ago: open at head c*40, with no flags."""
    return {"url": url, "state": "OPEN", "number": int(url.rsplit("/", 1)[1]), "sha": "c" * 40, "base": "main",
            "flags": [], "read_at": iso(ago_s), **more}


PR212 = "https://github.com/0xjgv/cos/pull/212"
PR7 = "https://github.com/o/r/pull/7"
DOCTOR_JOB = "cos doctor --alert every 15 minutes, outside cos serve, so a hung or dead cos serve is seen"
MACHINE = '{"reason": "mini", "person": "mini-person"}'
# machine.json as an earlier cos wrote it, naming the orchestrator: it still parses, and nothing reads the key.
OLD_MINI = '{"reason": "mini", "person": "mini-person", "orchestrator": "mini-person"}'
OLD_LAPTOP = '{"reason": "laptop", "person": "laptop-person", "orchestrator": "mini-person"}'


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
        stub(self.bin, "launchctl", f'case $2 in */com.0xjgv.cos|*/com.0xjgv.cos-doctor) [ -e "{self.dir}/unloaded" ] '
                                    f'&& exit 113;; *) [ -e "{self.dir}/${{2##*/}}-loaded" ] || exit 113;; esac; echo loaded')
        stub(self.bin, "gh", 'echo "  ✓ Logged in to github.com account alice (keyring)"\n'
                              'echo "  ✓ Logged in to github.com account bob (keyring)"')
        self.ps = self.dir / "ps.txt"
        self.ps.write_text("")
        # cos teammate host's cos-actions listener runs until a test says not.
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
        (self.state / "machine.json").write_text(MACHINE)
        for ledger in ("cos-a", "cos-b"):
            (self.state / ledger).mkdir(parents=True)
            (self.state / ledger / "events.jsonl").write_text("")
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin", HOME=str(self.home), COS_STATE=str(self.state))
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

    def prs(self, docs, branches=None):
        """wakes.db's PR and Branch rows, in place of any before: each PR's doc, by its URL, and each branch's, by its
        key (owner/repo branch)."""
        with state_root(self.state), wakes.write() as tx:
            for kind, found in (("PR", docs), ("Branch", branches or {})):
                for key in tx.all(kind):
                    tx.put(kind, key, {})
                for key, doc in found.items():
                    tx.put(kind, key, doc)

    def passed(self, ago_s, asleep=0, took=None):
        """The wakes loop's last pass, its ("Loop", "pass") row, ago_s seconds ago by the uptime clock and ago_s +
        asleep by the wall's, begun took seconds before that (none: no start, as an older cos stamped it); None: no
        pass yet."""
        at = None if ago_s is None else time.time() - ago_s - asleep
        seed(self.state, {("Loop", "pass"): {} if at is None else {
            "at": at, "up": cli.serve_loop.uptime() - ago_s, **({} if took is None else {"start": at - took})}})

    def booted(self, seconds):
        """Skips the test on a machine up for less than seconds, as a fresh CI runner is, read from the OS clock and not
        the doctor's: the doctor counts a pass or a cos serve start from before the boot from the boot, so a stamp the
        test seeds older than the uptime may not get the answer the test asserts."""
        up = time.clock_gettime(getattr(time, "CLOCK_UPTIME_RAW", time.CLOCK_MONOTONIC))
        if up < seconds:
            self.skipTest(f"this machine booted {int(up)} s ago, under the {seconds} s of uptime the test needs")

    def started(self, ago_s):
        """cos serve started ago_s seconds ago by the uptime clock, as its serve.lock says."""
        (self.state / "serve.lock").write_text(f"{cli.serve_loop.uptime() - ago_s}\n")

    def lag(self, load=3.0):
        """cli._pr_problems()'s poller-lag text on a 12-core machine under load, else None."""
        with mock.patch.dict(os.environ, self.env), mock.patch.object(cli.os, "cpu_count", return_value=12), \
                mock.patch.object(cli.os, "getloadavg", return_value=(load, 90.0, 100.0)):
            routed = cli._pr_problems()[0]
        self.assertLessEqual(set(routed), {"poller-lag"})
        return routed["poller-lag"][1] if routed else None

    def test_a_key_the_loop_left_unread_for_two_polls_is_late_never_read_or_not_and_its_failure_is_quoted(self):
        """A PR subscribed 12 minutes ago whose every read failed: its doc holds no last read."""
        self.cos_chief()
        self.passed(0)
        never, gone = "https://github.com/o/r/pull/9", "https://github.com/o/r/pull/8"
        tree, due = "https://github.com/o/r/tree/feat", time.time() + 60
        unread = lambda since_s, at_s, why: {"due": due, "unread": {"since": iso(since_s), "at": iso(at_s), "why": why}}
        pushed = lambda since_s, at_s, why: dict(unread(since_s, at_s, why), subscribers=[{"conv": "claude-code:b"}])
        dead = "gh exited 1: gh: Bad credentials (HTTP 401)"
        head = "the wakes loop is behind: {} unread for two of its reads (11m: 2 × COS_POLL_S 330 s) or more; the stalest, "
        fix = ("; the loop reads and its reads fail: fix what the failure names (`gh auth status` shows a dead login, "
               "and a rate limit ends by itself) (load 3.0 on 12 cores)")
        self.task("cos-a", "t9", pr=never)
        self.prs({never: unread(10 * 60, 60, dead)}, {"o/r feat": pushed(5 * 60, 30, "x")})
        self.assertIsNone(self.lag(), "unread for 10 minutes: within two polls")
        # A doc out of the reads (a PR read no more, a branch no session pushed) and one with no dates count for nothing.
        self.prs({never: unread(12 * 60, 60, dead), gone: {"unread": unread(40 * 60, 5, "gone")["unread"]},
                  "https://github.com/o/r/pull/7": {"due": due, "unread": {"why": "undated"}},
                  "https://github.com/o/r/pull/6": {"due": due, "unread": "no entry"}},
                 {"o/r feat": pushed(5 * 60, 90, "x"), "o/r old": unread(40 * 60, 5, "no session")})
        self.assertEqual(self.lag(), head.format("1 open PR") + f"{never}, has gone unread for 12m; the loop's last "
                         f"failed read, of {never} 1m ago: {dead}" + fix)
        got = self.doctor("--alert")
        self.assertEqual((got.returncode, got.stderr, [i["key"] for i in self.inbox()]), (1, "", ["poller-lag"]))
        self.assertTrue(got.stdout.startswith("PROBLEM " + head.format("1 open PR")), got.stdout)
        self.assertEqual(len(self.problems(self.doctor())), 1, "plain cos doctor prints it too")
        # A branch counts as a PR does, and the cause, which is outside text, is shown escaped on the one line.
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}, never: unread(12 * 60, 5 * 60, dead)},
                 {"o/r feat": pushed(30 * 60, 2 * 60, "x\n\x1b[2J\u061c")})
        self.assertEqual(self.lag(), head.format("2 open PRs and 1 pushed branch") + f"{tree}, has gone unread for 30m; "
                         f"the loop's last failed read, of {tree} 2m ago: " + r'"x\n\u001b[2J\u061c"' + fix)
        # A PR read 22 minutes ago whose reads fail is late once, by its last read.
        self.prs({PR212: dict(unread(15 * 60, 14 * 60, "gh timed out after 60 s"), last=pr_read(PR212, 22 * 60))})
        self.assertEqual(self.lag(), head.format("1 open PR") + f"{PR212}, was read 22m ago; the loop's last failed "
                         f"read, of {PR212} 14m ago: gh timed out after 60 s; the loop is not reading them: look for its "
                         "lag or a stuck PR (`cos doctor`); with neither, `cos wakes` runs one pass and prints each read "
                         "or step that fails (load 3.0 on 12 cores)", "its last failed read is old too")
        self.assertIn("gh timed out after 60 s; the machine is overloaded (load 84.0 on 12 cores): ", self.lag(84.0))
        # A key whose name holds a format character is shown escaped too.
        odd = json.dumps(tree + "\u202e")
        self.prs({}, {"o/r feat\u202e": pushed(12 * 60, 60, "x")})
        self.assertIn(f"the stalest, {odd}, has gone unread for 12m; the loop's last failed read, of {odd} 1m ago: x; ",
                      self.lag())

    def test_an_open_tasks_pr_unread_for_two_polls_is_one_problem_filed_once_for_the_cos_chief(self):
        """A replay: each PR's last read 22 and 12 minutes ago, the loop's reads 330 s apart (COS_POLL_S's default)."""
        self.cos_chief()
        never = "https://github.com/o/r/pull/9"
        self.task("cos-b", "t212", pr=PR212)
        self.task("cos-b", "t7", pr=PR7)
        self.task("cos-a", "t9", pr=never)  # no PR row: not subscribed yet, which is no lag
        self.prs({PR212: {"last": pr_read(PR212, 5 * 60)}, PR7: {"last": pr_read(PR7, 60)}})
        self.assertEqual(self.doctor("--alert").stdout, "", "read 5 minutes ago: within two polls")
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}, PR7: {"last": pr_read(PR7, 12 * 60)}})
        lines = []
        for _ in range(2):  # the load in the line moves between runs; the key does not
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stderr), (1, ""))
            lines += got.stdout.splitlines()
        lag = (rf"^PROBLEM the wakes loop is behind: 2 open PRs unread for two of its reads \(11m: 2 × COS_POLL_S 330 s\) "
               rf"or more; the stalest, {re.escape(PR212)}, was read 22m ago; "
               r"(the machine is overloaded \(load [\d.]+ on \d+ cores\)|the loop is not reading them)")
        self.assertEqual(len(lines), 2)
        for line in lines + self.problems(self.doctor()):
            self.assertRegex(line, lag)
        [item] = self.inbox()
        self.assertEqual((item["key"], item["status"]), ("poller-lag", "open"))
        self.assertTrue(item["text"].startswith("FLAG from -/cos-doctor ")
                        and item["text"].endswith(": " + lines[0].removeprefix("PROBLEM ")), item["text"])
        self.assertEqual((self.pops(), self.alerted()), ([], ["poller-lag"]))
        (self.state / "machine.json").write_text(OLD_LAPTOP)
        self.assertRegex(self.doctor("--alert").stdout, lag, "every machine reads its own wakes.db")

    def test_a_flag_that_finds_no_cos_ledger_is_one_line_and_no_record_so_the_next_run_files_it(self):
        self.cos_chief()
        (self.state / "cos-cos").rename(self.dir / "cos-cos")
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}})
        got = self.doctor("--alert")
        self.assertTrue(got.stdout.startswith("PROBLEM the wakes loop is behind: "), got.stdout)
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
        """LEDGER_DIR names the state root the ledgers are read from (claim.state_root), over COS_STATE: cos flag files
        under that root too, not under COS_STATE's, while wakes.db stays the machine's, under COS_STATE."""
        self.cos_chief()
        self.task("cos-b", "t212", pr=PR212)
        elsewhere = self.dir / "elsewhere"
        elsewhere.mkdir()
        with state_root(elsewhere), wakes.write() as tx:
            tx.put("PR", PR212, {"last": pr_read(PR212, 22 * 60)})
        self.env.update(LEDGER_DIR=str(self.state / "cos-b"), COS_STATE=str(elsewhere))
        got = self.doctor("--alert")
        self.assertEqual(got.stderr, "")
        self.env["COS_STATE"] = str(self.state)
        self.assertEqual([i["key"] for i in self.inbox()], ["poller-lag"])
        self.assertFalse((self.state / "wakes.db").exists(), "the doctor read wakes.db under COS_STATE alone")

    def test_the_poller_lag_problem_says_whether_the_load_explains_it(self):
        self.real_ledger()
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}})
        for load, why in ((84.0, "the machine is overloaded (load 84.0 on 12 cores): reads queue behind it; shed load "
                                 "(fewer leads or checks) first; reads still behind once load is under the cores are the "
                                 "loop's: look for its lag or a stuck PR (`cos doctor`)"),
                          (3.0, "the loop is not reading them: look for its lag or a stuck PR (`cos doctor`); with "
                                "neither, `cos wakes` runs one pass and prints each read or step that fails (load 3.0 on "
                                "12 cores)")):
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
                         ["PROBLEM the wakes loop is behind"], "a read 12 minutes old: the loop's lag, not a stuck PR")
        flagged(40 * 60)
        want = (f"PROBLEM PR {PR212} (t212) is flagged conflict with no push for 40m, past its bound of 37m (2 "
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

    def test_a_wakes_db_that_does_not_read_keeps_the_poller_and_stuck_keys_so_an_answered_item_is_not_filed_again(self):
        """The chief answered the lag's item; wakes.db does not read for one run, then the lag still stands."""
        self.cos_chief()
        self.task("cos-b", "t212", pr=PR212)
        self.prs({PR212: {"last": pr_read(PR212, 22 * 60)}})
        self.doctor("--alert")
        [item] = self.inbox()
        got = cos(["ledger", "answer", str(item["n"]), "shed load"],
                  env=dict(self.env, LEDGER_DIR=str(self.state / "cos-cos")))
        self.assertEqual(got.returncode, 0, got.stderr)
        db, aside = self.state / "wakes.db", self.state / "wakes.db.aside"
        db.rename(aside)
        db.mkdir()
        self.assertRegex(self.doctor("--alert").stdout, r"\APROBLEM wakes.db does not read [^\n]+\n\Z")
        self.assertIn("poller-lag", self.alerted(), "an unread lag is no cleared lag")
        db.rmdir()
        aside.rename(db)
        got = self.doctor("--alert")
        self.assertTrue(got.stdout.startswith("PROBLEM the wakes loop is behind: ") and not got.stderr, got)
        self.assertEqual(self.inbox(), [], "no item open again: the inbox lists open items only")

    def test_a_fresh_pass_with_nothing_past_due_is_healthy_and_a_late_one_while_reads_wait_is_one_loop_lag(self):
        self.booted(13 * 60)
        self.prs({PR7: {"due": time.time() + 300}})
        got = cos(["wakes"], argv0=self.bin / "cos", env=self.env)  # one pass: no read due yet; its start and end stamped
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "", ""))
        stamp = stored(self.state)[("Loop", "pass")]
        self.assertLess(abs(stamp["at"] - time.time()), 60)
        self.assertTrue(stamp["at"] - 60 < stamp["start"] <= stamp["at"], stamp)
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (0, []), got.stdout)
        self.assertEqual(self.doctor("--alert").stdout, "")
        with state_root(self.state):  # a pushed branch with no PR yet waits on a read too
            wakes.push("o/r", "feat", {"conv": "claude-code:x", "address": "me/x", "via": "push",
                                       "push": {"sha": "a" * 40, "at": int(time.time())}})
        lag = ("PROBLEM the wakes loop finished no pass for 2 x COS_POLL_S (11m; {}) while 2 PR or branch reads wait, so "
               "no wake goes out here: `cos wakes` runs one pass and prints why it stops; `cos serve` runs it each "
               f"minute, and {KICK} restarts it")
        self.passed(12 * 60 + 5)
        for _ in range(2):
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stdout, got.stderr), (1, lag.format("its last 12m ago") + "\n", ""))
        self.assertEqual((self.pops(), self.alerted()), (["cos doctor: " + lag.format("its last 12m ago")[8:]], ["loop-lag"]))
        self.passed(None)
        self.started(12 * 60 + 5)
        self.assertEqual(self.problems(self.doctor()), [lag.format("none yet")])
        seed(self.state, {("PR", PR7): {}, ("Branch", "o/r feat"): {}})
        self.assertEqual((self.doctor("--alert").stdout, self.alerted()), ("", []), "no read waits: no lag")

    def test_a_sleep_or_a_cos_serve_start_since_the_last_pass_is_no_lag_or_stuck_pr_before_the_next_pass(self):
        self.booted(13 * 60)
        # The last pass two hours ago by the wall, its PR's next read due five minutes after it.
        self.prs({PR7: {"due": time.time() - 2 * 3600 + 300}})
        self.passed(30, asleep=2 * 3600 - 30)  # the machine slept since: 30 s awake
        self.started(4 * 3600)
        self.assertEqual(self.problems(self.doctor()), [], "a sleep is no lag, nor its read a stuck one")
        self.passed(2 * 3600)  # cos serve was down, awake, since its last pass, then started 30 s ago
        self.started(30)
        self.assertEqual(self.problems(self.doctor()), [], "a cos serve start counts as a pass")
        self.passed(None)  # no pass yet, as at the first install
        self.assertEqual(self.problems(self.doctor()), [], "no pass yet, cos serve started 30 s ago")
        self.started(12 * 60 + 5)
        self.assertEqual([p.split(" (")[0] for p in self.problems(self.doctor())],
                         ["PROBLEM the wakes loop finished no pass for 2 x COS_POLL_S"], "past the bound it lags")

    def test_a_pr_whose_ack_timer_is_far_past_due_while_the_loop_passes_is_one_loop_stuck_problem(self):
        self.booted(13 * 60)
        key = "loop-stuck:" + hashlib.sha256(f"PR {PR7}".encode()).hexdigest()[:16]

        def timer(phase, ago_s):
            """PR 7, its next read a minute off and its wake's phase timer due ago_s seconds ago."""
            self.prs({PR7: {"due": time.time() + 60, "pending": {"key": "c" * 40 + "/conflict", "to": "claude-code:x",
                                                                 "phase": phase, "due": time.time() - ago_s}}})
        stuck = ("PROBLEM PR {}: its {} timer was due 13m ago while the wakes loop passes, so a step of it fails each "
                 "pass: `cos wakes` prints it, and `cos serve` logs it to ~/.local/state/cos/cos-launchd.log")
        self.passed(30)
        timer("delivered", 5 * 60)
        self.assertEqual(self.problems(self.doctor()), [], "5 minutes past due: within 2 x COS_POLL_S")
        timer("delivered", 13 * 60 + 5)
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (1, [stuck.format(PR7, "ack")]), got.stdout)
        for _ in range(2):
            self.assertEqual(self.doctor("--alert").stdout, stuck.format(PR7, "ack") + "\n")
        self.assertEqual((self.pops(), self.alerted()), (["cos doctor: " + stuck.format(PR7, "ack")[8:]], [key]))
        timer("retry", 13 * 60 + 5)
        self.assertEqual(self.problems(self.doctor()), [stuck.format(PR7, "retry")])
        # A branch key is outside text: one with a control or format character is shown escaped on the one line.
        self.prs({}, {"o/r feat\x1b[2J\u061c": {"subscribers": [{"conv": "claude-code:x"}], "due": time.time() - 13 * 60}})
        self.assertEqual(self.problems(self.doctor()), [stuck.format(PR7, "ack").replace(
            f"PR {PR7}: its ack timer", 'Branch "o/r feat\\u001b[2J\\u061c": its next read')])
        self.passed(12 * 60 + 5)
        self.assertEqual([p.split(" (")[0] for p in self.problems(self.doctor())],
                         ["PROBLEM the wakes loop finished no pass for 2 x COS_POLL_S"], "no pass: its lag, not a stuck PR")

    def test_an_ended_prs_overdue_close_or_unsent_end_notice_is_work_the_loop_owes(self):
        self.booted(13 * 60)
        """An ended PR has no next read: its close, or an end notice it has not sent, is what a late or stuck loop
        leaves undone; a missed wake's pop-up, owed at 0, leaves its PR's next read to count."""
        key = "loop-stuck:" + hashlib.sha256(f"PR {PR7}".encode()).hexdigest()[:16]
        close = {"told": "t", "notice": "delivered", "by": time.time() - 2940, "due": time.time() - 2940, "try": 1,
                 "busy": 0}
        self.prs({PR7: {"ended": {"at": "t"}, "sessions": {"claude-code:x": {"close": close}}}})
        self.passed(3000)
        self.assertEqual([p.split(" (")[0] for p in self.problems(self.doctor())],
                         ["PROBLEM the wakes loop finished no pass for 2 x COS_POLL_S"])
        self.passed(30)
        got = self.doctor("--alert")
        self.assertEqual((got.stdout.split(" was due")[0], self.alerted()), (f"PROBLEM PR {PR7}: its close", [key]))
        self.prs({PR7: {"telling": {"claude-code:x": wakes.iso(time.time() - 15 * 60)}}})
        self.assertEqual([p.split(" was due")[0] for p in self.problems(self.doctor())],
                         [f"PROBLEM PR {PR7}: its end notice"])
        # A missed wake's pop-up, owed at 0, hides no stuck read of its PR.
        offline = dict(wakes.subscriber({"conv": "claude-code:x"}, "t"), status="offline")
        self.prs({PR7: {"due": time.time() - 15 * 60, "subscribers": [offline],
                        "missed": {"key": "aaaaaaa1/ci-failed/x", "packet": "p"}}})
        self.assertEqual([p.split(" was due")[0] for p in self.problems(self.doctor())],
                         [f"PROBLEM PR {PR7}: its next read"])

    def test_a_read_due_after_the_last_pass_began_is_not_stuck_however_long_that_pass_took(self):
        """A pass of slow deliveries ends 14 minutes after it began, and the read it took as it began is next due a
        minute after its start: that pass ran it, so it is not stuck; one due 13 minutes before the start is."""
        self.passed(30, took=14 * 60)
        began = time.time() - 30 - 14 * 60
        self.prs({PR7: {"due": began + 60}})
        self.assertEqual(self.problems(self.doctor()), [])
        self.prs({PR7: {"due": began - 13 * 60}})
        self.assertEqual([p.split(" was due")[0] for p in self.problems(self.doctor())], [f"PROBLEM PR {PR7}: its next read"])

    def test_a_reject_another_process_holds_the_send_lock_of_is_not_stuck_and_its_prs_read_still_counts(self):
        """A cos decide holds the reject's send lock while it sends, however long that takes, and the pass leaves the
        reject to it: no stuck step, while the PR's own overdue read, newer than the reject's deadline, still is."""
        row = {"sha": "h1", "verdict": "reject", "reason": "split it", "told": None,
               "at": wakes.iso(time.time() - wakes.CLAIM_S - 30 * 60)}
        self.passed(30)
        self.prs({PR7: {"due": time.time() - 15 * 60, "decisions": [row]}})
        self.assertEqual([p.split(" was due")[0] for p in self.problems(self.doctor())], [f"PROBLEM PR {PR7}: its rejection"])
        with state_root(self.state), wakes.sending(PR7, "decisions", row):
            self.assertEqual([p.split(" was due")[0] for p in self.problems(self.doctor())],
                             [f"PROBLEM PR {PR7}: its next read"])
        self.assertEqual([p.split(" was due")[0] for p in self.problems(self.doctor())],
                         [f"PROBLEM PR {PR7}: its rejection"], "a lock nobody holds leaves it stuck")

    def test_a_read_due_at_0_hides_no_overdue_end_notice_of_its_pr(self):
        key = "loop-stuck:" + hashlib.sha256(f"PR {PR7}".encode()).hexdigest()[:16]
        self.passed(30)
        self.prs({PR7: {"due": 0, "telling": {"claude-code:x": wakes.iso(time.time() - 1000)}}})
        got = self.doctor("--alert")
        self.assertEqual((got.stdout.split(" was due")[0], self.alerted()), (f"PROBLEM PR {PR7}: its end notice", [key]))

    def test_a_pr_subscribed_since_the_last_pass_is_not_stuck(self):
        """cos watch, or a push, leaves a PR for the next pass to read: until that pass it is not stuck."""
        self.passed(30)
        with state_root(self.state):
            wakes.subscribe(PR7, {"conv": "claude-code:x", "address": "me/x", "via": "watch"})
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (0, []), got.stdout)

    def test_a_wakes_db_that_does_not_read_is_one_problem_popped_up_once_and_again_after_it_clears(self):
        db = self.state / "wakes.db"
        db.mkdir()
        want = (f"PROBLEM wakes.db does not read ({db}: unable to open database file), so no wake goes out here and each "
                "hook logs its write to .sessions/hook.log; `cos wakes` runs one pass and names the cause")
        got = self.doctor()
        self.assertEqual((got.returncode, self.problems(got)), (1, [want]), got.stdout)
        first = self.doctor("--alert")
        self.assertEqual((first.returncode, first.stdout, first.stderr), (1, want + "\n", ""))
        self.assertEqual((self.pops(), self.alerted()), (["cos doctor: " + want[8:]], ["wakes"]))
        again = self.doctor("--alert")
        self.assertEqual((again.returncode, again.stdout, again.stderr), (1, first.stdout, ""))
        self.assertEqual(len(self.pops()), 1, "a problem that persists pops up once")
        db.rmdir()
        cleared = self.doctor("--alert")
        self.assertEqual((cleared.returncode, cleared.stdout, cleared.stderr), (0, "", ""))
        self.assertEqual(self.alerted(), [])
        db.unlink(missing_ok=True)  # whatever the cleared run left there
        db.mkdir()
        self.assertEqual(self.doctor("--alert").returncode, 1)
        self.assertEqual(len(self.pops()), 2, "a problem that cleared and came back pops up again")

    def test_a_wakes_db_that_does_not_read_keeps_the_loop_keys_so_a_stuck_pr_pops_up_once(self):
        self.passed(30)
        self.prs({PR7: {"due": time.time() + 60, "pending": {"key": "k", "to": "claude-code:x", "phase": "delivered",
                                                             "due": time.time() - 15 * 60}}})
        self.doctor("--alert")
        [stuck] = self.alerted()
        self.assertTrue(stuck.startswith("loop-stuck:"), stuck)
        db, aside = self.state / "wakes.db", self.state / "wakes.db.aside"
        db.rename(aside)
        db.mkdir()
        self.assertRegex(self.doctor("--alert").stdout, r"\APROBLEM wakes.db does not read [^\n]+\n\Z")
        self.assertEqual(self.alerted(), [stuck, "wakes"], "an unread stuck PR is no cleared one")
        db.rmdir()
        aside.rename(db)
        got = self.doctor("--alert")
        self.assertTrue(got.stdout.startswith(f"PROBLEM PR {PR7}: its ack timer was due "), got.stdout)
        self.assertEqual((len(self.pops()), self.alerted()), (2, [stuck]), "the stuck PR and the unread file, once each")

    def test_doctor_on_a_machine_with_no_wakes_db_makes_none(self):
        # Plain doctor writes nothing; --alert writes only its record, beside its lock, and the items it files.
        for args in ((), ("--alert",)):
            self.doctor(*args)
            self.assertFalse((self.state / "wakes.db").exists(), args)

    def test_healthy(self):
        pkg = cli.PKG / "bin"
        self.ps.write_text(f"   11 ?? bash {pkg}/cos-start a\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertNotIn("com.0xjgv.cos-heartbeat", got.stdout)
        for want in (f"cos {__version__}", f"ledger: {self.bin}/ledger", "s1r 0.3.0", "gh accounts: alice, bob",
                     "launchd com.0xjgv.cos-doctor: loaded", "launchd com.0xjgv.cos: loaded",
                     "rex: ", "reason-network: ", f"cos: {self.bin}/cos", "lead: resolves on claude:opus:high",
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
            "PROBLEM lead on claude:opus:high: the lead needs the Claude Code plugin pstack@cursor-plugins: claude "
            "plugin install pstack@cursor-plugins; every `cos start` that runs it without --harness refuses",
            f"PROBLEM account {config}: no pstack@cursor-plugins plugin, so `cos start` refuses a Claude lead there; "
            f"run `CLAUDE_CONFIG_DIR={shlex.quote(str(config))} claude plugin install pstack@cursor-plugins`"]), got.stdout)
        self.assertRegex(got.stdout, r"(?m)^lead on codex: cannot read installed Codex plugins.* \(unavailable here\)$")
        self.pstack(config)
        got = self.doctor()
        self.assertEqual(self.problems(got), [])
        for want in ("lead: resolves on claude:opus:high",
                     f"lead: skills_on names no skill in {config}/skills: blast-radius, benchmark-checklist"):
            self.assertIn(want, got.stdout)
        # leads.json: `*` is the default the line above resolves; a repo's entry the limits refuse is a problem.
        leads = self.home / ".config/cos/leads.json"
        leads.parent.mkdir(parents=True, exist_ok=True)
        # A repo's entry is resolved as its launch would be: the limits, and its kind's plugins (a Codex one here).
        leads.write_text('{"version": 1, "harness": {"o/r": "claude:fable:max", "o/s": "codex:gpt-6.2-sol:high", '
                         '"*": "claude:haiku:low"}}')
        got = self.doctor()
        self.assertIn("lead: resolves on claude:haiku:low", got.stdout)
        problems = self.problems(got)
        self.assertEqual(len(problems), 2, got.stdout)
        self.assertRegex(problems[0], r"^PROBLEM leads.json o/r: claude-fable-5-2 at effort max is over the "
                                      r"limits .*; every `cos start` in its repos without --harness refuses$")
        self.assertRegex(problems[1], r"^PROBLEM leads.json o/s: cannot read installed Codex plugins.*; every `cos "
                                      r"start` in its repos without --harness refuses$")
        leads.write_text("{")
        self.assertRegex(self.problems(self.doctor())[0], r"^PROBLEM leads.json: cannot read the lead harnesses in ")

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
            "PROBLEM lead on claude:opus:high: the lead needs the Claude Code plugin pstack@cursor-plugins: claude "
            "plugin install pstack@cursor-plugins; every `cos start` that runs it without --harness refuses",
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
        (self.state / "machine.json").write_text(MACHINE[:-1] + ', "stop_gate": "block"}')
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
        (self.state / "machine.json").write_text(MACHINE[:-1] + ', "auto_watchdog": "off", "auto_promises": "off"}')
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

    def test_doctor_lists_each_inbox_item_whose_ring_is_pending_and_a_ledger_it_cannot_read(self):
        self.real_ledger()

        def event(n, at, kind="ask", **more):  # by default lead-a's `cos tell` item #n, filed at seconds ago
            return json.dumps({"seq": n, "v": 3, "at": iso(at), "actor": "lead-a", "kind": kind, **(
                {"task": None, "to": "driver", "text": f"lead-a: DONE: {n}", "options": []} if kind == "ask" else {}),
                **more}) + "\n"
        # cos-a: #1 pending; #2 filed with no ring; #3 rung; #4 answered while pending. cos-b's log is no ledger's.
        (self.state / "cos-a/events.jsonl").write_text(
            event(1, 3 * 3600, ring=True) + event(2, 600) + event(3, 600, ring=True) + event(4, 600, ring=True)
            + event(5, 60, "rung", item=3) + event(6, 60, "answer", item=4, text="seen"))
        (self.state / "cos-b/events.jsonl").write_text("not json\n")
        got = self.doctor()
        corrupt = json.dumps({"error": "corrupt_log", "message": f"{self.state}/cos-b/events.jsonl: malformed line 1"})
        self.assertEqual([line for line in got.stdout.splitlines() if line.startswith("cos-")],
                         ["cos-a: inbox #1 not rung yet (filed 3h ago)", f"cos-b: ledger inbox failed: {corrupt}"])
        self.assertEqual(self.problems(got), [], got.stdout)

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
        for label in ("cos", "cos-doctor"):
            self.assertIn(f"launchd com.0xjgv.{label}: loaded (system)", got.stdout)
        hint = ("PROBLEM launchd com.0xjgv.{0}: loaded as a LaunchDaemon, but cos no longer ships it; as an admin, run "
                "`sudo launchctl bootout system/com.0xjgv.{0}` and remove /Library/LaunchDaemons/com.0xjgv.{0}.plist")
        self.assertEqual(self.problems(got), [hint.format("cos-durable"), (
            "PROBLEM launchd com.0xjgv.restate-server: loaded as a LaunchDaemon, but cos no longer ships it; wakes.db "
            "holds no import of its state; run `python3 scripts/restate_cutover.py` from a cos checkout, then "
            "`cos install-launchd --refresh`")], got.stdout)
        seed(self.state, {("Cutover", "restate"): {"prs": 1}})  # its state imported: it may go
        self.assertEqual(self.problems(self.doctor()), [hint.format("cos-durable"), hint.format("restate-server")])

    def test_a_launch_daemon_that_differs_from_the_staged_one_is_a_problem(self):
        stub(self.bin, "launchctl", 'case $2 in system/com.0xjgv.cos|system/com.0xjgv.cos-doctor) echo loaded;; '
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

    def test_no_machine_checks_restate_whatever_its_machine_json_names_as_orchestrator(self):
        for machine in (OLD_MINI, OLD_LAPTOP, MACHINE):
            (self.state / "machine.json").write_text(machine)
            got = self.doctor()
            self.assertEqual((got.returncode, self.problems(got)), (0, []), got.stdout)
            self.assertIn("launchd com.0xjgv.cos: loaded\n", got.stdout)
            # The checkout and temp dir paths doctor prints may contain the words; no check line may.
            shown = got.stdout.replace(str(ROOT), "").replace(str(self.dir), "").lower()
            self.assertNotIn("restate", shown)
            self.assertNotIn("orchestrator", shown)
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stdout, self.pops()), (0, "", []))
        for label in ("cos-teammates", "restate-server"):
            (self.dir / f"com.0xjgv.{label}-loaded").touch()
        self.assertEqual(self.problems(self.doctor()), [
            f"PROBLEM launchd com.0xjgv.{label}: loaded, but cos no longer ships it; run `cos install-launchd --refresh`"
            for label in ("cos-teammates", "restate-server")])

    def problems(self, got):
        return [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]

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
        (self.bin / "ledger").unlink()
        (self.home / ".reason/bin/reason-network").unlink()
        stub(self.bin, "gh", "exit 1")
        (self.dir / "unloaded").touch()
        got = self.doctor()
        self.assertEqual(got.returncode, 1)
        problems = [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]
        self.assertEqual(len(problems), 8, got.stdout)
        for want in (f"ledger: not on PATH, not this install's {os.path.realpath(self.tool / 'ledger')}",
                     "gh accounts: none",
                     "launchd com.0xjgv.cos-heartbeat: loaded, but cos no longer ships it; "
                     "run `cos install-launchd --refresh`",
                     "launchd com.0xjgv.cos: not loaded", "launchd com.0xjgv.cos-doctor: not loaded",
                     "rex: not on PATH", "reason-network: missing",
                     f"cos: {other}/cos, not the installed cos {os.path.realpath(self.tool / 'cos')}"):
            self.assertTrue(any(want in p for p in problems), want)

    def test_reads_only(self):
        self.passed(30)
        self.prs({PR212: {"last": pr_read(PR212, 60), "due": time.time() + 60}})

        def files():
            return {p: p.read_bytes() if p.is_file() else None for p in self.dir.rglob("*")}

        before = files()
        self.doctor()
        self.assertEqual(files(), before)

    def test_alert_sends_a_failed_pop_up_again_next_run(self):
        (self.state / "wakes.db").mkdir()
        (self.logs / "send-fails").touch()
        got = self.doctor("--alert")
        self.assertEqual(got.returncode, 1)
        self.assertEqual(got.stderr, "cos doctor --alert: no pop-up for wakes; the next run tries again\n")
        self.assertIsNone(self.alerted())
        (self.logs / "send-fails").unlink()
        who = (self.logs / "who.json").read_text()
        (self.logs / "who.json").unlink()  # who fails, so there is nobody to send to
        self.assertIn("no pop-up for wakes", self.doctor("--alert").stderr)
        self.assertIsNone(self.alerted())
        (self.logs / "who.json").write_text(who)
        self.assertEqual(self.doctor("--alert").stderr, "")
        self.assertEqual(self.alerted(), ["wakes"])
        calls = (self.logs / "reason.log").read_text().splitlines()
        self.assertEqual([call.split()[0] for call in calls], ["who", "send", "who", "who", "send"])

    def test_alert_pops_up_to_the_person_machine_json_names_as_notify(self):
        (self.state / "machine.json").write_text('{"reason": "mini", "person": "mini-person", "notify": "the-phone"}')
        (self.state / "wakes.db").mkdir()
        self.assertEqual(self.doctor("--alert").returncode, 1)
        calls = (self.logs / "reason.log").read_text().splitlines()
        self.assertEqual([call.split()[:3] for call in calls], [["send", "--notify", "the-phone/cos-actions"]])

    def test_alert_writes_only_its_record_and_calls_no_gh_or_launchctl(self):
        self.booted(13 * 60)
        stub(self.bin, "gh", f'echo "$*" >>"{self.logs}/gh.log"')
        stub(self.bin, "launchctl", f'echo "$*" >>"{self.logs}/launchctl.log"')
        self.passed(12 * 60)  # a problem read from wakes.db: the loop late while PR 7 waits on a read
        self.prs({PR7: {"due": time.time() + 60}})

        def files():
            return {p: p.read_bytes() if p.is_file() else None for p in self.dir.rglob("*")}

        before = files()
        self.assertEqual(self.doctor("--alert").returncode, 1)
        after, record, lock = files(), self.state / ".doctor-alerted.json", self.state / ".doctor-alerted.lock"
        self.assertEqual(set(after) - set(before), {record, lock})
        self.assertEqual({p: body for p, body in after.items() if p not in (record, lock)}, before)
        self.assertEqual(sorted(p.name for p in self.logs.iterdir()), ["reason.log", "who.json"])
        self.assertEqual(self.alerted(), ["loop-lag"])

    def test_two_alert_runs_at_once_pop_a_problem_up_once(self):
        (self.state / "wakes.db").mkdir()
        (self.logs / "slow-send").touch()  # without the lock, both read the record before either writes it
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            got = list(pool.map(lambda _: self.doctor("--alert"), range(2)))
        self.assertEqual([g.returncode for g in got], [1, 1])
        self.assertEqual((len(self.pops()), self.alerted()), (1, ["wakes"]))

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
        (self.state / "wakes.db").mkdir()
        self.state.chmod(0o555)
        self.addCleanup(self.state.chmod, 0o755)
        got = self.doctor("--alert")
        self.assertEqual(got.returncode, 1, got.stderr)
        self.assertRegex(got.stdout, r"\APROBLEM wakes.db does not read [^\n]+\n\Z")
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

    def test_no_cos_actions_listener_is_a_problem_popped_up_and_a_machine_json_needs_no_orchestrator(self):
        no_listener = ("PROBLEM no `reason-network listen --as cos-actions` runs here, so a pop-up another machine sends "
                       "here does not land: `cos serve` runs it; `cos install-launchd` loads its job, and `launchctl "
                       f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos` restarts it")
        for setup in (lambda: (self.state / "machine.json").unlink(),
                      lambda: (self.state / "machine.json").write_text('{"reason": "mini", "orchestrator": null}')):
            setup()
            got = self.doctor()
            self.assertEqual((got.returncode, self.problems(got)), (0, []), got.stdout)
            (self.dir / "no-listener").touch()
            got = self.doctor()
            self.assertEqual((got.returncode, self.problems(got)), (1, [no_listener]), got.stdout)
            (self.dir / "no-listener").unlink()
        (self.dir / "no-listener").touch()
        for _ in range(2):
            got = self.doctor("--alert")
            self.assertEqual((got.returncode, got.stdout), (1, f"{no_listener}\n"))
        self.assertEqual((self.pops(), self.alerted()), (["cos doctor: " + no_listener[8:]], ["cos-actions"]))
        (self.dir / "no-listener").unlink()
        self.assertEqual((self.doctor("--alert").stdout, self.alerted()), ("", []))

    def test_bad_options_print_the_usage(self):
        for args in (["--bogus"], ["--alert", "x"]):
            got = self.doctor(*args)
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)
            self.assertIn("usage: cos doctor [--alert]", got.stderr)


@unittest.skipUnless(platform.system() == "Darwin", "launchd is macOS only")
class LaunchdTests(unittest.TestCase):
    SERVE = "cos serve: the wakes loop, the host, doctor and minute loops"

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
             f'[ "$1" = bootstrap ] && [ -e "{root}/bootstrap-fails" ] && case $3 in *cos-doctor*) exit 5;; esac\n'
             f'[ "$1" = bootout ] && [ -e "{root}/bootout-fails" ] && exit 5\n'
             f'[ "$1" = print ] || exit 0\n'
             f'[ -e "{root}/print-fails" ] && case $2 in *restate-server) echo "Bad request." >&2; exit 5;; esac\n'
             f'[ -e "{root}/print-fails-${{2##*/}}" ] && {{ echo "Bad request." >&2; exit 5; }}\n'
             f'case $2 in gui/*/*|system/*) ;; *) [ -e "{root}/gui" ]; exit;; esac\n'
             f'grep -qx "${{2##*/}}" "{root}/loaded.txt" 2>/dev/null || exit 113\n'
             f'cat "{root}/pid-${{2##*/}}" 2>/dev/null; exit 0')
        # restate-server on PATH and its ingress in the shell, as on a machine that ran it: no job takes either.
        stub(root / "bin", "restate-server", "exit 0")
        self.env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin",
                        REX_SERVER="unix:///rex/server.sock", COS_RESTATE_INGRESS="http://mini.ts.net:18080",
                        COS_STATE=str(root / "state"))
        self.agents, self.daemons, self.boot = root / "home/Library/LaunchAgents", root / "daemons", root / "state/boot"
        (root / "state/machine.json").write_text(OLD_MINI)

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

    def test_launchd_job_reads_no_such_domain_as_no_job_and_any_other_exit_as_unknown(self):
        # 112: no such domain, as a gui domain with no screen login; 113: no such job.
        for code, want in ((0, True), (112, None), (113, None),
                           (5, "`launchctl print gui/501/x` exited 5 (Could not find it.)")):
            stub(self.root / "bin", "launchctl", f'echo "Could not find it." >&2; exit {code}')
            with mock.patch.dict(os.environ, PATH=f"{self.root / 'bin'}:/usr/bin:/bin"):
                self.assertEqual(cli._launchd_job("gui/501", "x"), want, code)

    def test_every_machine_gets_cos_serve_and_its_doctor_and_no_restate_server(self):
        root, uid = self.root, os.getuid()
        got = self.install()
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        serve, doctor = self.agents / "com.0xjgv.cos.plist", self.agents / "com.0xjgv.cos-doctor.plist"
        self.assertEqual(sorted(p.name for p in self.agents.iterdir()), [doctor.name, serve.name])
        self.assertEqual(got.stdout, f"Loaded {doctor} ({DOCTOR_JOB})\nLoaded {serve} ({self.SERVE})\n")
        serve_text, doctor_text = serve.read_text(), doctor.read_text()
        self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>serve</string>\n  </array>", serve_text)
        self.assertIn(f"<key>PATH</key>\n    <string>{root / 'bin'}:/usr/bin:/bin</string>", serve_text)
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex/server.sock</string>", serve_text)
        self.assertEqual(serve_text.count(f"<string>{root}/home/.local/state/cos/cos-launchd.log</string>"), 2)
        self.assertIn("<key>KeepAlive</key>\n  <true/>", serve_text)
        self.assert_job(serve_text, serve)
        # The observer: a fresh process each 15 minutes, never kept alive, so a hung cos serve cannot hang it too.
        self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>doctor</string>\n    <string>--alert</string>\n"
                      "  </array>", doctor_text)
        self.assertIn("<key>StartInterval</key>\n  <integer>900</integer>", doctor_text)
        self.assertNotIn("<key>KeepAlive</key>", doctor_text)
        self.assertNotIn("<key>RunAtLoad</key>", doctor_text)
        for key, value in (("PATH", f"{root / 'bin'}:/usr/bin:/bin"), ("REX_SERVER", "unix:///rex/server.sock")):
            self.assertIn(f"<key>{key}</key>\n    <string>{value}</string>", doctor_text)
        self.assertEqual(doctor_text.count(f"<string>{root}/home/.local/state/cos/doctor-launchd.log</string>"), 2)
        self.assert_job(doctor_text, doctor)
        for text in (serve_text, doctor_text):
            self.assertNotIn("RESTATE", text)
            self.assertNotIn("--host-only", text)
        self.assertFalse((root / "state/.restate").exists())
        self.assertTrue((root / "home/.local/state/cos").is_dir())
        self.assertEqual(self.calls(), [f"print gui/{uid}",
                                        f"print-disabled gui/{uid}", f"print gui/{uid}/com.0xjgv.cos-doctor",
                                        f"bootout gui/{uid} {doctor}", f"bootstrap gui/{uid} {doctor}",
                                        f"print-disabled gui/{uid}", f"print gui/{uid}/com.0xjgv.cos",
                                        f"bootout gui/{uid} {serve}", f"bootstrap gui/{uid} {serve}"])
        # The role an old machine.json named is gone: another machine's, or none, gets the same two jobs.
        jobs = {p: p.read_bytes() for p in self.agents.iterdir()}
        for machine in (OLD_LAPTOP, '{"reason": "air"}', None):
            if machine:
                (root / "state/machine.json").write_text(machine)
            else:
                (root / "state/machine.json").unlink()
            got = self.install()
            self.assertEqual((got.returncode, got.stderr), (0, ""), machine)
            self.assertEqual({p: p.read_bytes() for p in self.agents.iterdir()}, jobs, machine)
        self.assertEqual(self.install("--bogus").returncode, 2)

    def test_a_loaded_job_with_the_same_file_keeps_running_and_a_refresh_restarts_cos_serve_at_once(self):
        self.assertEqual(self.install().returncode, 0)
        self.loaded("cos-doctor", "cos")
        for args, unchanged in (([], 2), (["--refresh"], 1)):
            got = self.install(*args)
            self.assertEqual((got.returncode, got.stderr), (0, ""))
            self.assertEqual(got.stdout.count("Unchanged "), unchanged, got.stdout)
        self.assertIn(f"Restarted {self.agents}/com.0xjgv.cos.plist ({self.SERVE})", got.stdout)
        self.assertEqual([c for c in self.calls() if "boot" in c or "kickstart" in c],
                         [f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos"])
        self.loaded("cos-doctor")
        got = self.install("--refresh")
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)
        self.assertIn(f"Unchanged {self.agents}/com.0xjgv.cos-doctor.plist", got.stdout)

    def test_a_disabled_job_is_skipped_and_a_failed_one_does_not_stop_the_next(self):
        (self.root / "disabled.txt").write_text('\t\t"com.0xjgv.cos-doctor" => disabled\n')
        got = self.install()
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("Skipped com.0xjgv.cos-doctor: disabled in launchd", got.stdout)
        self.assertFalse(any("bootstrap" in c and "cos-doctor" in c for c in self.calls()))
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)
        (self.root / "disabled.txt").unlink()
        (self.root / "bootstrap-fails").touch()
        (self.agents / "com.0xjgv.cos.plist").write_text("changed")
        got = self.install()
        self.assertEqual(got.returncode, 1)
        self.assertIn("com.0xjgv.cos-doctor.plist failed", got.stderr)
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)

    def test_refresh_removes_the_retired_jobs_restate_servers_too_and_installs_cos_serve(self):
        cos_path, uid = str(self.root / "tools/cos"), os.getuid()
        shell_env = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "REX_SERVER": "unix:///rex",
                     "COS_RESTATE_INGRESS": "http://mini:18080"}
        retired = [self.old_job(self.agents, "distill", ["/bin/bash", "-lc", f"exec '{cos_path}' distill"],
                                {"PATH": "/usr/bin:/bin"}),
                   self.old_job(self.agents, "cos-heartbeat", [cos_path, "heartbeat", "--once", "--all"], shell_env),
                   self.old_job(self.agents, "cos-durable", [cos_path, "durable", "serve"], {"PATH": shell_env["PATH"]}),
                   self.old_job(self.agents, "cos-old", [cos_path, "old"]),
                   # It runs no cos, and goes as a retired label's job; its state dir stays.
                   self.old_job(self.agents, "restate-server", ["/opt/homebrew/bin/restate-server", "--no-logo"],
                                {"RESTATE_BASE_DIR": f"{self.root}/state/.restate"})]
        (self.root / "state/.restate/db").mkdir(parents=True)
        self.loaded("restate-server")
        seed(self.root / "state", {("Cutover", "restate"): {"prs": 1}})
        other = self.old_job(self.agents, "ssh-keys", ["/usr/bin/ssh-add"])
        # A retired label's job another install runs is that install's to retire.
        theirs = self.old_job(self.agents, "cos-teammates", [str(self.root / "other/cos"), "teammate", "host"], shell_env)
        doctor = self.old_job(self.agents, "cos-doctor", [cos_path, "doctor", "--alert"], shell_env)
        shell = dict(self.env, PATH=f"{self.root / 'bin'}:/usr/bin:/bin:/lead/shims", REX_SERVER="unix:///elsewhere",
                     COS_RESTATE_INGRESS="http://127.0.0.1:18080")
        got = self.install("--refresh", env=shell)
        self.assertEqual(got.returncode, 0, got.stderr)
        for job in retired:
            self.assertFalse(job.exists(), job)
            self.assertIn(f"Removed {job}: cos no longer ships it", got.stdout)
        self.assertTrue(other.exists() and theirs.exists())
        self.assertNotIn(f"Removed {theirs}", got.stdout)
        self.assertTrue((self.root / "state/.restate/db").is_dir())
        self.assertNotIn(f"Removed {doctor}", got.stdout)
        self.assertIn("<string>doctor</string>\n    <string>--alert</string>", doctor.read_text())
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex</string>", doctor.read_text())
        serve = (self.agents / "com.0xjgv.cos.plist").read_text()
        self.assertIn(f"<string>{self.root / 'bin'}:/usr/bin:/bin</string>", serve)
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex</string>", serve)
        self.assertIn(f"<string>{cos_path}</string>\n    <string>serve</string>\n  </array>", serve)
        self.assertNotIn("RESTATE", serve)
        self.assertNotIn("No screen login", got.stdout)
        self.assertEqual([c for c in self.calls() if c.startswith("boot")],
                         [f"bootout gui/{uid} {job}" for job in sorted(retired)]
                         + [f"bootout gui/{uid} {doctor}", f"bootstrap gui/{uid} {doctor}",
                            f"bootout gui/{uid} {self.agents}/com.0xjgv.cos.plist",
                            f"bootstrap gui/{uid} {self.agents}/com.0xjgv.cos.plist"])
        got = self.install("--refresh", argv0=self.root / "trial/cos", env=shell)
        self.assertEqual((got.returncode, got.stdout, self.calls()), (0, "", []), got.stderr)

    def test_a_loaded_restate_server_stays_until_wakes_db_holds_its_import(self):
        # cos update's refresh, on a machine whose restate-server state the cutover has not carried into wakes.db.
        uid, state = os.getuid(), self.root / "state"
        self.old_job(self.agents, "cos-doctor", [str(self.root / "tools/cos"), "doctor", "--alert"])
        job = self.old_job(self.agents, "restate-server", ["/opt/homebrew/bin/restate-server"])
        self.loaded("restate-server")
        fix = "; run `python3 scripts/restate_cutover.py` from a cos checkout, then `cos install-launchd --refresh`\n"
        kept = f"cos install-launchd: kept gui/{uid}/com.0xjgv.restate-server: "
        got = self.install("--refresh")
        self.assertEqual((got.returncode, got.stderr), (1, kept + "wakes.db holds no import of its state" + fix))
        self.assertTrue(job.exists())
        self.assertFalse((state / "wakes.db").exists())
        self.assertNotIn("restate-server", got.stdout)
        self.assertEqual([c for c in self.calls() if c.startswith("boot")],
                         [f"bootout gui/{uid} {self.agents}/com.0xjgv.cos-doctor.plist",
                          f"bootstrap gui/{uid} {self.agents}/com.0xjgv.cos-doctor.plist",
                          f"bootout gui/{uid} {self.agents}/com.0xjgv.cos.plist",
                          f"bootstrap gui/{uid} {self.agents}/com.0xjgv.cos.plist"])
        # A wakes.db that does not read cannot show the import either.
        (state / "wakes.db").write_text("not a database\n" * 100)
        got = self.install("--refresh")
        self.assertEqual((got.returncode, got.stderr), (1, kept + f"{state / 'wakes.db'}: file is not a database, so "
                                                           "whether its state was imported is unknown" + fix))
        self.assertTrue(job.exists())
        (state / "wakes.db").unlink()
        seed(state, {("Cutover", "restate"): {"prs": 1}})
        # Imported, but launchctl cannot say whether it runs, or its bootout fails: its plist stays, and exit 1.
        (self.root / "print-fails").touch()
        got = self.install("--refresh")
        self.assertEqual((got.returncode, got.stderr), (1, kept + f"`launchctl print gui/{uid}/com.0xjgv.restate-server` "
                                                           "exited 5 (Bad request.), so whether it runs is unknown; run "
                                                           "`cos install-launchd --refresh` again\n"))
        self.assertTrue(job.exists())
        self.assertNotIn(f"bootout gui/{uid} {job}", self.calls())
        (self.root / "print-fails").unlink()
        (self.root / "bootout-fails").touch()
        got = self.install("--refresh")
        self.assertEqual((got.returncode, got.stderr), (1, f"cos install-launchd: kept {job}: `launchctl bootout "
                                                           f"gui/{uid} {job}` left it loaded; run `cos install-launchd` "
                                                           "again\n"))
        self.assertTrue(job.exists())
        (self.root / "bootout-fails").unlink()
        got = self.install("--refresh")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertFalse(job.exists())
        self.assertIn(f"Removed {job}: cos no longer ships it", got.stdout)
        self.assertIn(f"bootout gui/{uid} {job}", self.calls())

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
        seed(self.root / "state", {("Cutover", "restate"): {"prs": 1}})
        before = {p: p.read_bytes() for p in self.daemons.iterdir()}
        got = self.install(env=dict(self.env, SSH_AUTH_SOCK="/agent.sock"))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual({p: p.read_bytes() for p in self.daemons.iterdir()}, before)
        self.assertFalse(self.agents.exists())
        self.assertEqual(sorted(p.name for p in self.boot.iterdir()), ["com.0xjgv.cos-doctor.plist", "com.0xjgv.cos.plist"])
        user = pwd.getpwuid(os.getuid()).pw_name
        for name in ("com.0xjgv.cos-doctor.plist", "com.0xjgv.cos.plist"):
            job = plistlib.loads((self.boot / name).read_bytes())
            self.assertEqual(job["UserName"], user)
            self.assertEqual({k: job["EnvironmentVariables"][k] for k in ("HOME", "USER", "LOGNAME")},
                             {"HOME": str(self.root / "home"), "USER": user, "LOGNAME": user})
            self.assertFalse({k for k in job["EnvironmentVariables"] if "RESTATE" in k}, name)
        serve = plistlib.loads((self.boot / "com.0xjgv.cos.plist").read_bytes())
        self.assertEqual(serve["ProgramArguments"], [cos_path, "serve"])
        self.assertEqual(serve["EnvironmentVariables"]["SSH_AUTH_SOCK"], "/agent.sock")
        doctor = plistlib.loads((self.boot / "com.0xjgv.cos-doctor.plist").read_bytes())
        self.assertNotIn("SSH_AUTH_SOCK", doctor["EnvironmentVariables"])
        self.assertEqual((doctor["ProgramArguments"], doctor["StartInterval"]), ([cos_path, "doctor", "--alert"], 900))
        d, b = (lambda name: shlex.quote(f"{self.daemons}/{name}")), (lambda name: shlex.quote(f"{self.boot}/{name}"))
        self.assertEqual(got.stdout.splitlines(), [
            "No screen login here, so the jobs are LaunchDaemons; as an admin, run once:",
            f"  sudo launchctl bootout system/com.0xjgv.cos-durable && sudo rm {d('com.0xjgv.cos-durable.plist')}",
            f"  sudo launchctl bootout system/com.0xjgv.distill && sudo rm {d('com.0xjgv.distill.plist')}",
            f"  sudo launchctl bootout system/com.0xjgv.restate-server && sudo rm {d('com.0xjgv.restate-server.plist')}",
            "  sudo launchctl bootout system/com.0xjgv.cos-doctor",
            f"  sudo install -m 644 -o root -g wheel {b('com.0xjgv.cos-doctor.plist')} {d('com.0xjgv.cos-doctor.plist')}",
            f"  sudo launchctl bootstrap system {d('com.0xjgv.cos-doctor.plist')}",
            f"  sudo install -m 644 -o root -g wheel {b('com.0xjgv.cos.plist')} {d('com.0xjgv.cos.plist')}",
            f"  sudo launchctl bootstrap system {d('com.0xjgv.cos.plist')}"])
        self.assertEqual([c for c in self.calls() if not c.startswith("print")], [])
        # A daemon launchd has not loaded only goes from the folder; one launchd does not say of is booted out
        # first, and its file goes only once that worked.
        self.loaded("cos-durable", "cos-doctor")
        (self.root / "print-fails-com.0xjgv.distill").touch()
        lines = self.install().stdout.splitlines()
        self.assertEqual(lines[1:4], [
            f"  sudo launchctl bootout system/com.0xjgv.cos-durable && sudo rm {d('com.0xjgv.cos-durable.plist')}",
            f"  sudo launchctl bootout system/com.0xjgv.distill && sudo rm {d('com.0xjgv.distill.plist')}",
            f"  sudo rm {d('com.0xjgv.restate-server.plist')}"])

    def test_refresh_restarts_an_unchanged_cos_daemon_with_no_sudo(self):
        (self.root / "gui").unlink()
        shell = dict(self.env, REX_SERVER="")
        self.assertEqual(self.install(env=shell).returncode, 0)
        staged = plistlib.loads((self.boot / "com.0xjgv.cos.plist").read_bytes())
        empty = {k for k, v in staged["EnvironmentVariables"].items() if v == ""}
        self.assertEqual(empty, {"REX_SERVER"})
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
        got = self.install("--refresh", env=shell)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout, f"Unchanged {self.daemons}/com.0xjgv.cos-doctor.plist ({DOCTOR_JOB})\n"
                                     f"Restarted {self.daemons}/com.0xjgv.cos.plist ({self.SERVE}): stopped pid "
                                     f"{serving.pid}\n")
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
        shell = {k: v for k, v in self.env.items() if k != "SSH_AUTH_SOCK"}
        self.assertEqual(self.install(env=dict(shell, SSH_AUTH_SOCK="/agent.sock")).returncode, 0)
        self.daemons.mkdir(parents=True, exist_ok=True)
        for label in ("com.0xjgv.cos-doctor", "com.0xjgv.cos"):
            (self.daemons / f"{label}.plist").write_bytes((self.boot / f"{label}.plist").read_bytes())
        self.loaded("cos-doctor", "cos")
        got = self.install(env=shell)
        self.assertEqual((got.returncode, got.stdout), (0, f"Unchanged {self.daemons}/com.0xjgv.cos-doctor.plist "
                                                           f"({DOCTOR_JOB})\nUnchanged {self.daemons}/com.0xjgv.cos.plist "
                                                           f"({self.SERVE})\n"), got.stderr)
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


class WatchTests(unittest.TestCase):
    URL = "https://github.com/o/r/pull/7"
    ME, OTHER, THIRD = "claude-code:conv-1", "codex:t-9", "claude-code:conv-3"

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos watch ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / "state"
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        # An Antigravity shell is is_me only when Reason is told its agent and conversation.
        self.reason = stub(bin_dir, "reason-network", f"""echo 'reason-network: a newer version is out' >&2
[ -n "$ANTIGRAVITY_CONVERSATION_ID" ] && [ "$REASON_NETWORK_AGENT $REASON_NETWORK_SESSION" != "antigravity $ANTIGRAVITY_CONVERSATION_ID" ] &&
  {{ echo '{{"person": "me", "sessions": []}}'; exit 0; }}
[ "$1" = send ] && {{ [ -e "{self.root}/send-fails" ] && exit 1; echo "$*" >>"{self.root}/sent.log"; exit 0; }}
[ "$1 $2" = "who --json" ] && echo '{{"person": "me",
  "sessions": [{{"address": "me/other", "is_me": false}}, {{"address": "me/fix-login", "is_me": true}}]}}'""")
        stub(bin_dir, "gh", f'case "$1 $2" in "api graphql") cat "{self.root}/pr.json" ;; *) exit 1 ;; esac')
        pr = dict(PrTests.PR, url=self.URL, number=7, headRefName="Feat/7", headRepository={"nameWithOwner": "o/r"})
        (self.root / "pr.json").write_text(json.dumps({"data": {"p0": {"pullRequest": pr}}}))
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", COS_STATE=str(self.state),
                        REASON_NETWORK=str(self.reason), CLAUDE_CODE_SESSION_ID="conv-1", REX_BLOCK="block:w-1")
        for key in ("LEDGER_DIR", "LEDGER_AS", "CODEX_THREAD_ID"):
            self.env.pop(key, None)

    def run_cos(self, *args, env=None):
        return cos(list(args), env=env or self.env, cwd=self.root)

    def subscribe(self, conv, address, take=False):
        with state_root(self.state):
            wakes.subscribe(self.URL, {"conv": conv, "address": address, "worktree": f"/w/{address}", "via": "push"},
                            take=take)

    def deliver(self, key):
        """The wake key, delivered to this session, which owns the PR and has not answered it."""
        with state_root(self.state), wakes.editing("PR", self.URL) as doc:
            now = time.time()
            doc["wake"] = {"key": key, "packet": "WAKE"}
            wakes.assign(doc, self.ME, {"key": key, "to": self.ME, "at": wakes.iso(now), "gen": wakes.new_id(),
                                        "phase": "delivered", "tried": [], "next": "none"}, now)

    def doc(self):
        return stored(self.state).get(("PR", self.URL)) or {}

    def statuses(self):
        return {s["conv"]: s["status"] for s in wakes.subscribers(self.doc())}

    def sent(self):
        log = self.root / "sent.log"
        return log.read_text().splitlines() if log.exists() else []

    def test_watch_subscribes_this_session_and_names_who_gets_the_wakes(self):
        got = self.run_cos("watch", "https://github.com/O/R/pull/7/files")
        self.assertEqual((got.returncode, got.stdout, got.stderr),
                         (0, f"watching {self.URL}: this session gets its wakes\n", ""))
        doc, here = self.doc(), os.path.realpath(self.root)
        [entry] = doc["subscribers"]
        self.assertRegex(entry["since"], r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")
        self.assertEqual(entry, dict(wakes.DEFAULTS, conv=self.ME, address="me/fix-login", worktree=here, via="watch",
                                     pane="block:w-1", cwd=here, since=entry["since"]))
        self.assertLessEqual(doc["due"], time.time(), "the loop's next pass reads it")
        self.subscribe(self.OTHER, "me/other", take=True)
        got = self.run_cos("watch", self.URL)
        self.assertEqual((got.returncode, got.stdout), (0, f"watching {self.URL}: me/other gets its wakes first, this "
                                                           "session when it does not answer; --take puts this session "
                                                           "first\n"))
        got = self.run_cos("watch", self.URL, "--take")
        self.assertEqual((got.returncode, got.stdout), (0, f"watching {self.URL}: this session gets its wakes\n"))
        doc = self.doc()
        self.assertEqual((doc["owner"], [s["conv"] for s in doc["subscribers"]]), (self.ME, [self.ME, self.OTHER]))

    def test_watch_from_an_agy_session_subscribes_its_antigravity_conversation(self):
        env = dict(self.env, ANTIGRAVITY_CONVERSATION_ID="g-1")
        del env["CLAUDE_CODE_SESSION_ID"]
        got = self.run_cos("watch", self.URL, env=env)
        self.assertEqual(got.returncode, 0, got.stderr)
        [sub] = self.doc()["subscribers"]
        self.assertEqual((sub["conv"], sub["address"]), ("antigravity:g-1", "me/fix-login"))

    def test_watch_refuses_a_session_that_declined_until_it_takes_the_pr(self):
        self.assertEqual(self.run_cos("unwatch", self.URL).returncode, 0)
        got = self.run_cos("watch", self.URL)
        self.assertEqual((got.returncode, got.stdout, got.stderr),
                         (1, "", f"cos watch: this session declined {self.URL} with cos unwatch; cos watch {self.URL} "
                                 "--take watches it again\n"))
        self.assertEqual(self.statuses(), {self.ME: "declined"})
        got = self.run_cos("watch", self.URL, "--take")
        self.assertEqual((got.returncode, got.stdout), (0, f"watching {self.URL}: this session gets its wakes\n"))
        self.assertEqual(self.statuses(), {self.ME: "active"})

    def test_unwatch_declines_this_session_or_everyone(self):
        self.subscribe(self.THIRD, "me/third")
        got = self.run_cos("unwatch", self.URL)
        self.assertEqual((got.returncode, got.stdout), (0, f"declined {self.URL} for this session: later pushes and "
                                                           f"watches stay declined until cos watch {self.URL} --take\n"))
        self.assertEqual(self.statuses(), {self.THIRD: "active", self.ME: "declined"})
        got = self.run_cos("unwatch", self.URL)
        self.assertEqual((got.returncode, got.stdout), (0, f"cos unwatch: this session already declined {self.URL}\n"))
        # Outside a session: the PR's pushed branch's subscribers too, which no read has carried to the PR yet.
        with state_root(self.state):
            wakes.push("o/r", "Feat/7", {"conv": self.OTHER, "address": "me/other", "via": "push",
                                         "push": {"sha": "a" * 40, "at": int(time.time())}})
        outside = dict(self.env, CLAUDE_CODE_SESSION_ID="")
        got = self.run_cos("unwatch", self.URL, env=outside)
        self.assertEqual((got.returncode, got.stdout), (0, f"declined {self.URL} for every subscriber: later pushes "
                                                           f"and watches stay declined until cos watch {self.URL} --take\n"))
        self.assertEqual(self.statuses(), {self.THIRD: "declined", self.ME: "declined", self.OTHER: "declined"})
        got = self.run_cos("unwatch", self.URL, env=outside)
        self.assertEqual((got.returncode, got.stdout), (0, f"cos unwatch: {self.URL} has no active subscriber to decline\n"))
        before = stored(self.state)
        (self.root / "pr.json").write_text("{}")
        got = self.run_cos("unwatch", self.URL, env=outside)
        self.assertEqual((got.returncode, got.stdout, got.stderr),
                         (1, "", f"cos unwatch: gh read of {self.URL} failed, so its pushed branch's subscribers stay; "
                                 "nothing declined\n"))
        self.assertEqual(stored(self.state), before)

    def test_ack_answers_this_sessions_wake_and_asks_the_human_with_ask(self):
        acked = f"acked the wake on {self.URL}: the same state does not wake this session again"
        why = "the bot's review found nothing to fix"
        self.subscribe(self.ME, "me/fix-login")
        self.deliver("k1")
        got = self.run_cos("ack", self.URL, why)
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, acked + "\n", ""))
        doc = self.doc()
        [row] = doc["acks"]
        self.assertRegex(row.pop("at"), r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")
        self.assertEqual(row, {"key": "k1", "conv": self.ME, "reason": why, "ask": False, "popped": None})
        self.assertNotIn("pending", doc)
        self.assertEqual((doc["owner"], self.sent()), (self.ME, []))
        self.deliver("k2")
        got = self.run_cos("ack", "--ask", "https://github.com/O/R/pull/7/files", "merge", "now?")
        self.assertEqual((got.returncode, got.stdout), (0, acked + "; your human got the question\n"))
        self.assertEqual(self.sent(), [f"send --notify me cos {self.URL}: me/fix-login asks you: merge now? (its session: "
                                       "cd /w/me/fix-login && claude --resume conv-1)"])
        self.assertEqual([(r["key"], r["ask"], r["popped"]) for r in self.doc()["acks"]],
                         [("k1", False, None), ("k2", True, True)])
        self.deliver("k3")
        (self.root / "send-fails").touch()
        got = self.run_cos("ack", self.URL, "merge now?", "--ask")
        self.assertEqual((got.returncode, got.stdout),
                         (0, acked + "; the pop-up to your human failed, so ask them another way\n"))
        self.assertEqual(self.doc()["acks"][-1]["popped"], False)

    def test_ack_ask_whose_pop_up_goes_unrecorded_says_the_ack_and_the_pop_up_went_and_exits_1(self):
        # Whether the pop-up went or failed, the loop pops the human up again: the session is told nothing else to do.
        self.subscribe(self.ME, "me/fix-login")
        locked = wakes.Error(f"{self.state / 'wakes.db'}: database is locked")
        for key, popped, asked in (("k1", True, "; your human got the question"),
                                   ("k2", False, "; the pop-up to your human failed")):
            self.deliver(key)
            fx = mock.Mock(popup=mock.Mock(return_value=popped))
            with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(cli, "_wakes", return_value=wakes), \
                    mock.patch.object(wakes, "Effects", return_value=fx), \
                    mock.patch.object(wakes, "marked", side_effect=locked), \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                code = cli.main(["ack", "--ask", self.URL, "merge", "now?"])
            self.assertEqual((code, out.getvalue(), err.getvalue()), (1, (
                f"acked the wake on {self.URL}: the same state does not wake this session again{asked}\n"), (
                f"cos ack: whether the pop-up went is not recorded ({locked}), so cos serve's loop pops your human up "
                "with the question again 10 minutes on\n")))
            self.assertEqual((self.doc()["acks"][-1]["key"], self.doc()["acks"][-1]["popped"]), (key, None))
            self.assertNotIn("pending", self.doc())

    def test_ack_ask_whose_send_lock_cannot_be_made_says_the_question_did_not_go_and_exits_1(self):
        self.subscribe(self.ME, "me/fix-login")
        self.deliver("k1")
        (self.state / "sends").write_text("")  # its send lock's folder cannot be made
        got = self.run_cos("ack", "--ask", self.URL, "merge", "now?")
        self.assertEqual((got.returncode, got.stdout),
                         (1, f"acked the wake on {self.URL}: the same state does not wake this session again\n"))
        self.assertRegex(got.stderr, r"\Acos ack: the question did not go to your human \([^\n]*/sends/[^\n]*Not a "
                                     r"directory[^\n]*\), so cos serve's loop pops your human up with it 10 minutes on\n\Z")
        self.assertEqual(([(r["key"], r["popped"]) for r in self.doc()["acks"]], self.sent()), ([("k1", None)], []))

    def test_ack_exits_1_when_nothing_is_held_or_no_session_runs_it(self):
        self.subscribe(self.ME, "me/fix-login")
        before = stored(self.state)
        got = self.run_cos("ack", self.URL, "why")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (1, "", (
            f"cos ack: this session holds no delivered wake on {self.URL}, so nothing was acked; most often a newer state "
            "of the PR replaced that wake, and a new WAKE follows if it needs this session\n")))
        got = self.run_cos("ack", self.URL, "why", env=dict(self.env, CLAUDE_CODE_SESSION_ID=""))
        self.assertEqual((got.returncode, got.stdout, got.stderr), (1, "", (
            "cos ack: no conversation id for this shell; run it from the agent session the WAKE reached\n")))
        self.assertEqual(stored(self.state), before)

    def test_watch_unwatch_and_ack_exit_1_naming_a_wakes_db_locked_past_5_s_or_that_cannot_be_opened(self):
        self.subscribe(self.THIRD, "me/third")
        db, before = self.state / "wakes.db", stored(self.state)
        runs = (("watch", self.URL), ("unwatch", self.URL), ("ack", self.URL, "why"))
        with locked(db), concurrent.futures.ThreadPoolExecutor(len(runs)) as pool:  # another writer holds it
            got = list(pool.map(lambda args: self.run_cos(*args), runs))
        self.assertEqual([(g.returncode, g.stdout, g.stderr) for g in got],
                         [(1, "", f"cos {args[0]}: {db}: database is locked\n") for args in runs])
        self.assertEqual(stored(self.state), before)
        for name in ("wakes.db", "wakes.db-wal", "wakes.db-shm"):
            (self.state / name).unlink(missing_ok=True)
        db.mkdir()
        outside = dict(self.env, CLAUDE_CODE_SESSION_ID="")  # its read of the pushed branch's subscribers fails first
        for args, env in [(args, self.env) for args in runs] + [(("unwatch", self.URL), outside)]:
            got = self.run_cos(*args, env=env)
            self.assertEqual((got.returncode, got.stdout, got.stderr),
                             (1, "", f"cos {args[0]}: {db}: unable to open database file\n"), args)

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
        self.assertFalse(self.state.exists(), "a refused command writes no wakes.db")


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
