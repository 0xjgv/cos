"""Covers cos/bin/profiles.py: the harness grammar, the poteto lead's launch on each harness kind (its Claude Code
settings, memory settings, permission mode and the files it inlines), the human's limits and retired models."""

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
AGY = ("cos runs no lead on agy, only a teammate: rex-agents cannot launch, resume or revive an agy session (it takes "
       "only claude-* and gpt-* models); the cos repo's docs/experiments/harness-conformance.md has the probes")


class HarnessTests(unittest.TestCase):
    def test_good_specs(self):
        for spec, want in (("claude:fable:high", ("claude-fable-5-2", "high")),
                           ("claude:sonnet", ("claude-sonnet-5-5", "medium")),
                           ("Claude:claude-opus-5-5:max", ("claude-opus-5-5", "max")),
                           ("claude:opus:ultra", ("claude-opus-5-6", "ultra")),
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


ON = {"how": "on", "why": "on", "blast-radius": "on", "benchmark-checklist": "on", "deslop": "on"}


def skills(*user):
    """The lead's skillOverrides: each on-claude.md skills_off name and each of the user's skills off, then ON."""
    off = set(profiles.parse(ROOT / "cos/agents/poteto/on-claude.md")[0]["skills_off"]) | set(user)
    return {**{s: "off" for s in sorted(off - set(ON))}, **ON}


def memory_off(root):
    """The settings every Claude session of the lead gets: no claude.ai connectors, no memory of Claude Code's own, no
    edit to shared memory."""
    root = Path(root).resolve()
    return {"disableClaudeAiConnectors": True, "autoMemoryEnabled": False,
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
        self.plugin = self.tmp / "pstack"
        for file in ("skills/poteto-mode/SKILL.md", "docs/harness/claude-code.md"):
            (self.plugin / file).parent.mkdir(parents=True, exist_ok=True)
            (self.plugin / file).write_text(file)
        (self.claude / "plugins").mkdir(parents=True)
        (self.claude / "plugins/installed_plugins.json").write_text(json.dumps({"plugins": {
            "pstack@cursor-plugins": [{"scope": "user", "installPath": str(self.plugin)}],
            "wio@wio": [{"scope": "user", "installPath": str(self.tmp)}]}}))

    def test_with_no_harness_the_lead_runs_on_claude_with_its_claude_overlay(self):
        for name in ("craft", "how", "code-review", "simplify"):
            (self.claude / "skills" / name).mkdir(parents=True)
            (self.claude / "skills" / name / "SKILL.md").touch()
        (self.claude / "skills/notes").mkdir()
        got = profiles.resolve()
        overrides = got["settings"]["skillOverrides"]
        # The bundled and claude.ai skills the chief approved turning off, pinned apart from on-claude.md.
        self.assertEqual({s for s, v in overrides.items() if v == "off"} - {"craft"}, {
            "dataviz", "update-config", "keybindings-help", "fewer-permission-prompts", "claude-approvals", "loop",
            "schedule", "claude-api", "workflow-authoring", "run", "plugin-authoring", "init", "security-review",
            "rigorous-work", *(f"anthropic-skills:{s}" for s in (
                "built-in-browser", "chrome-browser", "computer-use", "deep-research", "docs", "docx",
                "google-workspace", "import-memory", "morning", "pdf", "pptx", "skill-creator", "xlsx"))})
        self.assertEqual((overrides["craft"], overrides["how"], overrides["dataviz"], overrides["security-review"],
                          overrides["anthropic-skills:docs"], "notes" in overrides, "code-review" in overrides,
                          "simplify" in overrides), ("off", "on", "off", "off", "off", False, False, False))
        self.assertEqual((got["harness"], got["model"], got["effort"], got["permission_mode"], got["path"]),
                         ("claude:opus:low", "claude-opus-5-6", "low", "bypassPermissions",
                          str(ROOT / "cos/agents/poteto/on-claude.md")))
        self.assertEqual(got["plugin_dir"], str(self.plugin))
        self.assertEqual(got["inline"], [str(self.plugin / "skills/poteto-mode/SKILL.md"),
                                         str(self.plugin / "docs/harness/claude-code.md")])
        # pstack alone enabled; the four user skills that wrap pstack's and deslop on, every other skill off: the
        # user's (craft, but not how, which skills_on keeps, nor code-review, which skills_keep leaves as it is) and
        # the bundled and claude.ai ones skills_off names.
        self.assertEqual(got["settings"], {
            "skillOverrides": skills("craft"),
            "enabledPlugins": {"pstack@cursor-plugins": True, "wio@wio": False},
            **memory_off(self.tmp / "home/.local/state/cos")})
        self.assertRegex(got["terms"], r"^## Poteto lead\n\nYou work in poteto-mode, from the pstack plugin at `PLUGIN`")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(profiles.main(["resolve"]), 0)
        self.assertEqual(json.loads(out.getvalue()), got)
        self.assertEqual(profiles.resolve(harness="claude:fable:high")["path"], got["path"])

    def test_a_claude_session_of_the_lead_writes_no_shared_memory(self):
        # The state root through a link: Claude Code matches a deny rule on the resolved path.
        real = self.tmp / "real state"
        real.mkdir()
        (self.tmp / "state").symlink_to(real)
        os.environ["COS_STATE"] = str(self.tmp / "state")
        self.assertEqual({k: v for k, v in profiles.resolve()["settings"].items() if k in ("disableClaudeAiConnectors", "autoMemoryEnabled", "permissions")},
                         memory_off(real))

    def test_a_missing_plugin_or_inlined_file_refuses(self):
        (self.plugin / "docs/harness/claude-code.md").unlink()
        with self.assertRaises(profiles.Error) as caught:
            profiles.resolve()
        self.assertEqual(str(caught.exception), f"the lead has no file {self.plugin}/docs/harness/claude-code.md to inline")
        (self.claude / "plugins/installed_plugins.json").write_text('{"plugins": {}}')
        with self.assertRaises(profiles.Error) as caught:
            profiles.resolve()
        self.assertEqual(str(caught.exception), "the lead needs the Claude Code plugin pstack@cursor-plugins: "
                                                "claude plugin install pstack@cursor-plugins")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(profiles.main(["resolve"]), 1)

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
            got = profiles.resolve(harness="codex:gpt-6.2-sol:high", worktree=worktree)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["codex", "plugin", "list", "--marketplace", "pstack-claude", "--json"])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(run.call_args.kwargs["cwd"], worktree)
            self.assertEqual(got["harness"], "codex:gpt-6.2-sol:high")
            self.assertEqual(got["plugin_dir"], str(cache / "0.9.155"))
            self.assertEqual(got["inline"], [str(cache / "0.9.155" / file) for file in CODEX_FILES])
            self.assertEqual((got["settings"], got["permission_mode"]), ({}, ""))
            self.assertEqual(got["path"], str(ROOT / "cos/agents/poteto/on-codex.md"))
            self.assertRegex(got["terms"], r"^## Poteto lead\n\nWork in poteto-mode from the pstack plugin at `PLUGIN`")
            self.assertNotIn("You work in poteto-mode", got["terms"])
            # The overlay runs on every codex:* harness, so it names no model of its own.
            self.assertNotRegex(got["terms"], r"gpt-|\bSol\b")
            (cache / "0.9.155" / CODEX_FILES[1]).unlink()
            with self.assertRaisesRegex(profiles.Error, "no file .*codex-tools.md to inline"):
                profiles.resolve(harness="codex:gpt-6.2-sol:high")
            for installed in ([], [{**entry, "enabled": False}]):
                run.return_value.stdout = json.dumps({"installed": installed, "available": [entry]})
                with self.assertRaisesRegex(profiles.Error, "needs the installed and enabled Codex plugin"):
                    profiles.resolve(harness="codex:gpt-6.2-sol:high")

    def test_the_lead_on_claude_leaves_subagent_models_to_the_users_pstack_rule(self):
        self.assertNotRegex(profiles.resolve()["terms"], r"(?i)pstack-models|subagents? .*(opus|effort)|effort: ")
        self.assertEqual(profiles.LEAD_HARNESS, "claude:opus:low")

    def test_harness_override(self):
        got = profiles.resolve(harness="claude:haiku:medium")
        self.assertEqual((got["model"], got["effort"]), ("claude-haiku-5-5", "medium"))

    def test_a_lead_with_no_harness_runs_on_its_repos_entry_in_leads_json(self):
        def repo(name, remote):
            root = self.tmp / name
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            if remote:
                subprocess.run(["git", "-C", str(root), "remote", "add", "origin", remote], check=True)
            return str(root)
        cos, corgea, other, bare, local = (repo("cos", "git@github.com:0xjgv/cos.git"),
                                           repo("fusion", "https://github.com/Corgea/Fusion"),
                                           repo("other", "https://github.com/someone/else.git"), repo("bare", None),
                                           repo("local", "/srv/mirrors/0xjgv/cos"))
        self.assertEqual(profiles.resolve(worktree=cos)["harness"], "claude:opus:low", "no file: the built-in default")
        (self.config / "cos").mkdir(parents=True, exist_ok=True)
        leads = self.config / "cos/leads.json"
        # `*` first in the file still yields to every other pattern; a pattern matches either case.
        leads.write_text(json.dumps({"version": 1, "harness": {"*": "claude:sonnet:high", "0xjgv/cos": "claude:haiku:medium",
                                                                "CORGEA/f*": "claude:opus:xhigh"}}))
        # An origin on no host (a path) names no repo, so only `*` matches it.
        for root, want in ((cos, "claude:haiku:medium"), (corgea, "claude:opus:xhigh"), (other, "claude:sonnet:high"),
                           (bare, "claude:sonnet:high"), (None, "claude:sonnet:high"), (local, "claude:sonnet:high")):
            self.assertEqual(profiles.resolve(worktree=root)["harness"], want, root)
        self.assertEqual(profiles.resolve(harness="claude:fable:high", worktree=cos)["harness"], "claude:fable:high",
                         "--harness wins over the file")
        # git failing to say is a refusal, never the fallback.
        (self.tmp / "not a repo").mkdir()
        with self.assertRaisesRegex(profiles.Error, "cannot read the origin remote of .*not a git repository"):
            profiles.resolve(worktree=str(self.tmp / "not a repo"))
        leads.write_text(json.dumps({"version": 1, "harness": {"0xjgv/cos": "claude:haiku:medium"}}))
        self.assertEqual(profiles.resolve(worktree=other)["harness"], "claude:opus:low", "no match: the default")
        self.limits('{"version": 1, "max_effort": {"claude-haiku-*": "none"}}')
        with self.assertRaisesRegex(profiles.Error, "over the limits"):
            profiles.resolve(worktree=cos)
        for text, want in (("{", "cannot read the lead harnesses in"), ('{"version": 2, "harness": {}}', "malformed"),
                           ('{"version": 1, "harness": {"x/*": "claude"}}', "malformed lead harness for x/\\*"),
                           ('{"version": 1, "harness": {"x/*": 3}}', "malformed lead harnesses")):
            leads.write_text(text)
            with self.assertRaisesRegex(profiles.Error, want, msg=text):
                profiles.resolve(worktree=other)

    def limits(self, text):
        (self.config / "cos").mkdir(parents=True, exist_ok=True)
        (self.config / "cos/limits.json").write_text(text)

    def allowed(self, spec):
        """The harness a launch on spec runs, once the limits allow it; a Codex one needs no Codex plugin here."""
        got = profiles.parse_harness(spec)
        profiles.check_limits(got["model"], got["effort"], None)
        return got["harness"]

    def refused(self, spec, task=None):
        with self.assertRaises(profiles.Error, msg=spec) as caught:
            profiles.resolve(harness=spec, task=task)
        return str(caught.exception)

    def test_the_default_limits_cap_fable_at_high_astra_at_max_and_every_other_model_at_xhigh(self):
        path = self.config / "cos/limits.json"
        self.assertEqual(self.refused("claude:opus:max"),
                         f"claude-opus-5-6 at effort max is over the limits in {path}: *:xhigh; only the human allows "
                         f'more, for one task: ledger ask <task> "limit_override=claude-opus-5-6:max claude-opus-5-6 '
                         f'at max: <why>" --to human')
        self.assertIn(f"over the limits in {path}: *:xhigh;", self.refused("claude:opus:ultra"))
        self.assertIn(f"over the limits in {path}: *:xhigh;", self.refused("codex:gpt-6.1-sol:max"))
        self.assertIn(f"over the limits in {path}: claude-fable-*:high;", self.refused("claude:fable:xhigh"))
        # `*` applies only to a model no other pattern matches: fable at max breaks its own rule alone.
        self.assertIn(": claude-fable-*:high;", self.refused("claude:fable:max"))
        # The packaged reviewer teammate runs Astra at max.
        self.assertIn(f"over the limits in {path}: gpt-6.2-astra*:max;", self.refused("codex:gpt-6.2-astra:ultra"))
        for spec in ("claude:fable:high", "claude:opus:xhigh", "codex:gpt-6.1-sol:xhigh", "claude:sonnet",
                     "codex:gpt-6.2-astra:max"):
            self.assertEqual(self.allowed(spec), spec if spec.count(":") == 2 else spec + ":medium")

    def test_a_user_limits_file_replaces_the_default(self):
        path = self.config / "cos/limits.json"
        self.limits('{"version": 1, "max_effort": {"claude-opus-*": "medium", "gpt-*": "none"}}')
        self.assertIn(f"over the limits in {path}: claude-opus-*:medium;", self.refused("claude:opus:high"))
        self.assertIn(": gpt-*:none;", self.refused("codex:gpt-6.1-sol:minimal"))
        # A model no pattern matches is uncapped.
        self.assertEqual(profiles.resolve(harness="claude:fable:ultra")["effort"], "ultra")
        self.assertEqual(self.allowed("codex:gpt-6.1-sol:none"), "codex:gpt-6.1-sol:none")
        self.assertEqual(profiles.resolve(harness="claude:opus:low")["effort"], "low")
        # The lead's default harness is held to them too.
        self.limits('{"version": 1, "max_effort": {"claude-opus-*": "none"}}')
        self.assertIn(": claude-opus-*:none;", self.refused(None))

    def test_star_caps_only_a_model_no_other_pattern_matches(self):
        self.limits('{"version": 1, "max_effort": {"claude-fable-*": "high", "gpt-6.2-astra*": "max", "*": "xhigh"}}')
        self.assertEqual(self.allowed("codex:gpt-6.2-astra:max"), "codex:gpt-6.2-astra:max")
        self.assertIn(": gpt-6.2-astra*:max;", self.refused("codex:gpt-6.2-astra:ultra"))
        self.assertIn(": claude-fable-*:high;", self.refused("claude:fable:xhigh"))
        self.assertIn(": *:xhigh;", self.refused("claude:opus:max"))
        # Among the other matching patterns the strictest cap wins.
        self.limits('{"version": 1, "max_effort": {"gpt-*": "max", "gpt-6.2-astra*": "high", "*": "low"}}')
        self.assertIn(": gpt-6.2-astra*:high;", self.refused("codex:gpt-6.2-astra:xhigh"))
        self.assertEqual(self.allowed("codex:gpt-6.2-astra:high"), "codex:gpt-6.2-astra:high")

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
                # The asker's AskUserQuestion records the human's own text as an approve with it as the reason.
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


if __name__ == "__main__":
    unittest.main()
