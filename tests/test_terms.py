"""Covers cos/bin/terms.py: a lead's terms as cos start's bash wrote them, a chief's as cos chief passed them, and the
SessionStart hook that points a session whose terms changed since launch at a file holding the current ones."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos.bin import terms  # noqa: E402

AGENTS = ROOT / "cos" / "agents"
SCRIPT = ROOT / "cos" / "bin" / "terms.py"


def bash_terms(parent, kind="claude-code", profile=(), plugin="", inline=(), codemode=False):
    """The terms file as cos start's bash steps wrote it before terms.py rendered it."""
    q, chief = shlex.quote, f"s#CHIEF#{parent or 'none'}#g"
    steps = [f"{{ cat {q(str(AGENTS / 'harness' / f'{kind}.md'))}; echo; sed {q(chief)} {q(str(AGENTS / 'lead.md'))}; }}"]
    if profile:
        steps.append(f"sed -e '1,/^---$/d' -e {q(chief)} -e {q(f's#PLUGIN#{plugin}#g')} {' '.join(map(q, profile))}")
        if inline:
            steps.append(f"awk 'FNR == 1 {{ print \"\" }} 1' {' '.join(map(q, inline))}")
    if codemode:
        steps.append(f"sed {q(chief)} {q(str(AGENTS / 'lead-codemode.md'))}")
    return subprocess.run(["bash", "-c", "; ".join(steps)], capture_output=True, text=True, check=True).stdout


class Fixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos terms ")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(os.path.realpath(folder.name))  # the state root is LEDGER_DIR's real parent
        self.config, self.claude, self.plugin = self.tmp / "config", self.tmp / "claude", self.tmp / "pstack"
        self.env = {"HOME": str(self.tmp / "home"), "XDG_CONFIG_HOME": str(self.config),
                    "COS_LEAD_CONFIG": str(self.claude), "COS_STATE": str(self.tmp / "state")}
        patch = mock.patch.dict(os.environ, self.env)
        patch.start()
        self.addCleanup(patch.stop)
        for key in ("XDG_STATE_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR", "COS_TERMS", "COS_ROLE"):
            os.environ.pop(key, None)
        for file in ("skills/poteto-mode/SKILL.md", "docs/harness/claude-code.md"):
            (self.plugin / file).parent.mkdir(parents=True, exist_ok=True)
            (self.plugin / file).write_text(f"{file} body\n")
        (self.claude / "plugins").mkdir(parents=True)
        (self.claude / "plugins/installed_plugins.json").write_text(json.dumps({"plugins": {
            "pstack@cursor-plugins": [{"scope": "user", "installPath": str(self.plugin)}]}}))


