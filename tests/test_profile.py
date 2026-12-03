"""Covers cos/bin/profiles.py: the harness grammar, a user profile winning a name clash, and the Claude Code
settings a profile's skills and plugins turn into, a Claude lead's memory settings, its permission mode, and the files
it inlines."""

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

CODEX_FILES = ("skills/poteto-mode/SKILL.md", "skills/poteto-mode/references/codex-tools.md")
AGY = ("cos launches agy only as a chief: rex-agents cannot launch, resume or revive an agy session (it takes "
       "only claude-* and gpt-* models); the cos repo's docs/experiments/harness-conformance.md has the probes")


class HarnessTests(unittest.TestCase):
    def test_good_specs(self):
        for spec, want in (("claude:fable:high", ("claude-fable-5-2", "high")),
                           ("claude:sonnet", ("claude-sonnet-5-5", "medium")),
                           ("Claude:claude-opus-5-5:max", ("claude-opus-5-5", "max")),
                           ("claude:opus:ultra", ("claude-opus-5-5", "ultra")),
                           ("codex:gpt-6.1-sol:none", ("gpt-6.1-sol", "none")),
                           ("codex:gpt-6.1-sol:minimal", ("gpt-6.1-sol", "minimal")),
                           ("codex:gpt-6.1-sol:xhigh", ("gpt-6.1-sol", "xhigh"))):
            got = profiles.parse_harness(spec)
            self.assertEqual((got["model"], got["effort"]), want, spec)
        self.assertEqual(profiles.parse_harness("claude:haiku")["harness"], "claude:haiku:medium")

    def test_bad_specs(self):
        for spec, error in (("claude", "invalid harness spec 'claude': expected harness:model[:effort]"),
                            ("claude:opus:high:x", "invalid harness spec 'claude:opus:high:x': expected harness:model[:effort]"),
                            ("claude::high", "invalid harness spec 'claude::high': empty segment"),
                            ("cursor:x", "unknown harness 'cursor'. Use one of: claude, codex"),
                            ("agy:gemini-3-pro", AGY),
                            ("Antigravity:gemini-3-pro:high", AGY),
                            ("claude:opus:huge", "invalid harness spec 'claude:opus:huge': effort must be one of low, medium, high, xhigh, max, ultra"),
                            # `none` and `minimal` are Codex's: `claude --effort` takes neither.
                            ("claude:opus:none", "invalid harness spec 'claude:opus:none': effort must be one of low, medium, high, xhigh, max, ultra"),
                            ("claude:fable:minimal", "invalid harness spec 'claude:fable:minimal': effort must be one of low, medium, high, xhigh, max, ultra"),
                            ("codex:gpt-6.1-sol:huge", "invalid harness spec 'codex:gpt-6.1-sol:huge': effort must be one of none, minimal, low, medium, high, xhigh, max, ultra"),
                            ("claude:gpt-6", "unknown claude model 'gpt-6': use fable, opus, sonnet, haiku or a claude-* ID"),
                            ("codex:opus", "unknown codex model 'opus': use a gpt-* ID")):
            with self.assertRaises(profiles.Error, msg=spec) as caught:
                profiles.parse_harness(spec)
            self.assertEqual(str(caught.exception), error)


