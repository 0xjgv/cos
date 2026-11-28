"""Covers the cos command: the dispatcher reaching the packaged scripts, `cos`
and `ledger` as the installed commands, `cos ledger`, `cos prompt`, `cos profiles`, `cos pr` from one GraphQL call,
`cos doctor` on a healthy and a broken machine, `cos install-launchd` (the distill, restate-server, durable and
doctor jobs, and the retired heartbeat job removed), `cos doctor --alert`, `cos durable` usage and status, and
`cos update`."""

import ast
import contextlib
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import plistlib
import pwd
import re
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
from cos import __version__, cli  # noqa: E402
for _key in ("COS_CHIEF_TOKEN", "LEDGER_DIR", "LEDGER_AS"):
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
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return f"http://127.0.0.1:{server.server_port}"


def closed_port():
    with ThreadingHTTPServer(("127.0.0.1", 0), Admin) as server:
        return f"http://127.0.0.1:{server.server_port}"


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

    def test_version_help_and_unknown(self):
        self.assertEqual(cos(["version"]).stdout, __version__ + "\n")
        self.assertIn("prompt <cos|lead|lead-codemode|distill>", cos(["help", "prompt"]).stdout)
        for args in ([], ["bogus"]):
            got = cos(args)
            self.assertEqual(got.returncode, 2)
            self.assertIn("usage: cos <command>", got.stderr)


