"""Covers the cos command: the dispatcher reaching the packaged scripts, `cos wakes` among them, `cos` and `ledger` as
the installed commands, `cos ledger`, `cos prompt`, `cos profile`, `cos pr` from one GraphQL call and its stored read,
`cos watch`, `cos unwatch` and `cos ack` on a scratch wakes.db, `cos doctor` refused as a name cos never had,
`cos install-launchd` (the job as a LaunchAgent, or staged as a LaunchDaemon for an admin, and the retired jobs
removed, restate-server's and cos-doctor's among them), and `cos update`."""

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
from cos.bin import profiles  # noqa: E402
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import wakes  # noqa: E402
from wake_harness import seed  # noqa: E402
for _key in ("LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)

OLD_NAMES = ("cos-heartbeat", "cos-close", "cos-start", "cos-evidence", "retro", "distill")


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


    def test_doctor_is_refused_as_a_name_cos_never_had(self):
        never = cos(["nosuch"])
        self.assertEqual(never.returncode, 2)
        self.assertIn("usage: cos <command>", never.stderr)
        for args in (["doctor"], ["doctor", "--alert"], ["doctor", "--help"]):
            got = cos(args)
            self.assertEqual((got.returncode, got.stdout, got.stderr), (2, never.stdout, never.stderr), args)
        got = cos(["help", "doctor"])
        self.assertEqual((got.returncode, got.stderr), (2, "cos help: no command doctor; `cos help` lists them\n"))
        self.assertNotIn("doctor", cli.COMMANDS)
        self.assertNotRegex(cos(["help"]).stdout, r"(?m)^  doctor\b")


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
        self.assertFalse({"queue", "watch", "chief"} & tagged)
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

    def test_set_and_rules_print_on_bad_input_the_usage_their_help_and_the_readme_show(self):
        readme = (ROOT / "README.md").read_text()
        for name, bad, want in (("set", ["o/r", "nope", "x"], "cos set <scope> <key> [<value>] [--for <duration>]"),
                                ("rules", ["o/r"], "cos rules [<PR url>]")):
            got, shown = cos([name, *bad]), cos(["help", name])
            self.assertEqual((got.returncode, got.stdout, got.stderr.splitlines()[-1]), (2, "", f"usage: {want}"))
            self.assertEqual(shown.stdout.splitlines()[0], f"usage: {want}")
            self.assertIn(f"| `{want}` |", readme)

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
        # The four bullets word for word: cos.md's lines 42-45 at 075a2c40, with the Brief bullet's files: and review:
        # sentences and the Start bullet's usage-cap sentence since.
        self.assertEqual(hashlib.sha256(out.partition("\n")[2].encode()).hexdigest(),
                         "e49f0a73566900071aae6ebf188c9393b49f1c868cb2ac4d57473998c7f7d8e9")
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


# machine.json as an earlier cos wrote it, naming the orchestrator: it still parses, and nothing reads the key.
OLD_MINI = '{"reason": "mini", "person": "mini-person", "orchestrator": "mini-person"}'
OLD_LAPTOP = '{"reason": "laptop", "person": "laptop-person", "orchestrator": "mini-person"}'


@unittest.skipUnless(platform.system() == "Darwin", "launchd is macOS only")
class LaunchdTests(unittest.TestCase):
    SERVE = "cos serve: the wakes loop, the host and minute loops"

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
             f'[ "$1" = bootstrap ] && [ -e "{root}/bootstrap-fails" ] && exit 5\n'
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

    def test_every_machine_gets_cos_serve_and_no_restate_server(self):
        root, uid = self.root, os.getuid()
        got = self.install()
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        serve = self.agents / "com.0xjgv.cos.plist"
        self.assertEqual(sorted(p.name for p in self.agents.iterdir()), [serve.name])
        self.assertEqual(got.stdout, f"Loaded {serve} ({self.SERVE})\n")
        serve_text = serve.read_text()
        self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>serve</string>\n  </array>", serve_text)
        self.assertIn(f"<key>PATH</key>\n    <string>{root / 'bin'}:/usr/bin:/bin</string>", serve_text)
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex/server.sock</string>", serve_text)
        self.assertEqual(serve_text.count(f"<string>{root}/home/.local/state/cos/cos-launchd.log</string>"), 2)
        self.assertIn("<key>KeepAlive</key>\n  <true/>", serve_text)
        self.assert_job(serve_text, serve)
        self.assertNotIn("RESTATE", serve_text)
        self.assertNotIn("--host-only", serve_text)
        self.assertFalse((root / "state/.restate").exists())
        self.assertTrue((root / "home/.local/state/cos").is_dir())
        self.assertEqual(self.calls(), [f"print gui/{uid}",
                                        f"print-disabled gui/{uid}", f"print gui/{uid}/com.0xjgv.cos",
                                        f"bootout gui/{uid} {serve}", f"bootstrap gui/{uid} {serve}"])
        # The role an old machine.json named is gone: another machine's, or none, gets the same job.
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
        self.loaded("cos")
        for args, unchanged in (([], 1), (["--refresh"], 0)):
            got = self.install(*args)
            self.assertEqual((got.returncode, got.stderr), (0, ""))
            self.assertEqual(got.stdout.count("Unchanged "), unchanged, got.stdout)
        self.assertIn(f"Restarted {self.agents}/com.0xjgv.cos.plist ({self.SERVE})", got.stdout)
        self.assertEqual([c for c in self.calls() if "boot" in c or "kickstart" in c],
                         [f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos"])
        self.loaded()
        got = self.install("--refresh")
        self.assertIn(f"Loaded {self.agents}/com.0xjgv.cos.plist", got.stdout)

    def test_a_disabled_job_is_skipped_and_a_failed_one_exits_1(self):
        (self.root / "disabled.txt").write_text('\t\t"com.0xjgv.cos" => disabled\n')
        got = self.install()
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, "Skipped com.0xjgv.cos: disabled in launchd "
                                     f"(`launchctl enable gui/{os.getuid()}/com.0xjgv.cos` to run it)\n")
        self.assertFalse(any(c.startswith("boot") for c in self.calls()))
        (self.root / "disabled.txt").unlink()
        (self.root / "bootstrap-fails").touch()
        got = self.install()
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn(f"launchctl bootstrap gui/{os.getuid()} {self.agents}/com.0xjgv.cos.plist failed", got.stderr)

    def test_install_and_refresh_retire_the_doctor_job(self):
        cos_path, uid = str(self.root / "tools/cos"), os.getuid()
        d = lambda name: shlex.quote(f"{self.daemons}/{name}")
        for args in ([], ["--refresh"]):
            with self.subTest(args=args, domain="gui"):
                doctor = self.old_job(self.agents, "cos-doctor", [cos_path, "doctor", "--alert"])
                self.loaded("cos-doctor")
                got = self.install(*args)
                self.assertEqual((got.returncode, got.stderr), (0, ""))
                self.assertFalse(doctor.exists())
                self.assertEqual(sorted(p.name for p in self.agents.iterdir()), ["com.0xjgv.cos.plist"])
                self.assertIn(f"Removed {doctor}: cos no longer ships it", got.stdout)
                self.assertEqual([c for c in self.calls() if "cos-doctor" in c], [f"bootout gui/{uid} {doctor}"])
        (self.root / "gui").unlink()
        for path in self.agents.iterdir():
            path.unlink()
        for args in ([], ["--refresh"]):
            with self.subTest(args=args, domain="system"):
                self.old_job(self.daemons, "cos-doctor", [cos_path, "doctor", "--alert"])
                self.old_job(self.boot, "cos-doctor", [cos_path, "doctor", "--alert"])  # an older install staged it
                self.loaded("cos-doctor")
                got = self.install(*args)
                self.assertEqual((got.returncode, got.stderr), (0, ""))
                lines = got.stdout.splitlines()
                self.assertEqual(lines[:2], [
                    "No screen login here, so the jobs are LaunchDaemons; as an admin, run once:",
                    f"  sudo launchctl bootout system/com.0xjgv.cos-doctor && sudo rm {d('com.0xjgv.cos-doctor.plist')}"])
                self.assertEqual([line for line in lines if "cos-doctor" in line], lines[1:2])
                self.assertEqual(sorted(p.name for p in self.boot.iterdir()), ["com.0xjgv.cos.plist"])
                self.assertEqual([c for c in self.calls() if not c.startswith("print")], [])

    def test_refresh_removes_the_retired_jobs_restate_servers_too_and_installs_cos_serve(self):
        cos_path, uid = str(self.root / "tools/cos"), os.getuid()
        shell_env = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "REX_SERVER": "unix:///rex",
                     "COS_RESTATE_INGRESS": "http://mini:18080"}
        retired = [self.old_job(self.agents, "distill", ["/bin/bash", "-lc", f"exec '{cos_path}' distill"],
                                {"PATH": "/usr/bin:/bin"}),
                   self.old_job(self.agents, "cos-heartbeat", [cos_path, "heartbeat", "--once", "--all"], shell_env),
                   self.old_job(self.agents, "cos-durable", [cos_path, "durable", "serve"], {"PATH": shell_env["PATH"]}),
                   self.old_job(self.agents, "cos-old", [cos_path, "old"]),
                   self.old_job(self.agents, "cos-doctor", [cos_path, "doctor", "--alert"], shell_env),
                   # It runs no cos, and goes as a retired label's job; its state dir stays.
                   self.old_job(self.agents, "restate-server", ["/opt/homebrew/bin/restate-server", "--no-logo"],
                                {"RESTATE_BASE_DIR": f"{self.root}/state/.restate"})]
        (self.root / "state/.restate/db").mkdir(parents=True)
        self.loaded("restate-server")
        seed(self.root / "state", {("Cutover", "restate"): {"prs": 1}})
        other = self.old_job(self.agents, "ssh-keys", ["/usr/bin/ssh-add"])
        # A retired label's job another install runs is that install's to retire.
        theirs = self.old_job(self.agents, "cos-teammates", [str(self.root / "other/cos"), "teammate", "host"], shell_env)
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
        serve = (self.agents / "com.0xjgv.cos.plist").read_text()
        self.assertIn(f"<string>{self.root / 'bin'}:/usr/bin:/bin</string>", serve)
        self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex</string>", serve)
        self.assertIn(f"<string>{cos_path}</string>\n    <string>serve</string>\n  </array>", serve)
        self.assertNotIn("RESTATE", serve)
        self.assertNotIn("No screen login", got.stdout)
        self.assertEqual([c for c in self.calls() if c.startswith("boot")],
                         [f"bootout gui/{uid} {job}" for job in sorted(retired)]
                         + [f"bootout gui/{uid} {self.agents}/com.0xjgv.cos.plist",
                            f"bootstrap gui/{uid} {self.agents}/com.0xjgv.cos.plist"])
        got = self.install("--refresh", argv0=self.root / "trial/cos", env=shell)
        self.assertEqual((got.returncode, got.stdout, self.calls()), (0, "", []), got.stderr)

    def test_a_loaded_restate_server_stays_until_wakes_db_holds_its_import(self):
        # cos update's refresh, on a machine whose restate-server state the cutover has not carried into wakes.db.
        uid, state = os.getuid(), self.root / "state"
        self.old_job(self.agents, "cos", [str(self.root / "tools/cos"), "serve"])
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
                         [f"bootout gui/{uid} {self.agents}/com.0xjgv.cos.plist",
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
        self.assertEqual(sorted(p.name for p in self.boot.iterdir()), ["com.0xjgv.cos.plist"])
        user = pwd.getpwuid(os.getuid()).pw_name
        serve = plistlib.loads((self.boot / "com.0xjgv.cos.plist").read_bytes())
        self.assertEqual(serve["UserName"], user)
        self.assertEqual({k: serve["EnvironmentVariables"][k] for k in ("HOME", "USER", "LOGNAME")},
                         {"HOME": str(self.root / "home"), "USER": user, "LOGNAME": user})
        self.assertFalse({k for k in serve["EnvironmentVariables"] if "RESTATE" in k})
        self.assertEqual(serve["ProgramArguments"], [cos_path, "serve"])
        self.assertEqual(serve["EnvironmentVariables"]["SSH_AUTH_SOCK"], "/agent.sock")
        d, b = (lambda name: shlex.quote(f"{self.daemons}/{name}")), (lambda name: shlex.quote(f"{self.boot}/{name}"))
        self.assertEqual(got.stdout.splitlines(), [
            "No screen login here, so the jobs are LaunchDaemons; as an admin, run once:",
            f"  sudo launchctl bootout system/com.0xjgv.cos-doctor && sudo rm {d('com.0xjgv.cos-doctor.plist')}",
            f"  sudo launchctl bootout system/com.0xjgv.cos-durable && sudo rm {d('com.0xjgv.cos-durable.plist')}",
            f"  sudo launchctl bootout system/com.0xjgv.distill && sudo rm {d('com.0xjgv.distill.plist')}",
            f"  sudo launchctl bootout system/com.0xjgv.restate-server && sudo rm {d('com.0xjgv.restate-server.plist')}",
            f"  sudo install -m 644 -o root -g wheel {b('com.0xjgv.cos.plist')} {d('com.0xjgv.cos.plist')}",
            f"  sudo launchctl bootstrap system {d('com.0xjgv.cos.plist')}"])
        self.assertEqual([c for c in self.calls() if not c.startswith("print")], [])
        # A daemon launchd has not loaded only goes from the folder; one launchd does not say of is booted out
        # first, and its file goes only once that worked.
        self.loaded("cos-durable", "cos-doctor")
        (self.root / "print-fails-com.0xjgv.distill").touch()
        lines = self.install().stdout.splitlines()
        self.assertEqual(lines[1:5], [
            f"  sudo launchctl bootout system/com.0xjgv.cos-doctor && sudo rm {d('com.0xjgv.cos-doctor.plist')}",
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
        (self.root / "gui").touch()  # someone logged in at the screen: the daemon stays the job
        serving = subprocess.Popen(["sleep", "600"])
        self.addCleanup(serving.kill)
        (self.root / "pid-com.0xjgv.cos").write_text(f"\tstate = running\n\tpid = {serving.pid}\n")
        self.loaded("cos")
        got = self.install("--refresh", env=shell)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout, f"Restarted {self.daemons}/com.0xjgv.cos.plist ({self.SERVE}): stopped pid "
                                     f"{serving.pid}\n")
        self.assertEqual(serving.wait(timeout=5), -signal.SIGTERM)
        self.assertFalse(self.agents.exists())
        got = self.install(env=dict(self.env, REX_SERVER="unix:///elsewhere"))
        staged, daemon = (shlex.quote(str(folder / "com.0xjgv.cos.plist")) for folder in (self.boot, self.daemons))
        self.assertEqual(got.stdout.splitlines()[1:], ["  sudo launchctl bootout system/com.0xjgv.cos",
                                                       f"  sudo install -m 644 -o root -g wheel {staged} {daemon}",
                                                       f"  sudo launchctl bootstrap system {daemon}"])
        self.assertEqual([c for c in self.calls() if not c.startswith("print")], [])

    def test_a_shell_lacking_a_variable_keeps_the_installed_daemons_value(self):
        (self.root / "gui").unlink()
        shell = {k: v for k, v in self.env.items() if k != "SSH_AUTH_SOCK"}
        self.assertEqual(self.install(env=dict(shell, SSH_AUTH_SOCK="/agent.sock")).returncode, 0)
        self.daemons.mkdir(parents=True, exist_ok=True)
        (self.daemons / "com.0xjgv.cos.plist").write_bytes((self.boot / "com.0xjgv.cos.plist").read_bytes())
        self.loaded("cos")
        got = self.install(env=shell)
        self.assertEqual((got.returncode, got.stdout),
                         (0, f"Unchanged {self.daemons}/com.0xjgv.cos.plist ({self.SERVE})\n"), got.stderr)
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