class RenderTests(Fixture):
    def test_a_plain_lead_is_the_claude_preface_then_lead_md_under_its_parent(self):
        for parent in ("me/cos-chief-home", ""):
            self.assertEqual(terms.lead(parent), bash_terms(parent), parent)
        self.assertIn("the Reason address `none`", terms.lead(""))

    def test_a_model_over_the_limits_or_retired_still_renders_its_terms(self):
        # Rendering is not a launch: cos terms --hook must not go quiet when the limits or the retired list change.
        (self.config / "cos").mkdir(parents=True, exist_ok=True)
        (self.config / "cos" / "limits.json").write_text('{"version": 1, "max_effort": {"*": "low"}}')
        self.assertEqual(terms.lead("me/x", harness="claude:opus:xhigh"), bash_terms("me/x"))
        with mock.patch.object(terms.profiles, "RETIRED", ("claude-opus-*",)):
            self.assertEqual(terms.lead("me/x", harness="claude:opus:medium"), bash_terms("me/x"))

    def test_a_codex_lead_gets_the_codex_preface(self):
        self.assertEqual(terms.lead("me/x", harness="codex:gpt-6.1-sol"), bash_terms("me/x", kind="codex"))

    def test_a_profile_adds_its_terms_lead_md_and_inline_files_before_the_code_mode_terms(self):
        profile = AGENTS / "profiles" / "poteto"
        got = terms.lead("me/x", profile="poteto", codemode=True)
        self.assertEqual(got, bash_terms("me/x", profile=(str(profile / "PROFILE.md"), str(profile / "LEAD.md")),
                                         plugin=str(self.plugin), codemode=True,
                                         inline=(str(self.plugin / "skills/poteto-mode/SKILL.md"),
                                                 str(self.plugin / "docs/harness/claude-code.md"))))
        self.assertIn(f"`{self.plugin}`", got)
        self.assertNotIn("PLUGIN", got)
        self.assertNotIn("CHIEF", got)

    def test_inline_files_end_with_a_newline_and_an_empty_one_adds_nothing(self):
        files = [self.tmp / "a.md", self.tmp / "empty.md", self.tmp / "b.md"]
        for file, text in zip(files, ("A, no last newline", "", "B\n")):
            file.write_text(text)
        home = self.config / "cos/profiles/trial"
        home.mkdir(parents=True)
        (home / "PROFILE.md").write_text(f"---\ndescription: d\ninline: {', '.join(map(str, files))}\n---\n"
                                         "## Profile: trial\n\nReport to `CHIEF`; no plugin at `PLUGIN`.\n")
        got = terms.lead("me/x", profile="trial")
        self.assertEqual(got, bash_terms("me/x", profile=(str(home / "PROFILE.md"),), inline=tuple(map(str, files))))
        self.assertTrue(got.endswith("Report to `me/x`; no plugin at ``.\n\nA, no last newline\n\nB\n"), got[-200:])

    def test_a_chief_is_its_preface_then_cos_md(self):
        for kind in ("claude-code", "codex", "antigravity"):
            self.assertEqual(terms.chief(kind), (AGENTS / "harness" / f"{kind}.md").read_text().rstrip("\n") + "\n\n"
                             + (AGENTS / "cos.md").read_text().rstrip("\n"))

    def test_the_digest_is_the_sha256_of_the_text_cut_to_16(self):
        self.assertEqual(terms.digest("abc"), "ba7816bf8f01cfea")


class CliTests(Fixture):
    def run_terms(self, *args):
        return subprocess.run([str(SCRIPT), *args], capture_output=True, text=True, env=dict(os.environ))

    def test_lead_prints_the_terms(self):
        got = self.run_terms("lead", "--parent", "me/x", "--profile", "poteto", "--code-mode")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout, terms.lead("me/x", profile="poteto", codemode=True))
        self.assertEqual(self.run_terms("lead", "--parent", "", "--harness", "codex:gpt-6.1-sol").stdout,
                         terms.lead("", harness="codex:gpt-6.1-sol"))

    def test_usage_errors_exit_2_and_a_profile_that_does_not_resolve_1(self):
        for args in ([], ["lead"], ["lead", "--parent"], ["lead", "--parent", "x", "--bogus"], ["bogus"],
                     ["--hook", "x"]):
            got = self.run_terms(*args)
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)
            self.assertTrue(got.stderr.startswith("usage: cos terms lead --parent"), got.stderr)
        got = self.run_terms("lead", "--parent", "x", "--profile", "nope")
        self.assertEqual((got.returncode, got.stdout, got.stderr),
                         (1, "", "cos terms: no profile 'nope': cos profiles lists them\n"))