class HelpTests(unittest.TestCase):
    def test_the_index_groups_every_command_by_stage_with_its_tags(self):
        got = cos(["help"])
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        stages = ["SET UP", "RUN", "OBSERVE", "STEER", "FINISH", "LEARN", "RECORDS"]
        self.assertEqual([line for line in got.stdout.splitlines() if line in stages], stages)
        rows = [line.split() for line in got.stdout.splitlines() if line[:2] == "  " and line[2:3].strip()]
        self.assertEqual(sorted(row[0] for row in rows), sorted(cli.COMMANDS))
        for row in rows:
            self.assertEqual(len({"[read]", "[writes]"} & set(row)), 1, row)
        tagged = {row[0] for row in rows if row[-1] == "[LEDGER_DIR]"}
        self.assertLessEqual({"start", "chief-address", "close"}, tagged)
        self.assertFalse({"queue", "watch", "doctor", "chief"} & tagged)
        self.assertEqual(cos(["--help"]).stdout, got.stdout)

    def test_every_dispatched_command_has_help_and_no_other(self):
        self.assertEqual(set(cli.COMMANDS),
                         set(cli.SCRIPTS) | set(cli.HANDLERS) | {"board", "queue", "decide", "watches", "version"})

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

    def test_profiles_lists_user_and_packaged_profiles_with_when_to_use_them(self):
        config = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(config)]))
        env = dict(os.environ, XDG_CONFIG_HOME=str(config))
        got = cos(["profiles"], env=env)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertRegex(got.stdout, r"(?m)^poteto: .+\n  harness: claude:opus:medium\n  use when: .+\n  avoid when: .+$")
        self.assertRegex(got.stdout, r"(?m)^poteto-sol: .+\n  harness: codex:gpt-6.2-sol:high\n  use when: .+\n  avoid when: .+$")
        names = [line.split(":")[0] for line in got.stdout.splitlines() if not line.startswith(" ")]
        self.assertEqual(names, sorted(p.parent.name for p in (ROOT / "cos/agents/profiles").glob("*/PROFILE.md")))
        self.assertNotIn("---", got.stdout)
        self.assertIn("profiles ", cos(["help"]).stdout)
        for name, text in (("trial", "description: Try sonnet.\nharness: claude:sonnet:high\n"),
                           ("poteto", "description: My poteto.\n"), ("blank", "use_when: never\n")):
            (config / "cos/profiles" / name).mkdir(parents=True)
            (config / "cos/profiles" / name / "PROFILE.md").write_text(f"---\n{text}---\n## Profile: {name}\n")
        got = cos(["profiles"], env=env)
        self.assertEqual(got.returncode, 1, got.stderr)
        self.assertIn(f"cos profiles: blank: no description in {config}/cos/profiles/blank/PROFILE.md", got.stderr)
        self.assertIn("trial (user): Try sonnet.\n  harness: claude:sonnet:high\n", got.stdout)
        self.assertIn("poteto (user): My poteto.\n  harness: claude:opus:medium\n", got.stdout)
        listed = json.loads(cos(["profiles", "--json"], env=env).stdout)
        self.assertEqual([(p["name"], p["harness"]) for p in listed if p["user"]],
                         [("blank", "claude:opus:medium"), ("poteto", "claude:opus:medium"),
                          ("trial", "claude:sonnet:high")])
        self.assertEqual([p["name"] for p in listed], sorted(set(names) | {"blank", "poteto", "trial"}))
        bad = cos(["profiles", "poteto"])
        self.assertEqual((bad.returncode, bad.stdout), (2, ""))
        self.assertIn("usage: cos profiles", bad.stderr)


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

    def profile(self, name, frontmatter, prompt):
        profile_dir = self.config / "cos/profiles" / name
        profile_dir.mkdir(parents=True)
        (profile_dir / "PROFILE.md").write_text(f"---\n{frontmatter}---\n{prompt}\n")
        return profile_dir

    def harness(self, name):
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n"
                        "import json, os, sys\n"
                        "if sys.argv[1:3] == ['plugin', 'list']:\n"
                        "    with open(os.environ['TEST_CODEX_PLUGINS']) as plugins:\n"
                        "        print(plugins.read())\n"
                        "    sys.exit(0)\n"
                        "keys = ('LEDGER_DIR', 'LEDGER_AS', 'COS_CHIEF_TOKEN', 'REX_AGENTS_RECORD')\n"
                        "print(json.dumps({'cwd': os.getcwd(), 'args': sys.argv[1:],"
                        " 'claude_config': os.environ.get('CLAUDE_CONFIG_DIR'),"
                        " 'path': os.environ['PATH'], 'role': [os.environ.get(k) for k in ('COS_ROLE', 'COS_PROFILE')],"
                        " 'lead_env': [k for k in keys if k in os.environ]}))\n"
                        "sys.exit(7)\n")
        path.chmod(0o755)

    def launch(self, *args):
        return cos(["profile", *args], env=self.env, cwd=self.cwd)

    def test_claude_uses_the_named_profile_in_this_directory(self):
        self.harness("claude")
        plugin = self.tmp / "plugin path"
        plugin.mkdir()
        (self.claude_config / "plugins").mkdir()
        (self.claude_config / "plugins/installed_plugins.json").write_text(json.dumps({
            "plugins": {"trial@sample": [{"scope": "user", "installPath": str(plugin)}]},
        }))
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        for workdir, skill in ((self.repo, "other"), (self.cwd, "nested")):
            (workdir / ".claude/skills" / skill).mkdir(parents=True)
            (workdir / ".claude/skills" / skill / "SKILL.md").touch()
        (plugin / "SKILL.md").write_text("# Skill\nFollow it.\n")
        profile_dir = self.profile("poteto", "harness: claude:sonnet:high\nplugins: trial@sample\n"
                                   "skills: craft\nmemory: ./memory\ninline: PLUGIN/SKILL.md\n", "- Read `PLUGIN/SKILL.md`.")
        (profile_dir / "LEAD.md").write_text("Report to CHIEF.\n")
        for key in ("LEDGER_DIR", "LEDGER_AS", "COS_CHIEF_TOKEN", "REX_AGENTS_RECORD"):
            self.env[key] = "inherited"
        self.env["PATH"] = f"{ROOT / 'cos/shims'}:{self.env['PATH']}"

        got = self.launch("poteto")
        self.assertEqual(got.returncode, 7, got.stderr)
        run = json.loads(got.stdout)
        self.assertEqual(run["cwd"], str(self.cwd))
        self.assertEqual(run["claude_config"], str(self.claude_config))
        self.assertEqual(run["lead_env"], [])
        self.assertEqual(run["role"], ["profile", "poteto"])
        self.assertNotIn(str(ROOT / "cos/shims"), run["path"].split(os.pathsep))
        args = run["args"]
        self.assertEqual(args[:4], ["--model", "claude-sonnet-5-5", "--effort", "high"])
        self.assertEqual(args[4], "--settings")
        self.assertEqual(json.loads(args[5]), {
            "autoMemoryDirectory": str(profile_dir / "memory"),
            "enabledPlugins": {"trial@sample": True},
            "skillOverrides": {"nested": "off", "other": "off"},
        })
        self.assertEqual(args[6:], [f"--append-system-prompt=- Read `{plugin}/SKILL.md`.\n\n# Skill\nFollow it.\n"])
        self.assertTrue((profile_dir / "memory").is_dir())
        self.assertFalse((self.tmp / "state").exists())

    def test_claude_gets_the_profiles_permission_mode_after_its_effort(self):
        self.harness("claude")
        self.profile("trusted", "harness: claude:sonnet:high\npermission_mode: bypassPermissions\n", "- Work.")
        got = self.launch("trusted")
        self.assertEqual(got.returncode, 7, got.stderr)
        args = json.loads(got.stdout)["args"]
        self.assertEqual(args[:7], ["--model", "claude-sonnet-5-5", "--effort", "high",
                                    "--permission-mode", "bypassPermissions", "--settings"])

    def test_codex_receives_profile_terms_as_developer_instructions(self):
        self.harness("codex")
        terms = '- Inspect "the change" first.\nCheck it: 🧪\x7f'
        self.profile("review", "harness: codex:gpt-6.1-sol:xhigh\n", terms)
        got = self.launch("review")
        self.assertEqual(got.returncode, 7, got.stderr)
        args = json.loads(got.stdout)["args"]
        self.assertEqual(args[:2], ["--model", "gpt-6.1-sol"])
        self.assertEqual(args[2::2], ["-c", "-c"])
        self.assertEqual(tomllib.loads("\n".join(args[3::2])), {
            "model_reasoning_effort": "xhigh", "developer_instructions": terms + "\n",
        })

    def test_poteto_sol_inlines_the_codex_skill_and_adapter_in_the_standalone_prompt(self):
        self.harness("codex")
        codex_home = self.tmp / "codex settings"
        skill = codex_home / "plugins/cache/pstack-claude/pstack/0.9/skills/poteto-mode"
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_text("Pstack skill.\n")
        (skill / "references/codex-tools.md").write_text("Codex adapter.\n")
        plugins = self.tmp / "codex-plugins.json"
        plugins.write_text(json.dumps({"installed": [
            {"pluginId": "pstack@pstack-claude", "version": "0.9", "enabled": True},
        ]}))
        self.env.update(CODEX_HOME=str(codex_home), TEST_CODEX_PLUGINS=str(plugins))
        got = self.launch("poteto-sol")
        self.assertEqual(got.returncode, 7, got.stderr)
        run = json.loads(got.stdout)
        self.assertEqual(run["role"], ["profile", "poteto-sol"])
        self.assertEqual(run["cwd"], str(self.cwd))
        args = run["args"]
        self.assertEqual(args[:2], ["--model", "gpt-6.2-sol"])
        self.assertEqual(args[2::2], ["-c", "-c"])
        config = tomllib.loads("\n".join(args[3::2]))
        instructions = config.pop("developer_instructions")
        self.assertEqual(config, {"model_reasoning_effort": "high"})
        self.assertIn(str(skill), instructions)
        self.assertIn('reasoning_effort: "medium"', instructions)
        self.assertTrue(instructions.endswith("\nPstack skill.\n\nCodex adapter.\n"))
        self.assertNotIn("Poteto lead terms", instructions)
        self.assertFalse((self.tmp / "state").exists())

    def test_refuses_missing_profiles_and_legacy_lead_terms(self):
        self.assertEqual(self.launch("--help").returncode, 0)
        self.assertEqual(self.launch().returncode, 2)
        self.assertIn("no profile 'missing'", self.launch("missing").stderr)
        self.profile("legacy", "description: Existing lead.\n", "Report to CHIEF.")
        got = self.launch("legacy")
        self.assertEqual(got.returncode, 1)
        self.assertIn("LEAD.md", got.stderr)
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
        self.replies = {"/query": {"rows": []}}
        self.env = dict(os.environ, PATH=f"{self.tmp}:{os.environ['PATH']}", LEDGER_DIR=str(self.tmp),
                        COS_RESTATE_ADMIN=admin(self, self.replies))

    def lead(self, pr, **marks):
        key = f"{self.tmp.resolve().name}/cor-1838"
        self.replies["/query"] = {"rows": [{"service_name": "Owner", "service_key": key, "key": "prs",
                                            "value_utf8": json.dumps({pr: marks})}]}

    TEXT = ("[#2838 Fix it](https://github.com/o/r/pull/2838) juan/cor-1838 @ 03ffe30 · open"
            " · mergeable: CONFLICTING (main @ 9c1d2e4)\n"
            "checks: 2 pass, 1 fail (tests part 2), 2 pending\n"
            "review: REVIEW_REQUIRED · requested: yhoztak, core · threads: 1 open\n"
            "  a.py:3 bot: Nit: rename u#1\n"
            "ledger: cor-1838 state=review sha=03ffe30 (matches head) · after=cor-1837\n"
            "state: conflict+ci-failed+review-threads")

    def test_prints_the_state_from_one_graphql_call_and_the_wake_from_its_lead(self):
        self.lead(self.PR["url"], wake={"key": f"{self.PR['headRefOid']}/conflict+ci-failed+review-threads/t1",
                                        "id": "w", "open": True, "at": int(time.time()) - 720})
        for target in ("cor-1838", "2838", self.PR["url"]):
            got = cos(["pr", target], env=self.env)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertEqual(got.stdout, self.TEXT + " → lead woken 12m ago, no push since\n")
        calls = [c for c in (self.tmp / "gh.log").read_text().splitlines()
                 if c.split(" ")[0] in ("api", "pr", "run", "repo", "issue")]
        self.assertEqual([c.split(" -f query=")[0] for c in calls], ["api graphql -f o0=o -f r0=r -F n0=2838"] * 3)
        self.lead("https://github.com/o/r/pull/1", wake={"key": "x", "id": "w", "open": True, "at": 1})
        got = cos(["pr", "cor-1838"], env=self.env)
        self.assertEqual((got.returncode, got.stdout), (0, self.TEXT + "\n"))

    def test_an_unreachable_restate_leaves_the_wake_out_and_exits_1(self):
        env = dict(self.env, COS_RESTATE_ADMIN=closed_port())
        got = cos(["pr", "cor-1838"], env=env)
        self.assertEqual((got.returncode, got.stdout), (1, self.TEXT + "\n"))
        self.assertRegex(got.stderr, r"\Acos pr: restate: unreachable: POST \S+/query: .*: the last wake is left out\n\Z")
        # A PR URL with no ledger needs no Restate read.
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