def memory_off(root):
    """The settings every Claude session of a profile gets: no memory of Claude Code's own, no edit to shared memory."""
    root = Path(root).resolve()
    return {"autoMemoryEnabled": False,
            "permissions": {"deny": [f"Edit(/{root}/memory/**)", f"Edit(/{root}/profiles/*/memory/**)"]}}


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
        (self.config / "cos/profiles" / name).mkdir(parents=True, exist_ok=True)
        (self.config / "cos/profiles" / name / "PROFILE.md").write_text(f"---\n{frontmatter}---\n## Profile: {name}\n")

    def overlay(self, name, kind, frontmatter, terms):
        (self.config / "cos/profiles" / name / f"on-{kind}.md").write_text(f"---\n{frontmatter}---\n{terms}\n")

    def test_no_lists_keeps_the_users_skills_and_plugins(self):
        self.profile("bare", "description: d\n")
        got = profiles.resolve("bare")
        self.assertEqual((got["model"], got["effort"], got["harness"]), ("claude-opus-5-5", "medium", "claude:opus:medium"))
        self.assertEqual(got["settings"], memory_off(self.tmp / "home/.local/state/cos"))

    def test_a_claude_session_of_any_profile_writes_no_shared_memory(self):
        # The state root through a link: Claude Code matches a deny rule on the resolved path.
        real = self.tmp / "real state"
        real.mkdir()
        (self.tmp / "state").symlink_to(real)
        os.environ["COS_STATE"] = str(self.tmp / "state")
        self.profile("bare", "description: d\nmemory: ./memory\n")  # a profile's memory key is ignored
        self.assertEqual(profiles.resolve("bare")["settings"], memory_off(real))

    def test_skills_and_plugins_scope_the_lead(self):
        worktree = self.tmp / "wt"
        (worktree / ".claude/skills/repo-skill").mkdir(parents=True)
        (worktree / ".claude/skills/repo-skill/SKILL.md").touch()
        self.profile("trial", "description: d\nharness: claude:sonnet:high\nskills: craft, \nplugins: pstack@cursor-plugins\nmemory: ~/mem\n")
        got = profiles.resolve("trial", worktree=str(worktree))
        self.assertEqual(got["model"], "claude-sonnet-5-5")
        self.assertEqual(got["plugin_dir"], str(self.plugin))
        self.assertEqual(got["settings"], {
            "skillOverrides": {"other": "off", "repo-skill": "off"},
            "enabledPlugins": {"pstack@cursor-plugins": True, "wio@wio": False}, **memory_off(self.tmp / "home/.local/state/cos")})

    def test_skills_on_turns_a_skill_on_alone_and_over_the_skills_list(self):
        self.profile("alone", "skills_on: other, absent\n")
        self.assertEqual(profiles.resolve("alone")["settings"]["skillOverrides"], {"other": "on", "absent": "on"})
        self.profile("both", "skills: craft\nskills_on: other\n")
        self.assertEqual(profiles.resolve("both")["settings"]["skillOverrides"], {"other": "on"})
        self.assertEqual(profiles.resolve("lead")["settings"]["skillOverrides"],
                         {"how": "on", "why": "on", "blast-radius": "on", "benchmark-checklist": "on"})

    def test_inline_names_plugin_and_absolute_files_in_order(self):
        extra = self.tmp / "extra.md"
        extra.touch()
        self.profile("inl", f"plugins: pstack@cursor-plugins\ninline: PLUGIN/docs/harness/claude-code.md, {extra}\n")
        self.assertEqual(profiles.resolve("inl")["inline"], [str(self.plugin / "docs/harness/claude-code.md"), str(extra)])
        self.profile("bare", "description: d\n")
        self.assertEqual(profiles.resolve("bare")["inline"], [])
        self.assertEqual(profiles.resolve("lead")["inline"],
                         [str(self.plugin / "skills/poteto-mode/SKILL.md"), str(self.plugin / "docs/harness/claude-code.md")])

    def test_an_empty_plugins_list_turns_every_plugin_off(self):
        self.profile("none", "description: d\nplugins:\n")
        self.assertEqual(profiles.resolve("none")["settings"]["enabledPlugins"],
                         {"pstack@cursor-plugins": False, "wio@wio": False})

    def codex_cache(self):
        """pstack's Codex plugin cache at two versions, and the entry `codex plugin list` reports for 0.9.155."""
        codex_home = self.tmp.resolve() / "codex settings"
        os.environ["CODEX_HOME"] = str(codex_home)
        cache = codex_home / "plugins/cache/pstack-claude/pstack"
        for version in ("0.9.155", "1.0.0"):
            for file in CODEX_FILES:
                target = cache / version / file
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(version)
        return cache, {"pluginId": "pstack@pstack-claude", "enabled": True, "version": "0.9.155",
                       "source": {"path": "/marketplace/checkout"}}

    def test_the_lead_on_codex_takes_its_codex_overlay_and_the_enabled_codex_plugins_reported_version(self):
        cache, entry = self.codex_cache()
        worktree = self.tmp / "worktree"
        worktree.mkdir()
        with mock.patch.object(profiles.subprocess, "run") as run:
            run.return_value.stdout = json.dumps({"installed": [entry]})
            got = profiles.resolve("lead", harness="codex:gpt-6.2-sol:high", worktree=worktree)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["codex", "plugin", "list", "--marketplace", "pstack-claude", "--json"])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(run.call_args.kwargs["cwd"], worktree)
            self.assertEqual(got["harness"], "codex:gpt-6.2-sol:high")
            self.assertEqual(got["plugin_dir"], str(cache / "0.9.155"))
            self.assertEqual(got["inline"], [str(cache / "0.9.155" / file) for file in CODEX_FILES])
            self.assertEqual((got["settings"], got["permission_mode"]), ({}, ""))
            self.assertEqual(got["overlay"], str(ROOT / "cos/agents/profiles/lead/on-codex.md"))
            self.assertRegex(got["terms"], r"^## Profile: lead\n\nWork in poteto-mode from the pstack plugin at `PLUGIN`")
            self.assertNotIn("You work in poteto-mode", got["terms"])
            # The overlay runs on every codex:* harness, so it names no model of its own.
            self.assertNotRegex(got["terms"], r"gpt-|\bSol\b")
            (cache / "0.9.155" / CODEX_FILES[1]).unlink()
            with self.assertRaisesRegex(profiles.Error, "no file .*codex-tools.md to inline"):
                profiles.resolve("lead", harness="codex:gpt-6.2-sol:high")
            for installed in ([], [{**entry, "enabled": False}]):
                run.return_value.stdout = json.dumps({"installed": installed, "available": [entry]})
                with self.assertRaisesRegex(profiles.Error, "needs the installed and enabled Codex plugin"):
                    profiles.resolve("lead", harness="codex:gpt-6.2-sol:high")

    def test_a_profile_with_overlays_runs_on_their_harnesses_alone_with_their_keys_and_terms(self):
        self.profile("split", "description: d\n")
        self.overlay("split", "claude", "permission_mode: plan\n", "Claude terms.")
        got = profiles.resolve("split")
        self.assertEqual((got["permission_mode"], got["overlay"], got["terms"]),
                         ("plan", str(self.config / "cos/profiles/split/on-claude.md"), "## Profile: split\nClaude terms.\n"))
        with self.assertRaises(profiles.Error) as caught:
            profiles.resolve("split", harness="codex:gpt-6.2-sol")
        self.assertEqual(str(caught.exception), "profile split runs on claude; not codex")
        # An overlay's keys pass the checks PROFILE.md's pass on its harness.
        self.overlay("split", "codex", "permission_mode: plan\n", "Codex terms.")
        with self.assertRaises(profiles.Error) as caught:
            profiles.resolve("split", harness="codex:gpt-6.2-sol")
        self.assertEqual(str(caught.exception),
                         "profile split: permission_mode apply to claude harnesses only, not codex:gpt-6.2-sol:medium")
        self.assertEqual(profiles.resolve("lead")["overlay"], str(ROOT / "cos/agents/profiles/lead/on-claude.md"))
        self.profile("bare", "description: d\n")
        self.assertEqual(profiles.resolve("bare")["overlay"], "")

    def test_an_overlay_may_hold_keys_alone_but_profile_md_needs_terms(self):
        self.profile("keys", "description: d\n")
        (self.config / "cos/profiles/keys/on-claude.md").write_text("---\npermission_mode: plan\n---\n")
        got = profiles.resolve("keys")
        self.assertEqual((got["permission_mode"], got["terms"]), ("plan", "## Profile: keys\n"))
        (self.config / "cos/profiles/keys/PROFILE.md").write_text("---\ndescription: d\n---\n\n")
        with self.assertRaisesRegex(profiles.Error, "no terms in .*/keys/PROFILE.md"):
            profiles.resolve("keys")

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
        self.profile("codex-mode", "harness: codex:gpt-6.1-sol\npermission_mode: plan\n")
        self.profile("claude-with-codex-plugin", "codex_plugin: pstack@pstack-claude\n")
        self.profile("gone", "plugins: pstack@cursor-plugins\ninline: PLUGIN/nope.md\n")
        self.profile("no-plugin", "inline: PLUGIN/skills/poteto-mode/SKILL.md\n")
        self.profile("rel", "inline: notes.md\n")
        for name, error in (("missing", "profile missing needs the Claude Code plugin nope@x: claude plugin install nope@x"),
                            ("codex", "profile codex: skills apply to claude harnesses only, not codex:gpt-6.1-sol:medium"),
                            ("codex-on", "profile codex-on: skills_on apply to claude harnesses only, not codex:gpt-6.1-sol:medium"),
                            ("codex-mode", "profile codex-mode: permission_mode apply to claude harnesses only, not codex:gpt-6.1-sol:medium"),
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
        self.assertEqual(profiles.resolve("lead")["permission_mode"], "bypassPermissions")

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

    def test_the_lead_on_claude_leaves_subagent_models_to_the_users_pstack_rule(self):
        meta = profiles.parse(profiles.find("lead"))[0]
        for text in (meta["description"], profiles.resolve("lead")["terms"]):
            self.assertNotRegex(text, r"(?i)pstack-models|subagents? .*(opus|effort)|effort: ")
        self.assertEqual(meta["harness"], "claude:opus:medium")

    def test_a_user_profile_wins_a_name_clash(self):
        self.assertEqual(profiles.find("lead"), ROOT / "cos/agents/profiles/lead/PROFILE.md")
        self.profile("lead", "description: mine\n")
        self.assertEqual(profiles.find("lead"), self.config / "cos/profiles/lead/PROFILE.md")
        self.assertEqual([p["user"] for p in profiles.listing() if p["name"] == "lead"], [True])

    def test_a_launch_that_names_no_profile_runs_the_lead(self):
        got = profiles.resolve()
        self.assertEqual((got["name"], got["harness"], got["permission_mode"], got["overlay"]),
                         ("lead", "claude:opus:medium", "bypassPermissions",
                          str(ROOT / "cos/agents/profiles/lead/on-claude.md")))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(profiles.main(["resolve"]), 0)
        self.assertEqual(json.loads(out.getvalue())["name"], "lead")
        self.assertEqual(profiles.resolve(harness="claude:fable:high")["name"], "lead")
        with self.assertRaisesRegex(profiles.Error, "no profile 'default'"):
            profiles.resolve("default")

    def test_the_names_open_tasks_recorded_for_poteto_resolve_to_the_lead(self):
        got = profiles.resolve("poteto")
        self.assertEqual((got["name"], got["harness"], got["path"]),
                         ("lead", "claude:opus:medium", str(ROOT / "cos/agents/profiles/lead/PROFILE.md")))
        cache, entry = self.codex_cache()
        with mock.patch.object(profiles.subprocess, "run") as run:
            run.return_value.stdout = json.dumps({"installed": [entry]})
            got = profiles.resolve("poteto-sol", worktree=self.tmp)
        self.assertEqual((got["name"], got["harness"], got["overlay"]),
                         ("lead", "codex:gpt-6.2-sol:high", str(ROOT / "cos/agents/profiles/lead/on-codex.md")))
        # The harness the task recorded wins over the alias's.
        self.assertEqual(profiles.resolve("poteto-sol", harness="claude:opus:low")["harness"], "claude:opus:low")
        # A profile of that name wins over the alias.
        self.profile("poteto", "description: mine\n")
        self.assertEqual(profiles.resolve("poteto")["name"], "poteto")

    def test_harness_override(self):
        self.profile("trial", "harness: claude:sonnet:high\n")
        self.assertEqual(profiles.resolve("trial", harness="claude:haiku:low")["model"], "claude-haiku-5-5")

    def limits(self, text):
        (self.config / "cos").mkdir(parents=True, exist_ok=True)
        (self.config / "cos/limits.json").write_text(text)

    def refused(self, spec, task=None):
        with self.assertRaises(profiles.Error, msg=spec) as caught:
            profiles.resolve(harness=spec, task=task)
        return str(caught.exception)

    def test_the_default_limits_cap_fable_at_high_astra_at_max_and_every_other_model_at_xhigh(self):
        path = self.config / "cos/limits.json"
        self.assertEqual(self.refused("claude:opus:max"),
                         f"claude-opus-5-5 at effort max is over the limits in {path}: *:xhigh; only the human allows "
                         f'more, for one task: ledger ask <task> "limit_override=claude-opus-5-5:max claude-opus-5-5 '
                         f'at max: <why>" --to human')
        self.assertIn(f"over the limits in {path}: *:xhigh;", self.refused("claude:opus:ultra"))
        self.assertIn(f"over the limits in {path}: *:xhigh;", self.refused("codex:gpt-6.1-sol:max"))
        self.assertIn(f"over the limits in {path}: claude-fable-*:high;", self.refused("claude:fable:xhigh"))
        # `*` applies only to a model no other pattern matches: fable at max breaks its own rule alone.
        self.assertIn(": claude-fable-*:high;", self.refused("claude:fable:max"))
        self.profile("bare", "description: d\n")
        # The packaged reviewer teammate runs Astra at max.
        self.assertIn(f"over the limits in {path}: gpt-6.2-astra*:max;", self.refused("codex:gpt-6.2-astra:ultra"))
        for spec in ("claude:fable:high", "claude:opus:xhigh", "codex:gpt-6.1-sol:xhigh", "claude:sonnet",
                     "codex:gpt-6.2-astra:max"):
            self.assertEqual(profiles.resolve("bare", harness=spec)["harness"],
                             spec if spec.count(":") == 2 else spec + ":medium")
        self.profile("big", "harness: claude:opus:max\n")
        with self.assertRaisesRegex(profiles.Error, "over the limits"):
            profiles.resolve("big")

    def test_a_user_limits_file_replaces_the_default(self):
        path = self.config / "cos/limits.json"
        self.limits('{"version": 1, "max_effort": {"claude-opus-*": "medium", "gpt-*": "none"}}')
        self.assertIn(f"over the limits in {path}: claude-opus-*:medium;", self.refused("claude:opus:high"))
        self.assertIn(": gpt-*:none;", self.refused("codex:gpt-6.1-sol:minimal"))
        # A model no pattern matches is uncapped.
        self.profile("bare", "description: d\n")
        self.assertEqual(profiles.resolve("bare", harness="claude:fable:ultra")["effort"], "ultra")
        self.assertEqual(profiles.resolve("bare", harness="codex:gpt-6.1-sol:none")["effort"], "none")
        self.assertEqual(profiles.resolve("bare", harness="claude:opus:low")["effort"], "low")

    def test_star_caps_only_a_model_no_other_pattern_matches(self):
        self.limits('{"version": 1, "max_effort": {"claude-fable-*": "high", "gpt-6.2-astra*": "max", "*": "xhigh"}}')
        self.profile("bare", "description: d\n")
        self.assertEqual(profiles.resolve("bare", harness="codex:gpt-6.2-astra:max")["effort"], "max")
        self.assertIn(": gpt-6.2-astra*:max;", self.refused("codex:gpt-6.2-astra:ultra"))
        self.assertIn(": claude-fable-*:high;", self.refused("claude:fable:xhigh"))
        self.assertIn(": *:xhigh;", self.refused("claude:opus:max"))
        # Among the other matching patterns the strictest cap wins.
        self.limits('{"version": 1, "max_effort": {"gpt-*": "max", "gpt-6.2-astra*": "high", "*": "low"}}')
        self.assertIn(": gpt-6.2-astra*:high;", self.refused("codex:gpt-6.2-astra:xhigh"))
        self.assertEqual(profiles.resolve("bare", harness="codex:gpt-6.2-astra:high")["effort"], "high")

    def test_a_malformed_limits_file_refuses_every_launch(self):
        path = self.config / "cos/limits.json"
        for text in ("{", "[]", '{"version": 2, "max_effort": {}}', '{"version": true, "max_effort": {}}',
                     '{"version": 1}', '{"version": 1, "max_effort": ["*"]}',
                     '{"version": 1, "max_effort": {"*": "huge"}}', '{"version": 1, "max_effort": {"*": 3}}'):
            self.limits(text)
            message = self.refused("claude:opus:low")
            self.assertIn(str(path), message, text)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(profiles.main(["resolve"]), 1, text)

    def test_only_a_human_approved_override_allows_its_effort_for_its_own_task(self):
        path = self.config / "cos/limits.json"
        ask = {"kind": "ask", "seq": 5, "to": "human", "options": [],
               "text": "limit_override=claude-fable-*:xhigh claude-fable-5-2 at xhigh: the design is subtle"}
        approve = {"kind": "decision", "seq": 6, "by": "human", "verdict": "approve", "n": 5}
        task = {"id": "t1", "fields": {}, "history": [ask, approve]}
        self.assertEqual(profiles.resolve(harness="claude:fable:xhigh", task=task)["effort"], "xhigh")
        # The human allowed xhigh and nothing higher: `*` is set aside for fable, and the grant caps it.
        self.assertEqual(self.refused("claude:fable:max", task),
                         f"claude-fable-5-2 at effort max is over the limits in {path}: "
                         f"limit_override=claude-fable-*:xhigh, approved for this task; only the human allows more, "
                         f'for one task: ledger ask t1 "limit_override=claude-fable-*:max claude-fable-5-2 at max: '
                         f'<why>" --to human')
        # A grant above `*` holds for its model alone, and the highest of two grants wins.
        maxed = dict(task, history=[dict(ask, text="limit_override=claude-fable-*:max fable at max: proof"), approve,
                                    dict(ask, seq=7, text="limit_override=claude-fable-*:high"), dict(approve, n=7)])
        self.assertEqual(profiles.resolve(harness="claude:fable:max", task=maxed)["effort"], "max")
        self.assertIn(": *:xhigh;", self.refused("claude:opus:max", maxed))
        self.assertIn('ledger ask t2 "limit_override=claude-fable-*:xhigh claude-fable-5-2 at xhigh: <why>" --to human',
                      self.refused("claude:fable:xhigh", {"id": "t2", "fields": {}, "history": []}))
        for label, history, fields in (
                ("a task field", [], {"limit_override": "claude-fable-*:xhigh"}),
                ("no decision", [ask], {}),
                ("a rejection", [ask, dict(approve, verdict="reject")], {}),
                ("another item", [ask, dict(approve, n=4)], {}),
                ("an ask to the chief", [dict(ask, to="driver"), approve], {}),
                ("an unknown effort", [dict(ask, text="limit_override=claude-fable-*:huge"), approve], {}),
                ("a lower effort", [dict(ask, text="limit_override=claude-fable-*:high"), approve], {}),
                # The chief's AskUserQuestion records the human's own text as an approve with it as the reason.
                ("an approve with a reason", [ask, dict(approve, reason="no, keep it at high")], {}),
                # cos queue records picking any option as an approve, with the option's id as its reason.
                ("an ask with options", [dict(ask, options=["lift: run it", "keep: stay at high"]),
                                         dict(approve, reason="keep")], {})):
            self.assertIn("over the limits", self.refused("claude:fable:xhigh", {"id": "t1", "fields": fields,
                                                                                 "history": history}), label)

    def test_resolve_reads_the_task_from_stdin(self):
        task = {"id": "t1", "history": [{"kind": "ask", "seq": 5, "to": "human", "text": "limit_override=claude-opus-*:max"},
                                        {"kind": "decision", "by": "human", "verdict": "approve", "n": 5}]}
        for stdin, want in ((json.dumps(task), 0), ("", 1), ('{"error": "unknown_task"}', 1), ("[]", 1)):
            with mock.patch("sys.stdin", io.StringIO(stdin)), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(profiles.main(["resolve", "--harness", "claude:opus:max", "--task", "-"]), want, stdin)

    def test_a_retired_model_is_unavailable(self):
        for spec in ("claude:claude-3-opus-20240229", "claude:claude-2.1:high", "claude:claude-instant-1.2:max"):
            with self.assertRaises(profiles.Unavailable, msg=spec) as caught:
                profiles.resolve(harness=spec, task={"id": "t1", "history": []})
            self.assertIn(spec.split(":")[1] + " is retired", str(caught.exception))
            self.assertIn("cos start --recover t1", str(caught.exception))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(profiles.main(["resolve", "--harness", spec]), 4, spec)
            self.assertIn("is retired", err.getvalue())
        self.assertFalse(profiles.retired("claude-opus-5-5"))
        self.assertTrue(profiles.retired("claude-3-opus-20240229"))
        # A given harness is checked before the profile is read, so a recover whose profile is gone still stops.
        with self.assertRaises(profiles.Unavailable):
            profiles.resolve("no-such", harness="claude:claude-3-opus-20240229:low")


if __name__ == "__main__":
    unittest.main()
