"""Covers cos/bin/profiles.py: the harness grammar, a user profile winning a name clash, and the Claude Code
settings a profile's skills, plugins and memory turn into, its permission mode, and the files it inlines."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos.bin import profiles  # noqa: E402


class HarnessTests(unittest.TestCase):
    def test_good_specs(self):
        for spec, want in (("claude:fable:high", ("claude-fable-5-2", "high")),
                           ("claude:sonnet", ("claude-sonnet-5-5", "medium")),
                           ("Claude:claude-opus-5-5:max", ("claude-opus-5-5", "max")),
                           ("codex:gpt-6.1-sol:xhigh", ("gpt-6.1-sol", "xhigh"))):
            got = profiles.parse_harness(spec)
            self.assertEqual((got["model"], got["effort"]), want, spec)
        self.assertEqual(profiles.parse_harness("claude:haiku")["harness"], "claude:haiku:medium")

    def test_bad_specs(self):
        for spec, error in (("claude", "invalid harness spec 'claude': expected harness:model[:effort]"),
                            ("claude:opus:high:x", "invalid harness spec 'claude:opus:high:x': expected harness:model[:effort]"),
                            ("claude::high", "invalid harness spec 'claude::high': empty segment"),
                            ("cursor:x", "unknown harness 'cursor'. Use one of: claude, codex"),
                            ("claude:opus:huge", "invalid harness spec 'claude:opus:huge': effort must be one of low, medium, high, xhigh, max"),
                            ("claude:gpt-6", "unknown claude model 'gpt-6': use fable, opus, sonnet, haiku or a claude-* ID"),
                            ("codex:opus", "unknown codex model 'opus': use a gpt-* ID")):
            with self.assertRaises(profiles.Error, msg=spec) as caught:
                profiles.parse_harness(spec)
            self.assertEqual(str(caught.exception), error)


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.tmp)]))
        self.config, self.claude = self.tmp / "config", self.tmp / "claude"
        env = {"HOME": str(self.tmp / "home"), "XDG_CONFIG_HOME": str(self.config), "CLAUDE_CONFIG_DIR": str(self.claude)}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        for key in ("COS_LEAD_CONFIG", "COS_STATE", "XDG_STATE_HOME", "CODEX_HOME"):
            os.environ.pop(key, None)
        for skill in ("craft", "other", "agent-browser", "teammates"):
            (self.claude / "skills" / skill).mkdir(parents=True)
            (self.claude / "skills" / skill / "SKILL.md").touch()
        (self.claude / "skills/not-a-skill").mkdir()
        self.plugin = self.tmp / "pstack"
        for file in ("skills/poteto-mode/SKILL.md", "docs/harness/claude-code.md"):
            (self.plugin / file).parent.mkdir(parents=True, exist_ok=True)
            (self.plugin / file).write_text(file)
        (self.claude / "plugins").mkdir()
        (self.claude / "plugins/installed_plugins.json").write_text(json.dumps({"plugins": {
            "pstack@cursor-plugins": [{"scope": "user", "installPath": str(self.plugin)}],
            "wio@wio": [{"scope": "user", "installPath": str(self.tmp)}]}}))

    def profile(self, name, frontmatter):
        (self.config / "cos/profiles" / name).mkdir(parents=True)
        (self.config / "cos/profiles" / name / "PROFILE.md").write_text(f"---\n{frontmatter}---\n## Profile: {name}\n")

    def test_no_lists_keeps_the_users_skills_and_plugins_and_gives_the_profile_its_memory(self):
        self.profile("bare", "description: d\n")
        got = profiles.resolve("bare")
        self.assertEqual((got["model"], got["effort"], got["harness"]), ("claude-opus-5-5", "medium", "claude:opus:medium"))
        self.assertEqual(got["settings"], {"autoMemoryDirectory": str(self.tmp / "home/.local/state/cos/profiles/bare/memory")})

    def test_skills_plugins_and_memory_scope_the_lead(self):
        worktree = self.tmp / "wt"
        (worktree / ".claude/skills/repo-skill").mkdir(parents=True)
        (worktree / ".claude/skills/repo-skill/SKILL.md").touch()
        self.profile("trial", "description: d\nharness: claude:sonnet:high\nskills: craft, \nplugins: pstack@cursor-plugins\nmemory: ~/mem\n")
        got = profiles.resolve("trial", worktree=str(worktree))
        self.assertEqual(got["model"], "claude-sonnet-5-5")
        self.assertEqual(got["plugin_dir"], str(self.plugin))
        self.assertEqual(got["settings"], {
            "skillOverrides": {"other": "off", "repo-skill": "off"},
            "enabledPlugins": {"pstack@cursor-plugins": True, "wio@wio": False},
            "autoMemoryDirectory": str(self.tmp / "home/mem")})

    def test_skills_on_turns_a_skill_on_alone_and_over_the_skills_list(self):
        self.profile("alone", "skills_on: other, absent\n")
        self.assertEqual(profiles.resolve("alone")["settings"]["skillOverrides"], {"other": "on", "absent": "on"})
        self.profile("both", "skills: craft\nskills_on: other\n")
        self.assertEqual(profiles.resolve("both")["settings"]["skillOverrides"], {"other": "on"})
        self.assertEqual(profiles.parse(profiles.find("poteto"))[0]["skills_on"],
                         ["how", "why", "blast-radius", "benchmark-checklist"])

    def test_inline_names_plugin_and_absolute_files_in_order(self):
        extra = self.tmp / "extra.md"
        extra.touch()
        self.profile("inl", f"plugins: pstack@cursor-plugins\ninline: PLUGIN/docs/harness/claude-code.md, {extra}\n")
        self.assertEqual(profiles.resolve("inl")["inline"], [str(self.plugin / "docs/harness/claude-code.md"), str(extra)])
        self.profile("bare", "description: d\n")
        self.assertEqual(profiles.resolve("bare")["inline"], [])
        self.assertEqual(profiles.resolve("poteto")["inline"],
                         [str(self.plugin / "skills/poteto-mode/SKILL.md"), str(self.plugin / "docs/harness/claude-code.md")])

    def test_an_empty_plugins_list_turns_every_plugin_off(self):
        self.profile("none", "description: d\nplugins:\n")
        self.assertEqual(profiles.resolve("none")["settings"]["enabledPlugins"],
                         {"pstack@cursor-plugins": False, "wio@wio": False})

    def test_poteto_sol_uses_the_enabled_codex_plugins_reported_version(self):
        codex_home = self.tmp.resolve() / "codex settings"
        os.environ["CODEX_HOME"] = str(codex_home)
        cache = codex_home / "plugins/cache/pstack-claude/pstack"
        files = ("skills/poteto-mode/SKILL.md", "skills/poteto-mode/references/codex-tools.md")
        for version in ("0.9.155", "1.0.0"):
            for file in files:
                target = cache / version / file
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(version)
        entry = {"pluginId": "pstack@pstack-claude", "enabled": True, "version": "0.9.155",
                 "source": {"path": "/marketplace/checkout"}}
        worktree = self.tmp / "worktree"
        worktree.mkdir()
        with mock.patch.object(profiles.subprocess, "run") as run:
            run.return_value.stdout = json.dumps({"installed": [entry]})
            got = profiles.resolve("poteto-sol", worktree=worktree)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["codex", "plugin", "list", "--marketplace", "pstack-claude", "--json"])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(run.call_args.kwargs["cwd"], worktree)
            self.assertEqual(got["harness"], "codex:gpt-6.2-sol:high")
            self.assertEqual(got["plugin_dir"], str(cache / "0.9.155"))
            self.assertEqual(got["inline"], [str(cache / "0.9.155" / file) for file in files])
            self.assertEqual((got["settings"], got["permission_mode"]), ({}, ""))
            (cache / "0.9.155" / files[1]).unlink()
            with self.assertRaisesRegex(profiles.Error, "no file .*codex-tools.md to inline"):
                profiles.resolve("poteto-sol")
            for installed in ([], [{**entry, "enabled": False}]):
                run.return_value.stdout = json.dumps({"installed": installed, "available": [entry]})
                with self.assertRaisesRegex(profiles.Error, "needs the installed and enabled Codex plugin"):
                    profiles.resolve("poteto-sol")

    def test_codex_profile_can_inline_an_absolute_file_without_a_plugin(self):
        file = self.tmp / "extra.md"
        file.touch()
        self.profile("codex-inline", f"harness: codex:gpt-6.2-sol\ninline: {file}\n")
        self.assertEqual(profiles.resolve("codex-inline")["inline"], [str(file)])

    def test_inline_plugin_relative_path_requires_a_plugin_even_when_the_root_file_exists(self):
        file = self.tmp / "extra.md"
        file.touch()
        self.profile("missing-root", f"harness: codex:gpt-6.2-sol\ninline: PLUGIN{file}\n")
        with self.assertRaisesRegex(profiles.Error, "requires a plugin"):
            profiles.resolve("missing-root")

    def test_refusals(self):
        self.profile("missing", "plugins: nope@x\n")
        self.profile("codex", "harness: codex:gpt-6.1-sol\nskills: craft\nmemory: /m\n")
        self.profile("codex-on", "harness: codex:gpt-6.1-sol\nskills_on: how\n")
        self.profile("relative", "memory: mem\n")
        self.profile("codex-mode", "harness: codex:gpt-6.1-sol\npermission_mode: plan\n")
        self.profile("claude-with-codex-plugin", "codex_plugin: pstack@pstack-claude\n")
        self.profile("gone", "plugins: pstack@cursor-plugins\ninline: PLUGIN/nope.md\n")
        self.profile("no-plugin", "inline: PLUGIN/skills/poteto-mode/SKILL.md\n")
        self.profile("rel", "inline: notes.md\n")
        for name, error in (("missing", "profile missing needs the Claude Code plugin nope@x: claude plugin install nope@x"),
                            ("codex", "profile codex: skills, memory apply to claude harnesses only, not codex:gpt-6.1-sol:medium"),
                            ("codex-on", "profile codex-on: skills_on apply to claude harnesses only, not codex:gpt-6.1-sol:medium"),
                            ("codex-mode", "profile codex-mode: permission_mode apply to claude harnesses only, not codex:gpt-6.1-sol:medium"),
                            ("relative", "profile relative: memory must be an absolute path: mem"),
                            ("claude-with-codex-plugin", "profile claude-with-codex-plugin: codex_plugin applies to codex harnesses only, not claude:opus:medium"),
                            ("gone", f"profile gone: no file {self.plugin}/nope.md to inline"),
                            ("no-plugin", "profile no-plugin: PLUGIN/skills/poteto-mode/SKILL.md requires a plugin"),
                            ("rel", "profile rel: no file notes.md to inline"),
                            ("../x", "no profile '../x': cos profiles lists them"),
                            ("absent", "no profile 'absent': cos profiles lists them")):
            with self.assertRaises(profiles.Error, msg=name) as caught:
                profiles.resolve(name)
            self.assertEqual(str(caught.exception), error)

    def test_permission_mode_from_the_frontmatter(self):
        self.profile("plan", "permission_mode: plan\n")
        self.profile("bare", "description: d\n")
        self.assertEqual(profiles.resolve("plan")["permission_mode"], "plan")
        self.assertEqual(profiles.resolve("bare")["permission_mode"], "")
        self.assertEqual(profiles.resolve()["permission_mode"], "")
        self.assertEqual(profiles.resolve("poteto")["permission_mode"], "bypassPermissions")

    def test_unknown_permission_mode_is_refused(self):
        self.profile("yolo", "permission_mode: yolo\n")
        with self.assertRaises(profiles.Error) as caught:
            profiles.resolve("yolo")
        self.assertEqual(str(caught.exception), "profile yolo: unknown permission_mode 'yolo': use one of "
                         "acceptEdits, auto, bypassPermissions, dontAsk, manual, plan")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(profiles.main(["resolve", "yolo"]), 3)
        # Checked before any other field, so cos start --recover can refuse it before any change.
        self.profile("yolo-plugin", "permission_mode: yolo\ncodex_plugin: x@y\n")
        self.profile("yolo-harness", "permission_mode: yolo\nharness: gpt:x\n")
        for name in ("yolo-plugin", "yolo-harness"):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(profiles.main(["resolve", name]), 3, name)
        (self.config / "cos/profiles/yolo-empty").mkdir(parents=True)
        (self.config / "cos/profiles/yolo-empty/PROFILE.md").write_text("---\npermission_mode: yolo\n---\n")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(profiles.main(["resolve", "yolo-empty"]), 3)

    def test_poteto_leaves_subagent_models_to_the_users_pstack_rule(self):
        meta, terms = profiles.parse(profiles.find("poteto"))
        for text in (meta["description"], terms):
            self.assertNotRegex(text, r"(?i)pstack-models|subagents? .*(opus|effort)|effort: ")
        self.assertEqual(meta["harness"], "claude:opus:medium")

    def test_a_user_profile_wins_a_name_clash(self):
        self.assertEqual(profiles.find("poteto"), ROOT / "cos/agents/profiles/poteto/PROFILE.md")
        self.profile("poteto", "description: mine\n")
        self.assertEqual(profiles.find("poteto"), self.config / "cos/profiles/poteto/PROFILE.md")
        self.assertEqual([p["user"] for p in profiles.listing() if p["name"] == "poteto"], [True])

    def test_harness_alone_and_override(self):
        self.assertEqual(profiles.resolve(harness="claude:fable:max")["settings"], {})
        self.profile("trial", "harness: claude:sonnet:high\n")
        self.assertEqual(profiles.resolve("trial", harness="claude:haiku:low")["model"], "claude-haiku-5-5")


if __name__ == "__main__":
    unittest.main()