class DoctorAdmin(Admin):
    """The admin stub answering /query from replies[<the table the query reads>]."""

    def do_POST(self):
        sql = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)))["query"]
        self.reply(self.server.replies.get(re.search(r"FROM (\w+)", sql).group(1), {"rows": []}))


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
        # Every job loaded but the retired heartbeat's, which is loaded while heartbeat-loaded exists.
        stub(self.bin, "launchctl", f'case $2 in */com.0xjgv.cos-heartbeat) [ -e "{self.dir}/heartbeat-loaded" ] || '
                                    f'exit 113;; *) [ -e "{self.dir}/unloaded" ] && exit 113;; esac; echo loaded')
        stub(self.bin, "gh", 'echo "  ✓ Logged in to github.com account alice (keyring)"\n'
                              'echo "  ✓ Logged in to github.com account bob (keyring)"')
        self.ps = self.dir / "ps.txt"
        self.ps.write_text("")
        stub(self.bin, "ps", f'cat "{self.ps}"')
        self.home = self.dir / "home"
        # Logs each call outside the machine; who answers from who.json, send fails while send-fails exists.
        self.logs = Path(tempfile.mkdtemp(prefix="cos doctor logs "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.logs)])
        (self.logs / "who.json").write_text('{"person": "the-human", "sessions": []}')
        reason = stub(self.dir, "reason-network", f'echo "$*" >>"{self.logs}/reason.log"\n'
                      f'case $1 in who) cat "{self.logs}/who.json";; send) [ ! -e "{self.logs}/send-fails" ];; esac')
        (self.home / ".reason/bin").mkdir(parents=True)
        (self.home / ".reason/bin/reason-network").symlink_to(reason)
        self.state = self.dir / "state"
        for ledger in ("cos-a", "cos-b"):
            (self.state / ledger).mkdir(parents=True)
            (self.state / ledger / "events.jsonl").write_text("")
        self.replies = {}
        server = ThreadingHTTPServer(("127.0.0.1", 0), DoctorAdmin)
        server.replies = self.replies
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.up = f"http://127.0.0.1:{server.server_port}"
        # The registered endpoint: the stub answers its /health too.
        self.replies["/deployments"] = {"deployments": [{"uri": self.up + "/", "id": "dp_1", "services": [{"name": "PR"}]}]}
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin", HOME=str(self.home), COS_STATE=str(self.state),
                        COS_RESTATE_ADMIN=self.up)
        self.env.pop("REASON_NETWORK", None)
        self.env.pop("COS_LEDGER_S", None)

    def doctor(self, *args):
        return cos(["doctor", *args], argv0=self.bin / "cos", env=self.env)

    def ledger(self, name, *states):
        """A ledger directory with one task per state, each moved there from todo (left at todo for None)."""
        events = []
        for n, state in enumerate(states):
            events.append({"kind": "new", "task": f"t{n}", "title": "T"})
            if state:
                events.append({"kind": "set", "task": f"t{n}", "fields": {"state": state}})
        (self.state / name).mkdir(exist_ok=True)
        (self.state / name / "events.jsonl").write_text("".join(
            json.dumps({"seq": seq, "v": 3, "at": "2026-11-27T00:00:00Z", **e}) + "\n" for seq, e in enumerate(events, 1)))

    def pops(self):
        """The text of each pop-up sent to the human so far."""
        log = self.logs / "reason.log"
        return [line.removeprefix("send --notify the-human ") for line in log.read_text().splitlines()
                if line.startswith("send ")] if log.exists() else []

    def alerted(self):
        record = self.state / ".doctor-alerted.json"
        return json.loads(record.read_text()) if record.exists() else None

    def test_healthy(self):
        pkg = cli.PKG / "bin"
        self.ps.write_text(f"   11     1 bash {pkg}/cos-start a\n")
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertNotIn("com.0xjgv.cos-heartbeat", got.stdout)
        for want in (f"cos {__version__}", f"ledger: {self.bin}/ledger", "s1r 0.3.0", "gh accounts: alice, bob",
                     "launchd com.0xjgv.restate-server: loaded", "launchd com.0xjgv.cos-durable: loaded",
                     "launchd com.0xjgv.cos-doctor: loaded",
                     f"restate-server: {self.bin}/restate-server", f"restate admin {self.env['COS_RESTATE_ADMIN']}: up",
                     "rex: ", "reason-network: ", f"cos: {self.bin}/cos"):
            self.assertIn(want, got.stdout)
        self.assertNotIn("PROBLEM", got.stdout)
        self.assertNotIn("warning", got.stdout)

    def test_jobs_loaded_as_launch_daemons_count_and_a_retired_one_names_its_removal(self):
        # A machine with no screen login: no gui domain, every job a LaunchDaemon, the heartbeat's among them.
        stub(self.bin, "launchctl", 'case $2 in system/*) echo loaded;; *) exit 113;; esac')
        got = self.doctor()
        self.assertEqual(got.returncode, 1, got.stdout)
        for label in ("restate-server", "cos-durable", "cos-doctor"):
            self.assertIn(f"launchd com.0xjgv.{label}: loaded (system)", got.stdout)
        problems = [line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")]
        self.assertEqual(problems, ["PROBLEM launchd com.0xjgv.cos-heartbeat: loaded as a LaunchDaemon, but cos no "
                                    "longer ships it; as an admin, run `sudo launchctl bootout "
                                    "system/com.0xjgv.cos-heartbeat` and remove "
                                    "/Library/LaunchDaemons/com.0xjgv.cos-heartbeat.plist"], got.stdout)

    def test_old_names_warn_without_failing(self):
        self.ps.write_text("   24     1 bash /u/.local/bin/cos-start a\n"
                           "   25     1 vim distill\n"
                           "   26     1 bash /u/.local/bin/distill\n")  # the Bash distill, still running
        stub(self.bin, "cos-close", "exit 0")  # left by an old install
        stub(self.bin, "distill", "exit 0")  # the Bash distill, before distill.py
        got = self.doctor()
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertIn(f"warning: {self.bin}/cos-close is an old cos command; use `cos close`", got.stdout)
        self.assertIn(f"warning: {self.bin}/distill is an old cos command; use `cos distill`", got.stdout)
        for pid in (24, 26):
            self.assertIn(f"warning: pid {pid} runs", got.stdout)
        self.assertNotIn("warning: pid 25", got.stdout)  # an editor

    def test_problems_fail(self):
        (self.dir / "heartbeat-loaded").touch()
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
                     "launchd com.0xjgv.restate-server: not loaded", "launchd com.0xjgv.cos-durable: not loaded",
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

    def test_a_ledger_with_open_tasks_needs_a_ledger_tick_due_less_than_3_ticks_ago(self):
        self.ledger("cos-a", None, "done")  # open, and Restate holds no Ledger for it
        self.ledger("cos-b", "active")  # open, its tick due 18 minutes ago
        self.ledger("cos-c", "review")  # open, its tick due 15 minutes ago: not 3 ticks of 330 s
        self.ledger("cos-d", "done", "dropped")  # nothing open, no Ledger
        self.ledger("cos-e", "blocked")  # open, its tick due in 5 minutes
        self.ledger(".old", "active")  # no ledger name, so no Ledger to start
        (self.state / "cos-f").mkdir()
        (self.state / "cos-f/events.jsonl").write_text("junk\n")  # unreadable, so checked as open
        self.replies["state"] = {"rows": [{"service_key": key, "value_utf8": json.dumps(time.time() + seconds)}
                                          for key, seconds in (("cos-b", -1080), ("cos-c", -900), ("cos-e", 300))]}
        kick = (f"`launchctl kickstart -k gui/{os.getuid()}/com.0xjgv.cos-durable` "
                "(a LaunchDaemon: `sudo launchctl kickstart -k system/com.0xjgv.cos-durable`)")
        missing = "open tasks and no Ledger tick in Restate; restart `cos durable serve` to start it: " + kick
        want = [f"PROBLEM ledger cos-a: {missing}",
                "PROBLEM ledger cos-b: its Ledger tick was due 18 minutes ago, more than 3 ticks late; a paused "
                f"invocation holds it, or `cos durable serve` is down: {kick}",
                f"PROBLEM ledger cos-f: {missing}"]
        for args in ((), ("--alert",)):
            got = self.doctor(*args)
            self.assertEqual(got.returncode, 1, got.stdout)
            self.assertEqual([line for line in got.stdout.splitlines() if line.startswith("PROBLEM ")], want, args)
        self.assertEqual(self.pops(), [f"cos doctor: {line.removeprefix('PROBLEM ')}" for line in want])
        self.assertEqual(self.alerted(), ["ledger:cos-a", "ledger:cos-b", "ledger:cos-f"])

    def test_alert_pops_up_a_down_endpoint_or_none_registered(self):
        down = closed_port()
        self.replies["/deployments"] = {"deployments": [{"uri": down + "/", "id": "dp_1", "services": [{"name": "PR"}]}]}
        kick = (f"`launchctl kickstart -k gui/{os.getuid()}/com.0xjgv.cos-durable` "
                "(a LaunchDaemon: `sudo launchctl kickstart -k system/com.0xjgv.cos-durable`)")
        for args in ((), ("--alert",)):
            got = self.doctor(*args)
            self.assertEqual(got.returncode, 1, got.stdout)
            self.assertIn(f"PROBLEM cos durable serve does not answer (GET {down}/health: ", got.stdout)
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

    def test_alert_writes_only_its_record_and_calls_no_gh_or_launchctl(self):
        stub(self.bin, "gh", f'echo "$*" >>"{self.logs}/gh.log"')
        stub(self.bin, "launchctl", f'echo "$*" >>"{self.logs}/launchctl.log"')
        self.ledger("cos-a", "active")

        def files():
            return {p: p.read_bytes() if p.is_file() else None for p in self.dir.rglob("*")}

        before = files()
        self.assertEqual(self.doctor("--alert").returncode, 1)
        after, record = files(), self.state / ".doctor-alerted.json"
        self.assertEqual(set(after) - set(before), {record})
        self.assertEqual({p: body for p, body in after.items() if p != record}, before)
        self.assertEqual(sorted(p.name for p in self.logs.iterdir()), ["reason.log", "who.json"])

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
        self.assertEqual(got.stdout, f"restate admin {url}: up\ndeployment http://127.0.0.1:19080/: dp_1\n"
                                     "PR objects: 2\nBranch objects: 1\nPoller objects: 0\n")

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
    def test_install_launchd_points_at_the_installed_cos(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            (root / "bin").mkdir()
            stub(root / "bin", "launchctl", f'echo "$*" >>"{root}/launchctl.log"')
            stub(root / "bin", "restate-server", "exit 0")
            env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin",
                       REX_SERVER="unix:///rex/server.sock", COS_STATE=str(root / "state"))
            got = cos(["install-launchd"], argv0=root / "tools/cos", env=env)
            self.assertEqual(got.returncode, 0, got.stderr)
            agents = root / "home/Library/LaunchAgents"
            distill = agents / "com.0xjgv.distill.plist"
            self.assertFalse((agents / "com.0xjgv.cos-heartbeat.plist").exists())
            server, durable = agents / "com.0xjgv.restate-server.plist", agents / "com.0xjgv.cos-durable.plist"
            mates = agents / "com.0xjgv.cos-teammates.plist"
            text = distill.read_text()
            self.assertIn(f"<string>exec '{root}/tools/cos' distill</string>", text)
            self.assertIn(f"<string>{root}/home/.local/state/cos/distill/launchd.log</string>", text)
            server_text, durable_text = server.read_text(), durable.read_text()
            self.assertIn(f"<string>{root}/bin/restate-server</string>\n    <string>--no-logo</string>", server_text)
            for key, value in (("RESTATE_NODE_NAME", "cos"), ("RESTATE_BASE_DIR", f"{root}/state/.restate"), ("RESTATE_BIND_IP", "127.0.0.1"),
                               ("RESTATE_INGRESS__BIND_PORT", "18080"), ("RESTATE_ADMIN__BIND_PORT", "19070"),
                               ("RESTATE_BIND_PORT", "15122"), ("RESTATE_ROCKSDB_TOTAL_MEMORY_SIZE", "256 MiB")):
                self.assertIn(f"<key>{key}</key>\n    <string>{value}</string>", server_text)
            self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>durable</string>\n"
                          "    <string>serve</string>", durable_text)
            self.assertIn(f"<key>PATH</key>\n    <string>{root / 'bin'}:/usr/bin:/bin</string>", durable_text)
            self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex/server.sock</string>", durable_text)
            mates_text = mates.read_text()
            self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>teammate</string>\n"
                          "    <string>host</string>", mates_text)
            self.assertIn(f"<key>PATH</key>\n    <string>{root / 'bin'}:/usr/bin:/bin</string>", mates_text)
            for body in (server_text, durable_text, mates_text):
                self.assertIn("<key>KeepAlive</key>\n  <true/>", body)
            doctor = agents / "com.0xjgv.cos-doctor.plist"
            doctor_text = doctor.read_text()
            self.assertIn(f"<string>{root}/tools/cos</string>\n    <string>doctor</string>\n"
                          "    <string>--alert</string>", doctor_text)
            self.assertIn("<key>RunAtLoad</key>\n  <true/>\n  <key>StartInterval</key>\n  <integer>900</integer>",
                          doctor_text)
            self.assertIn(f"<key>PATH</key>\n    <string>{root / 'bin'}:/usr/bin:/bin</string>", doctor_text)
            self.assertIn("<key>REX_SERVER</key>\n    <string>unix:///rex/server.sock</string>", doctor_text)
            self.assertEqual(doctor_text.count(f"<string>{root}/home/.local/state/cos/doctor-launchd.log</string>"), 2)
            self.assertTrue((root / "state/.restate").is_dir())
            for agent, body in ((distill, text), (server, server_text), (durable, durable_text), (doctor, doctor_text),
                                (mates, mates_text)):
                self.assertNotRegex(body, r"__[A-Z]+(_[A-Z]+)*__")
                self.assertNotIn("/Users/juan", body)
                self.assertEqual(subprocess.run(["plutil", "-lint", str(agent)], capture_output=True).returncode, 0)
            self.assertTrue((root / "home/.local/state/cos/distill").is_dir())
            uid = os.getuid()
            self.assertEqual((root / "launchctl.log").read_text(),
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.distill\nbootout gui/{uid} {distill}\nbootstrap gui/{uid} {distill}\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.restate-server\nbootout gui/{uid} {server}\nbootstrap gui/{uid} {server}\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.cos-durable\nbootout gui/{uid} {durable}\nbootstrap gui/{uid} {durable}\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.cos-doctor\nbootout gui/{uid} {doctor}\nbootstrap gui/{uid} {doctor}\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.cos-teammates\nbootout gui/{uid} {mates}\nbootstrap gui/{uid} {mates}\n")
            self.assertEqual(cos(["install-launchd", "--bogus"], env=env).returncode, 2)

    def test_restate_server_missing_fails_only_its_job(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            (root / "bin").mkdir()
            stub(root / "bin", "launchctl", f'echo "$*" >>"{root}/launchctl.log"; [ "$1" != print ]')
            env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin",
                       COS_STATE=str(root / "state"))
            got = cos(["install-launchd"], argv0=root / "tools/cos", env=env)
            self.assertEqual(got.returncode, 1)
            self.assertIn("restate-server is not on PATH: brew install restatedev/tap/restate-server", got.stderr)
            agents = root / "home/Library/LaunchAgents"
            self.assertFalse((agents / "com.0xjgv.restate-server.plist").exists())
            for label in ("distill", "cos-durable", "cos-doctor", "cos-teammates"):
                self.assertIn(f"Loaded {agents}/com.0xjgv.{label}.plist", got.stdout)

    def setup_jobs(self, root):
        """A stub launchctl (loaded when `print` finds the label in loaded.txt) and the jobs installed once."""
        (root / "bin").mkdir()
        stub(root / "bin", "launchctl",
             f'echo "$*" >>"{root}/launchctl.log"\n'
             f'[ "$1" = print-disabled ] && {{ cat "{root}/disabled.txt" 2>/dev/null; exit 0; }}\n'
             f'[ "$1" = print ] || exit 0\ngrep -qx "${{2##*/}}" "{root}/loaded.txt" 2>/dev/null')
        stub(root / "bin", "restate-server", "exit 0")
        env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin", REX_SERVER="unix:///rex",
                   COS_STATE=str(root / "state"))
        got = cos(["install-launchd"], argv0=root / "tools/cos", env=env)
        self.assertEqual(got.returncode, 0, got.stderr)
        (root / "loaded.txt").write_text("com.0xjgv.distill\ncom.0xjgv.restate-server\ncom.0xjgv.cos-durable\n"
                                         "com.0xjgv.cos-doctor\ncom.0xjgv.cos-teammates\n")
        (root / "launchctl.log").unlink()
        return env, root / "home/Library/LaunchAgents"

    def test_a_loaded_job_with_the_same_file_keeps_running(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            env, agents = self.setup_jobs(root)
            for args, unchanged in ((["install-launchd"], 5), (["install-launchd", "--refresh"], 4)):
                got = cos(args, argv0=root / "tools/cos", env=env)
                self.assertEqual(got.returncode, 0, got.stderr)
                self.assertEqual(got.stdout.count("Unchanged "), unchanged, got.stdout)
            self.assertIn(f"Restarted {agents}/com.0xjgv.cos-durable.plist", got.stdout)
            log = (root / "launchctl.log").read_text()
            self.assertNotIn("boot", log)
            self.assertEqual(log.count("kickstart"), 1, log)
            self.assertIn(f"kickstart -k gui/{os.getuid()}/com.0xjgv.cos-durable\n", log)
            # An unloaded job is loaded again even when its file is the same.
            (root / "loaded.txt").write_text("com.0xjgv.distill\n")
            got = cos(["install-launchd", "--refresh"], argv0=root / "tools/cos", env=env)
            self.assertIn(f"Loaded {agents}/com.0xjgv.cos-doctor.plist", got.stdout)
            self.assertIn(f"Loaded {agents}/com.0xjgv.cos-durable.plist", got.stdout)
            self.assertIn(f"Unchanged {agents}/com.0xjgv.distill.plist", got.stdout)

    BOOT_LABELS = ("com.0xjgv.distill", "com.0xjgv.restate-server", "com.0xjgv.cos-durable",
                   "com.0xjgv.cos-doctor", "com.0xjgv.cos-teammates")

    def boot_machine(self, root):
        (root / "bin").mkdir()
        (root / "daemons").mkdir()
        # A job is loaded in system while root's stub launchctl below has bootstrapped it.
        stub(root / "bin", "launchctl",
             f'echo "$*" >>"{root}/launchctl.log"\ncase "$1 $2" in\n'
             f'"print-disabled "*|"print gui/{os.getuid()}/com.0xjgv.cos-doctor") exit 0;;\n'
             f'"print system/"*) [ -e "{root}/loaded/${{2#system/}}" ];;\n*) exit 1;;\nesac')
        stub(root / "bin", "restate-server", "exit 0")
        env = dict(os.environ, HOME=str(root / "home"), PATH=f"{root / 'bin'}:/usr/bin:/bin",
                   REX_SERVER="unix:///rex", COS_STATE=str(root / "state"), LANG="en_US.UTF-8")
        code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); sys.argv[0] = {str(root / 'tools/cos')!r}; "
                f"from pathlib import Path; from cos import cli; cli.LAUNCH_DAEMONS = Path({str(root / 'daemons')!r}); "
                "sys.exit(cli.main(sys.argv[1:]))")

        def boot(*args, **shell):
            got = subprocess.run([sys.executable, "-c", code, "install-launchd", *args],
                                 capture_output=True, text=True, env=dict(env, **shell))
            return got, got.stdout.splitlines()[-1].strip() if got.stdout else ""

        def run_as_root(command):
            root_bin = root / "root-bin"
            root_bin.mkdir(exist_ok=True)
            stub(root_bin, "install", 'shift 6; cp "$1" "$2"')
            stub(root_bin, "launchctl",
                 f'echo "$*" >>"{root}/root-launchctl.log"\nmkdir -p "{root}/loaded"\ncase $1 in\n'
                 f'bootstrap) [ ! -e "{root}/fail-bootstrap" ] || exit 5; touch "{root}/loaded/$(basename "$3" .plist)";;\n'
                 f'bootout) rm -f "{root}/loaded/${{2#system/}}";;\nesac')
            return subprocess.run(command.removeprefix("sudo "), shell=True, capture_output=True, text=True,
                                  env=dict(env, PATH=f"{root_bin}:/usr/bin:/bin"))

        return boot, run_as_root

    def test_boot_stages_daemons_and_loads_nothing(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            boot, _ = self.boot_machine(root)
            got, command = boot("--boot")
            self.assertEqual(got.returncode, 0, got.stderr)
            user = pwd.getpwuid(os.getuid())
            for label in self.BOOT_LABELS:
                staged = root / "state/boot" / f"{label}.plist"
                self.assertIn(f"Staged {staged} for {root}/daemons/{label}.plist", got.stdout)
                text = staged.read_text()
                self.assertNotRegex(text, r"__[A-Z]+(_[A-Z]+)*__")
                self.assertIn(str(root / "tools/cos") if label != "com.0xjgv.restate-server" else
                              str(root / "bin/restate-server"), text)
                self.assertEqual(subprocess.run(["plutil", "-lint", str(staged)], capture_output=True).returncode, 0)
                job = plistlib.loads(staged.read_bytes())
                self.assertEqual((job["UserName"], job["GroupName"]), (user.pw_name, cli.grp.getgrgid(user.pw_gid).gr_name))
                self.assertEqual({k: job["EnvironmentVariables"][k] for k in ("HOME", "USER", "LOGNAME", "LANG")},
                                 {"HOME": str(root / "home"), "USER": user.pw_name, "LOGNAME": user.pw_name,
                                  "LANG": "en_US.UTF-8"})
            self.assertTrue((root / "state/.restate").is_dir())
            log = (root / "launchctl.log").read_text()
            self.assertNotIn("boot", log)
            self.assertIn("print-disabled system\n", log)
            self.assertIn(f"warning: com.0xjgv.cos-doctor is loaded in gui/{os.getuid()} too", got.stdout)
            self.assertEqual(got.stdout.count("warning:"), 1, got.stdout)
            self.assertTrue(command.startswith("sudo sh -c "), got.stdout)
            self.assertIn("plutil -extract UserName raw", command)
            self.assertEqual(boot("--boot", "--refresh")[0].returncode, 2)

    def test_root_refuses_a_staged_job_that_runs_as_another_user(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            boot, run_as_root = self.boot_machine(root)
            _, command = boot("--boot")
            server = root / "state/boot/com.0xjgv.restate-server.plist"
            server.write_bytes(plistlib.dumps(dict(plistlib.loads(server.read_bytes()), UserName="root")))
            ran = run_as_root(command)
            self.assertEqual(ran.returncode, 1)
            self.assertIn(f"refusing {server}", ran.stderr)
            self.assertEqual(sorted(p.name for p in (root / "daemons").iterdir()), ["com.0xjgv.distill.plist"])
            got, command = boot("--boot")
            self.assertIn(f"Unchanged {root}/daemons/com.0xjgv.distill.plist", got.stdout)
            self.assertNotIn("com.0xjgv.distill ", command)

    def test_the_root_command_installs_and_reloads_each_staged_job(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            boot, run_as_root = self.boot_machine(root)
            _, command = boot("--boot")
            ran = run_as_root(command)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            for label in self.BOOT_LABELS:
                self.assertEqual((root / "daemons" / f"{label}.plist").read_bytes(),
                                 (root / "state/boot" / f"{label}.plist").read_bytes())
            self.assertEqual((root / "root-launchctl.log").read_text(), "".join(
                f"bootout system/{label}\nbootstrap system {root}/daemons/{label}.plist\n" for label in self.BOOT_LABELS))
            got, _ = boot("--boot")
            self.assertEqual(got.stdout.count("Unchanged "), 5, got.stdout)
            self.assertNotIn("sudo", got.stdout)

    def test_a_rerun_stages_an_installed_job_whose_bootstrap_failed(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            boot, run_as_root = self.boot_machine(root)
            _, command = boot("--boot")
            (root / "fail-bootstrap").touch()
            self.assertNotEqual(run_as_root(command).returncode, 0)
            (root / "fail-bootstrap").unlink()
            distill = root / "daemons/com.0xjgv.distill.plist"
            self.assertEqual(distill.read_bytes(), (root / "state/boot/com.0xjgv.distill.plist").read_bytes())
            got, command = boot("--boot")
            self.assertIn(f"Staged {root}/state/boot/com.0xjgv.distill.plist for {distill}", got.stdout)
            self.assertNotIn("Unchanged", got.stdout)
            ran = run_as_root(command)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            got, _ = boot("--boot")
            self.assertEqual(got.stdout.count("Unchanged "), 5, got.stdout)

    def test_refresh_of_a_boot_install_stages_durable_for_the_admin_to_restart(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            boot, run_as_root = self.boot_machine(root)
            _, command = boot("--boot")
            self.assertEqual(run_as_root(command).returncode, 0)
            installer = {"PATH": f"{root / 'bin'}:/usr/bin:/bin:/opt/other", "REX_SERVER": "unix:///other",
                         "COS_STATE": str(root / "other"), "LANG": "C"}
            got, command = boot("--refresh", **installer)
            self.assertEqual(got.returncode, 0, got.stderr)
            durable = "com.0xjgv.cos-durable"
            self.assertIn(f"Staged {root}/state/boot/{durable}.plist for {root}/daemons/{durable}.plist", got.stdout)
            self.assertEqual(got.stdout.count("Unchanged "), 4, got.stdout)
            self.assertFalse((root / "other").exists())
            (root / "root-launchctl.log").unlink()
            ran = run_as_root(command)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            self.assertEqual((root / "root-launchctl.log").read_text(),
                             f"bootout system/{durable}\nbootstrap system {root}/daemons/{durable}.plist\n")

    def test_a_disabled_job_is_skipped_and_a_failed_one_does_not_stop_the_next(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            env, agents = self.setup_jobs(root)
            (root / "loaded.txt").write_text("")
            (root / "disabled.txt").write_text('\t\t"com.0xjgv.distill" => disabled\n')
            got = cos(["install-launchd"], argv0=root / "tools/cos", env=env)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertIn("Skipped com.0xjgv.distill: disabled in launchd", got.stdout)
            self.assertNotIn(f"bootstrap gui/{os.getuid()} {agents}/com.0xjgv.distill.plist",
                             (root / "launchctl.log").read_text())
            self.assertIn(f"Loaded {agents}/com.0xjgv.cos-doctor.plist", got.stdout)
            (root / "disabled.txt").unlink()
            stub(root / "bin", "launchctl", '[ "$1" = print ] && exit 1\n[ "$1" = bootstrap ] && case $3 in *distill*) exit 5;; esac; exit 0')
            (agents / "com.0xjgv.cos-doctor.plist").write_text("changed")
            got = cos(["install-launchd"], argv0=root / "tools/cos", env=env)
            self.assertEqual(got.returncode, 1)
            self.assertIn("com.0xjgv.distill.plist failed", got.stderr)
            self.assertIn(f"Loaded {agents}/com.0xjgv.cos-doctor.plist", got.stdout)

    def test_refresh_keeps_the_jobs_env_and_removes_retired_jobs(self):
        with tempfile.TemporaryDirectory(prefix="cos launchd ") as folder:
            root = Path(folder)
            env, agents = self.setup_jobs(root)
            doctor, durable = agents / "com.0xjgv.cos-doctor.plist", agents / "com.0xjgv.cos-durable.plist"
            distill = agents / "com.0xjgv.distill.plist"
            distill.unlink()
            # The heartbeat job an older cos installed, and another job this cos no longer ships.
            beat = agents / "com.0xjgv.cos-heartbeat.plist"
            beat.write_text(doctor.read_text().replace("com.0xjgv.cos-doctor", "com.0xjgv.cos-heartbeat")
                            .replace("<string>doctor</string>\n    <string>--alert</string>",
                                     "<string>heartbeat</string>\n    <string>--once</string>\n    <string>--all</string>"))
            retired = agents / "com.0xjgv.cos-old.plist"
            retired.write_text(doctor.read_text().replace("com.0xjgv.cos-doctor", "com.0xjgv.cos-old"))
            other = agents / "com.0xjgv.ssh-keys.plist"
            other.write_text(doctor.read_text().replace(str(root / "tools/cos"), "/usr/bin/ssh-add"))
            doctor.write_text(doctor.read_text().replace("<integer>900</integer>", "<integer>60</integer>"))
            # A durable job from before it carried REX_SERVER: the doctor job's is kept.
            rex = "    <key>REX_SERVER</key>\n    <string>unix:///rex</string>\n"
            self.assertIn(rex, durable.read_text())
            durable.write_text(durable.read_text().replace(rex, ""))
            shell = dict(env, PATH=f"{root / 'bin'}:/usr/bin:/bin:/lead/shims", REX_SERVER="unix:///elsewhere",
                         COS_STATE=str(root / "elsewhere"))
            got = cos(["install-launchd", "--refresh"], argv0=root / "tools/cos", env=shell)
            self.assertEqual(got.returncode, 0, got.stderr)
            for job in (doctor, durable):
                text = job.read_text()
                self.assertIn(f"<string>{root / 'bin'}:/usr/bin:/bin</string>", text)
                self.assertIn(rex, text)
            self.assertIn("<integer>900</integer>", doctor.read_text())
            self.assertFalse(distill.exists(), "a refresh installs no job this cos did not have")
            self.assertFalse(beat.exists())
            self.assertFalse(retired.exists())
            self.assertTrue(other.exists())
            self.assertIn(f"Removed {beat}: cos no longer ships it", got.stdout)
            self.assertIn(f"<string>{root}/state/.restate</string>", (agents / "com.0xjgv.restate-server.plist").read_text())
            self.assertFalse((root / "elsewhere").exists())
            uid = os.getuid()
            self.assertEqual((root / "launchctl.log").read_text(),
                             f"bootout gui/{uid} {beat}\nbootout gui/{uid} {retired}\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.restate-server\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.cos-durable\n"
                             f"bootout gui/{uid} {durable}\nbootstrap gui/{uid} {durable}\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.cos-doctor\n"
                             f"bootout gui/{uid} {doctor}\nbootstrap gui/{uid} {doctor}\n"
                             f"print-disabled gui/{uid}\nprint gui/{uid}/com.0xjgv.cos-teammates\n")
            # Another cos's jobs (a trial install) are not this one's to refresh or retire.
            (root / "launchctl.log").unlink()
            got = cos(["install-launchd", "--refresh"], argv0=root / "trial/cos", env=shell)
            self.assertEqual((got.returncode, got.stdout), (0, ""), got.stderr)
            self.assertFalse((root / "launchctl.log").exists())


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
            stub(folder, "ps", "cat <<'EOF'\n" + "".join(f"{pids[n]} 1 {c}\n" for n, c in rows.items()) + "EOF")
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
        self.reason = stub(bin_dir, "reason-network", """echo 'reason-network: a newer version is out' >&2
[ "$1 $2" = "who --json" ] && echo '{"person": "me",
  "sessions": [{"address": "me/other", "is_me": false}, {"address": "me/fix-login", "is_me": true}]}'""")
        stub(bin_dir, "gh", f'case "$1 $2" in "api graphql") cat "{self.root}/pr.json" ;; *) exit 1 ;; esac')
        pr = dict(PrTests.PR, url=self.URL, number=7, headRefName="Feat/7", headRepository={"nameWithOwner": "o/r"})
        (self.root / "pr.json").write_text(json.dumps({"data": {"p0": {"pullRequest": pr}}}))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Ingress)
        self.server.seen, self.server.replies = [], {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", COS_STATE=str(self.root / "state"),
                        REASON_NETWORK=str(self.reason), CLAUDE_CODE_SESSION_ID="conv-1",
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
               "via": "watch"}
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

    def test_refusals(self):
        bad = cos(["watch", "https://github.com/o/r/issues/7"], env=self.env)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("usage: cos watch <PR url>", bad.stderr)
        self.assertEqual(cos(["watch", self.URL, "--bogus"], env=self.env).returncode, 2)
        self.assertEqual(cos(["unwatch"], env=self.env).returncode, 2)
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
