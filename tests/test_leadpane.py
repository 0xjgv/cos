import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from herdr_harness import herdr_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cos.bin import leadpane, profiles


class StartCommand(unittest.TestCase):
    def test_new_lead_uses_herdr_and_rerun_reuses_its_viewer(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        sock, server = herdr_server(self)
        machine = "a" * 32
        server.results["server.status"] = {"core": {"id": machine}}
        server.results["terminal.run"] = {"address": "t2"}
        repo, ledger, cmds = root / "repo", root / "ledger", root / "bin"
        for path in (ledger, cmds):
            path.mkdir()
        log = root / "rex.log"
        brief = root / "brief.md"
        brief.write_text("Look at HEAD.\n")
        env = dict(os.environ, PYTHONPATH=str(profiles.PKG.parent), PATH=f"{cmds}{os.pathsep}{os.environ['PATH']}",
                   HOME=str(root), COS_STATE=str(root / "state"), LEDGER_DIR=str(ledger), HC_SOCKET=sock,
                   COS_RESTATE_INGRESS="http://127.0.0.1:9", COS_RESTATE_ADMIN="http://127.0.0.1:9",
                   GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", CODEX_THREAD_ID="chief",
                   CODEX_HOME=str(root / "codex"), GH_CONFIG_DIR=str(root / "gh config"), GH_TOKEN="caller-token")
        for key in ("COS_RUNNER", "COS_HC_NAME", "REX_BLOCK", "REX_SESSION", "REX_SERVER", "LEDGER_AS"):
            env.pop(key, None)

        def stub(name, body):
            path = cmds / name
            path.write_text("#!/bin/sh\n" + body + "\n")
            path.chmod(0o755)

        stub("ledger", 'exec python3 -c \'from cos.ledger.cli import main; raise SystemExit(main())\' "$@"')
        stub("codex", "exit 2")  # the fake core records argv, but does not execute it
        stub("hc", "exit 2")
        stub("gh", "exit 2")
        stub("rex-agents", "exit 2")
        stub("wt-impl", "pwd -P")
        stub("rex", f'''printf '%s\n' "$*" >> "{log}"
case "$4" in
  ls) echo '{{"sessions":[]}}' ;;
  new) echo '{{"session_id":"session:new","initial_windows":[{{"block_ids":["block:view"]}}]}}' ;;
  block) exit 0 ;;
  session) echo '{{"session_id":"session:new"}}' ;;
  *) exit 2 ;;
esac''')
        subprocess.run(["git", "init", "-q", "-b", "test-branch", str(repo)], env=env, check=True)
        cmd = [str(profiles.PKG / "bin/cos-start"), "terra", "--repo", str(repo), "--branch", "test-branch",
               "--title", "Review", "--brief", str(brief), "--done", "Review complete",
               "--harness", "codex:gpt-6.1-terra:low"]

        def start():
            done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout

        self.assertIn("started terra", start())
        task = json.loads(subprocess.check_output(["ledger", "show", "--json", "terra"], env=env))
        run = next(r["params"] for r in server.requests if r["method"] == "terminal.run")
        self.assertEqual(run["name"], "terra")
        self.assertIn(f"GH_CONFIG_DIR={root / 'gh config'}", run["argv"])
        self.assertNotIn("caller-token", " ".join(run["argv"]))
        self.assertEqual(task["fields"]["lead_machine"], machine)
        self.assertEqual(task["fields"]["lead_terminal"], "t2")
        self.assertEqual(task["fields"]["lead_launch"], run["labels"]["cos.launch"])
        self.assertEqual(task["fields"]["lead_pane"], "block:view")
        self.assertIn("block rename -s session:new block:view terra", log.read_text())
        terminal = {"address": "t2", "name": "terra", "state": "live", "labels": run["labels"]}
        server.results.update({"terminal.list": {"terminals": [terminal]}, "terminal.get": terminal})
        self.assertIn("already has a live Herdr terminal", start())
        self.assertEqual(sum(r["method"] == "terminal.run" for r in server.requests), 1)


class HerdrLaunch(unittest.TestCase):
    def setUp(self):
        sandbox = self.enterContext(tempfile.TemporaryDirectory())
        self.worktree = Path(sandbox)
        self.ledger = self.worktree / "ledger"
        self.ledger.mkdir()
        self.task = {"id": "review", "lead": "terra", "state": "active", "fields": {
            "worktree": sandbox, "owner": "codex:chief", "mode": "codemode"}}
        self.machine = "1" * 32
        self.spec = profiles.resolve(harness="codex:gpt-6.1-terra:low")
        self.enterContext(mock.patch.object(leadpane.herdr, "core_id", return_value=self.machine))
        self.enterContext(mock.patch.object(leadpane.herdr, "hc_env",
                                            return_value={"HC_SOCKET": str(self.worktree / "hc.sock")}))
        self.rpc = self.enterContext(mock.patch.object(leadpane.herdr, "rpc"))
        self.ledger_set = self.enterContext(mock.patch.object(leadpane, "ledger_set"))
        self.attach = self.enterContext(mock.patch.object(leadpane, "attach_hc", return_value="block:view"))

    def test_spawn_records_identity_and_same_name_view(self):
        self.rpc.side_effect = [{"terminals": []}, {"address": "t1"}]
        with mock.patch.object(profiles.shutil, "which", return_value="/bin/codex"):
            route = leadpane.start_hc(self.ledger, self.task, spec=self.spec, packet="look at HEAD",
                                      beside="block:parent")
        self.assertEqual(route, {"hc_machine": self.machine, "hc_name": "terra", "hc_terminal": "t1",
                                 "hc_launch": route["hc_launch"], "pane": "block:view"})
        spawned = self.rpc.call_args.kwargs
        self.assertEqual(self.rpc.call_args.args, ("terminal.run",))
        self.assertTrue(spawned["no_parent"])
        self.assertEqual(spawned["name"], "terra")
        self.assertEqual(spawned["labels"], leadpane.launch_labels(self.ledger, self.task, route["hc_launch"]))
        self.assertIn("COS_HC_MACHINE=" + self.machine, spawned["argv"])
        self.assertIn("COS_HC_NAME=terra", spawned["argv"])
        self.assertIn("LEDGER_AS=review", spawned["argv"])
        self.assertIn("shell_environment_policy.set.COS_HC_LAUNCH=" + json.dumps(route["hc_launch"]), spawned["argv"])
        self.assertEqual(spawned["argv"][-1], "look at HEAD")
        self.assertEqual(self.ledger_set.call_args_list[0].args[-1]["lead_launch"], route["hc_launch"])
        self.assertEqual(self.ledger_set.call_args_list[1].args[-1], {"lead_terminal": "t1"})
        self.assertEqual(self.ledger_set.call_args_list[2].args[-1], {"lead_pane": "block:view"})
        self.attach.assert_called_once_with(self.ledger, "terra", "t1", "block:parent")

    def test_pending_launch_with_no_reply_reuses_the_terminal_even_if_rex_fails(self):
        nonce = "2" * 32
        self.task["fields"].update(runner="hc", lead_launch=nonce, lead_machine=self.machine)
        local = {"name": "terra", "state": "live", "address": "t4"}
        self.rpc.side_effect = [{"terminals": [dict(local, address="air/t8"), local]},
                                dict(local, labels=leadpane.launch_labels(self.ledger, self.task, nonce))]
        self.attach.side_effect = leadpane.Error("Rex unavailable")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            route = leadpane.start_hc(self.ledger, self.task, spec=self.spec, packet="look at HEAD")
        self.assertIn("Rex unavailable", err.getvalue())
        self.assertEqual(route["hc_terminal"], "t4")
        self.assertEqual(route["pane"], "")
        self.ledger_set.assert_called_once_with(self.ledger, self.task,
                                                {"lead_launch": nonce, "lead_terminal": None},
                                                {"lead_terminal": "t4"})
        self.assertEqual([c.args[0] for c in self.rpc.call_args_list], ["terminal.list", "terminal.get"])

    def test_name_collision_requires_matching_launch(self):
        other = {"name": "terra", "state": "live", "address": "t7"}
        self.rpc.side_effect = [{"terminals": [other]}, dict(other, labels={"cos.launch": "3" * 32})]
        with self.assertRaisesRegex(leadpane.Error, "belongs to another launch"):
            leadpane.start_hc(self.ledger, self.task, spec=self.spec, packet="nope")
        self.ledger_set.assert_not_called()
        self.attach.assert_not_called()

    def saved_conversation(self):
        native = "abcde-12345"
        config = self.worktree / "codex"
        history = config / "sessions" / "2026"
        history.mkdir(parents=True)
        (history / f"rollout-{native}.jsonl").touch()
        self.task["fields"].update(runner="hc", lead_launch="4" * 32, lead_terminal="t5",
                                   lead_machine=self.machine, lead_home=str(config), lead_conversation=f"codex:{native}",
                                   harness="codex:gpt-6.1-terra:low")
        return native, config

    def test_resume_uses_saved_conversation_and_changes_terminal_identity(self):
        native, config = self.saved_conversation()
        self.rpc.side_effect = [{"terminals": []}, {"address": "t8"}]
        with mock.patch.object(profiles.shutil, "which", return_value="/bin/codex"):
            route = leadpane.resume_hc(self.ledger, self.task, "WAKE test")
        self.assertNotEqual(route["hc_launch"], "4" * 32)
        self.assertEqual(route["hc_terminal"], "t8")
        launched = self.rpc.call_args.kwargs
        self.assertEqual(launched["labels"]["cos.conv"], f"codex:{native}")
        self.assertEqual(launched["argv"][-3:], ["--", native, "WAKE test"])
        self.assertIn("CODEX_HOME=" + str(config.resolve()), launched["argv"])

    def test_definite_spawn_failure_preserves_the_binding_for_next_wake(self):
        self.saved_conversation()
        denied = leadpane.herdr.HerdrError("spawn_failed", "launch rejected", rpc_message="executable missing")
        self.rpc.side_effect = [{"terminals": []}, denied, {"terminals": []}, {"address": "t8"}]
        with mock.patch.object(profiles.shutil, "which", return_value="/bin/codex"):
            with self.assertRaisesRegex(leadpane.herdr.HerdrError, "launch rejected"):
                leadpane.resume_hc(self.ledger, self.task, "WAKE test")
            self.assertEqual(set(self.ledger_set.call_args_list[0].args[-1]), {"lead_resume"})
            prior, updates = self.ledger_set.call_args_list[1].args[-2:]
            self.assertEqual(updates, {"lead_resume": ""})
            self.assertEqual((prior["lead_launch"], prior["lead_terminal"]), ("4" * 32, "t5"))
            self.assertEqual(leadpane.resume_hc(self.ledger, self.task, "WAKE test")["hc_terminal"], "t8")

    def test_ambiguous_spawn_keeps_the_old_binding_until_its_labels_can_be_reconciled(self):
        self.saved_conversation()
        timeout = leadpane.herdr.HerdrError("spawn_failed", "holder timeout", rpc_message="the holder did not answer")
        self.rpc.side_effect = [{"terminals": []}, timeout, {"terminals": []}]
        with mock.patch.object(profiles.shutil, "which", return_value="/bin/codex"):
            with self.assertRaisesRegex(leadpane.Error, "previous Herdr resume is unconfirmed"):
                leadpane.resume_hc(self.ledger, self.task, "WAKE test")
        self.ledger_set.assert_called_once()
        self.task["fields"].update(self.ledger_set.call_args.args[-1])
        calls = self.rpc.call_args_list
        self.assertEqual(calls[-1].kwargs, {"labels": calls[-2].kwargs["labels"], "all": True})
        labels = calls[-2].kwargs["labels"]
        self.rpc.reset_mock(side_effect=True)
        self.rpc.return_value = {"terminals": []}
        with self.assertRaisesRegex(leadpane.Error, "previous Herdr resume is unconfirmed"):
            leadpane.resume_hc(self.ledger, self.task, "WAKE test")
        self.rpc.assert_called_once_with("terminal.list", labels=labels, all=True)
        self.rpc.reset_mock()
        self.rpc.return_value = {"terminals": [{"address": "t8", "name": "terra", "state": "live",
                                                "pid": 120, "labels": labels}]}
        self.assertEqual(leadpane.resume_hc(self.ledger, self.task, "WAKE test")["hc_terminal"], "t8")
        self.rpc.assert_called_once_with("terminal.list", labels=labels, all=True)

    def test_an_abandoned_resume_is_cleared_and_launched_again(self):
        self.saved_conversation()
        staged = {"launch": "5" * 32, "prompt": leadpane.prompt_digest("WAKE test"), "at": int(time.time())}
        self.task["fields"]["lead_resume"] = json.dumps(staged)
        self.rpc.return_value = {"terminals": []}
        with self.assertRaisesRegex(leadpane.Error, "unconfirmed; a resume 10 minutes after it was staged"):
            leadpane.resume_hc(self.ledger, self.task, "WAKE test")
        self.ledger_set.assert_not_called()
        staged["at"] -= leadpane.RESUME_ATTEMPT_S
        self.task["fields"]["lead_resume"] = json.dumps(staged)
        self.rpc.reset_mock(return_value=True)
        self.rpc.side_effect = [{"terminals": []}, {"terminals": []}, {"address": "t8"}]
        with mock.patch.object(profiles.shutil, "which", return_value="/bin/codex"):
            route = leadpane.resume_hc(self.ledger, self.task, "WAKE test")
        self.assertEqual(route["hc_terminal"], "t8")
        cleared, restaged = (c.args[-2:] for c in self.ledger_set.call_args_list[:2])
        self.assertEqual((cleared[0]["lead_resume"], cleared[1]), (json.dumps(staged), {"lead_resume": ""}))
        self.assertEqual(restaged[0]["lead_resume"], "")
        self.assertNotEqual(json.loads(restaged[1]["lead_resume"])["launch"], staged["launch"])

    def test_finished_resume_is_recorded_without_replaying_its_prompt(self):
        self.saved_conversation()
        nonce = "5" * 32
        self.task["fields"]["lead_resume"] = json.dumps({"launch": nonce, "prompt": leadpane.prompt_digest("WAKE test")})
        labels = dict(leadpane.launch_labels(self.ledger, self.task, nonce),
                      **{"cos.conv": self.task["fields"]["lead_conversation"]})
        self.rpc.return_value = {"terminals": [{"address": "t8", "name": "terra", "state": "finished", "labels": labels}]}
        with self.assertRaisesRegex(leadpane.ResumeEnded, "previous Herdr resume ended at t8"):
            leadpane.resume_hc(self.ledger, self.task, "WAKE test")
        self.rpc.assert_called_once_with("terminal.list", labels=labels, all=True)
        self.assertEqual(self.ledger_set.call_args.args[-1], {"lead_resume": "", "lead_terminal": "t8",
                                                            "lead_launch": nonce, "lead_pane": ""})
        self.attach.assert_not_called()

    def test_codex_child_shell_gets_herdr_terminal_id(self):
        harness = self.worktree / "codex"
        harness.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        harness.chmod(0o755)
        argv = profiles.hc_argv(self.spec, str(self.worktree), "terra", None, False, "check", "terms",
                                 {"PATH": str(self.worktree)})
        out = subprocess.check_output(argv, text=True, env=dict(os.environ, HC_TERMINAL_ID="t91")).splitlines()
        self.assertIn('shell_environment_policy.set.HC_TERMINAL_ID="t91"', out)
        self.assertIn('hooks.PostToolUse=[{matcher="Bash",hooks=[{type="command",command="cos claim-hook codex"}]}]', out)
        self.assertEqual(out[-2:], ["--", "check"])

    def test_daemon_environment_does_not_select_the_leads_restate_or_github_account(self):
        harness = self.worktree / "codex"
        inherited = {"COS_RESTATE_INGRESS": "http://core.invalid", "COS_RESTATE_ADMIN": "http://core-admin.invalid",
                     "COS_STATE": "/other-state", "XDG_STATE_HOME": "/other-xdg", "SSH_AUTH_SOCK": "/other-ssh.sock",
                     "REASON_NETWORK": "/other-reason", "COS_RUNNER": "rex-agents",
                     "GH_CONFIG_DIR": "/other-account", "GH_HOST": "other.github", "GH_REPO": "other/repo",
                     "GH_TOKEN": "core-token", "GITHUB_TOKEN": "core-github-token", "COS_GH": "1", "HC_SESSION": "other"}
        observed = " ".join(f'"{key}=${{{key}-}}"' for key in inherited)
        harness.write_text(f'#!/bin/sh\nprintf "%s\\n" {observed}\n')
        harness.chmod(0o755)
        caller = {"PATH": str(self.worktree), "COS_RESTATE_ADMIN": "http://caller-admin.invalid",
                  "GH_CONFIG_DIR": "/caller-account"}
        argv = profiles.hc_argv(self.spec, str(self.worktree), "terra", None, False, "check", "", caller)
        lines = subprocess.check_output(argv, text=True, env=dict(inherited, HC_TERMINAL_ID="t1")).splitlines()
        self.assertEqual(dict(line.split("=", 1) for line in lines), {key: caller.get(key, "") for key in inherited})

    def test_claude_launcher_adds_session_start_and_push_hooks(self):
        settings_dir = self.worktree / "claude-settings"
        settings_dir.mkdir()
        spec = profiles.resolve(harness="claude:haiku:low")
        env = {"PATH": str(self.worktree), "CLAUDE_CONFIG_DIR": str(settings_dir)}
        with mock.patch.object(profiles.shutil, "which", return_value="/bin/claude"):
            argv = profiles.hc_argv(spec, str(self.worktree), "terra", "abcde-12345", False, "check", "terms", env)
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertEqual(settings["hooks"]["SessionStart"], [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}])
        self.assertEqual(settings["hooks"]["PostToolUse"][0]["matcher"], "Bash")
        self.assertEqual(argv[argv.index("--session-id") + 1], "abcde-12345")


if __name__ == "__main__":
    unittest.main()