class HookTests(Fixture):
    def setUp(self):
        super().setUp()
        self.bin, self.task = self.tmp / "bin", self.tmp / "task.json"
        self.bin.mkdir()
        (self.bin / "ledger").write_text(f"""#!/bin/sh
echo "$*" >>{shlex.quote(str(self.tmp / "ledger.log"))}
[ -e {shlex.quote(str(self.task))} ] || {{ echo '{{"error": "unknown_task"}}' >&2; exit 1; }}
cat {shlex.quote(str(self.task))}
""")
        (self.bin / "ledger").chmod(0o755)
        self.terms_dir = self.tmp / "state" / ".sessions" / "terms"

    def hook(self, **env):
        """The hook's stdout, run as Claude Code runs it: the script, a resume payload on stdin."""
        got = subprocess.run([str(SCRIPT), "--hook"], input='{"hook_event_name": "SessionStart", "source": "resume"}',
                             capture_output=True, text=True, timeout=30,
                             env=dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", LEDGER_AS="t1",
                                      **{"LEDGER_DIR": str(self.tmp / "state" / "ledger"), **env}))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        return got.stdout

    def pointed(self, out, text):
        """The pointer's file, after checking it names a file that holds text."""
        note = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(note["hookEventName"], "SessionStart")
        path = self.terms_dir / f"{terms.digest(text)}.md"
        self.assertIn(f"read {path} in full: it holds the current cos terms", note["additionalContext"])
        self.assertIn("replaces the terms appended to your system prompt at launch", note["additionalContext"])
        self.assertLess(len(note["additionalContext"]), 2000)
        self.assertEqual(path.read_text(), text)
        return path

    def test_a_chief_on_the_terms_it_launched_with_hears_nothing(self):
        self.assertEqual(self.hook(COS_ROLE="chief", COS_TERMS=terms.digest(terms.chief("claude-code"))), "")
        self.assertFalse(self.terms_dir.exists())

    def test_a_chief_whose_terms_changed_is_pointed_at_a_file_holding_the_current_ones(self):
        text = terms.chief("claude-code")
        path = self.pointed(self.hook(COS_ROLE="chief", COS_TERMS="0123456789abcdef"), text)
        inode = path.stat().st_ino
        # Each restart or compaction gets the note again; the file, already whole, is left as it is.
        self.pointed(self.hook(COS_ROLE="chief", COS_TERMS="0123456789abcdef"), text)
        self.assertEqual(path.stat().st_ino, inode)
        self.assertEqual(sorted(p.name for p in self.terms_dir.iterdir()), [path.name])
        path.write_text("torn")
        self.pointed(self.hook(COS_ROLE="chief", COS_TERMS="0123456789abcdef"), text)

    def test_a_lead_renders_its_terms_from_its_tasks_fields(self):
        fields = {"parent": "me/cos-chief-home", "profile": "poteto", "harness": "claude:opus:medium",
                  "worktree": str(self.tmp), "mode": "codemode", "brief": "/b.md"}
        self.task.write_text(json.dumps({"id": "t1", "state": "active", "fields": fields}))
        text = terms.lead("me/cos-chief-home", profile="poteto", harness="claude:opus:medium",
                          worktree=str(self.tmp), codemode=True)
        self.assertEqual(self.hook(COS_ROLE="lead", COS_TERMS=terms.digest(text)), "")
        self.pointed(self.hook(COS_ROLE="lead", COS_TERMS="0123456789abcdef"), text)
        self.assertEqual((self.tmp / "ledger.log").read_text(), "show --json t1\n" * 2)
        # No parent recorded: the terms name `none`, as cos start wrote them.
        self.task.write_text(json.dumps({"id": "t1", "state": "active", "fields": {"parent": ""}}))
        self.pointed(self.hook(COS_ROLE="lead", COS_TERMS="0123456789abcdef"), terms.lead(""))

    def test_no_launch_digest_or_another_role_does_nothing(self):
        self.task.write_text(json.dumps({"id": "t1", "state": "active", "fields": {}}))
        for env in ({"COS_ROLE": "chief"}, {"COS_ROLE": "lead", "COS_TERMS": ""},
                    {"COS_ROLE": "profile", "COS_TERMS": "0123456789abcdef"}, {"COS_TERMS": "0123456789abcdef"}):
            self.assertEqual(self.hook(**env), "", env)
        self.assertFalse((self.tmp / "ledger.log").exists())
        self.assertFalse(self.terms_dir.exists())

    def test_a_failure_prints_nothing_and_exits_0(self):
        changed = {"COS_ROLE": "lead", "COS_TERMS": "0123456789abcdef"}
        self.assertEqual(self.hook(**changed), "")  # the ledger fails
        for body in ("not json", '{"state": "active"}', json.dumps({"fields": {"profile": "nope"}})):
            self.task.write_text(body)
            self.assertEqual(self.hook(**changed), "", body)
        self.assertFalse(self.terms_dir.exists())
        (self.tmp / "file").touch()
        self.assertEqual(self.hook(COS_ROLE="chief", COS_TERMS="0123456789abcdef",
                                   LEDGER_DIR=str(self.tmp / "file" / "ledger")), "")

    def test_the_file_goes_to_the_state_root_of_the_sessions_ledger(self):
        # A lead's launch sets LEDGER_DIR, not COS_STATE: its ledger's parent is the state root, as for cos claim-hook.
        other = self.tmp / "other"
        out = self.hook(COS_ROLE="chief", COS_TERMS="0123456789abcdef", LEDGER_DIR=str(other / "ledger"))
        self.terms_dir = other / ".sessions" / "terms"
        self.pointed(out, terms.chief("claude-code"))


if __name__ == "__main__":
    unittest.main()
