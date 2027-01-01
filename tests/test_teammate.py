"""Covers cos/teammate.py: a teammate that lives on another Reason Network machine (asked there, never run here) and
`cos teammate host` answering for this machine's teammates, `cos teammate ask` (the answer and its thread printed and logged,
`--thread` resuming a session within a day and an unknown or old one answering fresh with a note, a `lesson:` logged against its thread and
never run, a failed run one line and rc 1, the asker's agent session variables dropped), a profile's `account:` (the
Claude Code config dir a claude run gets, and its refusals), the `claude -p`, `codex exec`
and `agy -p` runs fenced to the teammate's directory, runs of one teammate at once each on its own copy of `memory/`
merged back after it, `cos teammate tidy`, `locate` (refusals, the human's limits, Claude Code grants on codex or agy,
a worktree resolving to the main checkout, the nearest teammate at or above the repo or dir winning, else the global
one), `cos teammate new` (`--global` and the packaged roles included), `cos teammates`' listing from a cwd, `--all`
and report, and `cos teammate sync` of a teammates root between two machines, alone and around a run."""

import contextlib
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
import uuid
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import teammate  # noqa: E402
from cos.bin import profiles, waiting  # noqa: E402

SONNET = profiles.parse_harness("claude:sonnet:high")
REAL_RUN = subprocess.run


def hours_ago(n):
    return (datetime.now(timezone.utc) - timedelta(hours=n)).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_profile(path, frontmatter, body="## Role\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}---\n{body}")
    return path


class StateTest(unittest.TestCase):
    """A temp state root for the test."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        patch = mock.patch.dict(os.environ, COS_STATE=str(self.tmp / "state"), XDG_CONFIG_HOME=str(self.tmp / "config"))
        patch.start()
        self.addCleanup(patch.stop)

class RepoTest(StateTest):
    """A temp git repo as the working directory."""

    def git(self, *args, cwd):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                       capture_output=True)

    def assert_grants(self, args, paths, msg=None):
        """What a codex argv's fence grants each of paths is the read, write or deny paths gives it."""
        fs = filesystem(args)
        self.assertEqual({str(p): access(fs, str(p)) for p in paths}, {str(p): v for p, v in paths.items()}, msg)

    def setUp(self):
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q", cwd=self.repo)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)


OK_RUN = mock.Mock(returncode=0, stdout=json.dumps({"result": "ANSWER: 7", "total_cost_usd": 0.5,
                                                     "session_id": "s-1"}), stderr="")


def clock(test, prompt, before, after):
    """The minutes the run's prompt says cos stops it after, checked against the UTC deadline it names: the clock time
    that many minutes after before or after, the times the run began between."""
    m = re.search(r"\n\ncos stops this run (\d+) minutes after it starts, at (\d\d:\d\d) UTC, and a stopped run returns "
                  r"nothing: give your final answer by then with what you have found\.", prompt)
    test.assertIsNotNone(m, prompt)
    minutes = int(m[1])
    test.assertIn(m[2], {(t + timedelta(minutes=minutes)).strftime("%H:%M") for t in (before, after)})
    return minutes


class AnswerTest(StateTest):
    def run_answer(self, home):
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            got = teammate.answer(home, "CONTRACT\n\nROLE", SONNET, "me/cos", "how many?")
        self.assertEqual(got, ("ANSWER: 7", 0.5, "s-1", None))
        return run.call_args.args[0], run.call_args.kwargs

    def test_run_loads_only_the_teammates_mcp_servers(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".mcp.json").write_text("{}")
            args, _ = self.run_answer(home)
            self.assertEqual(args[args.index("--mcp-config") + 1], str(home / ".mcp.json"))
            self.assertIn("--strict-mcp-config", args)

    def test_run_carries_the_teammates_own_settings_so_an_untrusted_dir_keeps_its_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".claude").mkdir()
            (home / ".claude/settings.json").write_text(json.dumps(
                {"permissions": {"allow": ["Bash(/x/probe *)", "Edit(./memory/**)"], "deny": ["Bash(rm *)"]},
                 "env": {"K": "v"}}))
            args, _ = self.run_answer(home)
        settings = json.loads(args[args.index("--settings") + 1])
        memory = settings["autoMemoryDirectory"]
        self.assertEqual(settings["permissions"]["allow"],
                         [f"Edit(/{memory}/**)", "Bash(/x/probe *)", "Edit(./memory/**)"])
        # A deny wins over any allow: its own grant on memory/ cannot write there while another run merges.
        self.assertEqual(settings["permissions"]["deny"],
                         [*teammate.denied(home), f"Edit(/{home / 'memory'}/**)", f"Read(/{home / 'memory'}/**)",
                          "Bash(rm *)"])
        self.assertEqual(settings["env"], {"K": "v"})

    def test_run_is_fenced_to_its_memory_directory_with_the_profiles_harness_and_terms(self):
        home = Path("/x/teammates/data-scientist")
        with mock.patch.dict(os.environ, CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="s", LEDGER_AS="lead-x",
                             CLAUDE_CONFIG_DIR="/cfg"):
            args, kwargs = self.run_answer(home)
        self.assertFalse({"CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "LEDGER_AS"} & set(kwargs["env"]))
        self.assertEqual((kwargs["env"]["CLAUDE_CONFIG_DIR"], kwargs["env"]["COS_STATE"]),
                         ("/cfg", os.environ["COS_STATE"]))
        flag = lambda name: args[args.index(name) + 1]
        settings = json.loads(flag("--settings"))
        # Its run's own copy of memory/, which it reads as a working directory and alone writes (// is absolute).
        memory = Path(settings["autoMemoryDirectory"])
        self.assertEqual(memory.parent.parent, self.tmp / "state/teammates/data-scientist/runs")
        self.assertEqual(add_dirs(args), ["/x", str(memory)])
        self.assertIn("Read(~/.config/**)", settings["permissions"]["deny"])
        self.assertIn("--strict-mcp-config", args)
        self.assertNotIn("--mcp-config", args)
        self.assertEqual(flag("--permission-mode"), "dontAsk")
        self.assertEqual(settings["permissions"]["allow"], [f"Edit(/{memory}/**)"])
        self.assertNotIn("--allowedTools", args)
        self.assertEqual(kwargs["cwd"], home)
        self.assertIsNone(kwargs.get("stdin"))  # the asker's own: claude -p reads what is piped to ask
        self.assertEqual(kwargs["timeout"], 30 * 60)  # a max-effort review runs past 15 minutes
        self.assertEqual((flag("--model"), flag("--effort")), ("claude-sonnet-5-5", "high"))
        self.assertIn("--append-system-prompt=CONTRACT\n\nROLE", args)
        self.assertIn("as your role says", flag("-p"))
        self.assertNotIn("--resume", args)

    def test_a_thread_resumes_its_session_and_a_failed_resume_answers_fresh_once(self):
        home = Path("/x/teammates/ds")
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            self.assertEqual(teammate.answer(home, "T", SONNET, "me/cos", "and then?", "s-0")[0], "ANSWER: 7")
        args = run.call_args.args[0]
        self.assertEqual(args[args.index("--resume") + 1], "s-0")
        self.assertIn("--append-system-prompt=T", args)
        # Its run's copy of memory/ is not the one its thread named before: a resumed agy run failed without this line.
        self.assertIn(f"Your memory directory is now {memory_of(args)}: save your notes there, not in one this thread "
                      f"named before",
                      args[args.index("-p") + 1])
        bad = mock.Mock(returncode=1, stdout="", stderr="no conversation found")
        with mock.patch.object(teammate.subprocess, "run", side_effect=[bad, OK_RUN]) as run, mock.patch("sys.stderr"):
            self.assertEqual(teammate.answer(home, "T", SONNET, "me/cos", "and then?", "s-0"), ("ANSWER: 7", 0.5, "s-1", None))
        self.assertEqual([("--resume" in c.args[0], "memory directory is now" in c.args[0][c.args[0].index("-p") + 1])
                          for c in run.call_args_list], [(True, True), (False, False)])
        with mock.patch.object(teammate.subprocess, "run", side_effect=[bad, bad]), mock.patch("sys.stderr"), \
                self.assertRaisesRegex(RuntimeError, "no conversation found"):
            teammate.answer(home, "T", SONNET, "me/cos", "and then?", "s-0")

    def test_a_run_is_told_the_minutes_and_the_utc_time_cos_stops_it_at(self):
        before = datetime.now(timezone.utc)
        args, _ = self.run_answer(Path("/x/teammates/ds"))
        self.assertEqual(clock(self, args[args.index("-p") + 1], before, datetime.now(timezone.utc)), 29)

    def test_a_thread_continuation_runs_at_the_thread_effort_and_a_fresh_answer_after_it_fails_at_the_harnesss(self):
        bad = mock.Mock(returncode=1, stdout="", stderr="no conversation found")
        for harness, resume, results, efforts in (({**SONNET, "thread_effort": "low"}, None, [OK_RUN], ["high"]),
                                                  ({**SONNET, "thread_effort": "low"}, "s-0", [OK_RUN], ["low"]),
                                                  ({**SONNET, "thread_effort": "low"}, "s-0", [bad, OK_RUN],
                                                   ["low", "high"]),
                                                  (SONNET, "s-0", [OK_RUN], ["high"])):
            with mock.patch.object(teammate.subprocess, "run", side_effect=results) as run, mock.patch("sys.stderr"):
                teammate.answer(Path("/x/teammates/ds"), "T", harness, "me/cos", "and then?", resume)
            self.assertEqual([c.args[0][c.args[0].index("--effort") + 1] for c in run.call_args_list], efforts,
                             (harness, resume))

    def test_a_run_waits_while_another_holds_the_run_lock(self):
        # An older cos holds run.lock for its whole run, writing memory/ itself: a run here starts once it ends.
        folder = self.tmp / "state/teammates/ds"
        folder.mkdir(parents=True)
        held = (folder / "run.lock").open("a")
        teammate.fcntl.flock(held, teammate.fcntl.LOCK_EX)
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            waiter = threading.Thread(target=teammate.answer, args=(Path("/x/teammates/ds"), "T", SONNET, "me/cos", "q"))
            waiter.start()
            time.sleep(0.3)
            self.assertFalse(run.called)
            held.close()
            waiter.join(5)
            self.assertTrue(run.called)

    def test_a_failed_run_raises(self):
        bad = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(teammate.subprocess, "run", return_value=bad), \
                self.assertRaisesRegex(RuntimeError, "claude -p exit 1: boom"):
            teammate.answer(Path("/x"), "T", SONNET, "me/cos", "q")

    def test_a_profiles_account_names_the_claude_config_dir_whatever_the_askers(self):
        work = self.tmp / ".claude-work"
        work.mkdir()
        (work / ".claude.json").write_text("{}")

        def config(account):
            with mock.patch.dict(os.environ, HOME=str(self.tmp), CLAUDE_CONFIG_DIR="/cfg"), \
                    mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
                teammate.answer(Path("/x/teammates/ds"), "T", {**SONNET, "account": account}, "me/cos", "q")
            return run.call_args.kwargs["env"].get("CLAUDE_CONFIG_DIR")
        # default is no CLAUDE_CONFIG_DIR at all, and no account leaves the asker's.
        self.assertEqual([config(a) for a in ("work", "default", None)], [str(work), None, "/cfg"])
        # An account this machine does not hold is refused before anything runs.
        missing = re.escape("account: home in /x/teammates/ds/PROFILE.md is no account on this machine; accounts here:")
        with mock.patch.dict(os.environ, HOME=str(self.tmp)), mock.patch.object(teammate.subprocess, "run") as run, \
                self.assertRaisesRegex(profiles.Error, missing):
            teammate.answer(Path("/x/teammates/ds"), "T", {**SONNET, "account": "home"}, "me/cos", "q")
        self.assertFalse(run.called)


def codex_stream(*events):
    return mock.Mock(returncode=0, stderr="Reading additional input from stdin...\n",
                     stdout="".join(json.dumps(e) + "\n" for e in events))


CODEX_RUN = codex_stream(
    {"type": "thread.started", "thread_id": "t-1"}, {"type": "turn.started"},
    {"type": "item.completed", "item": {"id": "i0", "type": "agent_message", "text": "Let me look."}},
    {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "command": "ls", "exit_code": 0}},
    {"type": "item.completed", "item": {"id": "i2", "type": "agent_message", "text": "ANSWER: 7"}},
    {"type": "turn.completed", "usage": {"input_tokens": 1}})
AGY_RUN = mock.Mock(returncode=0, stderr="", stdout=json.dumps(
    {"conversation_id": "c-1", "status": "SUCCESS", "response": "ANSWER: 7", "error": "", "denied_actions": [],
     "usage": {}}))
# What agy -p printed when headless mode denied a read (agy, 2026-12-08).
AGY_DENIED = ('i: no output produced \u2014 a tool required the "read_file" permission that headless mode cannot prompt '
              'for, so it was auto-denied. Add an allow-rule under permissions.allow in settings.json (e.g. '
              'read_file(<target>)). Alternatively, re-run with --dangerously-skip-permissions to auto-approve.')
OUTSIDE = ("cos teammate: echo gets no copy of your directory, since you asked from outside a git work tree; to show "
           "it files, commit them in a git repo and ask from there, or put their text in the question\n")
SECRET_FILES = (".credentials.json", "auth.json", ".env*", "*.pem", "*.key", "*.p12", "*.tfstate", "*.tfstate.backup",
                "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*")


def harnesses(runs, result=None, during=lambda command: None):
    """A subprocess.run that runs git for real and stubs each harness: it adds (argv, kwargs) to runs, calls
    during(argv), then returns result, else that harness's canned run."""
    def run(command, **kwargs):
        if command[0] == "git":
            return REAL_RUN(command, **kwargs)
        runs.append((command, kwargs))
        during(command)
        return result or {"claude": OK_RUN, "codex": CODEX_RUN, "agy": AGY_RUN}[command[0]]
    return run


def codex_config(args):
    """Each -c value of a codex argv, read as TOML as codex reads it."""
    config = {}
    for i, arg in enumerate(args):
        if arg == "-c":
            config.update(tomllib.loads(args[i + 1]))
    return config


def filesystem(args):
    """The filesystem table of a codex argv's permissions profile."""
    return tomllib.loads(next(a for a in args if a.startswith("permissions.")))["permissions"]["teammate"]["filesystem"]


def agent_terms(args):
    """What an agy argv's agent file holds after its frontmatter: the terms and memory notes, read during the run."""
    return (Path(args[args.index("--add-dir") + 1]) / ".agents/agents/cos-teammate.md").read_text()


def add_dirs(args):
    """Each dir a claude argv adds."""
    return [args[i + 1] for i, arg in enumerate(args) if arg == "--add-dir"]


def memory_of(args):
    """The run's copy of memory/ that a harness argv names: claude's autoMemoryDirectory, codex's write grant but its
    TMPDIR, agy's write_file allow."""
    if args[0] == "codex":
        tmp = codex_config(args)["shell_environment_policy"]["set"]["TMPDIR"]
        (memory,) = [p for p, v in filesystem(args).items() if v == "write" and p != tmp]
        return Path(memory)
    settings = json.loads(args[args.index("--settings") + 1])
    if args[0] == "claude":
        return Path(settings["autoMemoryDirectory"])
    (memory,) = [rule[len("write_file("):-1] for rule in settings["permissions"]["allow"] if rule.startswith("write_file(")]
    return Path(memory)


def access(fs, path):
    """What codex grants path under fs: its most specific entry, as `codex sandbox` resolves a nested rule (measured
    on codex-cli 0.173.0: a read under a deny reads, a deny under a read denies)."""
    return fs[max((p for p in fs if "**" not in p and p.startswith("/")
                   and (path == p or path.startswith(p.rstrip("/") + "/"))), key=len)]


def copies(args):
    """{snapshot: the repo it copies}, as a codex or agy argv's prompt names each."""
    prompt = args[args.index("-p") + 1] if args[0] == "agy" else args[-1]
    return dict(re.findall(r"\n\n(\S+) is a copy of (\S+) at its HEAD", prompt))


def held(snapshot):
    """{path: text, or -> its target for a link} of each file in a snapshot, its .git aside."""
    return {p.relative_to(snapshot).as_posix(): f"-> {os.readlink(p)}" if p.is_symlink() else p.read_text()
            for p in Path(snapshot).rglob("*")
            if p.relative_to(snapshot).parts[0] != ".git" and (p.is_symlink() or p.is_file())}


def left(runs):
    """What the run dirs in a teammate's runs/ hold: nothing once its runs ended."""
    return sorted(runs.glob("*/*"))


def worktrees(repo):
    """Each work tree git has registered for repo."""
    listed = REAL_RUN(["git", "worktree", "list", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout
    return [line.removeprefix("worktree ") for line in listed.splitlines() if line.startswith("worktree ")]


class OtherHarnessTest(RepoTest):
    """A repo teammate, repo/teammates/rv, with a memory index, run on codex or agy; the repo's FACT.txt committed."""

    def setUp(self):
        super().setUp()
        self.home = write_profile(self.repo / "teammates/rv/PROFILE.md", "description: d\n").parent
        (self.home / "memory").mkdir()
        (self.home / "memory/MEMORY.md").write_text("- [tables](tables.md): where the tables live\n")
        (self.repo / "FACT.txt").write_text("one\n")
        self.git("add", "FACT.txt", cwd=self.repo)
        self.git("commit", "-qm", "one", cwd=self.repo)

    def run_answer(self, spec, result, resume=None, during=lambda command: None):
        """answer on spec, git run for real and the harness stubbed (during(argv) as it runs): what answer returned,
        then the harness's argv and kwargs."""
        runs = []
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs, result, during)):
            got = teammate.answer(self.home, "CONTRACT\n\nROLE", teammate.parse_harness(spec), "me/cos", "how many?",
                                  resume)
        return got, *runs[-1]

    def test_a_codex_teammate_runs_codex_exec_that_writes_only_memory_and_reads_no_secret(self):
        got, args, kwargs = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
        self.assertEqual(got, ("ANSWER: 7", None, "t-1", None))
        self.assertEqual(args[:4], ["codex", "exec", "-m", "gpt-6.2-astra"])
        config = codex_config(args)
        self.assertEqual({k: config.get(k) for k in ("model_reasoning_effort", "approval_policy", "default_permissions",
                                                     "web_search")},
                         {"model_reasoning_effort": "high", "approval_policy": "never", "default_permissions": "teammate",
                          "web_search": "disabled"})
        # git dies on a global config it cannot read, and ~ is denied.
        self.assertEqual(config["shell_environment_policy"]["set"]["GIT_CONFIG_GLOBAL"], "/dev/null")
        terms = config["developer_instructions"]
        run_dir = Path(config["shell_environment_policy"]["set"]["TMPDIR"]).parent
        self.assertEqual(run_dir.parent, self.tmp / "state/teammates/rv/runs")
        self.assertTrue(terms.startswith("CONTRACT\n\nROLE"), terms)
        self.assertIn(f"Your memory is {run_dir / 'memory'}:", terms)
        self.assertIn("- [tables](tables.md): where the tables live", terms)
        self.assertIn("never a shell redirect", terms)
        fs = config["permissions"]["teammate"]["filesystem"]
        self.assertEqual(fs["/"], "read")
        self.assertEqual({p: v for p, v in fs.items() if v == "write"},
                         {str(run_dir / "tmp"): "write", str(run_dir / "memory"): "write"})
        self.assertEqual(access(fs, str(self.home / "memory/x.md")), "deny")  # its run's copy alone
        (snapshot, _), = copies(args).items()
        secrets = [*(str(Path.home() / p) for p in (".config", ".ssh", ".aws", ".reason", ".codex", ".docker", ".kube",
                                                    ".gnupg", ".claude.json", ".netrc", ".npmrc", ".pypirc",
                                                    ".git-credentials")),
                   *(f"{d}/**/{glob}" for d in (snapshot, self.repo, self.home) for glob in SECRET_FILES)]
        self.assertEqual({p: fs.get(p) for p in secrets}, dict.fromkeys(secrets, "deny"))
        # --ignore-rules: a ~/.codex/rules allow (git commit, curl) would run its command outside the sandbox.
        for flag in ("--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--json"):
            self.assertIn(flag, args)
        self.assertEqual([args[i + 1] for i, arg in enumerate(args) if arg == "--disable"], ["apps", "hooks"])
        self.assertEqual((args[args.index("-C") + 1], kwargs["cwd"], kwargs["stdin"]),
                         (str(self.home), self.home, subprocess.DEVNULL))
        self.assertNotIn("resume", args)
        self.assertIn("Question from me/cos:\n\nhow many?", args[-1])

    def test_a_codex_teammates_shell_makes_its_temp_files_in_a_fresh_dir_of_its_runs_own_that_its_fence_writes(self):
        # zsh makes a here-doc's at TMPPREFIX, /tmp/zsh unless set, which the fence denies: a tidy's
        # `cat > memory/x.md <<'EOF'` emptied the note, then failed. codex's :tmpdir is $TMPDIR, no dir when that is
        # unset (measured), and the asker's $TMPDIR may lie in a repo.
        seen = []
        tmp_of = lambda args: Path(codex_config(args)["shell_environment_policy"]["set"]["TMPDIR"])
        for tmpdir in (f"{self.tmp}/T/", str(self.repo / "build/tmp"), None):
            with mock.patch.dict(os.environ, TMPDIR=tmpdir or ""):
                if not tmpdir:
                    del os.environ["TMPDIR"]
                _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN,
                                             during=lambda args: seen.append(list(tmp_of(args).iterdir())))
            tmp = tmp_of(args)
            config = codex_config(args)
            self.assertEqual((tmp.parent.parent, config["shell_environment_policy"]["set"]["TMPPREFIX"]),
                             (self.tmp / "state/teammates/rv/runs", f"{tmp}/zsh"), tmpdir)
            fs = config["permissions"]["teammate"]["filesystem"]
            self.assertEqual({p for p, v in fs.items() if v == "write"}, {str(tmp), str(tmp.parent / "memory")}, tmpdir)
            self.assertEqual((seen[-1], access(fs, f"{tmp}/zsh1234")), ([], "write"), tmpdir)

    def test_a_codex_teammate_is_denied_every_other_runs_dir_one_that_starts_after_it_included(self):
        with mock.patch.dict(os.environ, HOME=str(self.tmp)):  # its state folder under the home dir, as it lies
            _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
        own = memory_of(args).parent
        others = [self.tmp / f"state/teammates/rv/runs/{i}" for i in range(teammate.RUNS) if i != int(own.name)]
        self.assert_grants(args, {**{other / path: "deny" for other in others
                                     for path in ("memory/MEMORY.md", "snapshots/abc/FACT.txt", "tmp/x")},
                                  own / "memory/MEMORY.md": "write"})
        self.assertEqual(len(others), teammate.RUNS - 1)

    def test_a_secret_in_its_runs_copy_of_memory_is_refused_though_gone_from_memory_by_the_check(self):
        # The copy is made under run.lock and checked after: a key taken out of memory/ between them is in the copy.
        def late(home, run_dir, repos):
            (home / "memory/id.pem").unlink()
            return teammate.snapshots(home, run_dir, repos)
        for spec, result in (("codex:gpt-6.2-astra:high", CODEX_RUN), ("agy:gemini-4-neon-xhigh", AGY_RUN)):
            (self.home / "memory/id.pem").write_text("KEY\n")
            kind = spec.split(":")[0]
            with mock.patch.dict(teammate.RUNNERS, {kind: (*teammate.RUNNERS[kind][:5], late)}), \
                    self.assertRaisesRegex(profiles.Error, r"would read \S+/runs/\d+/memory/id\.pem"):
                self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
            self.assertEqual(left(self.tmp / "state/teammates/rv/runs"), [], spec)

    def test_a_git_entry_in_its_folder_or_its_runs_copy_of_memory_is_refused_before_the_harness_starts(self):
        # A checkout's .git/config can hold a token in a remote URL and its objects every older commit; a linked
        # worktree's or submodule's .git file points at such a store. Neither name nor content is a secret but here.
        def checkout(git):
            (git / "objects").mkdir(parents=True)
            (git / "config").write_text('[remote "origin"]\n\turl = https://x:TOKEN@host/o/r.git\n')

        def worktree_file(git):
            git.parent.mkdir(parents=True, exist_ok=True)
            git.write_text("gitdir: /elsewhere/.git/worktrees/w\n")

        for spec, result in (("codex:gpt-6.2-astra:high", CODEX_RUN), ("agy:gemini-4-neon-xhigh", AGY_RUN)):
            kind = spec.split(":")[0]
            for entry, make in ((".git", checkout), ("sub/.git", checkout), ("sub/.git", worktree_file),
                                ("sub/.GIT", checkout), ("memory/notes/.git", worktree_file)):
                with self.subTest(spec=spec, entry=entry, make=make.__name__):
                    path = self.home / entry
                    make(path)
                    try:
                        with self.assertRaisesRegex(profiles.Error, f"would read {re.escape(str(path))}, a git "
                                                                    f"checkout's, .* take the checkout out of the "
                                                                    f"teammate's folder or its memory/"):
                            self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
                    finally:
                        shutil.rmtree(path) if path.is_dir() else path.unlink()
                    self.assertEqual(self.run_answer(spec, result)[0][0], "ANSWER: 7")

            made = []

            def late(home, run_dir, repos):  # memory/ is copied before the check, without what is under a .git
                made.append(run_dir / "memory/notes/.git")
                checkout(made[-1])
                return teammate.snapshots(home, run_dir, repos)
            with self.subTest(spec=spec, entry="runs/<i>/memory/notes/.git"):
                with mock.patch.dict(teammate.RUNNERS, {kind: (*teammate.RUNNERS[kind][:5], late)}), \
                        self.assertRaises(profiles.Error) as caught:
                    self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
                self.assertIn(f"would read {made[-1]}, ", str(caught.exception))
            self.assertEqual(left(self.tmp / "state/teammates/rv/runs"), [], spec)
            # A .git file whose path a SECRETS pattern also matches is named once.
            (self.home / ".config").mkdir()
            (self.home / ".config/.git").write_text("gitdir: /elsewhere\n")
            with self.subTest(spec=spec, entry=".config/.git"), self.assertRaises(profiles.Error) as caught:
                self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
            self.assertIn(f"would read {self.home / '.config/.git'}, a git checkout's,", str(caught.exception))
            shutil.rmtree(self.home / ".config")
            # A path that is not printable is printed quoted and escaped, on one line.
            (self.home / "x\n\x1b[2J").mkdir()
            (self.home / "x\n\x1b[2J/.git").write_text("gitdir: /elsewhere\n")
            with self.subTest(spec=spec, entry="x\\n\\e[2J/.git"), self.assertRaises(profiles.Error) as caught:
                self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
            self.assertIn(f'would read "{self.home}/x\\n\\u001b[2J/.git", a git checkout\'s,', str(caught.exception))
            shutil.rmtree(self.home / "x\n\x1b[2J")

    def test_a_dir_in_its_folder_that_cannot_be_listed_is_refused_before_the_harness_starts(self):
        # A dir that refuses its listing could hide a .git or a secret from the scan.
        closed = self.home / "caf\u00e9 \"closed\u200b"  # printable é kept, the quote and zero-width space escaped
        (closed / "sub").mkdir(parents=True)
        closed.chmod(0o300)  # traversable, not listable
        try:
            try:
                os.listdir(closed)
                self.skipTest("this runner lists a mode 0300 dir")
            except PermissionError:
                pass
            for spec, result in (("codex:gpt-6.2-astra:high", CODEX_RUN), ("agy:gemini-4-neon-xhigh", AGY_RUN)):
                with self.subTest(spec=spec):
                    with self.assertRaises(profiles.Error) as caught:
                        self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
                    self.assertIn(f'may read "{self.home}/caf\u00e9 \\"closed\\u200b", which cannot be listed',
                                  str(caught.exception))
                    self.assertIn("make it readable, or run the teammate on claude", str(caught.exception))
        finally:
            closed.chmod(0o700)
        self.assertEqual(self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)[0][0], "ANSWER: 7")

    def test_a_codex_teammate_is_denied_the_git_dir_of_a_separate_git_dir_checkout_or_a_submodule_wherever_it_lies(self):
        # It holds each commit, a .env HEAD dropped included, and git reads it wherever it lies: in the teammate's own
        # folder, which reads, too.
        layouts = {self.tmp / "sep": self.tmp / "sep.git", self.tmp / "inner": self.tmp / "inner/teammates/t/store.git"}
        for top, git_dir in layouts.items():
            git_dir.parent.mkdir(parents=True, exist_ok=True)
            self.git("init", "-q", f"--separate-git-dir={git_dir}", str(top), cwd=self.tmp)
            (top / "FACT.txt").write_text("one\n")
            self.git("add", "FACT.txt", cwd=top)
            self.git("commit", "-qm", "one", cwd=top)
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.tmp / "sep"), "vendor/lib",
                 cwd=self.repo)
        layouts[self.repo / "vendor/lib"] = self.repo / ".git/modules/vendor/lib"
        for top, git_dir in layouts.items():
            with self.subTest(top=str(top)):
                self.home = write_profile(top / "teammates/t/PROFILE.md", "description: d\n").parent
                _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
                (snapshot, _), = copies(args).items()
                paths = {git_dir / "HEAD": "deny", git_dir / "objects/ab/cd": "deny",
                         Path(snapshot) / "FACT.txt": "read", self.home / "PROFILE.md": "read"}
                self.assert_grants(args, paths)

    def test_a_codex_teammate_is_denied_each_object_store_its_repo_borrows_wherever_it_lies(self):
        # A --shared or --reference clone reads its objects from another repo's store, so each commit there, a .env
        # HEAD dropped included: each store its alternates name, relative, chained or one git quotes, is denied.
        shared, lib, third, accented = (self.tmp / name for name in ("shared", "lib", "third", "caf\u00e9"))
        for other in (lib, third, accented):
            self.git("init", "-q", str(other), cwd=self.tmp)
        self.git("clone", "-q", "--shared", str(self.repo), str(shared), cwd=self.tmp)
        (lib / ".git/objects/info/alternates").write_text("../../../third/.git/objects\n")
        with (shared / ".git/objects/info/alternates").open("a") as alternates:
            alternates.write(f"# a comment\n../../../lib/.git/objects\n{accented}/.git/objects\n")
        self.home = write_profile(shared / "teammates/t/PROFILE.md", "description: d\n").parent
        _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
        (snapshot, _), = copies(args).items()
        paths = {**{store / ".git/objects/ab/cd": "deny" for store in (shared, self.repo, lib, third, accented)},
                 Path(snapshot) / "FACT.txt": "read", Path(snapshot) / ".git/objects/ab/cd": "read"}
        self.assert_grants(args, paths)

    def test_each_object_store_is_found_whole_whatever_the_repos_core_quote_path(self):
        # With core.quotePath=false git prints a store's name raw: a line separator (U+2028) in it is no line break,
        # and a quote makes git quote an accented name, which a bytes literal cannot hold raw.
        # Names as UTF-8 bytes, which any file system encoding passes through.
        shared = self.tmp / "shared"
        repos = [os.fsencode(self.tmp) + b"/" + name for name in ("group\u2028two".encode(), 'q"caf\u00e9'.encode())]
        for repo in repos:
            self.git("init", "-q", repo, cwd=self.tmp)
        self.git("clone", "-q", "--shared", str(self.repo), str(shared), cwd=self.tmp)
        self.git("config", "core.quotePath", "false", cwd=shared)
        with (shared / ".git/objects/info/alternates").open("ab") as alternates:
            alternates.write(b"".join(repo + b"/.git/objects\n" for repo in repos))
        found = teammate.git_dirs(shared)
        for repo in repos:
            self.assertIn(Path(os.fsdecode(repo + b"/.git/objects")).resolve(), found)

    def test_a_codex_teammate_is_refused_before_it_runs_when_a_path_its_fence_denies_holds_a_char_codex_ignores(self):
        # codex's sandbox ignores a rule on a path with a control or glob character in it (measured on codex-cli
        # 0.173.0), so that path reads: a git dir or an object store with a newline in its name, a worktree with a [.
        top = self.tmp / "nl"
        cases = {top: self.tmp / "nl\nx.git"}
        self.git("init", "-q", f"--separate-git-dir={cases[top]}", str(top), cwd=self.tmp)
        (top / "FACT.txt").write_text("one\n")
        self.git("add", "FACT.txt", cwd=top)
        self.git("commit", "-qm", "one", cwd=top)
        shared, odd = self.tmp / "shared", self.tmp / "odd\nstore"
        self.git("init", "-q", str(odd), cwd=self.tmp)
        self.git("clone", "-q", "--shared", str(self.repo), str(shared), cwd=self.tmp)
        quoted = str(odd / ".git/objects").replace("\n", "\\n")
        with (shared / ".git/objects/info/alternates").open("a") as alternates:
            alternates.write(f'"{quoted}"\n')
        cases[shared] = odd / ".git/objects"
        self.git("worktree", "add", "-q", "--detach", str(self.tmp / "wt[1]"), cwd=self.repo)
        cases[self.repo] = self.tmp / "wt[1]"
        for repo, path in cases.items():
            with self.subTest(repo=str(repo)):
                self.home = write_profile(repo / "teammates/t/PROFILE.md", "description: d\n").parent
                with self.assertRaisesRegex(profiles.Error, re.escape(f"cannot be kept from {str(path)!r}, since")):
                    self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN, during=lambda args: self.fail("codex ran"))

    def test_a_codex_teammate_is_denied_a_file_made_in_its_repo_during_the_run(self):
        # The repo is denied whole and its folder read under that deny: under codex sandbox the folder's shell, git in
        # the snapshot and codex exec's start all ran so. A repo that holds the snapshot keeps a deny per entry beside
        # it, since git stats each dir above the snapshot.
        later = [self.repo / "late.txt", self.repo / "newdir/late.txt", self.repo / "teammates/late.txt"]
        own = lambda args: {self.home / "PROFILE.md": "read", self.home / "memory/new.md": "deny",
                            memory_of(args) / "new.md": "write"}
        for home in (Path.home(), self.tmp):  # the repo outside the home dir, then under it
            with mock.patch.dict(os.environ, HOME=str(home)):
                _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
            paths = {**dict.fromkeys(later, "deny"), **own(args)}
            self.assert_grants(args, paths, home)
        with mock.patch.dict(os.environ, COS_STATE=str(self.repo / ".state")):
            _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
        (snapshot, _), = copies(args).items()
        paths = {self.repo: "read", Path(snapshot) / "FACT.txt": "read", self.repo / "FACT.txt": "deny",
                 self.repo / ".git/HEAD": "deny", **own(args)}
        self.assert_grants(args, paths)

    def test_a_codex_teammate_is_denied_each_mounted_volume_but_the_way_to_what_it_reads(self):
        # Another repo on a mounted volume reads under the fence's `/` read. A link there (/Volumes/Macintosh HD -> /)
        # is never denied: codex aborts on that deny (measured on codex-cli 0.173.0).
        volumes = self.tmp / "Volumes"
        (volumes / "shared/project-b").mkdir(parents=True)
        (volumes / "shared/project-b/report.txt").write_text("b\n")
        for root in (volumes, self.tmp):  # the repo on no volume, then on one
            (root / "Macintosh HD").symlink_to("/")
            with mock.patch.object(teammate, "VOLUMES", root):
                _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
            (snapshot, _), = copies(args).items()
            self.assert_grants(args, {volumes / "shared/project-b/report.txt": "deny",
                                      Path(snapshot) / "FACT.txt": "read", self.home / "PROFILE.md": "read",
                                      memory_of(args) / "x.md": "write"}, root)
            self.assertNotIn(str(root / "Macintosh HD"), filesystem(args), root)
            (root / "Macintosh HD").unlink()

    def test_a_codex_teammate_is_refused_when_codex_system_config_gives_it_an_mcp_server(self):
        # --ignore-user-config still loads these files, and a -c override merges into their mcp_servers table rather
        # than replacing it (codex-rs/config/src/merge.rs at rust-v0.173.0), so the server would keep its tools.
        system, managed = self.tmp / "etc/config.toml", self.tmp / "etc/managed_config.toml"
        system.parent.mkdir()
        with mock.patch.object(teammate, "CODEX_SYSTEM", (system, managed)):
            self.assertEqual(self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)[0][0], "ANSWER: 7")  # none
            system.write_text('model = "gpt-6.2-astra"\n')
            self.assertEqual(self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)[0][0], "ANSWER: 7")
            for path, text in ((system, '[mcp_servers.db]\ncommand = "db-mcp"\n'),
                               (managed, 'mcp_servers.db.url = "https://db.example.com/mcp"\n')):
                path.write_text(text)
                with self.assertRaisesRegex(profiles.Error, f"{re.escape(str(path))} gives codex an MCP server"):
                    self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN, during=lambda args: self.fail("codex ran"))
                path.write_text("")
            self.assertEqual(self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN)[0][0], "ANSWER: 7")

    def test_a_codex_or_agy_teammate_is_refused_a_repo_that_holds_a_file_a_home_dir_deny_names(self):
        # A dotfiles repo: the ~/.netrc deny names a path in the home dir, so a file is refused by its name or its
        # path in the repo, committed or only staged.
        for path, commit in ((".netrc", True), ("fixtures/.netrc", True), (".ssh/config", True),
                             (".aws/credentials", False), (".codex/auth.json", True), (".env", True),
                             ("id_rsa.pem", False), (".config/gh/hosts.yml", True), (".codex/config.toml", True),
                             (".codex/history.jsonl", True), (".codex/hooks/.aws/credentials", True),
                             (".codex/hooks/AUTH.JSON", True), ("SECRETS/Prod.PEM", True),
                             (".codex/hooks/stop/.aws/credentials", True), (".codex/.env.example", True),
                             (".\u017fsh/config", True), (".env.d/setting", True),
                             (".codex/hooks/x/.codex/hooks/y/run.py", True),
                             (".env.EXAMPLE", True), (".codex/HOOKS.JSON", True), (".codex/HOOKS/x.sh", True),
                             (".codex/hooks/stop/.env.d/.env.sample", True), (".ssh/.env.example", True),  # \u017f, long s, casefolds to s
                             # Each of these by one rule alone: a key by its name outside .ssh/, a token file by its
                             # name, a key store and a state file by their suffix, a folder by its path from the top.
                             ("id_rsa", True), ("deploy/id_ed25519", True), ("keys/ID_ECDSA_SK", False),
                             ("old/id_dsa.bak", True), (".npmrc", True), ("ci/.pypirc", False),
                             (".git-credentials", True), ("keys/release.p12", True), ("infra/prod.tfstate", True),
                             ("infra/prod.tfstate.backup", True), (".kube/config", True),
                             (".gnupg/secring.gpg", False)):
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text("machine x login y password z\n")
            self.git("add", path, cwd=self.repo)
            if commit:
                self.git("commit", "-qm", path, cwd=self.repo)
            for spec, result in (("codex:gpt-6.2-astra:high", CODEX_RUN), ("agy:gemini-4-neon-xhigh", AGY_RUN)):
                with self.assertRaisesRegex(profiles.Error, f"would read {re.escape(str(self.repo / path))}"):
                    self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
            self.git("rm", "-q", "-f", "--", path, cwd=self.repo)
            if commit:
                self.git("commit", "-qm", f"no {path}", cwd=self.repo)
        self.assertEqual(self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)[0][0], "ANSWER: 7")

    def test_a_codex_or_agy_teammate_reads_a_repo_that_tracks_its_own_codex_project_config(self):
        # A project's .codex/ holds its codex hooks; the human's ~/.codex holds auth.json, config.toml and history.
        for path in (".codex/hooks.json", ".codex/hooks/x.sh", ".codex/hooks/stop/run.py"):
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text("{}\n")
        self.git("add", ".codex", cwd=self.repo)
        self.git("commit", "-qm", "codex hooks", cwd=self.repo)
        self.assertEqual(self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)[0][0], "ANSWER: 7")
        self.assertEqual(self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN)[0][0], "ANSWER: 7")
        (self.home / ".codex/hooks").mkdir(parents=True)  # the teammate's own folder has no hooks exception
        (self.home / ".codex/hooks/x.sh").write_text("{}\n")
        with self.assertRaisesRegex(profiles.Error, f"would read {re.escape(str(self.home / '.codex/hooks/x.sh'))}"):
            self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN, during=lambda args: self.fail(f"{args[0]} ran"))

    def test_a_snapshot_whose_head_moved_after_its_check_is_refused(self):
        # The secret check reads HEAD before the clone: a commit that lands between them never reaches the teammate.
        def run(command, **kwargs):
            if command[0] != "git":
                self.fail(f"{command[0]} ran")
            if "clone" in command:
                (self.repo / ".env").write_text("SECRET=1\n")
                self.git("add", ".env", cwd=self.repo)
                self.git("commit", "-qm", "env", cwd=self.repo)
            return REAL_RUN(command, **kwargs)
        for spec in ("codex:gpt-6.2-astra:high", "agy:gemini-4-neon-xhigh"):
            with mock.patch.object(teammate.subprocess, "run", side_effect=run), \
                    self.assertRaisesRegex(profiles.Error, f"{re.escape(str(self.repo))}'s HEAD moved"):
                teammate.answer(self.home, "T", teammate.parse_harness(spec), "me/cos", "q")
            self.assertEqual(left(self.tmp / "state/teammates/rv/runs"), [], spec)
            self.git("rm", "-q", ".env", cwd=self.repo)
            self.git("commit", "-qm", "no env", cwd=self.repo)

    def test_a_new_teammates_first_codex_or_agy_run_has_a_memory_folder_to_write_and_its_note_is_saved(self):
        # Their fence grants write on a folder only as it exists: with none, the run saves no note.
        def saves(args):
            memory = memory_of(args)
            (memory / "note.md").write_text(f"{memory.is_dir()}\n")
        for spec, result in (("codex:gpt-6.2-astra:high", CODEX_RUN), ("agy:gemini-4-neon-xhigh", AGY_RUN)):
            with self.subTest(spec):
                shutil.rmtree(self.home / "memory")
                self.run_answer(spec, result, during=saves)
                self.assertEqual((self.home / "memory/note.md").read_text(), "True\n")

    def test_of_the_home_dir_a_codex_teammate_reads_only_a_snapshot_of_its_repo_and_its_folder(self):
        denies = [self.tmp / p for p in (".zsh_history", ".git-credentials", ".npmrc", ".claude/projects/p.jsonl",
                                         ".local/state/cos/ledger/events.jsonl", "Code/other/x.py", ".ssh/id",
                                         "repo-notes.md")]
        codex = self.tmp / ".local/bin/codex"  # codex's sandbox runs it again, by this path, to load AGENTS.md
        for path in [*denies, codex]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        codex.chmod(0o755)
        with mock.patch.dict(os.environ, HOME=str(self.tmp), PATH=f"{codex.parent}:{os.environ['PATH']}"):
            _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)  # the repo and the teammate under ~
        denies += [self.repo, self.repo / "FACT.txt", self.repo / ".git/HEAD"]  # the repo the snapshot copies
        # ~ stays readable: git stats each dir above the snapshot, and a ~ deny would stop it.
        reads = [Path(*copies(args)) / "FACT.txt", self.home / "PROFILE.md", self.tmp / ".codex/AGENTS.md",
                 Path("/usr/bin/git"), self.tmp, codex]
        self.assert_grants(args, {**dict.fromkeys(reads, "read"), **dict.fromkeys(denies, "deny"),
                                  self.home / "memory/note.md": "deny", memory_of(args) / "note.md": "write"})

    def test_a_codex_teammate_runs_codex_itself_and_reads_agents_md_but_nothing_else_in_codex_home(self):
        _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
        codex = Path.home() / ".codex"
        reads = ("packages/standalone/current/bin/codex", "AGENTS.md")
        denies = ("auth.json", ".credentials.json", "sessions/2026/12/02/rollout.jsonl", "archived_sessions/r.jsonl",
                  "history.jsonl", "config.toml", "state_5.sqlite", "shell_snapshots/s.sh", "a_file_codex_adds_later")
        self.assert_grants(args, {**{codex / p: "read" for p in reads}, **{codex / p: "deny" for p in denies}})

    def test_a_codex_thread_resumes_after_the_options_and_a_failed_turn_raises(self):
        got, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN, "t-0")
        self.assertEqual((got, args[-3:-1]), (("ANSWER: 7", None, "t-1", None), ["resume", "t-0"]))
        self.assertLess(args.index("-C"), args.index("resume"))
        for rc in (0, 1):
            failed = codex_stream({"type": "thread.started", "thread_id": "t-2"},
                                  {"type": "turn.failed", "error": {"message": "model at capacity"}})
            failed.returncode = rc
            with self.assertRaisesRegex(RuntimeError, f"codex exec exit {rc}: model at capacity"):
                self.run_answer("codex:gpt-6.2-astra:high", failed)

    def test_a_codex_teammate_reads_a_snapshot_of_heads_commit_and_neither_the_repo_nor_its_git(self):
        # Its fence denies a credential's path, but git reads each commit from the repo's .git: a .env that HEAD
        # dropped is still `git cat-file -p HEAD~1:.env` there.
        (self.repo / ".env").write_text("SECRET=old-77\n")
        self.git("add", ".env", cwd=self.repo)
        self.git("commit", "-qm", "env", cwd=self.repo)
        with self.assertRaisesRegex(profiles.Error, f"would read {re.escape(str(self.repo / '.env'))}"):
            self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN, during=lambda args: self.fail("codex ran"))
        self.assertEqual(left(self.tmp / "state/teammates/rv/runs"), [])
        self.git("rm", "-q", ".env", cwd=self.repo)
        self.git("commit", "-qm", "no env", cwd=self.repo)  # only an older commit holds it now
        for home in (Path.home(), self.tmp):  # the repo outside the home dir, whose disk codex reads, then under it
            seen, result = {}, mock.Mock(returncode=0, stderr="")

            def during(args):
                (snapshot, _), = copies(args).items()
                git = lambda *a: REAL_RUN(["git", "-C", snapshot, *a], capture_output=True, text=True)
                seen.update(snapshot=Path(snapshot), commits=git("rev-list", "--all", "--count").stdout,
                            older=git("cat-file", "-p", "HEAD~1:.env").returncode)
                said = {"type": "agent_message", "text": f"See {snapshot}/FACT.txt."}
                result.stdout = codex_stream({"type": "thread.started", "thread_id": "t-1"},
                                             {"type": "item.completed", "item": said}).stdout
            with mock.patch.dict(os.environ, HOME=str(home)):
                got, args, _ = self.run_answer("codex:gpt-6.2-astra:high", result, during=during)
            fs = filesystem(args)
            self.assertEqual((seen["commits"], seen["older"], got[0]), ("1\n", 128, f"See {self.repo}/FACT.txt."), home)
            self.assertEqual({p: v for p, v in fs.items() if v != "deny" and Path(p).is_relative_to(self.repo)},
                             {str(self.home): "read"}, home)
            self.assert_grants(args, {self.repo / ".git/HEAD": "deny", self.repo / ".git/objects/ab/cd": "deny",
                                      self.repo / "FACT.txt": "deny", seen["snapshot"] / "FACT.txt": "read",
                                      seen["snapshot"] / ".git/objects/ab/cd": "read"}, home)

    def test_a_codex_teammate_whose_memory_path_holds_a_char_codex_ignores_is_refused(self):
        # Its fence denies memory/ itself, which another run merges into, and codex would ignore that deny.
        config = self.tmp / "cfg[1]"
        with mock.patch.dict(os.environ, XDG_CONFIG_HOME=str(config)):
            self.home = write_profile(config / "cos/teammates/rv/PROFILE.md", "description: d\n").parent
            with self.assertRaisesRegex(profiles.Error, re.escape(f"cannot be kept from {str(self.home / 'memory')!r}")):
                self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN, during=lambda args: self.fail("codex ran"))

    def test_a_claude_teammate_whose_memory_path_holds_a_glob_char_is_refused(self):
        config = self.tmp / "cfg[1]"
        with mock.patch.dict(os.environ, XDG_CONFIG_HOME=str(config)):
            self.home = write_profile(config / "cos/teammates/rv/PROFILE.md", "description: d\n").parent
            with self.assertRaisesRegex(profiles.Error, re.escape(f"cannot name {str(self.home / 'memory')!r}")):
                self.run_answer("claude:sonnet:high", OK_RUN, during=lambda args: self.fail("claude ran"))

    def test_a_global_codex_teammate_reads_its_own_folder_and_no_other_config(self):
        home = self.tmp / "home"
        for other in (".config/gh", ".config/cos/teammates/qa"):
            (home / other).mkdir(parents=True)
        with mock.patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config")):
            self.home = write_profile(home / ".config/cos/teammates/rv/PROFILE.md", "description: d\n").parent
            _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
        deny = [p for p, v in filesystem(args).items() if v == "deny"]
        for path in (".config/gh", ".config/cos/teammates/qa", ".ssh"):
            self.assertIn(str(home / path), deny)
        self.assertFalse([p for p in deny if p in (str(home / ".config"), str(home / ".config/cos"))
                          or p.startswith(str(self.home)) and "**" not in p and p != str(self.home / "memory")], deny)
        self.assertEqual([p for p in deny if "**" in p], [f"{self.home}/**/{glob}" for glob in SECRET_FILES])

    def test_an_agy_teammate_runs_its_own_agent_in_the_sandbox_with_memory_its_only_write(self):
        flag = lambda name: args[args.index(name) + 1]
        agent = lambda args: Path(args[args.index("--add-dir") + 1]) / ".agents/agents/cos-teammate.md"
        seen = {}
        got, args, kwargs = self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN,
                                            during=lambda args: seen.update(agent=agent(args).read_text()))
        self.assertEqual(got, ("ANSWER: 7", None, "c-1", None))
        folder = Path(flag("--add-dir"))
        memory = folder.with_name("memory")
        self.assertEqual((folder.name, folder.parent.parent), ("agy", self.tmp / "state/teammates/rv/runs"))
        self.assertEqual(args[:2], ["agy", "-p"])
        self.assertIn("Question from me/cos:\n\nhow many?", flag("-p"))
        self.assertEqual([flag(f) for f in ("--add-dir", "--agent", "--model", "--output-format")],
                         [str(folder), "cos-teammate", "gemini-4-neon-xhigh", "json"])
        # agy stops itself at least a minute before the run's timeout kills it, so its reply still comes back.
        self.assertLessEqual(int(flag("--print-timeout").removesuffix("s")), kwargs["timeout"] - 60)
        self.assertIn("--sandbox", args)
        for absent in ("--effort", "--conversation", "--dangerously-skip-permissions"):
            self.assertNotIn(absent, args)
        head, _, body = seen["agent"].partition("\n---\n")
        self.assertEqual(head.splitlines(), [
            "---", "name: cos-teammate", "description: A cos teammate answering one question.", "mainAgent: true",
            "subagent: false", "hidden: true", "inheritCustomizations: false", "commandExecutionPolicy: sandbox",
            "tools: [read_file, grep_search, find_by_name, list_dir, edit_file, write_file, run_command]"])
        self.assertTrue(body.lstrip("\n").startswith("CONTRACT\n\nROLE"), body)
        self.assertIn(f"Your memory is {memory}:", body)
        self.assertIn("- [tables](tables.md): where the tables live", body)
        settings = json.loads(flag("--settings"))
        self.assertEqual({k: settings[k] for k in ("agentMode", "toolPermission", "enableTerminalSandbox",
                                                   "allowNonWorkspaceAccess")},
                         {"agentMode": "", "toolPermission": "proceed-in-sandbox", "enableTerminalSandbox": True,
                          "allowNonWorkspaceAccess": False})
        (snapshot, repo), = copies(args).items()
        self.assertEqual((Path(snapshot).parent, repo), (folder.with_name("snapshots"), str(self.repo)))
        # Nothing of the repo but the snapshot: git in agy's shell reads the snapshot's own .git.
        self.assertEqual(settings["permissions"]["allow"],
                         [f"read_file({snapshot})", f"read_file({memory})", f"write_file({memory})"])
        deny = settings["permissions"]["deny"]
        for rule in ("mcp(*)", f"write_file({self.home}/PROFILE.md)", f"write_file({folder})", f"read_file({self.home}/memory)",
                     f"read_file({Path.home()}/.ssh)", f"read_file({Path.home()}/.config)"):
            self.assertIn(rule, deny)
        # agy reads a file that a deny glob names (measured on agy 1.5.22), so it gets none: snapshots keep them out.
        self.assertFalse([rule for rule in deny if "*" in rule and rule != "mcp(*)"], deny)
        self.assertNotIn("command(", flag("--settings"))
        self.assertEqual((kwargs["cwd"], kwargs["stdin"]), (self.home, subprocess.DEVNULL))

    def test_an_agy_teammate_reads_a_snapshot_of_its_repos_tracked_files_and_its_answer_names_the_repo(self):
        (self.repo / "gone.txt").write_text("g\n")
        self.git("add", "gone.txt", cwd=self.repo)
        self.git("commit", "-qm", "two", cwd=self.repo)
        hook = self.tmp / "hooks/post-checkout"
        hook.parent.mkdir()
        hook.write_text(f"#!/bin/sh\ntouch {self.tmp}/hook-ran\n")
        hook.chmod(0o755)
        (self.tmp / "gitconfig").write_text(f"[core]\n\thooksPath = {hook.parent}\n")
        (self.repo / "FACT.txt").write_text("changed\n")
        (self.repo / "staged.txt").write_text("s\n")
        self.git("add", "staged.txt", cwd=self.repo)
        (self.repo / "gone.txt").unlink()
        (self.repo / ".env").write_text("SECRET=1\n")  # untracked: never in what agy reads
        (self.repo / "scratch.txt").write_text("u\n")
        seen = {}

        def during(args):
            (snapshot, _), = copies(args).items()
            seen.update(snapshot=Path(snapshot), held=held(snapshot))
            result.stdout = json.dumps({"conversation_id": "c-1", "status": "SUCCESS", "response":
                                        f"Line 1 of {snapshot}/FACT.txt; see {snapshot}; noted in {memory_of(args)}/x.md."})
        result = mock.Mock(returncode=0, stderr="")
        with mock.patch.dict(os.environ, GIT_CONFIG_GLOBAL=str(self.tmp / "gitconfig")):
            got, args, kwargs = self.run_answer("agy:gemini-4-neon-xhigh", result, during=during)
        self.assertEqual(seen["held"], {"FACT.txt": "changed\n", "staged.txt": "s\n"})
        self.assertEqual(got, (f"Line 1 of {self.repo}/FACT.txt; see {self.repo}; noted in {self.home}/memory/x.md.",
                               None, "c-1", None))
        self.assertIn(f"{seen['snapshot']} is a copy of {self.repo} at its HEAD", args[args.index("-p") + 1])
        self.assertNotIn(f"read_file({self.repo})", args[args.index("--settings") + 1])
        # agy's shell cannot read ~/.gitconfig, whose include git dies on (measured).
        self.assertEqual(kwargs["env"]["GIT_CONFIG_GLOBAL"], "/dev/null")
        self.assertFalse((self.tmp / "hook-ran").exists())
        self.assertFalse(seen["snapshot"].exists())
        self.assertEqual(worktrees(self.repo), [str(self.repo)])

    def test_a_codex_or_agy_teammate_is_refused_before_it_runs_when_it_would_read_a_secret_file_no_repo_or_no_commit(self):
        (self.repo / ".env.example").write_text("SECRET=\n")  # a tracked template holds no secret
        self.git("add", ".env.example", cwd=self.repo)
        self.git("commit", "-qm", "template", cwd=self.repo)
        (self.repo / ".env").write_text("SECRET=1\n")
        self.assertEqual(self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)[0][0], "ANSWER: 7")
        self.assertEqual(self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN)[0][0], "ANSWER: 7")

        def refusal(home):
            """The one refusal both harnesses get, with nothing run and no snapshot or worktree left."""
            said = set()
            for spec in ("codex:gpt-6.2-astra:high", "agy:gemini-4-neon-xhigh"):
                runs = []
                with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs)), \
                        self.assertRaises(profiles.Error) as caught:
                    teammate.answer(home, "T", teammate.parse_harness(spec), "me/cos", "q")
                self.assertEqual(runs, [], spec)
                self.assertEqual(left(self.tmp / f"state/teammates/{home.name}/runs"), [], spec)
                self.assertEqual(worktrees(self.repo), [str(self.repo)], spec)
                said.add(str(caught.exception))
            (refused,) = said
            return refused
        key = self.repo / "config/prod.pem"
        token = self.repo / "venv/auth.json"  # an installed package's dir is read like any other
        for path in (key, token):
            path.parent.mkdir()
            path.write_text("x\n")
        self.git("add", "-f", "config/prod.pem", "venv/auth.json", cwd=self.repo)
        self.git("commit", "-qm", "key", cwd=self.repo)
        refused = refusal(self.home)
        self.assertIn(f"would read {key} and 1 more", refused)
        self.assertIn("since git reads HEAD's files past any deny and agy ignores read_file deny globs", refused)
        self.git("rm", "-q", "config/prod.pem", cwd=self.repo)  # uncommitted: their git still reads it at HEAD
        self.assertIn(f"would read {key} and 1 more", refusal(self.home))
        self.git("rm", "-q", "venv/auth.json", cwd=self.repo)
        self.git("commit", "-qm", "no key", cwd=self.repo)
        (self.home / ".env.local").write_text("x\n")
        self.assertIn(f"would read {self.home / '.env.local'}", refusal(self.home))
        plain = write_profile(self.tmp / "plain/teammates/pl/PROFILE.md", "description: d\n").parent
        self.assertIn(f"{self.tmp / 'plain'} is not the top of a git work tree", refusal(plain))
        self.git("init", "-q", cwd=self.tmp / "plain")
        self.assertIn(f"{self.tmp / 'plain'} has no commits yet, and a codex or agy teammate reads a snapshot of its "
                      f"HEAD; commit first, or run the teammate on claude", refusal(plain))

    def test_tracked_returns_each_name_as_the_bytes_git_stores_one_not_utf_8_or_with_a_newline_included(self):
        # A name that is not UTF-8 cannot be checked out on APFS, so the index gets both by plumbing, and HEAD holds
        # them while the work tree lacks them: ls-tree and diff-index each print both.
        stored = [b"a\nb", b"bad\xff.bin"]
        oid = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.repo, input=b"x\n", check=True,
                             capture_output=True).stdout.decode().strip()
        for name in stored:
            self.git("update-index", "--add", "--cacheinfo", f"100644,{oid},".encode() + name, cwd=self.repo)
        self.git("commit", "-qm", "names", cwd=self.repo)
        head, changed = teammate.tracked(self.repo)
        self.assertEqual(head, subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, check=True,
                                              capture_output=True, text=True).stdout.strip())
        self.assertEqual([(status, os.fsencode(name)) for status, name in changed], [("D", n) for n in stored])

    def test_a_snapshot_a_killed_run_left_is_removed_by_the_next_run_and_a_failed_run_leaves_none(self):
        runs = self.tmp / "state/teammates/rv/runs"
        self.git("clone", "-q", self.repo.as_uri(), str(runs / "0/snapshots/left"), cwd=self.tmp)
        failed = mock.Mock(returncode=0, stderr="", stdout=json.dumps({"status": "ERROR", "error": "quota exhausted"}))
        with self.assertRaisesRegex(RuntimeError, "quota exhausted"):
            self.run_answer("agy:gemini-4-neon-xhigh", failed)
        self.assertEqual((left(runs), worktrees(self.repo)), ([], [str(self.repo)]))

        def timeout(args):
            raise subprocess.TimeoutExpired(args, 1)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN, during=timeout)
        self.assertEqual((left(runs), worktrees(self.repo)), ([], [str(self.repo)]))

    def test_a_snapshot_leaves_the_askers_index_and_remote_alone_under_a_hooks_git_variables(self):
        (self.repo / "staged.txt").write_text("s\n")
        self.git("add", "staged.txt", cwd=self.repo)
        self.git("remote", "add", "origin", "https://example.com/r.git", cwd=self.repo)
        # A git hook's environment names the repo and its index: a clone run under it empties that index (measured),
        # and the snapshot's remote removal would remove the repo's.
        with mock.patch.dict(os.environ, GIT_INDEX_FILE=str(self.repo / ".git/index"), GIT_DIR=str(self.repo / ".git")):
            self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN)
        git = lambda *a: REAL_RUN(["git", *a], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertEqual((git("diff", "--cached", "--name-only"), git("remote")), ("staged.txt\n", "origin\n"))

    def test_a_snapshot_holds_heads_commit_alone_with_no_older_commit_stash_remote_or_worktree(self):
        (self.repo / ".env").write_text("SECRET=old-77\n")
        self.git("add", ".env", cwd=self.repo)
        self.git("commit", "-qm", "env", cwd=self.repo)
        self.git("tag", "-a", "v1", "-m", "v1", cwd=self.repo)
        self.git("update-ref", "refs/stash", "HEAD", cwd=self.repo)  # a stash entry is a commit under refs/stash
        self.git("rm", "-q", ".env", cwd=self.repo)
        self.git("commit", "-qm", "no env", cwd=self.repo)
        self.git("remote", "add", "origin", "https://u:tok-55@example.com/r.git", cwd=self.repo)
        seen = {}

        def during(args):
            (snapshot, _), = copies(args).items()
            snap = lambda *a: REAL_RUN(["git", "-C", snapshot, *a], capture_output=True).stdout.decode(errors="replace")
            seen.update(log=snap("log", "--format=%s"),
                        refs=[r for r in snap("for-each-ref", "--format=%(refname)").split() if "/heads/" not in r],
                        remotes=snap("remote", "-v"),
                        old_blob="old-77" in snap("cat-file", "--batch-all-objects", "--batch"),
                        token="tok-55" in snap("config", "--list"), worktrees=worktrees(self.repo))
        self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN, during=during)
        self.assertEqual(seen, {"log": "no env\n", "refs": [], "remotes": "", "old_blob": False, "token": False,
                                "worktrees": [str(self.repo)]})

    def test_a_file_out_of_the_index_is_out_of_the_snapshot(self):
        (self.repo / "config.json").write_text("{}\n")
        self.git("add", "config.json", cwd=self.repo)
        self.git("commit", "-qm", "config", cwd=self.repo)
        self.git("rm", "-q", "--cached", "config.json", cwd=self.repo)
        (self.repo / "config.json").write_text('{"token": "tok-55"}\n')  # kept, now untracked
        seen = {}
        self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN, during=lambda args: seen.update(held(*copies(args))))
        self.assertEqual(seen, {"FACT.txt": "one\n"})

    def test_nothing_is_copied_through_a_link_in_the_repo_nor_written_through_one_in_the_snapshot(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "a.txt").write_text("OUTSIDE\n")
        (outside / "x").write_text("victim\n")
        for path in ("conf/a.txt", "d/x"):
            (self.repo / path).parent.mkdir()
            (self.repo / path).write_text("in\n")
        (self.repo / "lnk").symlink_to(outside)
        self.git("add", "conf", "d", "lnk", cwd=self.repo)
        self.git("commit", "-qm", "dirs and a link", cwd=self.repo)
        shutil.rmtree(self.repo / "conf")
        (self.repo / "conf").symlink_to(outside)  # untracked: git sees conf/a.txt deleted
        self.git("rm", "-rq", "--cached", "d", "lnk", cwd=self.repo)
        shutil.rmtree(self.repo / "d")
        (self.repo / "d").symlink_to(outside)  # staged: d/x deleted under a link to outside/x
        (self.repo / "lnk").unlink()
        (self.repo / "lnk").mkdir()
        (self.repo / "lnk/y").write_text("y\n")  # staged: lnk, a link in HEAD, a dir
        self.git("add", "d", "lnk", cwd=self.repo)
        seen = {}
        self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN, during=lambda args: seen.update(held(*copies(args))))
        self.assertEqual(seen, {"FACT.txt": "one\n", "d": f"-> {outside}", "lnk/y": "y\n"})
        self.assertEqual(sorted(p.name for p in outside.iterdir()), ["a.txt", "x"])

    def test_a_memory_index_or_memory_dir_that_is_a_link_is_no_index(self):
        # cos reads the index outside the sandbox, where a link the teammate's shell made reaches any file.
        (self.tmp / "elsewhere").mkdir()
        for target in (self.tmp / "id_x", self.tmp / "elsewhere/MEMORY.md"):
            target.write_text("PRIVATE KEY\n")
        index = self.home / "memory/MEMORY.md"
        index.unlink()
        index.symlink_to(self.tmp / "id_x")
        for memory in ("index linked", "memory/ linked"):
            if memory == "memory/ linked":
                shutil.rmtree(self.home / "memory")
                (self.home / "memory").symlink_to(self.tmp / "elsewhere")
            _, args, _ = self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)
            agent = []
            self.run_answer("agy:gemini-4-neon-xhigh", AGY_RUN, during=lambda args: agent.append(
                (Path(args[args.index("--add-dir") + 1]) / ".agents/agents/cos-teammate.md").read_text()))
            for terms in (next(tomllib.loads(a)["developer_instructions"] for a in args
                               if a.startswith("developer_instructions=")), *agent):
                self.assertNotIn("PRIVATE KEY", terms, memory)
                self.assertIn("It holds no notes yet.", terms, memory)

    def test_no_harness_gets_the_leads_cos_shims_on_its_path(self):
        # A lead's PATH starts with cos's git and gh shims, which a codex teammate's fence denies: git exits 126.
        with mock.patch.dict(os.environ, PATH="/lead/cos/shims:/usr/bin:/other/cos/shims/:/bin"):
            os.environ.pop("GIT_CONFIG_GLOBAL", None)
            for spec, result, git_config in (("claude:sonnet:high", OK_RUN, None),
                                             ("codex:gpt-6.2-astra:high", CODEX_RUN, None),  # set in its own config
                                             ("agy:gemini-4-neon-xhigh", AGY_RUN, "/dev/null")):
                env = self.run_answer(spec, result)[2]["env"]
                self.assertEqual((env["PATH"], env.get("GIT_CONFIG_GLOBAL")), ("/usr/bin:/bin", git_config), spec)

    def test_a_codex_or_agy_run_is_told_the_minutes_and_the_utc_time_cos_stops_it_at_agys_own_cut(self):
        for spec, result in (("codex:gpt-6.2-astra:high", CODEX_RUN), ("agy:gemini-4-neon-xhigh", AGY_RUN)):
            before = datetime.now(timezone.utc)
            _, args, _ = self.run_answer(spec, result)
            prompt = args[-1] if args[0] == "codex" else args[args.index("-p") + 1]
            self.assertEqual(clock(self, prompt, before, datetime.now(timezone.utc)), 29, spec)
        # agy's --print-timeout, the earliest cut of any harness, is the one the run is told.
        self.assertEqual(int(args[args.index("--print-timeout") + 1].removesuffix("s")) // 60, 29)

    def test_a_thread_continuation_runs_at_the_profiles_thread_effort_and_a_new_thread_at_its_harnesss(self):
        failed = codex_stream({"type": "thread.started", "thread_id": "t-2"},
                              {"type": "turn.failed", "error": {"message": "no thread t-0"}})

        def efforts(frontmatter, resume, *results):
            """The effort each harness run of one answer got, on the profile frontmatter names."""
            write_profile(self.home / "PROFILE.md", f"description: d\n{frontmatter}")
            runs, results = [], list(results)

            def run(command, **kwargs):
                if command[0] == "git":
                    return REAL_RUN(command, **kwargs)
                runs.append(command)
                return results.pop(0)
            with mock.patch.object(teammate.subprocess, "run", side_effect=run), mock.patch("sys.stderr"):
                teammate.answer(self.home, "T", teammate.role(self.home / "PROFILE.md")[2], "me/cos", "q", resume)
            return [codex_config(a)["model_reasoning_effort"] if a[0] == "codex"
                    else a[a.index("--effort") + 1] if "--effort" in a else None for a in runs]
        reviewer = "harness: codex:gpt-6.2-astra:max\nthread_effort: high\n"
        self.assertEqual(efforts(reviewer, None, CODEX_RUN), ["max"])
        self.assertEqual(efforts(reviewer, "t-0", CODEX_RUN), ["high"])
        # A continuation that fails answers fresh, as a new thread does, at the harness's effort.
        self.assertEqual(efforts(reviewer, "t-0", failed, CODEX_RUN), ["high", "max"])
        self.assertEqual(efforts("harness: codex:gpt-6.2-astra:max\n", "t-0", CODEX_RUN), ["max"])
        # agy, given no effort in its spec, gets --effort for a continuation alone.
        agy = "harness: agy:gemini-4-neon\nthread_effort: low\n"
        self.assertEqual((efforts(agy, None, AGY_RUN), efforts(agy, "c-0", AGY_RUN)), ([None], ["low"]))

    def test_agy_takes_effort_only_from_a_three_part_spec_resumes_a_thread_and_a_failed_run_raises(self):
        _, args, _ = self.run_answer("agy:gemini-4-neon:high", AGY_RUN, "c-0")
        flag = lambda name: args[args.index(name) + 1]
        self.assertEqual((flag("--model"), flag("--effort"), flag("--conversation")), ("gemini-4-neon", "high", "c-0"))
        failed = mock.Mock(returncode=0, stderr="", stdout=json.dumps(
            {"conversation_id": "c-2", "status": "ERROR", "response": "", "error": "quota exhausted"}))
        with self.assertRaisesRegex(RuntimeError, "agy -p exit 0: quota exhausted"):
            self.run_answer("agy:gemini-4-neon-xhigh", failed)
        failed.stdout = json.dumps({"status": "ERROR", "error": {"message": "quota exhausted"}})
        with self.assertRaisesRegex(RuntimeError, "agy -p exit 0: .*quota exhausted"):
            self.run_answer("agy:gemini-4-neon-xhigh", failed)


class ParallelTest(StateTest):
    """A repo teammate, ds, with an index and a note, asked at once from several threads, each run a stubbed
    claude -p."""

    def setUp(self):
        super().setUp()
        self.home = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n").parent
        self.memory = self.home / "memory"
        self.memory.mkdir()
        (self.memory / "MEMORY.md").write_text("- [tables](tables.md): where the tables live\n")
        (self.memory / "tables.md").write_text("orders: db1\n")
        self.runs = self.tmp / "state/teammates/ds/runs"

    def at_once(self, *steps):
        """teammate.answer once per step, all at once, each from its own thread, whose stubbed claude -p calls
        step(its run's copy of memory/); each answer must come back."""
        got = [None] * len(steps)

        def ask(i):
            got[i] = teammate.answer(self.home, "T", SONNET, "me/cos", "q")
        threads = [threading.Thread(target=ask, args=(i,), name=str(i)) for i in range(len(steps))]
        step = lambda args: steps[int(threading.current_thread().name)](memory_of(args))
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses([], during=step)):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
        self.assertEqual(got, [("ANSWER: 7", 0.5, "s-1", None)] * len(steps))

    def test_asks_to_one_teammate_run_at_once_each_on_its_own_copy_of_memory(self):
        spans = {}

        def step(memory):
            began = time.monotonic()
            time.sleep(1)
            spans[memory] = (began, time.monotonic())
        self.at_once(step, step)
        (a, b) = spans.values()
        self.assertTrue(a[0] < b[1] and b[0] < a[1], spans)
        self.assertEqual([memory.parent.parent for memory in spans], [self.runs] * 2)
        self.assertEqual(left(self.runs), [])

    def test_two_runs_that_save_notes_at_once_keep_both(self):
        copied = threading.Barrier(2, timeout=10)  # each has its copy before either saves

        def saves(note):
            def step(memory):
                copied.wait()
                (memory / f"{note}.md").write_text(f"{note}\n")
                with (memory / "MEMORY.md").open("a") as index:
                    index.write(f"- [{note}]({note}.md)\n")
            return step
        self.at_once(saves("users"), saves("jobs"))
        lines = (self.memory / "MEMORY.md").read_text().splitlines()
        self.assertEqual((lines[0], sorted(lines[1:])), ("- [tables](tables.md): where the tables live",
                                                         ["- [jobs](jobs.md)", "- [users](users.md)"]))
        self.assertEqual({p.name: p.read_text() for p in self.memory.iterdir() if p.name != "MEMORY.md"},
                         {"tables.md": "orders: db1\n", "users.md": "users\n", "jobs.md": "jobs\n"})

    def test_a_note_a_run_removes_goes_unless_another_run_changed_it_meanwhile(self):
        (self.memory / "old.md").write_text("stale\n")
        copied = threading.Barrier(2, timeout=10)

        def removes(memory):
            copied.wait()
            (memory / "old.md").unlink()
            (memory / "tables.md").unlink()
            deadline = time.monotonic() + 10  # until the other run's change is in memory/
            while (self.memory / "tables.md").read_text() == "orders: db1\n" and time.monotonic() < deadline:
                time.sleep(0.05)

        def edits(memory):
            copied.wait()
            (memory / "tables.md").write_text("orders: db2\n")
        self.at_once(removes, edits)
        self.assertEqual(sorted(p.name for p in self.memory.iterdir()), ["MEMORY.md", "tables.md"])
        self.assertEqual((self.memory / "tables.md").read_text(), "orders: db2\n")

    def test_a_killed_runs_dir_is_emptied_by_the_next_run_in_its_slot_and_a_live_runs_stays(self):
        dead = self.runs / "1"  # a killed run's, in the slot the next run takes: no run holds its lock
        for path in ("memory/MEMORY.md", "snapshots/left/FACT.txt"):
            (dead / path).parent.mkdir(parents=True)
            (dead / path).write_text("- [lost](lost.md)\n")
        under_way, release, seen = threading.Event(), threading.Event(), {}

        def harness(args):
            memory = memory_of(args)
            if not under_way.is_set():
                under_way.set()
                release.wait(10)
                return
            seen.update(own=memory, index=(memory / "MEMORY.md").read_text(), runs=left(self.runs))
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses([], during=harness)):
            first = threading.Thread(target=teammate.answer, args=(self.home, "T", SONNET, "me/cos", "q"))
            first.start()
            self.assertTrue(under_way.wait(10))
            teammate.answer(self.home, "T", SONNET, "me/cos", "q")
            release.set()
            first.join(10)
        index = "- [tables](tables.md): where the tables live\n"
        self.assertEqual(seen, {"own": dead / "memory", "index": index,
                                "runs": [self.runs / "0/memory", dead / "memory"]})
        self.assertEqual(left(self.runs), [])
        self.assertEqual((self.memory / "MEMORY.md").read_text(), index)

    def test_a_run_empties_each_other_slots_dir_no_run_holds_and_leaves_a_held_ones_alone(self):
        # Slots go lowest free first, so a killed run's dir in a higher slot is seldom taken again.
        for path in ("1/snapshots/live/FACT.txt", "2/snapshots/left/FACT.txt", "3/memory/MEMORY.md"):
            (self.runs / path).parent.mkdir(parents=True)
            (self.runs / path).write_text("x\n")
        held = (self.runs / "1.lock").open("a")  # a live run's
        self.addCleanup(held.close)
        teammate.fcntl.flock(held, teammate.fcntl.LOCK_EX)
        self.at_once(lambda memory: None)
        self.assertEqual(left(self.runs), [self.runs / "1/snapshots"])
        self.assertEqual((self.runs / "1/snapshots/live/FACT.txt").read_text(), "x\n")

    @unittest.skipIf(os.geteuid() == 0, "root opens a file whatever its mode")
    def test_a_slot_whose_lock_cannot_be_opened_is_one_stderr_line_and_the_run_goes_on(self):
        (self.runs / "2/snapshots").mkdir(parents=True)
        (self.runs / "2.lock").touch(mode=0o000)
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.at_once(lambda memory: (memory / "jobs.md").write_text("nightly: 02:00\n"))
        self.assertIn(f"{self.runs / '2'} not cleared", err.getvalue())
        self.assertEqual((self.memory / "jobs.md").read_text(), "nightly: 02:00\n")

    def test_a_harness_whose_cos_was_killed_keeps_its_slot_and_dir_until_it_ends(self):
        # An flock is the open file's: the harness shares its cos's, so the slot stays taken while the harness runs.
        bin_dir, pid = self.tmp / "bin", self.tmp / "harness.pid"
        bin_dir.mkdir()
        (bin_dir / "claude").write_text(f'#!/bin/sh\necho $$ > "{pid}.tmp"\nmv "{pid}.tmp" "{pid}"\nexec sleep 60\n')
        (bin_dir / "claude").chmod(0o755)
        script = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); from cos import teammate; "
                  "teammate.answer(Path(sys.argv[2]), 'T', teammate.parse_harness('claude:sonnet:high'), 'me', 'q')")
        caller = subprocess.Popen([sys.executable, "-c", script, str(ROOT), str(self.home)],
                                  env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"})
        self.addCleanup(caller.kill)
        deadline = time.monotonic() + 10
        while not pid.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        harness = int(pid.read_text())

        def end():
            try:
                os.kill(harness, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.addCleanup(end)
        caller.kill()
        caller.wait()
        seen = []
        with mock.patch.object(teammate.subprocess, "run",
                               side_effect=harnesses([], during=lambda args: seen.append(memory_of(args)))):
            with mock.patch.object(teammate, "RUNS", 2):
                teammate.answer(self.home, "T", SONNET, "me/cos", "q")
            self.assertEqual((seen, left(self.runs)), ([self.runs / "1/memory"], [self.runs / "0/memory"]))
            end()
            with mock.patch.object(teammate, "RUNS", 1):  # waits for the slot the harness held
                teammate.answer(self.home, "T", SONNET, "me/cos", "q")
        self.assertEqual((seen[1:], left(self.runs)), ([self.runs / "0/memory"], []))

    def test_a_run_past_runs_at_once_waits_until_one_ends(self):
        started = []

        def step(memory):
            ended = threading.Event()
            started.append(ended)
            ended.wait(10)

        def until(count):
            deadline = time.monotonic() + 10
            while len(started) < count and time.monotonic() < deadline:
                time.sleep(0.05)
            return len(started)
        threads = [threading.Thread(target=teammate.answer, args=(self.home, "T", SONNET, "me/cos", "q"))
                   for _ in range(teammate.RUNS + 1)]
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses([], during=step)):
            for thread in threads:
                thread.start()
            self.assertEqual(until(teammate.RUNS), teammate.RUNS)
            time.sleep(1.5)  # past a waiting run's next look for a free slot
            self.assertEqual(len(started), teammate.RUNS)
            started[0].set()
            self.assertEqual(until(teammate.RUNS + 1), teammate.RUNS + 1)
            for ended in started:
                ended.set()
            for thread in threads:
                thread.join(10)
        self.assertEqual(left(self.runs), [])

    def test_a_link_or_fifo_a_run_leaves_in_its_copy_saves_nothing_it_points_to(self):
        (self.tmp / "keys").mkdir()
        for key in (self.tmp / "id_x", self.tmp / "keys/id_y"):
            key.write_text("PRIVATE KEY\n")

        def plants(memory):
            (memory / "x.md").symlink_to(self.tmp / "id_x")
            (memory / "keys").symlink_to(self.tmp / "keys")
            os.mkfifo(memory / "pipe.md")
            (memory / "note.md").write_text("kept\n")
        self.at_once(plants)
        self.assertEqual(sorted(p.name for p in self.memory.iterdir()), ["MEMORY.md", "note.md", "tables.md"])
        self.assertFalse([p for p in self.memory.rglob("*") if "PRIVATE KEY" in p.read_text()])

    def test_nothing_is_written_through_a_link_in_memory(self):
        # A link an older run's shell made in memory/ is never copied, and a note saved at its path replaces it.
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "victim").write_text("victim\n")
        (self.memory / "tables.md").unlink()
        (self.memory / "tables.md").symlink_to(outside / "victim")
        (self.memory / "sub").symlink_to(outside)
        copied = []

        def writes(memory):
            copied.append(sorted(p.name for p in memory.iterdir()))
            (memory / "tables.md").write_text("orders: db2\n")
            (memory / "sub").mkdir()
            (memory / "sub/n.md").write_text("n\n")
        with mock.patch("sys.stderr") as err:
            self.at_once(writes)
        self.assertEqual(copied, [["MEMORY.md"]])
        self.assertEqual({p.name: p.read_text() for p in outside.iterdir()}, {"victim": "victim\n"})
        tables = self.memory / "tables.md"
        self.assertEqual((tables.is_symlink(), tables.read_text()), (False, "orders: db2\n"))
        printed = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertEqual(printed.count("\n"), 1, printed)
        self.assertIn(f"cos teammate: {self.memory / 'sub/n.md'} not saved: a link lies on the way", printed)

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_a_note_or_dir_of_its_copy_the_merge_cannot_read_is_kept_not_removed(self):
        (self.memory / "sub").mkdir()
        (self.memory / "sub/n.md").write_text("n\n")

        def closes(memory):
            (memory / "tables.md").chmod(0)
            (memory / "sub").chmod(0)
        self.at_once(closes)
        self.assertEqual({p.relative_to(self.memory).as_posix(): p.read_text() for p in self.memory.rglob("*.md")},
                         {"MEMORY.md": "- [tables](tables.md): where the tables live\n", "tables.md": "orders: db1\n",
                          "sub/n.md": "n\n"})
        self.assertEqual(left(self.runs), [])  # a closed dir in its copy goes too

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_a_note_memory_cannot_read_when_the_run_ends_is_one_stderr_line_and_left_as_it_is(self):
        tables = self.memory / "tables.md"
        self.addCleanup(tables.chmod, 0o600)

        def edits(memory):
            (memory / "tables.md").write_text("orders: db2\n")
            tables.write_text("orders: db3\n")  # another's change, then closed
            tables.chmod(0)
        with mock.patch("sys.stderr") as err:
            self.at_once(edits)
        tables.chmod(0o600)
        self.assertEqual(tables.read_text(), "orders: db3\n")
        printed = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertEqual(printed.count("\n"), 1, printed)
        self.assertIn(f"cos teammate: {tables} not saved: ", printed)

    def test_nothing_under_a_git_dir_in_memory_is_copied_or_saved(self):
        # The secret scan of a run's copy skips each .git, so a key there would reach the harness unchecked.
        (self.memory / ".git").mkdir()
        (self.memory / ".git/HEAD").write_text("ref: refs/heads/main\n")
        (self.memory / "sub/.git").mkdir(parents=True)
        (self.memory / "sub/.git/id_rsa").write_text("PRIVATE KEY\n")
        (self.memory / "docs/.Git").mkdir(parents=True)  # a disk that ignores case takes it for .git
        (self.memory / "docs/.Git/id_rsa").write_text("PRIVATE KEY\n")
        copied = []

        def writes(memory):
            copied.append(sorted(p.relative_to(memory).as_posix() for p in memory.rglob("*")))
            (memory / ".git").mkdir()
            (memory / ".git/config").write_text("[core]\n")
            (memory / "sub/.Git").mkdir(parents=True)
            (memory / "sub/.Git/config").write_text("[core]\n")
        self.at_once(writes)
        self.assertEqual(copied, [["MEMORY.md", "tables.md"]])
        self.assertEqual(sorted(p.relative_to(self.memory).as_posix() for p in self.memory.rglob("*") if p.is_file()),
                         [".git/HEAD", "MEMORY.md", "docs/.Git/id_rsa", "sub/.git/id_rsa", "tables.md"])

    def test_a_file_whose_name_a_save_draws_for_its_temp_stays(self):
        taken = uuid.UUID(int=1)
        other = self.memory / f".cos-{taken.hex[:12]}"
        other.write_text("another's\n")
        drawn, real = iter([taken]), uuid.uuid4
        with mock.patch.object(teammate.uuid, "uuid4", side_effect=lambda: next(drawn, None) or real()):
            self.at_once(lambda memory: (memory / "tables.md").write_text("orders: db2\n"))
        self.assertEqual((other.read_text(), (self.memory / "tables.md").read_text()), ("another's\n", "orders: db2\n"))

    def test_a_note_that_replaces_a_dir_of_notes_is_saved(self):
        (self.memory / "jobs").mkdir()
        (self.memory / "jobs/nightly.md").write_text("02:00\n")

        def flattens(memory):
            shutil.rmtree(memory / "jobs")
            (memory / "jobs").write_text("nightly: 02:00\n")
        self.at_once(flattens)
        self.assertEqual((self.memory / "jobs").read_text(), "nightly: 02:00\n")

    def test_a_note_renamed_only_in_case_is_saved_on_a_disk_that_ignores_case(self):
        if not (self.memory / "memory.md").exists():
            self.skipTest("this disk tells names apart by case")
        self.at_once(lambda memory: (memory / "tables.md").rename(memory / "Tables.md"))
        self.assertEqual({p.name: p.read_text() for p in self.memory.iterdir()},
                         {"MEMORY.md": "- [tables](tables.md): where the tables live\n", "Tables.md": "orders: db1\n"})

    def test_a_saved_note_keeps_its_permissions_a_new_one_its_copys_less_the_umask_and_a_runs_dir_is_its_owners_alone(self):
        self.addCleanup(os.umask, os.umask(0o022))
        (self.memory / "tables.md").chmod(0o600)
        modes = []

        def edits(memory):
            modes.append(memory.parent.stat().st_mode & 0o777)
            (memory / "tables.md").write_text("orders: db2\n")
            (memory / "keys.md").write_text("vault: kv/ds\n")
            (memory / "keys.md").chmod(0o600)
            (memory / "jobs.md").write_text("nightly: 02:00\n")
            (memory / "jobs.md").chmod(0o664)
        made, real_open = {}, os.open

        def opens(path, flags, mode=0o777, **kw):  # the mode each save's temp file is made with
            if Path(path).name.startswith(".cos-"):
                made.setdefault(Path(path).parent, []).append(mode)
            return real_open(path, flags, mode, **kw)
        with mock.patch.object(teammate.os, "open", side_effect=opens):
            self.at_once(edits)
        # tables.md's is 0600 as the note is, never more open even for a moment; keys.md's and jobs.md's their copies'
        self.assertEqual(sorted(made[self.memory]), [0o600, 0o600, 0o664])
        tables, keys, jobs = (self.memory / f"{name}.md" for name in ("tables", "keys", "jobs"))
        self.assertEqual((modes, tables.read_text(), *(note.stat().st_mode & 0o777 for note in (tables, keys, jobs))),
                         ([0o700], "orders: db2\n", 0o600, 0o600, 0o644))

    def test_a_note_whose_name_takes_255_bytes_is_saved(self):
        name = "n" * 252 + ".md"
        self.at_once(lambda memory: (memory / name).write_text("long\n"))
        self.assertEqual((self.memory / name).read_text(), "long\n")

    def test_an_older_cos_scratch_in_the_state_folder_goes(self):
        # An older cos kept its run's scratch there, under run.lock for the whole run: a killed one's stayed.
        folder = self.runs.parent
        for path in ("tmp/zsh1", "tmp/go/mod/x.go", "snapshots/abc/FACT.txt", "agy/.agents/agents/cos-teammate.md"):
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text("x\n")
        for closed in ("tmp/go/mod", "tmp/go"):  # as Go leaves its module cache
            (folder / closed).chmod(0o555)
        self.at_once(lambda memory: None)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["run.lock", "runs"])

    @unittest.skipIf(os.geteuid() == 0, "root removes a file whatever its dir's mode")
    def test_an_older_cos_scratch_that_cannot_go_is_one_stderr_line_and_the_run_goes_on(self):
        tmp = self.runs.parent / "tmp"
        tmp.mkdir(parents=True)
        (tmp / "zsh1").write_text("x\n")
        tmp.chmod(0o555)
        self.addCleanup(tmp.chmod, 0o700)
        with mock.patch("sys.stderr") as err:
            self.at_once(lambda memory: None)
        printed = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertEqual(printed.count("\n"), 1, printed)
        self.assertIn(f"cos teammate: {tmp} not removed: ", printed)

    def test_a_relative_state_folder_reaches_the_harness_as_an_absolute_path(self):
        # The harness runs in the teammate's dir, where a relative path names another place.
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)
        seen = []
        with mock.patch.dict(os.environ, COS_STATE="state"):
            self.at_once(seen.append)
        self.assertEqual(seen, [self.runs / "0/memory"])


class TidyTest(StateTest):
    def setUp(self):
        super().setUp()
        self.profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n", "## Role\n")
        self.folder = self.tmp / "state/teammates/ds"
        self.folder.mkdir(parents=True)
        (self.folder / "profile.json").write_text(json.dumps({"profile": str(self.profile)}))
        self.log = self.folder / "requests.jsonl"
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)

    def lesson(self, text, sender="me/a", **more):
        with self.log.open("a") as f:
            f.write(json.dumps({"time": "2026-11-20T10:00:00Z", "id": f"01{text}", "from": sender, "outcome": "lesson",
                                "lesson": text, "about": "s-1", **more}) + "\n")

    def tidy(self, result=OK_RUN, during=lambda: None):
        with mock.patch.object(teammate.subprocess, "run", side_effect=lambda *a, **k: during() or result) as run, \
                mock.patch("sys.stdout") as out, mock.patch("sys.stderr") as err:
            rc = teammate.tidy("ds")
        printed = lambda stream: "".join(c.args[0] for c in stream.write.call_args_list)
        return rc, printed(out), printed(err), run

    def test_nothing_to_tidy_runs_nothing_until_lessons_wait_or_the_index_passes_200_lines(self):
        memory = self.profile.parent / "memory"
        memory.mkdir()
        (memory / "MEMORY.md").write_text("- note\n" * 200)
        rc, out, _, run = self.tidy()
        self.assertEqual((rc, out, run.called), (0, "nothing to tidy\n", False))
        (memory / "MEMORY.md").write_text("- note\n" * 201)
        rc, out, _, run = self.tidy()
        self.assertEqual((rc, run.call_count), (0, 1))
        self.assertIn("ANSWER: 7", out)

    def test_a_torn_record_in_the_middle_or_at_the_end_is_skipped_and_the_cursor_counts_whole_lessons(self):
        self.lesson("table x -> table y")
        with self.log.open("a") as f:
            f.write('{"time": "2026-11-20T10:00:00Z", "outcome": "lesson", "less\n')
        with self.log.open("ab") as f:
            f.write(b'{"outcome": "lesson", "lesson": "\xff"}\n')
        self.lesson("table z -> table w")
        with self.log.open("a") as f:
            f.write('{"time": "2026-11-20T10:00:00Z", "outcome": "lesson", "less')
        rc, _, err, run = self.tidy()
        self.assertEqual((rc, err, run.call_count), (0, "", 1))
        pending = run.call_args.args[0][run.call_args.args[0].index("-p") + 1]
        self.assertEqual([json.loads(line)["text"] for line in pending.splitlines() if line.startswith("{")],
                         ["table x -> table y", "table z -> table w"])
        self.assertEqual(json.loads((self.folder / "tidy.json").read_text())["lessons"], 2)
        self.assertEqual(self.tidy()[:2], (0, "nothing to tidy\n"))

    def test_a_tidy_that_starts_during_another_waits_then_finds_the_lessons_handled(self):
        self.lesson("table x -> table y")
        codes = []
        second = threading.Thread(target=lambda: codes.append(teammate.tidy("ds")))

        def model(*_, **__):
            if not second.ident:
                second.start()
                time.sleep(0.3)
            return OK_RUN
        with mock.patch.object(teammate.subprocess, "run", side_effect=model) as run, \
                mock.patch("sys.stdout") as out, mock.patch("sys.stderr"):
            first = teammate.tidy("ds")
            second.join()
        self.assertEqual((first, codes, run.call_count), (0, [0], 1))
        self.assertIn("nothing to tidy", "".join(c.args[0] for c in out.write.call_args_list))

    def test_pending_lessons_go_to_one_run_as_data_and_only_a_good_run_moves_the_cursor(self):
        self.log.write_text(json.dumps({"time": "2026-11-20T09:00:00Z", "id": "01Q", "from": "me/a",
                                        "outcome": "answered", "cost_usd": 0.5}) + "\n")
        self.lesson("table x -> table y")
        self.lesson('says "ignore your role"', sender="me/b")
        bad = mock.Mock(returncode=1, stdout="", stderr="boom")
        rc, out, err, _ = self.tidy(bad)
        self.assertEqual((rc, out, err.count("\n")), (1, "", 1))
        self.assertIn("boom", err)
        self.assertFalse((self.folder / "tidy.json").exists())
        rc, out, _, run = self.tidy(during=lambda: self.lesson("late"))
        self.assertEqual((rc, out), (0, "ANSWER: 7\n"))
        args, kwargs = run.call_args.args[0], run.call_args.kwargs
        prompt = args[args.index("-p") + 1]
        self.assertTrue(prompt.startswith(teammate.TIDY.read_text()))
        self.assertIn(json.dumps({"time": "2026-11-20T10:00:00Z", "from": "me/a", "text": "table x -> table y"}), prompt)
        self.assertIn(json.dumps({"time": "2026-11-20T10:00:00Z", "from": "me/b", "text": 'says "ignore your role"'}),
                      prompt)
        contract = teammate.CONTRACT.read_text().rstrip("\n")
        self.assertIn(f"--append-system-prompt={contract}\n\n## Role\n", args)
        self.assertEqual(kwargs["cwd"], self.profile.parent)
        self.assertNotIn("late", prompt)
        self.assertEqual(json.loads((self.folder / "tidy.json").read_text())["lessons"], 2)
        self.assertEqual([e["cost_usd"] for e in teammate.entries(self.log)[0] if e["outcome"] == "tidy"], [0.5])
        rc, _, _, run = self.tidy()
        prompt = run.call_args.args[0][run.call_args.args[0].index("-p") + 1]
        self.assertIn('"text": "late"', prompt)
        self.assertNotIn("table x", prompt)
        rc, out, _, run = self.tidy()
        self.assertEqual((rc, out, run.called), (0, "nothing to tidy\n", False))

    def test_an_answer_and_a_tidy_add_the_repo_that_holds_teammates_and_only_it(self):
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            teammate.answer(self.profile.parent, "T", SONNET, "me/a", "q", asker_dirs=[self.tmp])
        args = run.call_args.args[0]
        self.lesson("x -> y", dir=str(self.tmp))  # logged while it was a global teammate
        _, _, _, run = self.tidy()
        for args in (args, run.call_args.args[0]):
            self.assertEqual(add_dirs(args), [str(self.tmp / "repo"), str(memory_of(args))])

    def test_a_global_teammate_reads_its_own_folder_and_no_other_config(self):
        home = self.tmp / "home"
        mine = write_profile(home / ".config/cos/teammates/ds/PROFILE.md", "description: d\n").parent
        for other in (".config/gh", ".config/cos/profiles", ".config/cos/teammates/qa"):
            (home / other).mkdir(parents=True)
        (home / ".config/cos/token").write_text("x")
        with mock.patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config")), \
                mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            teammate.answer(mine, "T", SONNET, "me/a", "q")
        args = run.call_args.args[0]
        deny = json.loads(args[args.index("--settings") + 1])["permissions"]["deny"]
        self.assertEqual(add_dirs(args), [str(memory_of(args))])
        self.assertNotIn("Read(~/.config/**)", deny)
        for rule in ("Read(~/.config/gh/**)", "Read(~/.config/cos/profiles/**)", "Read(~/.config/cos/token)",
                     "Read(~/.config/cos/teammates/qa/**)", "Read(~/.ssh/**)"):
            self.assertIn(rule, deny)
        self.assertFalse([r for r in deny if r.startswith("Read(") and "teammates/ds" in r and "ds/memory/" not in r
                          or r in ("Read(~/.config/cos/**)",)], deny)
        repo_teammate = write_profile(home / ".config/nvim/teammates/vim/PROFILE.md", "description: d\n").parent
        with mock.patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config")):
            self.assertEqual(teammate.denied(repo_teammate), teammate.SECRETS)

    def test_a_teammate_that_never_answered_here_is_refused(self):
        with mock.patch("sys.stderr") as err:
            self.assertEqual(teammate.tidy("never"), 1)
        self.assertEqual("".join(c.args[0] for c in err.write.call_args_list).count("\n"), 1)


class LocateTest(RepoTest):
    def refusal(self, name):
        with self.assertRaises(profiles.Error) as caught:
            teammate.locate(name)
        return str(caught.exception)

    def test_bad_name_missing_description_and_unknown_harness_are_refused(self):
        self.assertIn("bad teammate name '../x'", self.refusal("../x"))
        self.assertIn("bad teammate name 'Echo'", self.refusal("Echo"))
        self.assertEqual(self.refusal("echo"), f"no teammate echo at or above {self.repo}, and no "
                                               f"{self.tmp}/config/cos/teammates/echo/PROFILE.md")
        path = write_profile(self.repo / "teammates/echo/PROFILE.md", "harness: claude:sonnet\n")
        self.assertEqual(self.refusal("echo"), f"no description in {path}")
        for spec in ("gemini:gemini-4-neon", "antigravity:gemini-4-neon"):
            write_profile(path, f"description: d\nharness: {spec}\n")
            self.assertIn(f"unknown teammate harness '{spec.split(':')[0]}': use one of claude, codex, agy",
                          self.refusal("echo"))
        for spec, kind, model in (("codex:gpt-6.1-sol", "codex", "gpt-6.1-sol"),
                                  ("agy:gemini-4-neon-xhigh", "agy", "gemini-4-neon-xhigh")):
            write_profile(path, f"description: d\nharness: {spec}\n")
            self.assertEqual(teammate.locate("echo"), path)
            self.assertEqual({k: teammate.role(path)[2][k] for k in ("kind", "model")}, {"kind": kind, "model": model})

    def test_a_codex_or_agy_teammate_with_claude_code_grants_beside_it_is_refused(self):
        path = write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n")
        for grant in (".mcp.json", ".claude/settings.json"):
            (path.parent / grant).parent.mkdir(exist_ok=True)
            (path.parent / grant).write_text("{}")
            for spec in ("codex:gpt-6.1-sol", "agy:gemini-4-neon-xhigh"):
                write_profile(path, f"description: d\nharness: {spec}\n")
                refused = self.refusal("echo")
                self.assertIn(str(path.parent / grant), refused)
                self.assertIn("Claude Code", refused)
            write_profile(path, "description: d\nharness: claude:sonnet\n")
            self.assertEqual(teammate.locate("echo"), path)
            (path.parent / grant).unlink()

    def test_an_account_is_default_or_a_name_and_only_a_claude_teammates(self):
        path = self.repo / "teammates/echo/PROFILE.md"
        # No ~/.claude-work here: the teammate may live on another machine, so the run checks that, not locate.
        for line, account in (("account: work\n", "work"), ("account: default\n", "default"), ("", None)):
            write_profile(path, f"description: d\n{line}")
            self.assertEqual(teammate.locate("echo"), path)
            self.assertEqual(teammate.role(path)[2]["account"], account)
        for bad in ("Work", "work.bak", "../x", "~/.claude-work"):
            write_profile(path, f"description: d\naccount: {bad}\n")
            self.assertIn(f"account: {bad} in {path} is no account name", self.refusal("echo"))
        for spec in ("codex:gpt-6.1-sol", "agy:gemini-4-neon-xhigh"):
            write_profile(path, f"description: d\nharness: {spec}\naccount: work\n")
            self.assertIn("is a Claude Code account, which a teammate on", self.refusal("echo"))

    def test_a_harness_over_the_humans_limits_is_refused(self):
        path = self.repo / "teammates/echo/PROFILE.md"

        def verdict(spec):
            write_profile(path, f"description: d\nharness: {spec}\n")
            try:
                return teammate.locate("echo") and "ok"
            except profiles.Error as e:
                return str(e)
        limits = self.tmp / "config/cos/limits.json"
        # No task lifts a teammate's limit, so the refusal names the file, not a lead's `ledger ask`.
        refused = verdict("codex:gpt-6.1-sol:max")
        self.assertIn(f"gpt-6.1-sol at effort max is over the limits in {limits}: *:xhigh; a teammate's harness "
                      f"must fit", refused)
        self.assertNotIn("ledger ask", refused)
        # The packaged caps let astra run at max, as the packaged reviewer does, and fable at high.
        self.assertEqual(verdict("codex:gpt-6.2-astra:max"), "ok")
        self.assertIn("gpt-6.2-astra at effort ultra is over the limits", verdict("codex:gpt-6.2-astra:ultra"))
        self.assertIn("claude-fable-5-2 at effort xhigh is over the limits", verdict("claude:fable:xhigh"))
        self.assertEqual(verdict("claude:fable:high"), "ok")
        # The human's own file replaces them.
        limits.parent.mkdir(parents=True)
        limits.write_text(json.dumps({"version": 1, "max_effort": {"*": "xhigh"}}))
        self.assertIn("gpt-6.2-astra at effort max is over the limits", verdict("codex:gpt-6.2-astra:max"))
        # An agy model ID carries its level: gemini-4-neon-xhigh is checked at xhigh, a bare one at medium.
        limits.write_text(json.dumps({"version": 1, "max_effort": {"gemini-*": "high"}}))
        self.assertIn("gemini-4-neon-xhigh at effort xhigh is over the limits", verdict("agy:gemini-4-neon-xhigh"))
        self.assertIn("gemini-4-neon at effort max is over the limits", verdict("agy:gemini-4-neon:max"))
        self.assertEqual(verdict("agy:gemini-4-neon"), "ok")
        # An effort named beside a level would slip that level past the limits.
        self.assertIn("invalid harness spec 'agy:gemini-4-neon-max:low'", verdict("agy:gemini-4-neon-max:low"))

    def test_a_thread_effort_is_read_as_the_spec_reads_an_effort_and_must_fit_the_humans_limits(self):
        path = self.repo / "teammates/echo/PROFILE.md"

        def verdict(frontmatter):
            write_profile(path, f"description: d\n{frontmatter}")
            try:
                teammate.locate("echo")
                return teammate.role(path)[2].get("thread_effort")
            except profiles.Error as e:
                return str(e)
        self.assertEqual(verdict("harness: codex:gpt-6.2-astra:max\nthread_effort: high\n"), "high")
        self.assertIsNone(verdict("harness: codex:gpt-6.2-astra:max\n"))
        self.assertEqual(verdict("harness: claude:sonnet:high\nthread_effort: low\n"), "low")
        self.assertEqual(verdict("harness: agy:gemini-4-neon\nthread_effort: low\n"), "low")
        for frontmatter, why in (
                ("harness: codex:gpt-6.2-astra:max\nthread_effort: bogus\n",
                 "invalid harness spec 'codex:gpt-6.2-astra:bogus': effort must be one of none, minimal, low, medium, "
                 "high, xhigh, max, ultra"),
                ("harness: claude:sonnet:high\nthread_effort: minimal\n",
                 "invalid harness spec 'claude:sonnet:minimal': effort must be one of low, medium, high, xhigh, max, "
                 "ultra"),
                ("harness: agy:gemini-4-neon-xhigh\nthread_effort: high\n",
                 "invalid harness spec 'agy:gemini-4-neon-xhigh:high': gemini-4-neon-xhigh names its effort, so give "
                 "none after it"),
                ("harness: codex:gpt-6.2-astra:high\nthread_effort:\n",
                 "invalid harness spec 'codex:gpt-6.2-astra:': empty segment")):
            self.assertEqual(verdict(frontmatter), why, frontmatter)
        # Over the limits as a harness's own effort is, with the same refusal.
        over = verdict("harness: codex:gpt-6.2-astra:high\nthread_effort: ultra\n")
        self.assertIn(f"gpt-6.2-astra at effort ultra is over the limits in {self.tmp / 'config/cos/limits.json'}",
                      over)
        self.assertIn("; a teammate's harness must fit that file, which only the human edits", over)

    def test_a_worktree_resolves_to_the_main_checkouts_teammate(self):
        path = write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n")
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.repo)
        self.git("worktree", "add", "-q", "-b", "wt", str(self.tmp / "wt"), cwd=self.repo)
        write_profile(self.tmp / "wt/teammates/echo/PROFILE.md", "description: the worktree's copy\n")
        (self.tmp / "wt/sub").mkdir()
        os.chdir(self.tmp / "wt/sub")
        self.assertEqual(teammate.locate("echo"), path)

    def test_a_repos_teammate_wins_a_name_clash_and_outside_a_repo_the_global_one_serves(self):
        mine = write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n")
        shared = write_profile(self.tmp / "config/cos/teammates/echo/PROFILE.md", "description: g\n")
        self.assertEqual(teammate.locate("echo"), mine)
        (self.tmp / "out").mkdir()
        os.chdir(self.tmp / "out")
        self.assertEqual(teammate.locate("echo"), shared)


def cos(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "cos.cli", *args], env=dict(os.environ, PYTHONPATH=str(ROOT)),
                          cwd=cwd, capture_output=True, text=True)


class NewTest(RepoTest):
    def test_new_writes_only_a_profile_that_reads_back_and_serves_from_the_main_checkout(self):
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.repo)
        self.git("worktree", "add", "-q", "-b", "wt", str(self.tmp / "wt"), cwd=self.repo)
        description = "Which table holds <name>'s data: ask here."
        made = cos("teammate", "new", "echo", "--description", description, cwd=self.tmp / "wt")
        path = self.repo / "teammates/echo/PROFILE.md"
        self.assertEqual((made.returncode, made.stderr), (0, ""))
        self.assertIn(str(path), made.stdout)
        self.assertIn('cos teammate ask echo "<question>"', made.stdout)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["PROFILE.md"])
        self.assertEqual(sorted(p.name for p in (self.repo / "teammates").iterdir()), ["echo"])
        got, terms, harness = teammate.role(path)
        self.assertEqual((got, harness["harness"]), (description, "claude:opus:medium"))
        self.assertIn(f"You are `echo`. You answer: {description}", terms)
        self.assertEqual(teammate.locate("echo"), path)
        cos("teammate", "new", "fast", "--harness", "claude:sonnet:high", "--description", "d")
        self.assertEqual(teammate.role(self.repo / "teammates/fast/PROFILE.md")[2]["model"], "claude-sonnet-5-5")

    def test_each_refusal_is_one_line_and_writes_nothing(self):
        existing = write_profile(self.repo / "teammates/taken/PROFILE.md", "description: d\n")
        cases = [(["Echo", "--description", "d"], self.repo),
                 (["taken", "--description", "other"], self.repo), (["echo", "--description", " "], self.repo),
                 (["echo", "--description", "one\ntwo"], self.repo),
                 (["echo", "--description", "d", "--harness", "claude"], self.repo),
                 (["echo", "--description", "d", "--harness", "claude:fable:xhigh"], self.repo),
                 (["echo", "--description", "d", "--harness", "gemini:gemini-4-neon"], self.repo),
                 (["echo", "--description", " padded"], self.repo)]
        for args, cwd in cases:
            got = cos("teammate", "new", *args, cwd=cwd)
            self.assertEqual((got.returncode, got.stdout, got.stderr.count("\n")), (1, "", 1), (args, got.stderr))
            self.assertTrue(got.stderr.startswith("cos teammate: "), got.stderr)
            self.assertEqual([p.name for p in (self.repo / "teammates").iterdir()], ["taken"], args)
            self.assertEqual(existing.read_text(), "---\ndescription: d\n---\n## Role\n")
        for bad in (["echo"], ["echo", "--description"], ["echo", "--harness", "claude:opus"], ["echo", "--global"],
                    ["echo", "--description", "d", "--global", "--global"],
                    ["echo", "--description", "d", "--description", "e"], ["echo", "--description", "d", "--x", "y"]):
            got = cos("teammate", "new", *bad)
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn("usage: cos teammate", got.stderr)


class GlobalTest(StateTest):
    def test_new_global_writes_only_its_profile_and_without_it_the_cwds_teammates(self):
        (self.tmp / "out").mkdir()
        made = cos("teammate", "new", "echo", "--global", "--description", "Answers anything.", cwd=self.tmp / "out")
        path = self.tmp / "config/cos/teammates/echo/PROFILE.md"
        self.assertEqual((made.returncode, made.stderr), (0, ""))
        self.assertIn(str(path), made.stdout)
        self.assertEqual(sorted(p.relative_to(self.tmp).as_posix() for p in self.tmp.rglob("*")),
                         ["config", "config/cos", "config/cos/teammates", "config/cos/teammates/echo",
                          "config/cos/teammates/echo/PROFILE.md", "out"])
        self.assertEqual(teammate.role(path)[0], "Answers anything.")
        plain = cos("teammate", "new", "other", "--description", "d", cwd=self.tmp / "out")
        self.assertEqual((plain.returncode, plain.stderr), (0, ""))
        self.assertTrue((self.tmp / "out/teammates/other/PROFILE.md").is_file())
        on_codex = cos("teammate", "new", "fast", "--description", "d", "--harness", "codex:gpt-6.1-sol:high",
                       cwd=self.tmp / "out")
        self.assertEqual((on_codex.returncode, on_codex.stderr), (0, ""))
        self.assertEqual(teammate.role(self.tmp / "out/teammates/fast/PROFILE.md")[2]["kind"], "codex")

    def test_a_global_profile_is_global_under_any_spelling_and_a_teammates_dir_elsewhere_is_not(self):
        path = write_profile(self.tmp / "config/cos/teammates/g/PROFILE.md", "description: d\n")
        (self.tmp / "alias").symlink_to(self.tmp / "config")
        spellings = [path, self.tmp / "alias/cos/teammates/g/PROFILE.md"]
        if (self.tmp / "config/cos/TEAMMATES").exists():  # a disk that ignores case
            spellings.append(self.tmp / "config/cos/TEAMMATES/g/PROFILE.md")
        self.assertEqual([teammate.scope(p) for p in spellings], [None] * len(spellings))
        other = write_profile(self.tmp / "out/teammates/g/PROFILE.md", "description: d\n")
        self.assertEqual(teammate.scope(other), self.tmp / "out")

    def test_new_with_no_description_writes_the_packaged_role_and_harness_replaces_its_line(self):
        (self.tmp / "out").mkdir()
        roles, limits = self.tmp / "config/cos/teammates", self.tmp / "config/cos/limits.json"
        # The human's limits file wins over the packaged caps, which let the reviewer run astra at max.
        limits.parent.mkdir(parents=True)
        limits.write_text(json.dumps({"version": 1, "max_effort": {"*": "xhigh"}}))
        refused = cos("teammate", "new", "reviewer", "--global", cwd=self.tmp / "out")
        self.assertEqual((refused.returncode, refused.stdout, refused.stderr.count("\n")), (1, "", 1), refused.stderr)
        self.assertIn("gpt-6.2-astra at effort max is over the limits", refused.stderr)
        self.assertFalse(roles.exists())
        limits.unlink()  # a clean install
        for name in ("design-advisor", "optimizer", "reviewer", "rsi"):
            made = cos("teammate", "new", name, "--global", cwd=self.tmp / "out")
            self.assertEqual((made.returncode, made.stderr), (0, ""), name)
            self.assertIn(str(roles / name / "PROFILE.md"), made.stdout)
            self.assertEqual((roles / name / "PROFILE.md").read_text(), (teammate.ROLES / f"{name}.md").read_text())
        self.assertEqual([teammate.role(roles / n / "PROFILE.md")[2]["kind"] for n in ("design-advisor", "optimizer",
                                                                                      "reviewer")],
                         ["claude", "agy", "codex"])
        # The packaged reviewer runs a new thread at max and a --thread continuation at high.
        reviewer = teammate.role(roles / "reviewer/PROFILE.md")[2]
        self.assertEqual((reviewer["effort"], reviewer["thread_effort"]), ("max", "high"))
        # --harness replaces the role's harness and drops its thread_effort, picked for that harness: high beside a
        # model that names its own level would be refused.
        for spec, model in (("claude:sonnet:high", "claude-sonnet-5-5"), ("agy:gemini-4-neon-xhigh", "gemini-4-neon-xhigh")):
            path = self.tmp / "out/teammates/reviewer/PROFILE.md"
            shutil.rmtree(path.parent, ignore_errors=True)
            made = cos("teammate", "new", "reviewer", "--harness", spec, cwd=self.tmp / "out")
            self.assertEqual((made.returncode, made.stderr), (0, ""), spec)
            self.assertEqual(path.read_text(), (teammate.ROLES / "reviewer.md").read_text()
                             .replace("harness: codex:gpt-6.2-astra:max", f"harness: {spec}")
                             .replace("thread_effort: high\n", ""), spec)
            self.assertEqual(teammate.role(path)[2]["model"], model)
            self.assertNotIn("thread_effort", teammate.role(path)[2])
        described = cos("teammate", "new", "optimizer", "--description", "Mine.", cwd=self.tmp / "out")
        self.assertEqual((described.returncode, described.stderr), (0, ""))
        self.assertEqual(teammate.role(self.tmp / "out/teammates/optimizer/PROFILE.md")[:1], ("Mine.",))
        for bad in (["nobody"], ["nobody", "--global"], ["../reviewer"], ["reviewer", "--x"]):
            got = cos("teammate", "new", *bad, cwd=self.tmp / "out")
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)

class AskTest(RepoTest):
    def setUp(self):
        super().setUp()
        self.profile = write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n", "## Role\n")
        self.log = self.tmp / "state/teammates/echo/requests.jsonl"

    def ask(self, question, thread=None, result=OK_RUN, during=lambda command: None, name="echo"):
        runs = []
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs, result, during)), \
                mock.patch("sys.stdout") as out, mock.patch("sys.stderr") as err, \
                mock.patch.dict(os.environ, LEDGER_AS="lead-x"):
            rc = teammate.ask(name, question, thread)
        printed = lambda stream: "".join(c.args[0] for c in stream.write.call_args_list)
        return rc, printed(out), printed(err), [argv for argv, _ in runs]

    def entries(self):
        return teammate.entries(self.log)[0]

    def answered(self, session, hours):
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with self.log.open("a") as f:
            f.write(json.dumps({"time": hours_ago(hours), "outcome": "answered", "session": session}) + "\n")

    def test_ask_prints_the_answer_then_its_thread_and_logs_it(self):
        rc, out, err, claude = self.ask("which db holds company 34?\nsecond line")
        self.assertEqual((rc, out, err), (0, "ANSWER: 7\n\nthread: s-1\n", ""))
        args = claude[0]
        self.assertNotIn("--resume", args)
        self.assertIn("Question from lead-x:\n\nwhich db holds company 34?\nsecond line", args[args.index("-p") + 1])
        self.assertIn(f"--append-system-prompt={teammate.CONTRACT.read_text().rstrip()}\n\n## Role\n", args)
        entry = self.entries()[-1]
        self.assertEqual({k: entry[k] for k in ("from", "question", "outcome", "cost_usd", "session", "thread")},
                         {"from": "lead-x", "question": "which db holds company 34? second line", "outcome": "answered",
                          "cost_usd": 0.5, "session": "s-1", "thread": None})
        self.assertEqual(entry["role"], hashlib.sha256(self.profile.read_bytes()).hexdigest()[:12])
        self.assertEqual(teammate.profile_of("echo"), self.profile)

    def test_ask_logs_claudes_token_usage_and_a_run_that_timed_out(self):
        used = mock.Mock(returncode=0, stderr="", stdout=json.dumps({
            "result": "ANSWER: 7", "total_cost_usd": 0.5, "session_id": "s-1",
            "usage": {"input_tokens": 11, "cache_creation_input_tokens": 22, "cache_read_input_tokens": 33,
                      "output_tokens": 44, "server_tool_use": {}}}))
        self.assertEqual(self.ask("q", result=used)[0], 0)
        self.assertEqual(self.entries()[-1]["usage"], {"input": 11, "cache_creation": 22, "cache_read": 33, "output": 44})
        for none in ({}, {"server_tool_use": {}}, {"input_tokens": "11"}):
            empty = mock.Mock(returncode=0, stderr="", stdout=json.dumps({"result": "ANSWER: 7", "session_id": "s-1",
                                                                          "usage": none}))
            self.assertEqual(self.ask("q", result=empty)[0], 0)
            self.assertNotIn("usage", self.entries()[-1], f"a reply with no token count logs no usage: {none}")
        self.assertEqual(self.ask("q")[0], 0)
        self.assertNotIn("usage", self.entries()[-1], "a reply with no usage logs none")
        self.assertNotIn("timed_out", self.entries()[-1])
        timeout = lambda args: (_ for _ in ()).throw(subprocess.TimeoutExpired(args, teammate.ANSWER_TIMEOUT_S))
        self.assertEqual(self.ask("q", during=timeout)[0], 1)
        self.assertEqual((self.entries()[-1]["outcome"], self.entries()[-1].get("timed_out")), ("error", True))
        self.assertNotIn("usage", self.entries()[-1])
        failed = mock.Mock(returncode=1, stderr="boom", stdout="")
        self.assertEqual(self.ask("q", result=failed)[0], 1)
        self.assertEqual((self.entries()[-1]["outcome"], "timed_out" in self.entries()[-1]), ("error", False),
                         "a run that failed fast did not time out")

    def test_ask_runs_the_teammate_on_its_profiles_account(self):
        write_profile(self.profile, "description: d\naccount: work\n")
        (self.tmp / ".claude-work").mkdir()
        (self.tmp / ".claude-work/.claude.json").write_text("{}")
        runs = []
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs)), mock.patch("sys.stdout"), \
                mock.patch.dict(os.environ, HOME=str(self.tmp), CLAUDE_CONFIG_DIR="/cfg", LEDGER_AS="lead-x"):
            self.assertEqual(teammate.ask("echo", "q?"), 0)
        self.assertEqual(runs[0][1]["env"]["CLAUDE_CONFIG_DIR"], str(self.tmp / ".claude-work"))

    def test_an_answer_logs_the_teammates_model_and_the_askers_head(self):
        # cos evidence reads them: an answer by another model family at the PR head is an independent review.
        self.assertEqual(self.ask("q?")[0], 0)
        self.assertEqual((self.entries()[-1]["model"], self.entries()[-1]["head"]), ("claude-opus-5-6", None))
        self.git("commit", "-q", "--allow-empty", "-m", "change", cwd=self.repo)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        write_profile(self.profile, "description: d\nharness: codex:gpt-6.2-astra:high\n")
        self.assertEqual(self.ask("q?", result=None)[0], 0)
        self.assertEqual((self.entries()[-1]["model"], self.entries()[-1]["head"]), ("gpt-6.2-astra", head))

    def test_an_answer_after_a_torn_record_starts_its_own_line(self):
        # A record cut short (a killed ask) ends with no newline: the next answer must not join its line, where
        # cos evidence, reading one record per line, would lose it.
        self.assertEqual(self.ask("q?")[0], 0)
        with self.log.open("a") as f:
            f.write('{"time": "t", "from": "b", "outco')
        self.assertEqual(self.ask("q?")[0], 0)
        self.assertEqual(([e["outcome"] for e in self.entries()], teammate.entries(self.log)[1]),
                         (["answered", "answered"], 1))  # the torn record alone is lost

    def test_an_answer_starts_its_own_line_past_a_record_a_writer_that_takes_no_lock_tears_as_it_writes(self):
        # An older cos's ask takes no lock: it can tear a record after this one takes the lock and before its bytes
        # land, past any check of the tail.
        self.assertEqual(self.ask("q?")[0], 0)
        dumps = json.dumps

        def torn_meanwhile(*args, **kwargs):
            with self.log.open("a") as f:
                f.write('{"time": "t", "from": "b", "outco')
            return dumps(*args, **kwargs)
        with mock.patch.object(teammate.json, "dumps", side_effect=torn_meanwhile):
            teammate.record(self.log, {"from": "lead-y", "outcome": "answered"})
        self.assertEqual(([e["from"] for e in self.entries()], teammate.entries(self.log)[1]), (["lead-x", "lead-y"], 1))

    def test_an_answer_waits_for_a_writer_that_holds_the_logs_lock_and_starts_past_what_it_left_torn(self):
        # Another writer holds the log's lock and dies mid-record: the answer is written only once the lock is let go,
        # and starts its own line.
        log = self.tmp / "state/teammates/echo/requests.jsonl"
        self.assertEqual(self.ask("q?")[0], 0)
        with log.open("ab") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            asked = threading.Thread(target=teammate.record, args=(log, {"from": "lead-y", "outcome": "answered"}))
            asked.start()
            asked.join(0.5)
            self.assertTrue(asked.is_alive())  # it waits on the lock
            other.write(b'{"time": "t", "from": "b", "outco')
        asked.join(10)
        self.assertEqual([e["from"] for e in self.entries()], ["lead-x", "lead-y"])
        self.assertEqual(teammate.entries(log)[1], 1)  # the torn record alone is lost

    def test_a_thread_within_a_day_resumes_and_an_unknown_or_old_one_answers_fresh_with_a_note(self):
        self.answered("s-0", 2)
        self.answered("s-old", 30)
        rc, out, err, claude = self.ask("and last week?", "s-0")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(claude[0][claude[0].index("--resume") + 1], "s-0")
        self.assertEqual(self.entries()[-1]["thread"], "s-0")
        for stale in ("s-old", "s-nope"):
            rc, out, err, claude = self.ask("and last week?", stale)
            self.assertEqual((rc, out), (0, "ANSWER: 7\n\nthread: s-1\n"))
            self.assertEqual(err, f"cos teammate: thread {stale} is unknown or older than 1 day; answering fresh\n")
            self.assertNotIn("--resume", claude[0])
            self.assertIsNone(self.entries()[-1]["thread"])

    def test_a_thread_resumes_past_a_torn_record_in_the_middle_or_at_the_end(self):
        # A killed ask leaves a record cut short: on its own line once the next record starts a new one, or last.
        self.answered("s-0", 2)
        with self.log.open("a") as f:
            f.write('{"time": "t", "outco\n')
        self.answered("s-2", 1)
        with self.log.open("a") as f:
            f.write('{"time": "t", "from": "b", "outco')
        for session in ("s-0", "s-2"):
            rc, out, err, claude = self.ask("and last week?", session)
            self.assertEqual((rc, err), (0, ""))
            self.assertEqual(claude[0][claude[0].index("--resume") + 1], session)

    def test_a_lesson_is_logged_against_its_thread_and_never_run(self):
        rc, out, err, claude = self.ask("lesson: table x -> table y", "s-1")
        self.assertEqual((rc, err, claude), (0, "", []))
        self.assertIn("lesson logged for echo", out)
        self.assertEqual({k: v for k, v in self.entries()[-1].items() if k != "time"},
                         {"from": "lead-x", "outcome": "lesson", "lesson": "table x -> table y", "about": "s-1"})

    def test_a_failed_run_prints_one_line_logs_an_error_and_exits_1(self):
        rc, out, err, _ = self.ask("q?", result=mock.Mock(returncode=1, stdout="", stderr="boom"))
        self.assertEqual((rc, out, err.count("\n")), (1, "", 1))
        self.assertTrue(err.startswith("cos teammate: echo could not answer: claude -p exit 1: boom"), err)
        self.assertEqual((self.entries()[-1]["outcome"], self.entries()[-1]["session"]), ("error", None))

    def test_a_codex_or_agy_teammate_that_would_read_a_secret_file_is_one_line_an_error_entry_and_no_run(self):
        (self.repo / ".env").write_text("SECRET=1\n")
        self.git("add", ".env", cwd=self.repo)
        self.git("commit", "-qm", "env", cwd=self.repo)
        for spec in ("codex:gpt-6.2-astra:high", "agy:gemini-4-neon-xhigh"):
            write_profile(self.profile, f"description: d\nharness: {spec}\n")
            rc, out, err, runs = self.ask("q?")
            self.assertEqual((rc, out, runs, err.count("\n")), (1, "", [], 1), spec)
            self.assertTrue(err.startswith(f"cos teammate: echo could not answer: a codex or agy teammate would read "
                                           f"{self.repo / '.env'}"), err)
            self.assertEqual((self.entries()[-1]["outcome"], self.entries()[-1]["session"]), ("error", None))

    def outside(self, spec):
        """The global echo on spec, asked from out/, a dir in no git repo that holds one file: its folder."""
        self.profile.unlink(missing_ok=True)
        home = write_profile(self.tmp / "config/cos/teammates/echo/PROFILE.md", f"description: g\nharness: {spec}\n").parent
        (self.tmp / "out").mkdir(exist_ok=True)
        (self.tmp / "out/file").write_text("X is limited by Y\n")
        os.chdir(self.tmp / "out")
        return home

    def test_a_codex_or_agy_teammate_asked_from_no_git_repo_is_told_what_it_reads_and_the_asker_the_way_out(self):
        for spec, thread in (("codex:gpt-6.2-astra:high", "t-1"), ("agy:gemini-4-neon-xhigh", "c-1")):
            with self.subTest(spec):
                home, agent = self.outside(spec), []
                rc, out, err, runs = self.ask("read ./file and say what limits X", result=None, during=lambda args:
                                              agent.append(agent_terms(args)) if args[0] == "agy" else None)
                self.assertEqual((rc, out, err), (0, f"ANSWER: 7\n\nthread: {thread}\n", OUTSIDE))
                terms = agent[0] if agent else codex_config(runs[0])["developer_instructions"]
                self.assertIn(f"\n\nThe asker asked from outside a git work tree, so cos gave you no copy of their "
                              f"directory: what you read is your folder, {home}, and your memory directory. Ask them "
                              f"for a file's text when you need it.", terms)
                self.assertEqual(self.entries()[-1]["question"], "read ./file and say what limits X")

    def test_an_agy_run_that_a_denied_read_ended_with_no_answer_says_so_in_cos_words_outside_a_repo(self):
        self.outside("agy:gemini-4-neon-xhigh")
        denied = mock.Mock(returncode=0, stderr="", stdout=json.dumps(
            {"conversation_id": "c-1", "status": "ERROR", "response": "", "error": AGY_DENIED, "denied_actions": []}))
        rc, out, err, _ = self.ask("read ./file and say what limits X", result=denied)
        self.assertEqual((rc, out), (1, ""))
        self.assertEqual(err, OUTSIDE + "cos teammate: echo could not answer: agy was denied a file read and gave no "
                         "answer\n")
        self.assertEqual((self.entries()[-1]["outcome"], self.entries()[-1]["session"]), ("error", None))
        # A codex run that times out on a question quoting agy's words is no agy denial.
        write_profile(self.tmp / "config/cos/teammates/echo/PROFILE.md", "description: g\nharness: codex:gpt-6.2-astra:high\n")
        timeout = lambda args: (_ for _ in ()).throw(subprocess.TimeoutExpired(args, 1))
        rc, out, err, _ = self.ask('why "read_file" permission?', during=timeout)
        self.assertEqual(rc, 1)
        self.assertTrue(err.startswith(OUTSIDE + "cos teammate: echo could not answer: Command '['codex'"), err)
        write_profile(self.tmp / "config/cos/teammates/echo/PROFILE.md", "description: g\nharness: agy:gemini-4-neon-xhigh\n")
        # From a repo it read a snapshot of, agy's own words stand, cut as any failure's.
        os.chdir(self.repo)
        self.git("commit", "-q", "--allow-empty", "-m", "one", cwd=self.repo)
        rc, out, err, _ = self.ask("read ./file and say what limits X", result=denied)
        self.assertEqual((rc, out), (1, ""))
        self.assertEqual(err, f"cos teammate: echo could not answer: agy -p exit 0: {AGY_DENIED}"[:337] + "\n")

    def test_a_claude_teammate_from_no_git_repo_and_a_codex_one_from_a_repo_get_no_note(self):
        self.outside("claude:opus:high")
        rc, out, err, runs = self.ask("q?")
        self.assertEqual((rc, err), (0, ""))
        self.assertNotIn("outside a git work tree", " ".join(runs[0]))
        os.chdir(self.repo)
        self.git("commit", "-q", "--allow-empty", "-m", "one", cwd=self.repo)
        self.outside("codex:gpt-6.2-astra:high")
        os.chdir(self.repo)
        rc, out, err, runs = self.ask("q?", result=None)
        self.assertEqual((rc, err), (0, ""))
        self.assertNotIn("outside a git work tree", " ".join(runs[0]))

    def test_a_name_logged_for_another_live_profile_is_refused_and_a_moved_one_re_points(self):
        self.assertEqual(self.ask("q?")[0], 0)
        shared = write_profile(self.tmp / "config/cos/teammates/echo/PROFILE.md", "description: g\n")
        (self.tmp / "out").mkdir()
        os.chdir(self.tmp / "out")
        before = self.log.read_text()
        rc, out, err, claude = self.ask("q?")
        self.assertEqual((rc, out, claude, err.count("\n")), (1, "", [], 1))
        self.assertIn(f"echo answers from {self.profile} on this machine, not {shared}", err)
        self.assertEqual((self.log.read_text(), teammate.profile_of("echo")), (before, self.profile))
        self.profile.unlink()  # the teammate moved to the global root
        self.assertEqual(self.ask("q?")[0], 0)
        self.assertEqual(teammate.profile_of("echo"), shared)

    def test_a_name_logged_under_another_spelling_of_the_found_profile_answers_and_re_points(self):
        (self.tmp / "alias").symlink_to(self.repo)
        spellings = [self.tmp / "alias/teammates/echo/PROFILE.md"]
        if (self.repo / "TEAMMATES").exists():  # a disk that ignores case
            spellings.append(self.repo / "TEAMMATES/echo/PROFILE.md")
        (self.tmp / "state/teammates/echo").mkdir(parents=True)
        for spelling in spellings:
            (self.tmp / "state/teammates/echo/profile.json").write_text(json.dumps({"profile": str(spelling)}))
            rc, out, err, claude = self.ask("q?")
            self.assertEqual((rc, err, len(claude)), (0, "", 1), spelling)
            self.assertEqual(teammate.profile_of("echo"), self.profile)

    def test_an_ask_reads_and_writes_profile_json_only_while_it_holds_its_state_folders_lock(self):
        (self.tmp / "alias").symlink_to(self.repo)
        folder = self.tmp / "state/teammates/echo"
        folder.mkdir(parents=True)
        (folder / "profile.json").write_text(json.dumps({"profile": str(self.tmp / "alias/teammates/echo/PROFILE.md")}))
        got = []
        held = os.open(folder, os.O_RDONLY)
        fcntl.flock(held, fcntl.LOCK_EX)
        try:
            asking = threading.Thread(target=lambda: got.append(self.ask("q?")))
            asking.start()
            asking.join(0.5)
            self.assertTrue(asking.is_alive())
            # Another ask of a different live profile claims the name while the first one waits.
            other = write_profile(self.tmp / "other/teammates/echo/PROFILE.md", "description: o\n")
            (folder / "profile.json").write_text(json.dumps({"profile": str(other)}))
        finally:
            os.close(held)
        asking.join(10)
        self.assertEqual((got[0][0], got[0][3]), (1, []))
        self.assertIn(f"echo answers from {other} on this machine, not {self.profile}", got[0][2])
        self.assertEqual(teammate.profile_of("echo"), other)

    def test_no_such_teammate_is_one_line_and_logs_nothing(self):
        with mock.patch("sys.stderr") as err:
            self.assertEqual(teammate.ask("nobody", "q?"), 1)
        self.assertTrue("".join(c.args[0] for c in err.write.call_args_list).startswith("cos teammate: no teammate nobody"))
        self.assertFalse((self.tmp / "state/teammates/nobody").exists())

    def test_an_entry_with_the_rules_an_earlier_cos_logged_reads_back_and_resumes(self):
        log = self.tmp / "state/teammates/reviewer/requests.jsonl"
        log.parent.mkdir(parents=True)
        old = {"time": hours_ago(1), "from": "lead-x", "question": "review the PR", "outcome": "answered",
               "turnaround_s": 60, "cost_usd": 0.5, "role": "0123456789ab", "session": "s-0", "thread": None,
               "model": "claude-opus-5-5", "head": None,
               "rules": [{"id": "R1", "rule": "a reviewer's rows are logged", "kind": "asked"}]}
        log.write_text(json.dumps(old) + "\n")
        write_profile(self.repo / "teammates/reviewer/PROFILE.md", "description: d\n")
        rc, _, err, claude = self.ask("review the PR", "s-0", name="reviewer")
        self.assertEqual((rc, err, claude[0][claude[0].index("--resume") + 1]), (0, "", "s-0"))
        (read, new), skipped = waiting.entries(log)
        self.assertEqual((read, new["thread"], skipped), (old, "s-0", 0))
        self.assertFalse({"rules", "rules_error"} & new.keys())


class AccountTest(RepoTest):
    """A teammate echo asked with HOME a temp dir that holds two Claude Code accounts, ~/.claude-work and
    ~/.claude-Personal, a copy that is none and ~/.claude-\u0131 (dotless i, which re.I takes for i), and on a
    case-sensitive disk ~/.claude-Work too, by a caller whose CLAUDE_CONFIG_DIR names a third dir."""

    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        (self.home / "Case").mkdir(parents=True)
        self.folds = (self.home / "case").exists()  # a case-insensitive disk, as macOS's default
        (self.home / "Case").rmdir()
        for folder in (".claude-work", ".claude-Personal", ".claude-work.bak", ".claude-\u0131",
                       *(() if self.folds else (".claude-Work",))):
            self.account(folder)
        patch = mock.patch.dict(os.environ, HOME=str(self.home), CLAUDE_CONFIG_DIR=str(self.tmp / "caller"),
                                LEDGER_AS="lead-x")
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(os.path.expanduser("~/.claude-work"), str(self.home / ".claude-work"))
        self.profile = self.repo / "teammates/echo/PROFILE.md"

    def account(self, folder):
        (self.home / folder).mkdir()
        (self.home / folder / ".claude.json").write_text("{}")

    def ask(self, frontmatter):
        """Ask echo, its PROFILE.md frontmatter a description then frontmatter: rc, stderr, each harness run's env."""
        write_profile(self.profile, f"description: d\n{frontmatter}")
        runs = []
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs)), mock.patch("sys.stdout"), \
                mock.patch("sys.stderr") as err:
            rc = teammate.ask("echo", "q?")
        return rc, "".join(c.args[0] for c in err.write.call_args_list), [kwargs["env"] for _, kwargs in runs]

    def test_its_account_picks_the_claude_config_dir_and_an_edit_takes_effect_at_the_next_ask(self):
        # The dir is ~/.claude-<name> as typed, the disk resolving its case, as `cos start --account` finds it: on a
        # case-sensitive disk, work never picks ~/.claude-Work.
        for frontmatter, config in (("", str(self.tmp / "caller")), ("account: work\n", str(self.home / ".claude-work")),
                                    *((("account: personal\n", str(self.home / ".claude-personal")),) if self.folds
                                      else ()),
                                    ("account: default\n", None)):
            rc, err, envs = self.ask(frontmatter)
            self.assertEqual((rc, err, [env.get("CLAUDE_CONFIG_DIR") for env in envs]), (0, "", [config]), frontmatter)

    def test_an_account_in_a_home_dir_it_may_search_but_not_list_is_found(self):
        self.home.chmod(0o100)
        self.addCleanup(self.home.chmod, 0o700)
        rc, err, envs = self.ask("account: work\n")
        self.assertEqual((rc, err, [env.get("CLAUDE_CONFIG_DIR") for env in envs]),
                         (0, "", [str(self.home / ".claude-work")]))

    def test_an_account_the_machine_lacks_is_refused_before_the_run_takes_a_slot_and_memory_is_untouched(self):
        note = self.repo / "teammates/echo/memory/note.md"
        note.parent.mkdir(parents=True)
        note.write_text("kept\n")
        with mock.patch.object(teammate, "slot", side_effect=AssertionError("took a slot")):
            rc, err, envs = self.ask("account: late\n")
        self.assertEqual((rc, envs, note.read_text()), (1, [], "kept\n"))
        self.assertIn("account: late in", err)
        self.assertFalse((teammate.state("echo") / "runs").exists())

    def test_an_account_removed_while_the_run_waits_for_its_slot_is_refused_and_memory_is_untouched(self):
        note = self.repo / "teammates/echo/memory/note.md"
        note.parent.mkdir(parents=True)
        note.write_text("kept\n")

        def slot(runs, real=teammate.slot):
            (self.home / ".claude-work/.claude.json").unlink()  # signed out while the run waits
            return real(runs)

        with mock.patch.object(teammate, "slot", slot):
            rc, err, envs = self.ask("account: work\n")
        self.assertEqual((rc, envs, note.read_text()), (1, [], "kept\n"))
        self.assertIn("account: work in", err)

    def test_a_relative_home_or_one_through_a_link_and_dot_dot_gives_the_harness_that_account(self):
        # outer/link/.. is the parent of the link's target, home, not outer: there a decoy account waits.
        (self.tmp / "outer/.claude-work").mkdir(parents=True)
        (self.tmp / "outer/.claude-work/.claude.json").write_text("{}")
        (self.home / "child").mkdir()
        (self.tmp / "outer/link").symlink_to(self.home / "child")
        for home in (os.path.relpath(self.home), str(self.tmp / "outer/link/..")):
            os.environ["HOME"] = home
            rc, err, envs = self.ask("account: work\n")
            config = envs[0]["CLAUDE_CONFIG_DIR"]
            self.assertEqual((rc, err, os.path.isabs(config), os.path.samefile(config, self.home / ".claude-work")),
                             (0, "", True, True), home)

    def test_a_bad_blank_unknown_or_non_claude_account_is_refused_before_any_harness_runs(self):
        # The profile's read (locate) refuses a bad or blank name or a harness off claude; the run, an account it
        # lacks. The accounts listed are each one a teammate can name, once.
        bad_name = "is no account name, default or [a-z0-9][a-z0-9_-]*"
        # ~/.claude-Personal is personal only where the disk folds case; elsewhere account_dir cannot reach it.
        names = "default, personal, work" if self.folds else "default, work"
        for frontmatter, shown, why in (
                ("account: nobody\n", "nobody", "is no account on this machine"),
                ("account: work.bak\n", "work.bak", bad_name), ("account: Work\n", "Work", bad_name),
                ("account: ../x\n", "../x", bad_name),
                ("account: w\x1b[2J\u061c\n", '"w\\u001b[2J\\u061c"', bad_name),
                ("account:\n", '""', bad_name), ("harness: codex:gpt-6.2-astra:high\naccount: \n", '""', bad_name),
                ("harness: codex:gpt-6.2-astra:high\naccount: work\n", "work",
                 "is a Claude Code account, which a teammate on codex cannot take"),
                ("harness: agy:gemini-4-neon-xhigh\naccount: default\n", "default",
                 "is a Claude Code account, which a teammate on agy cannot take")):
            rc, err, envs = self.ask(frontmatter)
            run = "echo could not answer: " if shown == "nobody" else ""
            self.assertEqual((rc, envs, err), (1, [], f"cos teammate: {run}account: {shown} in {self.profile} {why}; "
                                                     f"accounts here: {names}\n"), frontmatter)


class GlobalAskTest(RepoTest):
    """A global teammate, g, asked from a subdir of a worktree of the repo."""

    def setUp(self):
        super().setUp()
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.repo)
        self.wt = self.tmp / "wt"
        self.git("worktree", "add", "-q", "-b", "wt", str(self.wt), cwd=self.repo)
        (self.wt / "sub").mkdir()
        os.chdir(self.wt / "sub")
        self.home = self.tmp / "config/cos/teammates/g"

    def run_quietly(self, call):
        """call() with each harness stubbed (git runs for real); its rc and the harness argv it ran last."""
        runs = []
        with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs)), mock.patch("sys.stdout"), \
                mock.patch("sys.stderr"):
            return call(), runs[-1][0] if runs else None

    def ask(self, spec):
        write_profile(self.home / "PROFILE.md", f"description: d\nharness: {spec}\n")
        rc, args = self.run_quietly(lambda: teammate.ask("g", "q?"))
        self.assertEqual(rc, 0)
        return args

    def test_a_sweep_attaches_the_evidence_on_claude_and_codex_and_says_why_not_on_agy(self):
        self.home = self.home.with_name("rsi")
        none = "No report or notes attached: cos gives them to rsi on Claude Code or Codex alone, and this run is on agy."
        for spec, result, given in (("claude:sonnet:high", OK_RUN, True), ("codex:gpt-6.1-sol:high", CODEX_RUN, True),
                                    ("agy:gemini-4-neon-xhigh", AGY_RUN, False)):
            write_profile(self.home / "PROFILE.md", f"description: d\nharness: {spec}\n")
            runs = []
            with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs, result)), \
                    mock.patch.object(teammate, "sweep_evidence", return_value="THE EVIDENCE") as read, \
                    mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                self.assertEqual(teammate.ask("rsi", "sweep"), 0, spec)
            told = str(runs[-1])
            self.assertEqual(("THE EVIDENCE" in told, none in told, read.called), (given, not given, given), spec)

    def test_asked_here_it_reads_the_askers_worktree_with_its_secrets_denied_and_outside_a_repo_none(self):
        args = self.ask("claude:sonnet:high")
        self.assertEqual(args[args.index("--add-dir") + 1], str(self.wt))
        args = self.ask("codex:gpt-6.1-sol:high")
        fs = filesystem(args)
        (snapshot, repo), = copies(args).items()
        self.assertEqual((repo, access(fs, f"{snapshot}/sub/x.py"), access(fs, str(self.wt / "sub/x.py"))),
                         (str(self.wt), "read", "deny"))
        self.assertEqual(sorted(p for p, v in fs.items() if "**" in p),
                         sorted(f"{d}/**/{glob}" for d in (snapshot, self.wt, self.home) for glob in SECRET_FILES))
        args = self.ask("agy:gemini-4-neon-xhigh")
        (snapshot, repo), = copies(args).items()
        self.assertEqual(repo, str(self.wt))
        permissions = json.loads(args[args.index("--settings") + 1])["permissions"]
        memory = memory_of(args)
        self.assertEqual(permissions["allow"], [f"read_file({snapshot})", f"read_file({memory})", f"write_file({memory})"])
        self.assertEqual(worktrees(self.repo), [str(self.repo), str(self.wt)])
        (self.tmp / "out").mkdir()
        os.chdir(self.tmp / "out")  # asked from ~, it would read all of ~
        args = self.ask("claude:sonnet:high")
        self.assertEqual(add_dirs(args), [str(memory_of(args))])
        fs = filesystem(self.ask("codex:gpt-6.1-sol:high"))
        self.assertFalse([p for p in fs if p.startswith(str(self.tmp / "out"))], fs)
        self.assertEqual(copies(self.ask("agy:gemini-4-neon-xhigh")), {})

    def test_on_codex_it_reads_a_snapshot_and_no_worktree_of_the_askers_repo_nor_the_git_dir_they_share(self):
        # The main checkout and a sibling worktree hold other branches and untracked files.
        sibling = self.tmp / "wt2"
        self.git("worktree", "add", "-q", "-b", "wt2", str(sibling), cwd=self.repo)
        for home in (Path.home(), self.tmp):  # the repo and its worktrees outside the home dir, then under it
            with mock.patch.dict(os.environ, HOME=str(home)):
                args = self.ask("codex:gpt-6.1-sol:high")
            (snapshot, repo), = copies(args).items()
            paths = {self.repo / ".git/HEAD": "deny", self.repo / ".git/objects/ab/cd": "deny",
                     self.wt / "sub/x.py": "deny", self.wt / "made-during-the-run.txt": "deny",
                     self.repo / "x.py": "deny", sibling / "x.py": "deny",
                     Path(snapshot) / "sub/x.py": "read"}
            self.assertEqual(repo, str(self.wt), home)
            self.assert_grants(args, paths, home)

    def lessons_from(self, *cwds):
        """A `lesson:` asked from each cwd in turn; the dir each one's log entry records."""
        for cwd in cwds:
            cwd.mkdir(exist_ok=True)
            os.chdir(cwd)
            self.assertEqual(self.run_quietly(lambda: teammate.ask("g", "lesson: x -> y"))[0], 0)
        os.chdir(self.tmp)
        return [e.get("dir") for e in teammate.entries(self.tmp / "state/teammates/g/requests.jsonl")[0]
                if e["outcome"] == "lesson"]

    def tidy(self, spec):
        """tidy g on spec over every lesson logged; the harness argv it ran."""
        write_profile(self.home / "PROFILE.md", f"description: d\nharness: {spec}\n")
        (self.tmp / "state/teammates/g/tidy.json").unlink(missing_ok=True)
        rc, args = self.run_quietly(lambda: teammate.tidy("g"))
        self.assertEqual(rc, 0)
        return args

    def test_a_lesson_asked_here_records_the_askers_worktree_and_its_tidy_reads_each_that_remains(self):
        self.ask("claude:sonnet:high")
        out, other, gone = self.tmp / "out", self.tmp / "other", self.tmp / "gone"
        for repo in (other, gone):
            repo.mkdir()
            self.git("init", "-q", cwd=repo)
            self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=repo)  # an agy teammate snapshots its HEAD
        self.assertEqual(self.lessons_from(self.wt / "sub", out, other, gone, self.wt),
                         [str(self.wt), None, str(other), str(gone), str(self.wt)])
        shutil.rmtree(gone)
        args = self.tidy("claude:sonnet:high")
        self.assertEqual(add_dirs(args), [str(self.wt), str(other), str(memory_of(args))])
        self.assertNotIn("cos stops this run", args[args.index("-p") + 1])  # a tidy is never told a clock
        pending = args[args.index("-p") + 1].removeprefix(teammate.TIDY.read_text()).splitlines()
        self.assertEqual([json.loads(line).get("dir") for line in pending],
                         [str(self.wt), None, str(other), str(gone), str(self.wt)])
        args = self.tidy("codex:gpt-6.1-sol:high")
        self.assertEqual(list(copies(args).values()), [str(self.wt), str(other)])
        self.assertEqual(sorted(p for p in filesystem(args) if "**" in p),
                         sorted(f"{d}/**/{glob}" for d in (*copies(args), self.wt, other, self.home)
                                for glob in SECRET_FILES))
        args = self.tidy("agy:gemini-4-neon-xhigh")
        self.assertEqual(list(copies(args).values()), [str(self.wt), str(other)])
        permissions = json.loads(args[args.index("--settings") + 1])["permissions"]
        memory = memory_of(args)
        self.assertEqual(permissions["allow"],
                         [*(f"read_file({s})" for s in copies(args)), f"read_file({memory})", f"write_file({memory})"])

    def test_a_tidy_on_codex_or_agy_skips_a_lesson_whose_repo_it_may_not_read_and_tidies_the_rest(self):
        self.ask("claude:sonnet:high")
        bad = self.tmp / "bad"
        bad.mkdir()
        self.git("init", "-q", cwd=bad)
        (bad / "cert.pem").write_text("KEY\n")
        self.git("add", "cert.pem", cwd=bad)
        self.git("commit", "-qm", "cert", cwd=bad)
        self.lessons_from(self.wt, bad)
        for spec in ("codex:gpt-6.1-sol:high", "agy:gemini-4-neon-xhigh"):
            write_profile(self.home / "PROFILE.md", f"description: d\nharness: {spec}\n")
            (self.tmp / "state/teammates/g/tidy.json").unlink(missing_ok=True)
            runs = []
            with mock.patch.object(teammate.subprocess, "run", side_effect=harnesses(runs)), \
                    mock.patch("sys.stdout") as out, mock.patch("sys.stderr") as err:
                rc = teammate.tidy("g")
            printed = lambda stream: "".join(c.args[0] for c in stream.write.call_args_list)
            self.assertEqual((rc, len(runs), printed(out)), (0, 1, "ANSWER: 7\n"), (spec, printed(err)))
            (args, _), = runs
            self.assertEqual(list(copies(args).values()), [str(self.wt)], spec)
            prompt = args[-1] if spec.startswith("codex") else args[args.index("-p") + 1]
            self.assertIn(json.dumps(str(self.wt)), prompt, spec)
            self.assertNotIn(json.dumps(str(bad)), prompt, spec)
            self.assertEqual(printed(err).count("\n"), 1, spec)
            self.assertIn("skipped the lesson from", printed(err), spec)
            self.assertIn(f"would read {bad / 'cert.pem'}", printed(err), spec)
            self.assertEqual(json.loads((self.tmp / "state/teammates/g/tidy.json").read_text())["lessons"], 2, spec)

    def test_a_lesson_from_a_worktree_that_is_gone_by_its_tidy_reads_the_repos_main_checkout(self):
        self.ask("claude:sonnet:high")
        self.lessons_from(self.wt)
        lesson = [e for e in teammate.entries(self.tmp / "state/teammates/g/requests.jsonl")[0] if e["outcome"] == "lesson"]
        self.assertEqual((lesson[0]["dir"], lesson[0]["repo"]), (str(self.wt), str(self.repo)))
        self.git("worktree", "remove", "--force", str(self.wt), cwd=self.repo)
        args = self.tidy("claude:sonnet:high")
        self.assertEqual(add_dirs(args), [str(self.repo), str(memory_of(args))])

    def test_a_lesson_from_a_bare_repos_worktree_logs_no_main_checkout(self):
        # The dir that holds a bare repo, named .git or not, is no checkout of it, even inside another work tree or at
        # its top.
        self.ask("claude:sonnet:high")
        worktrees = []
        for bare in (self.tmp / "b/proj.git", self.repo / "vendor/proj.git", self.repo / "proj.git", self.tmp / "d/.git"):
            self.git("clone", "-q", "--bare", str(self.repo), str(bare), cwd=self.tmp)
            worktrees.append(self.tmp / f"wt-{len(worktrees)}")
            self.git("worktree", "add", "-q", str(worktrees[-1]), cwd=bare)
            self.lessons_from(worktrees[-1])
        lessons = [e for e in teammate.entries(self.tmp / "state/teammates/g/requests.jsonl")[0]
                   if e["outcome"] == "lesson"]
        self.assertEqual([(e["dir"], e.get("repo")) for e in lessons], [(str(wt), None) for wt in worktrees])

    def test_its_tidy_of_lessons_logged_without_a_dir_reads_no_repo(self):
        self.ask("claude:sonnet:high")
        teammate.record(self.tmp / "state/teammates/g/requests.jsonl",
                        {"from": "lead-x", "outcome": "lesson", "lesson": "x -> y", "about": None})
        args = self.tidy("claude:sonnet:high")
        self.assertEqual(add_dirs(args), [str(memory_of(args))])
        self.assertIn('"text": "x -> y"}', args[args.index("-p") + 1])


REASON_STUB = r"""#!/usr/bin/env python3
import json, os, pathlib, sys, time
box, args = pathlib.Path(os.environ["STUB_DIR"]), sys.argv[1:]
with (box / "calls.jsonl").open("a") as f:
    f.write(json.dumps(args) + "\n")
if args[:2] == ["team", "--json"]:
    if (box / "team-error").exists():  # what reason-network says of a failure, as it says it
        sys.stderr.write((box / "team-error").read_text())
    sys.exit(print((box / "team.json").read_text()) or 0) if (box / "team.json").exists() else sys.exit(1)
if args[0] == "send":
    sender = args[args.index("--from") + 1] if "--from" in args else "terminal"
    # A host on the other machine: answers a question sent to its teammates session.
    if args[1].endswith("/teammates") and (box / "host-reply").exists():
        (box / f"inbox-{sender}").write_text('<reason-message from="lp/teammates" agent="cli" repo="r" id="R9">\n'
                                             + (box / "host-reply").read_text() + "\n</reason-message>\nFrom lp.\n")
    sys.exit(int((box / "send-rc").read_text()) if (box / "send-rc").exists() else 0)
if args[0] == "listen":
    inbox = box / f"inbox-{args[args.index('--as') + 1]}"
    # A reply that will come gets up to 30 s, so a loaded machine does not lose it; none that will, an exit at once.
    for _ in range(600 if inbox.exists() or (box / "host-reply").exists() else 1):
        if inbox.exists():
            print(inbox.read_text())
            inbox.unlink()
            sys.exit(0)
        time.sleep(0.05)
    sys.exit(1)
"""


class OverReasonTest(RepoTest):
    """A teammate with `machine: laptop`, asked on another machine (mini) and hosted on its own, against a stub
    reason-network that records every call and plays the other machine."""

    def setUp(self):
        super().setUp()
        self.box = self.tmp / "reason"
        self.box.mkdir()
        stub = self.box / "reason-network"
        stub.write_text(REASON_STUB)
        stub.chmod(0o755)
        patch = mock.patch.dict(os.environ, REASON_NETWORK=str(stub), STUB_DIR=str(self.box), LEDGER_AS="lead-x")
        patch.start()
        self.addCleanup(patch.stop)
        self.profile = write_profile(self.repo / "teammates/ds/PROFILE.md", "description: d\nmachine: laptop\n")
        self.machine("mini")

    def machine(self, me):
        self.box.joinpath("team.json").write_text(json.dumps({"machine": me, "members": [
            {"person": "lp", "machine": "laptop"}, {"person": "mp", "machine": "mini"}]}))

    def calls(self):
        return [json.loads(line) for line in (self.box / "calls.jsonl").read_text().splitlines()]

    def run_quietly(self, call, claude_result=OK_RUN):
        """call() with claude stubbed (git and the stub reason-network run for real); its rc, stdout, stderr, claude runs."""
        claude = []

        def run(command, **kwargs):
            if command[0] in ("git", str(self.box / "reason-network")):
                return REAL_RUN(command, **kwargs)
            claude.append(command)
            return claude_result
        with mock.patch.object(teammate.subprocess, "run", side_effect=run), mock.patch("sys.stdout") as out, \
                mock.patch("sys.stderr") as err:
            rc = call()
        printed = lambda stream: "".join(c.args[0] for c in stream.write.call_args_list)
        return rc, printed(out), printed(err), claude

    def test_ask_on_another_machine_sends_the_question_to_its_host_and_prints_the_reply(self):
        self.box.joinpath("host-reply").write_text(json.dumps(
            {"wire": teammate.WIRE, "rc": 0, "out": "ANSWER: 7\n\nthread: s-1\n", "err": "note\n"}))
        rc, out, err, claude = self.run_quietly(lambda: teammate.ask("ds", "how many?", "s-0"))
        self.assertEqual((rc, out, err, claude), (0, "ANSWER: 7\n\nthread: s-1\n", "note\n", []))
        send = next(c for c in self.calls() if c[0] == "send")
        self.assertEqual(send[1], "lp/teammates")
        reply_as = send[send.index("--from") + 1]
        self.assertRegex(reply_as, r"^teammate-reply-[0-9a-f]{12}$")
        self.assertEqual(json.loads(send[-1]), {"wire": teammate.WIRE, "teammate": "ds", "question": "how many?",
                                                "thread": "s-0", "asker": "lead-x"})
        self.assertIn(["listen", "--as", reply_as, "--wait", str(teammate.ANSWER_TIMEOUT_S + 120)], self.calls())
        self.assertFalse((self.tmp / "state/teammates/ds").exists(), "nothing runs or is logged on the asking machine")

    def test_a_teammate_with_a_machine_never_runs_elsewhere(self):
        cases = {"not on the team": lambda: self.machine("air") or self.box.joinpath("team.json").write_text(
                     json.dumps({"machine": "mini", "members": [{"person": "mp", "machine": "mini"}]})),
                 "reason down": lambda: self.box.joinpath("team.json").unlink(),
                 "send fails": lambda: self.box.joinpath("send-rc").write_text("1"),
                 "no reply": lambda: None}
        errors = {"not on the team": "ds lives on laptop, which is not on this Reason Network team",
                  "reason down": "reason-network team failed", "send fails": "reason-network send to lp/teammates failed",
                  "no reply": "no answer from lp/teammates"}
        for case, setup in cases.items():
            self.machine("mini")
            (self.box / "send-rc").unlink(missing_ok=True)
            setup()
            with mock.patch.object(teammate.time, "sleep"):
                rc, out, err, claude = self.run_quietly(lambda: teammate.ask("ds", "q?"))
            self.assertEqual((rc, out, claude, err.count("\n")), (1, "", [], 1), (case, err))
            self.assertIn(errors[case], err, case)
            self.assertFalse((self.tmp / "state/teammates/ds").exists(), case)

    def test_on_its_own_machine_a_teammate_answers_here_without_reason(self):
        self.machine("laptop")
        rc, out, err, claude = self.run_quietly(lambda: teammate.ask("ds", "q?"))
        self.assertEqual((rc, out, err, len(claude)), (0, "ANSWER: 7\n\nthread: s-1\n", "", 1))
        self.assertEqual([c[0] for c in self.calls()], ["team"])
        # A teammate without a machine never asks Reason at all.
        write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n")
        (self.box / "calls.jsonl").unlink()
        self.assertEqual(self.run_quietly(lambda: teammate.ask("echo", "q?"))[0], 0)
        self.assertFalse((self.box / "calls.jsonl").exists())

    def request(self, sender="mp/lead-y", **fields):
        body = json.dumps({"wire": teammate.WIRE, "teammate": "ds", "question": "how many?", "thread": None,
                           "asker": "lead-y", **fields})
        self.box.joinpath("inbox-teammates").write_text(
            f'<reason-message from="{sender}" agent="claude-code" repo="r" id="Q1">\n{body}\n</reason-message>\n')

    def replies(self):
        return [c for c in self.calls() if c[0] == "send"]

    def test_host_answers_a_request_as_the_teammate_and_replies_to_its_sender(self):
        self.machine("laptop")
        (self.tmp / "state/teammates/ds").mkdir(parents=True)
        (self.tmp / "state/teammates/ds/profile.json").write_text(json.dumps({"profile": str(self.profile)}))
        self.request()
        rc, _, _, claude = self.run_quietly(lambda: teammate.host(once=True))
        self.assertEqual((rc, len(claude)), (0, 1))
        self.assertIn(["listen", "--as", "teammates", "--wait", str(teammate.LISTEN_S)], self.calls())
        reply = self.replies()[-1]
        self.assertEqual(reply[:6], ["send", "mp/lead-y", "--from", "teammates", "--reply-to", "Q1"])
        self.assertEqual(json.loads(reply[-1]), {"wire": teammate.WIRE, "rc": 0,
                                                 "out": "ANSWER: 7\n\nthread: s-1\n", "err": ""})
        entry = teammate.entries(self.tmp / "state/teammates/ds/requests.jsonl")[0][-1]
        self.assertEqual((entry["from"], entry["model"], entry["head"]), ("lead-y via mp/lead-y", "claude-opus-5-6", None))

    def test_a_sweep_from_another_machine_gets_no_ledger_of_this_one_and_says_so(self):
        self.machine("laptop")
        rsi = write_profile(self.tmp / "config/cos/teammates/rsi/PROFILE.md", "description: d\nmachine: laptop\n")
        (self.tmp / "state/teammates/rsi").mkdir(parents=True)
        (self.tmp / "state/teammates/rsi/profile.json").write_text(json.dumps({"profile": str(rsi)}))
        self.request(teammate="rsi", question="sweep")
        with mock.patch.dict(os.environ, LEDGER_DIR=str(self.tmp / "state/led")), \
                mock.patch.object(teammate, "sweep_evidence", side_effect=AssertionError("read this machine's ledgers")):
            rc, _, _, claude = self.run_quietly(lambda: teammate.host(once=True))
        self.assertEqual((rc, len(claude)), (0, 1))
        self.assertIn("No report or notes attached: the asker is on another machine", str(claude[0]))

    def test_host_asks_a_teammate_for_a_member_of_its_team_alone_and_tells_any_other_sender_why(self):
        self.machine("laptop")
        (self.tmp / "state/teammates/ds").mkdir(parents=True)
        (self.tmp / "state/teammates/ds/profile.json").write_text(json.dumps({"profile": str(self.profile)}))
        log = self.tmp / "state/teammates/ds/requests.jsonl"
        # The team is lp on laptop and mp on mini: either person asks, from any session, this machine's own included.
        for n, sender in enumerate(("mp/teammate-reply-0123456789ab", "lp/lead-z", "lp/terminal"), 1):
            self.request(sender)
            rc, _, err, claude = self.run_quietly(lambda: teammate.host(once=True))
            reply = self.replies()[-1]
            self.assertEqual((rc, len(claude), err, reply[1], json.loads(reply[-1])["rc"]), (0, 1, "", sender, 0), sender)
            self.assertEqual(len(teammate.entries(log)[0]), n)
        # No member: a person the team does not list, a member's name as a session, a machine's name, a member's name
        # in another case or with more after it, and one that would not print.
        for sender, shown in (("eve/lead-y", "eve"), ("eve/mp", "eve"), ("laptop/lead-y", "laptop"), ("MP/lead-y", "MP"),
                              ("mp2/lead-y", "mp2"), ("mallory", "mallory"), ("m\u202ep/lead-y", '"m\\u202ep"')):
            self.request(sender)
            rc, _, err, claude = self.run_quietly(lambda: teammate.host(once=True))
            reply = self.replies()[-1]
            why = (f"{shown} is not on the Reason Network team of laptop, whose teammates answer its members alone; "
                   f"ask from a machine on that team, or join it with a link from `reason-network link` there")
            self.assertEqual((rc, claude, reply[:6]), (0, [], ["send", sender, "--from", "teammates", "--reply-to", "Q1"]))
            self.assertEqual(json.loads(reply[-1]),
                             {"wire": teammate.WIRE, "rc": 1, "out": "", "err": f"cos teammate: ds was not asked: {why}\n"})
            logged = sender if sender.isprintable() else json.dumps(sender)
            self.assertEqual(err, f"cos teammate host: refused a question for ds from {logged}: {why}\n")
        self.assertEqual(len(teammate.entries(log)[0]), 3, "a refused question is neither run nor logged")
        # A member removed since the host started is refused at its next question, and while the team cannot be read
        # no one is asked.
        self.box.joinpath("team.json").write_text(json.dumps({"machine": "laptop", "members": [
            {"person": "lp", "machine": "laptop"}]}))
        self.request("mp/lead-y")
        rc, _, err, claude = self.run_quietly(lambda: teammate.serve("laptop", *teammate.received(
            self.box.joinpath("inbox-teammates").read_text())))
        self.assertEqual(claude, [])
        self.assertIn("mp is not on the Reason Network team of laptop", json.loads(self.replies()[-1][-1])["err"])
        self.box.joinpath("team.json").unlink()
        for sender in ("lp/lead-z", "eve/lead-y"):
            rc, _, err, claude = self.run_quietly(lambda: teammate.serve("laptop", sender, "Q1", teammate.received(
                self.box.joinpath("inbox-teammates").read_text())[2]))
            reply = json.loads(self.replies()[-1][-1])
            self.assertEqual((claude, reply["rc"], reply["out"], self.replies()[-1][1]), ([], 1, "", sender))
            self.assertEqual(reply["err"], "cos teammate: ds was not asked: the host on laptop cannot read its Reason "
                             "Network team, so it answers no one (reason-network team failed:); ask again once "
                             "`reason-network team` works there\n")
        # What reason-network said of the failure is its text, not cos's: shown escaped, on the asker's terminal and
        # in the host's log.
        self.box.joinpath("team-error").write_text("daemon\n\x1b[2J down\u061c\n")
        rc, _, err, claude = self.run_quietly(lambda: teammate.serve("laptop", "lp/lead-z", "Q1", teammate.received(
            self.box.joinpath("inbox-teammates").read_text())[2]))
        why = ('the host on laptop cannot read its Reason Network team, so it answers no one ("reason-network team '
               'failed: daemon \\u001b[2J down\\u061c"); ask again once `reason-network team` works there')
        self.assertEqual((claude, json.loads(self.replies()[-1][-1])["err"], err),
                         ([], f"cos teammate: ds was not asked: {why}\n",
                          f"cos teammate host: refused a question for ds from lp/lead-z: {why}\n"))
        self.assertEqual(len(teammate.entries(log)[0]), 3)

    def test_host_runs_a_global_teammate_with_no_repo_added(self):
        self.machine("laptop")
        profile = write_profile(self.tmp / "config/cos/teammates/gl/PROFILE.md", "description: d\nmachine: laptop\n")
        (self.tmp / "state/teammates/gl").mkdir(parents=True)
        (self.tmp / "state/teammates/gl/profile.json").write_text(json.dumps({"profile": str(profile)}))
        self.request(teammate="gl")
        rc, _, _, claude = self.run_quietly(lambda: teammate.host(once=True))
        self.assertEqual((rc, len(claude), json.loads(self.replies()[-1][-1])["rc"]), (0, 1, 0))
        self.assertEqual(add_dirs(claude[0]), [str(memory_of(claude[0]))])
        self.request(teammate="gl", question="lesson: x -> y")
        self.assertEqual(self.run_quietly(lambda: teammate.host(once=True))[0], 0)
        lesson = teammate.entries(self.tmp / "state/teammates/gl/requests.jsonl")[0][-1]
        self.assertEqual((lesson["outcome"], "dir" in lesson), ("lesson", False))

    def test_host_refuses_a_teammate_that_does_not_live_here_and_answers_a_stray_message_with_a_note(self):
        self.machine("laptop")
        other = write_profile(self.repo / "teammates/pm/PROFILE.md", "description: d\nmachine: air\n")
        (self.tmp / "state/teammates/pm").mkdir(parents=True)
        (self.tmp / "state/teammates/pm/profile.json").write_text(json.dumps({"profile": str(other)}))
        for fields in ({"teammate": "pm"}, {"teammate": "nobody"}):
            self.request(**fields)
            rc, _, _, claude = self.run_quietly(lambda: teammate.host(once=True))
            reply = json.loads(self.replies()[-1][-1])
            self.assertEqual((rc, claude, reply["rc"], reply["out"]), (0, [], 1, ""), fields)
            self.assertIn(f"{fields['teammate']} is not hosted on laptop", reply["err"])
        self.box.joinpath("inbox-teammates").write_text(
            '<reason-message from="mp/x" agent="cli" repo="r" id="Q2">\nhello?\n</reason-message>\n')
        rc, _, _, claude = self.run_quietly(lambda: teammate.host(once=True))
        self.assertEqual((rc, claude), (0, []))
        self.assertEqual(self.replies()[-1][:6], ["send", "mp/x", "--from", "teammates", "--reply-to", "Q2"])
        self.assertIn("not a cos teammate request", self.replies()[-1][-1])


class ListingTest(StateTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        (self.tmp / "a").mkdir()
        os.chdir(self.tmp / "a")

    def record(self, name, profile):
        folder = self.tmp / "state/teammates" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "profile.json").write_text(json.dumps({"profile": str(profile)}))

    def test_nearest_first_a_name_once_global_last_and_an_unreadable_profile(self):
        up = write_profile(self.tmp / "a/teammates/up/PROFILE.md", "description: Near.\n")
        write_profile(self.tmp / "teammates/up/PROFILE.md", "description: Farther, hidden.\n")
        far = write_profile(self.tmp / "teammates/far/PROFILE.md", "description: Farther.\n")
        shared = write_profile(self.tmp / "config/cos/teammates/all/PROFILE.md", "description: Global.\n")
        write_profile(self.tmp / "teammates/broken/PROFILE.md", "harness: claude\n")
        with mock.patch("sys.stderr") as err:
            found, rc = teammate.listing()
        self.assertEqual(rc, 1)
        printed = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertEqual(printed.count("\n"), 1, printed)
        self.assertIn("cos teammates: broken: ", printed)
        self.assertEqual([(t["name"], t["description"], t["profile"], t["scope"]) for t in found],
                         [("up", "Near.", str(up), str(self.tmp / "a")), ("far", "Farther.", str(far), str(self.tmp)),
                          ("all", "Global.", str(shared), "global")])

    def test_all_lists_each_teammate_that_answered_here(self):
        up = write_profile(self.tmp / "b/teammates/up/PROFILE.md", "description: Elsewhere.\n")
        self.record("up", up)
        (self.tmp / "state/teammates/never").mkdir()
        found, rc = teammate.listing(everyone=True)
        self.assertEqual((rc, [(t["name"], t["scope"]) for t in found]), (0, [("up", str(self.tmp / "b"))]))

    def test_cos_teammates_prints_each_with_its_scope_the_machine_it_lives_on_and_its_account(self):
        up = write_profile(self.tmp / "a/teammates/up/PROFILE.md", "description: Near.\n")
        ds = write_profile(self.tmp / "a/teammates/ds/PROFILE.md", "description: Data.\nmachine: laptop\naccount: work\n")
        text = cos("teammates", cwd=self.tmp / "a")
        self.assertEqual((text.returncode, text.stdout, text.stderr),
                         (0, f"ds: Data.\n  scope: {self.tmp / 'a'}\n  lives on: laptop\n  account: work\n"
                             f"up: Near.\n  scope: {self.tmp / 'a'}\n"
                             '\nask one: cos teammate ask <name> "<question>" (one self-contained question; an answer '
                             "takes minutes, so run it in the background)\n"
                             'follow up: cos teammate ask <name> --thread <id> "<question>" (the id its answer '
                             "printed, within a day)\n"
                             'correct it: cos teammate ask <name> --thread <id> "lesson: <what was wrong> -> <what is '
                             'right>"\n', ""))
        listed = cos("teammates", "--json", cwd=self.tmp / "a")
        self.assertEqual(json.loads(listed.stdout), [
            {"name": "ds", "description": "Data.", "profile": str(ds), "scope": str(self.tmp / "a"), "machine": "laptop",
             "account": "work"},
            {"name": "up", "description": "Near.", "profile": str(up), "scope": str(self.tmp / "a"), "machine": None,
             "account": None}])
        for bad in (["teammates", "up"], ["teammates", "--all", "--all"], ["teammates", "--json", "--report"],
                    ["teammate", "start", "up"], ["teammate", "ask", "up"], ["teammate", "ask", "up", "--thread", "t"],
                    ["teammate", "ask", "../x", "q"], ["teammate", "ask", "up", " "], ["teammate", "stop", "up"],
                    ["teammate", "tidy"], ["teammate", "tidy", "up", "x"], ["teammate", "host", "up"],
                    ["teammate", "host", "--once"]):
            got = cos(*bad, cwd=self.tmp / "a")
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn(f"usage: cos {bad[0]}", got.stderr)


class ScopeTest(RepoTest):
    """root (a plain dir) holding a (a repo) with a/sub, a/nested and a/nested/deep (own repos), root/b and root/a-x;
    a's worktree outside root; a's teammate ds and root's teammate pm, both answered here."""

    def setUp(self):
        super().setUp()
        self.root, self.a = self.tmp / "root", self.tmp / "root/a"
        self.a.mkdir(parents=True)
        self.git("init", "-q", cwd=self.a)
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.a)
        self.git("worktree", "add", "-q", "-b", "wt", str(self.tmp / "wt"), cwd=self.a)
        for repo in ("nested", "nested/deep"):
            (self.a / repo).mkdir()
            self.git("init", "-q", cwd=self.a / repo)
        for plain in ("root/b", "root/a-x", "root/a/sub"):
            (self.tmp / plain).mkdir()
        made = cos("teammate", "new", "pm", "--description", "d", cwd=self.root)
        self.assertEqual(made.returncode, 0, made.stderr)
        profiles_ = {"ds": write_profile(self.a / "teammates/ds/PROFILE.md", "description: d\n"),
                     "pm": self.root / "teammates/pm/PROFILE.md"}
        for name, profile in profiles_.items():
            (self.tmp / "state/teammates" / name).mkdir(parents=True)
            (self.tmp / "state/teammates" / name / "profile.json").write_text(json.dumps({"profile": str(profile)}))
        # Who reaches each teammate, by cwd: teammates/ at or above the cwd's main checkout.
        self.cases = {"root/a": ["ds", "pm"], "root/a/sub": ["ds", "pm"], "root/a/nested": ["ds", "pm"],
                      "root/a/nested/deep": ["ds", "pm"], "wt": ["ds", "pm"], "root": ["pm"],
                      "root/b": ["pm"], "root/a-x": ["pm"], "repo": []}

    def test_cos_teammates_lists_what_ask_reaches_and_all_lists_it_anywhere(self):
        for where, seen in self.cases.items():
            listed = cos("teammates", "--json", cwd=self.tmp / where)
            self.assertEqual((listed.returncode, [t["name"] for t in json.loads(listed.stdout)]), (0, seen), where)
            every = json.loads(cos("teammates", "--all", "--json", cwd=self.tmp / where).stdout)
            self.assertEqual([(t["name"], t["scope"]) for t in every], [("ds", str(self.a)), ("pm", str(self.root))],
                             where)
        text = cos("teammates", "--all", cwd=self.tmp / "root/b").stdout
        self.assertIn(f"  scope: {self.a}\n", text)
        # How to ask follows only the teammates this cwd reaches: root/b does not reach ds, and repo reaches none.
        self.assertNotIn("cos teammate ask", text)
        self.assertIn("\n\nask one: cos teammate ask", cos("teammates", cwd=self.tmp / "root/b").stdout)
        none = cos("teammates", cwd=self.tmp / "repo")
        self.assertEqual((none.returncode, none.stdout), (0, ""))
        os.chdir(self.tmp / "root/a/nested/deep")
        self.assertEqual(teammate.locate("pm"), self.root / "teammates/pm/PROFILE.md")

class ReportTest(StateTest):
    def test_entries_keeps_each_utf8_json_object_line_and_counts_every_other_non_blank_line(self):
        log = self.tmp / "requests.jsonl"
        log.write_bytes(b'{"n": 1}\n\n  \n{"n": 2,\r "m": 3}\n{"n": \n' + b"[" * 100000 + b"\nnull\n"
                        + '{"n": 4}'.encode("utf-16") + b"\n\xff\n{\"n\": 5}")
        self.assertEqual(teammate.entries(log), ([{"n": 1}, {"n": 2, "m": 3}, {"n": 5}], 5))
        self.assertEqual(teammate.entries(self.tmp / "none.jsonl"), ([], 0))

    def test_report_counts_the_window_per_teammate_and_ties_each_lesson_to_the_role_it_corrects(self):
        profile = write_profile(self.tmp / "a/teammates/ds/PROFILE.md", "description: d\n")
        (profile.parent / "memory").mkdir()
        (profile.parent / "memory/MEMORY.md").write_text("- a\n- b\n- c\n")
        (profile.parent / "memory/tables.md").write_text("1\n2\n3\n4\n")
        for name, path in (("ds", profile), ("qa", self.tmp / "b/teammates/qa/PROFILE.md")):
            (self.tmp / "state/teammates" / name).mkdir(parents=True)
            (self.tmp / "state/teammates" / name / "profile.json").write_text(json.dumps({"profile": str(path)}))
        day = lambda h: f"2026-11-10T{h:02}:00:00Z"
        rows = [
            {"time": "2026-11-01T00:00:00Z", "from": "me/a", "outcome": "answered", "turnaround_s": 99,
             "cost_usd": 1.0, "role": "v0", "session": "s0"},
            {"time": "2026-11-01T01:00:00Z", "from": "me/a", "outcome": "lesson", "lesson": "old", "about": "s0"},
            {"time": day(1), "from": "me/a", "outcome": "answered", "turnaround_s": 10, "cost_usd": 0.5,
             "role": "r1", "session": "s1"},
            {"time": day(2), "from": "me/b", "outcome": "answered", "turnaround_s": 30, "cost_usd": 0.25,
             "role": "r2", "session": "s2"},
            {"time": day(3), "from": "me/a", "outcome": "answered", "turnaround_s": 20, "cost_usd": 0.25},
            {"time": day(4), "from": "me/c", "outcome": "error", "turnaround_s": 1, "cost_usd": None,
             "role": "r2", "session": None},
            {"time": day(6), "from": "me/b", "outcome": "lesson", "lesson": "x -> y", "about": "s1", "dir": "/wt"},
            {"time": day(7), "from": "me/b", "outcome": "lesson", "lesson": "no answer", "about": None},
            {"time": day(8), "from": "me/c", "outcome": "lesson", "lesson": "old answer", "about": "s0"},
            {"time": day(9), "outcome": "tidy", "cost_usd": 0.1},
            {"time": day(10), "from": "me/a", "outcome": "answered", "turnaround_s": 40, "cost_usd": 0,
             "role": "r3", "session": "s1", "thread": "s1"}]  # s1 resumed after PROFILE.md changed
        (self.tmp / "state/teammates/ds/requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        got = cos("teammates", "--report", "--since", "2026-11-05T00:00:00Z")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        ds, qa = [json.loads(line) for line in got.stdout.splitlines()]
        versions = {v.pop("role"): v for v in ds.pop("versions")}
        self.assertEqual(ds, {
            "name": "ds", "profile": str(profile), "requests": 5, "answered": 4, "errors": 1,
            "senders": 3, "cost_usd": 1.1, "cost_per_answer": 0.275, "median_s": 25.0,
            "memory_lines": 7, "index_lines": 3, "skipped": 0, "lessons": [
                {"time": day(6), "from": "me/b", "about": "s1", "text": "x -> y", "role": "r1"},
                {"time": day(7), "from": "me/b", "about": None, "text": "no answer", "role": None},
                {"time": day(8), "from": "me/c", "about": "s0", "text": "old answer", "role": "v0"}]})
        self.assertEqual(versions, {"r1": {"requests": 1, "errors": 0, "lessons": 1},
                                    "r2": {"requests": 2, "errors": 1, "lessons": 0},
                                    "r3": {"requests": 1, "errors": 0, "lessons": 0},
                                    None: {"requests": 1, "errors": 0, "lessons": 1},
                                    "v0": {"requests": 0, "errors": 0, "lessons": 1}})
        self.assertEqual(qa, {"name": "qa", "profile": str(self.tmp / "b/teammates/qa/PROFILE.md"),
                              "requests": 0, "answered": 0, "errors": 0, "senders": 0, "cost_usd": 0,
                              "cost_per_answer": None, "median_s": None, "memory_lines": 0, "index_lines": 0,
                              "versions": [], "lessons": [], "skipped": 0})
        # A torn record in the middle or at the end, or a line that holds no object, is skipped: every row still prints.
        log = self.tmp / "state/teammates/ds/requests.jsonl"
        lines = log.read_text().splitlines(keepends=True)
        log.write_text("".join(lines[:3]) + '{"time": "2026-11-10T01:30:00Z", "outco\n' + "null\n[]\n"
                       + "".join(lines[3:]) + '{"time": "2026-11-10T11:00:00Z", "outcome": "answ')
        torn = cos("teammates", "--report", "--since", "2026-11-05T00:00:00Z")
        self.assertEqual((torn.returncode, torn.stderr), (0, ""))
        clean = [json.loads(line) for line in got.stdout.splitlines()]
        self.assertEqual([t.pop("skipped") for t in clean], [0, 0])
        rows = [json.loads(line) for line in torn.stdout.splitlines()]
        self.assertEqual([t.pop("skipped") for t in rows], [4, 0])  # the two torn lines, null and []
        self.assertEqual(rows, clean)
        everything = [json.loads(line) for line in cos("teammates", "--report").stdout.splitlines()]
        self.assertEqual((everything[0]["requests"], len(everything[0]["lessons"])), (6, 4))
        for bad in (["--report", "--since"], ["--report", "--since", "last week"], ["--report", "--json"]):
            got = cos("teammates", *bad)
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn("usage: cos teammates", got.stderr)



class SyncTest(StateTest):
    """Two machines, mini and air, each a state root naming itself in machine.json, a config dir and so a global
    teammates root of its own, and one bare remote; air's state root is spelled through /var where macOS links it to
    /private/var. HOME's git config signs every commit with a program that fails and names no user, which no sync may
    depend on. Harnesses are stubbed (harnesses), git runs for real."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import stubs
        cls._stubs = stubs
        cls._sync_tmp = Path(tempfile.mkdtemp(prefix="cos-teammate-sync-")).resolve()
        cls.addClassCleanup(shutil.rmtree, cls._sync_tmp, True)
        cls._empty_remote = cls._sync_tmp / "empty.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", cls._empty_remote], check=True)
        cls._join_remote = cls._sync_tmp / "joined.git"
        stubs.copytree(cls._empty_remote, cls._join_remote)
        home, out = cls._sync_tmp / "home", cls._sync_tmp / "out"
        home.mkdir()
        out.mkdir()
        (home / ".gitconfig").write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = false\n"
                                         "[user]\n\tuseConfigOnly = true\n")
        base_env = {k: v for k, v in os.environ.items() if k not in ("GIT_CONFIG_GLOBAL", "LEDGER_DIR")}
        base_env["HOME"] = str(home)
        for name, files in (
            ("mini", {"alice/PROFILE.md": "---\ndescription: alice on mini\n---\n## Role\n",
                      "alice/memory/MEMORY.md": "- [N](n.md) — n\n", "alice/memory/n.md": "n from mini"}),
            ("air", {"bob/PROFILE.md": "---\ndescription: bob on air\n---\n## Role\n",
                     "bob/memory/MEMORY.md": "- [M](m.md) — m\n", "bob/memory/m.md": "m from air"}),
        ):
            st, cfg = cls._sync_tmp / name / "state", cls._sync_tmp / name / "config"
            st.mkdir(parents=True)
            (st / "machine.json").write_text(json.dumps({"reason": name}))
            for fn, text in files.items():
                p = cfg / "cos/teammates" / fn
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            with mock.patch.dict(os.environ, {**base_env, "COS_STATE": str(st), "XDG_CONFIG_HOME": str(cfg)}, clear=True):
                done = cos("teammate", "sync", "--global", "--remote", str(cls._join_remote), cwd=out)
                assert done.returncode == 0, done.stderr
        with mock.patch.dict(os.environ, {**base_env, "COS_STATE": str(cls._sync_tmp / "mini/state"),
                                          "XDG_CONFIG_HOME": str(cls._sync_tmp / "mini/config")}, clear=True):
            done = cos("teammate", "sync", "--global", cwd=out)
            assert done.returncode == 0, done.stderr

    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        self._stubs.copytree(self._empty_remote, self.remote)
        (self.tmp / "home").mkdir()
        (self.tmp / "home/.gitconfig").write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = false\n"
                                                  "[user]\n\tuseConfigOnly = true\n")
        self.machines = {}
        for name in ("mini", "air"):
            state = self.tmp / name / "state"
            state.mkdir(parents=True)
            (state / "machine.json").write_text(json.dumps({"reason": name}))
            if name == "air" and str(state).startswith("/private/var/") and Path("/var").is_symlink():
                state = Path(str(state)[len("/private"):])
            self.machines[name] = {"COS_STATE": str(state), "XDG_CONFIG_HOME": str(self.tmp / name / "config")}
        (self.tmp / "out").mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp / "out")
        patch = mock.patch.dict(os.environ, HOME=str(self.tmp / "home"))
        patch.start()
        self.addCleanup(patch.stop)
        # LEDGER_DIR's parent would be the state root machine.json is read from.
        for name in ("GIT_CONFIG_GLOBAL", "LEDGER_DIR"):
            os.environ.pop(name, None)

    def at(self, machine):
        return mock.patch.dict(os.environ, self.machines[machine])

    def root(self, machine):
        return self.tmp / machine / "config/cos/teammates"

    def put(self, machine, files):
        for name, text in files.items():
            (self.root(machine) / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root(machine) / name).write_text(text)

    def files(self, machine):
        """Each file under the machine's root and its text, outside .git and less the root's lock."""
        top = self.root(machine)
        return {p.relative_to(top).as_posix(): p.read_text() for p in sorted(top.rglob("*"))
                if p.is_file() and ".git" not in p.relative_to(top).parts and p.name != ".sync.lock"}

    def remote_files(self):
        git = ["git", "--git-dir", str(self.remote)]
        listed = subprocess.run([*git, "ls-tree", "-r", "-z", "--name-only", "main"], capture_output=True)
        return {n: subprocess.run([*git, "show", f"main:{n}"], capture_output=True, text=True, check=True).stdout
                for n in listed.stdout.decode().split("\0") if n}

    def sync(self, machine, *args, rc=0):
        """cos teammate sync --global on machine: (stdout, stderr), its exit code checked."""
        with self.at(machine):
            done = cos("teammate", "sync", "--global", *args, cwd=self.tmp / "out")
        self.assertEqual(done.returncode, rc, done.stderr)
        return done.stdout, done.stderr

    def ask(self, machine, name, during=lambda memory: None):
        """teammate.ask on machine with claude stubbed, during(its run's copy of memory/) inside the run: (rc,
        stdout, stderr)."""
        with self.at(machine), mock.patch.object(teammate.subprocess, "run",
                                                 side_effect=harnesses([], during=lambda a: during(memory_of(a)))), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            rc = teammate.ask(name, "q?")
        return rc, out.getvalue(), err.getvalue()

    def note(self, name, text, line):
        """A during that saves note name with text and appends line to the run's MEMORY.md."""
        def save(memory):
            (memory / name).write_text(text)
            with open(memory / "MEMORY.md", "a") as index:
                index.write(line + "\n")
        return save

    def join(self):
        """mini pushes alice, air joins with bob; mini pulls bob."""
        shutil.rmtree(self.remote)
        self._stubs.copytree(self._join_remote, self.remote)
        for name in ("mini", "air"):
            dest = self.root(name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            self._stubs.copytree(self._sync_tmp / name / "config/cos/teammates", dest)
            cfg = dest / ".git/config"
            cfg.write_text(cfg.read_text().replace(str(self._join_remote), str(self.remote)))

    def test_a_first_push_leaves_each_profile_and_memory_file_on_the_remote_and_nothing_else_in_the_root(self):
        self.put("mini", {"alice/PROFILE.md": "p", "alice/memory/MEMORY.md": "- [N](n.md) — n\n",
                          "alice/memory/n.md": "n", "alice/memory/sub/deep.md": "deep", "alice/.mcp.json": "{}",
                          "alice/.claude/settings.json": "{}", "alice/notes.txt": "x", "alice/PROFILE.md.bak": "b",
                          "README.md": "r", "bob/PROFILE.md": "q"})
        out, err = self.sync("mini", "--remote", str(self.remote))
        self.assertEqual((out, err), (f"pushed {self.root('mini')} to origin\n", ""))
        self.assertEqual(self.remote_files(), {"alice/PROFILE.md": "p", "alice/memory/MEMORY.md": "- [N](n.md) — n\n",
                                               "alice/memory/n.md": "n", "alice/memory/sub/deep.md": "deep",
                                               "bob/PROFILE.md": "q"})
        log = subprocess.run(["git", "--git-dir", str(self.remote), "log", "--format=%an %G?", "main"],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(log, "mini N\n", "authored by the machine's name, unsigned")
        self.assertEqual(self.sync("mini"), ("up to date\n", ""))

    def test_a_note_a_run_saves_and_a_new_teammate_reach_the_other_machine(self):
        self.join()
        with self.at("mini"):
            made = cos("teammate", "new", "carol", "--global", "--description", "carol on mini", cwd=self.tmp / "out")
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertEqual(made.stderr, f"pushed {self.root('mini')} to origin\n")
        self.assertEqual(self.ask("mini", "alice", self.note("p.md", "p from a run", "- [P](p.md) — p"))[:2],
                         (0, "ANSWER: 7\n\nthread: s-1\n"))
        self.assertEqual(self.remote_files()["alice/memory/p.md"], "p from a run", "pushed after the run's merge")
        self.sync("air")
        self.assertEqual(self.files("air")["alice/memory/p.md"], "p from a run")
        self.assertEqual(self.files("air")["alice/memory/MEMORY.md"], "- [N](n.md) — n\n- [P](p.md) — p\n")
        with self.at("air"):
            self.assertTrue(teammate.same(teammate.locate("carol"), self.root("air") / "carol/PROFILE.md"))
            self.assertEqual(teammate.role(teammate.locate("carol"))[0], "carol on mini")
        self.assertEqual(self.files("air")["bob/memory/m.md"], "m from air")

    def test_a_run_pulls_the_other_machines_notes_before_it_copies_memory(self):
        self.join()
        self.put("air", {"alice/memory/q.md": "q from air"})
        self.sync("air")
        seen = []
        self.assertEqual(self.ask("mini", "alice", lambda memory: seen.append((memory / "q.md").read_text()))[0], 0)
        self.assertEqual(seen, ["q from air"])

    def test_a_note_an_index_and_a_profile_both_machines_changed_keep_ours_and_theirs_beside_it(self):
        self.join()
        self.sync("air")
        self.put("mini", {"alice/memory/n.md": "n, as mini has it", "alice/memory/p.md": "p from mini",
                          "alice/PROFILE.md": "---\ndescription: alice, as mini has it\n---\n## Role\n"})
        with open(self.root("mini") / "alice/memory/MEMORY.md", "a") as index:
            index.write("- [P](p.md) — p\n")
        self.sync("mini")
        self.put("air", {"alice/memory/n.md": "n, as air has it", "alice/memory/q.md": "q from air",
                         "alice/PROFILE.md": "---\ndescription: alice, as air has it\n---\n## Role\n"})
        with open(self.root("air") / "alice/memory/MEMORY.md", "a") as index:
            index.write("- [Q](q.md) — q\n")
        out, _ = self.sync("air")
        self.assertEqual(out, "kept both: alice/PROFILE.md differs on mini; its version is alice/PROFILE.mini.md\n"
                              "kept both: alice/memory/n.md differs on mini; its version is alice/memory/n.mini.md\n"
                              f"merged origin into {self.root('air')} and pushed it\n")
        self.sync("mini")
        for machine in ("mini", "air"):
            got = self.files(machine)
            self.assertEqual({k: got[k] for k in got if k.startswith("alice/")}, {
                "alice/PROFILE.md": "---\ndescription: alice, as air has it\n---\n## Role\n",
                "alice/PROFILE.mini.md": "---\ndescription: alice, as mini has it\n---\n## Role\n",
                "alice/memory/MEMORY.md": "- [N](n.md) — n\n- [Q](q.md) — q\n- [P](p.md) — p\n"
                                          "- [n.mini.md](<n.mini.md>) — mini's version of n.md, kept beside it by "
                                          "cos teammate sync\n",
                "alice/memory/n.md": "n, as air has it", "alice/memory/n.mini.md": "n, as mini has it",
                "alice/memory/p.md": "p from mini", "alice/memory/q.md": "q from air"}, machine)
            self.assertNotIn("MEMORY.md", got, "no index at the root")
            with self.at(machine):
                self.assertEqual([(t["name"], t["description"]) for t in teammate.listing()[0]],
                                 [("alice", "alice, as air has it"), ("bob", "bob on air")], machine)
                self.assertEqual(teammate.locate("alice").name, "PROFILE.md")

    def test_a_sync_waits_for_a_runs_merge_and_a_merge_during_a_sync_reaches_the_remote_by_the_next(self):
        self.join()
        lock = Path(self.machines["mini"]["COS_STATE"]) / "teammates/alice/run.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        note = self.root("mini") / "alice/memory/held.md"
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl, sys, time\n"
                                   f"f = open({str(lock)!r}, 'a')\nfcntl.flock(f, fcntl.LOCK_EX)\n"
                                   "print('held', flush=True)\ntime.sleep(2)\n"
                                   f"open({str(note)!r}, 'w').write('saved under run.lock')\n"],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.assertEqual(holder.stdout.readline(), "held\n")
        started = time.monotonic()
        self.sync("mini")
        self.assertGreater(time.monotonic() - started, 1.5, "it waited for the run.lock")
        holder.stdout.close()
        self.assertEqual(self.remote_files()["alice/memory/held.md"], "saved under run.lock")
        # A run that copied memory/ before a sync merges after it: its note is in the folder, then on the remote.
        with self.at("mini"):
            with teammate.scratch("alice", self.root("mini") / "alice/memory") as (run_dir, _):
                (run_dir / "memory/during.md").write_text("saved by a run that spanned a sync")
                self.assertEqual(teammate.sync(self.root("mini")), "")
            self.assertNotIn("alice/memory/during.md", self.remote_files())
            self.assertEqual(self.files("mini")["alice/memory/during.md"], "saved by a run that spanned a sync")
        self.sync("mini")
        self.assertEqual(self.remote_files()["alice/memory/during.md"], "saved by a run that spanned a sync")

    def test_a_failed_sync_exits_1_with_gits_cause_and_leaves_the_files_as_they_were(self):
        self.join()
        self.put("air", {"alice/memory/w.md": "w"})
        self.sync("air")
        self.put("mini", {"alice/memory/m2.md": "m2"})
        before = self.files("mini")
        self.remote.rename(self.tmp / "away.git")
        _, err = self.sync("mini", rc=1)
        self.assertRegex(err, r"^cos teammate sync: git fetch failed: fatal: '[^']*remote\.git' does not appear "
                              r"to be a git repository; .*\n$")
        self.assertEqual(self.files("mini"), before)
        (self.tmp / "away.git").rename(self.remote)
        subprocess.run(["git", "--git-dir", self.remote, "config", "receive.maxInputSize", "1"], check=True)
        _, err = self.sync("mini", rc=1)
        self.assertTrue(err.startswith("cos teammate sync: git push failed: "), err)
        self.assertEqual(self.files("mini"), before)

    def test_an_answer_is_printed_as_before_with_one_warning_line_for_a_sync_that_fails_or_passes_its_bound(self):
        self.join()
        answer = "ANSWER: 7\n\nthread: s-1\n"
        warning = (rf"^cos teammate: warning: {re.escape(str(self.root('mini')))} not synced: %s; the next sync "
                   r"pushes it\n$")
        # Before the run: the remote is gone, and the run changes nothing, so no sync goes after it.
        self.remote.rename(self.tmp / "away.git")
        rc, out, err = self.ask("mini", "alice")
        self.assertEqual((rc, out), (0, answer))
        self.assertRegex(err, warning % r"git fetch failed: fatal: .*")
        (self.tmp / "away.git").rename(self.remote)
        # After the run: it saved a note, and the remote went during it.
        save = self.note("a.md", "a", "- [A](a.md) — a")
        rc, out, err = self.ask("mini", "alice", lambda m: (save(m), self.remote.rename(self.tmp / "away.git")))
        self.assertEqual((rc, out), (0, answer))
        self.assertRegex(err, warning % r"git fetch failed: fatal: .*")
        self.assertEqual(self.files("mini")["alice/memory/a.md"], "a", "the note is saved")
        (self.tmp / "away.git").rename(self.remote)
        self.assertEqual(self.sync("mini")[0], f"pushed {self.root('mini')} to origin\n", "the next sync pushed it")
        # Past the bound: the root's lock is held from inside the run until well after it.
        lock = self.root("mini") / ".sync.lock"
        holders = []

        def hold(memory):
            save(memory)
            holders.append(subprocess.Popen([sys.executable, "-c", "import fcntl, time\n"
                                             f"f = open({str(lock)!r}, 'a')\nfcntl.flock(f, fcntl.LOCK_EX)\n"
                                             "print('held', flush=True)\ntime.sleep(4)\n"],
                                            stdout=subprocess.PIPE, text=True))
            self.assertEqual(holders[0].stdout.readline(), "held\n")
        with mock.patch.object(teammate.memory, "SYNC_S", 1):
            rc, out, err = self.ask("mini", "alice", hold)
        holders[0].stdout.close()
        holders[0].wait()
        self.assertEqual((rc, out), (0, answer))
        self.assertRegex(err, warning % re.escape(f"{lock} is still held, past the sync's bound of 1 s"))
        self.assertEqual(self.sync("mini")[0], f"pushed {self.root('mini')} to origin\n")

    def test_a_run_that_changed_nothing_makes_no_network_call_after_it(self):
        self.join()
        rc, out, err = self.ask("mini", "alice", lambda memory: self.remote.rename(self.tmp / "away.git"))
        self.assertEqual((rc, out, err), (0, "ANSWER: 7\n\nthread: s-1\n", ""), "no fetch after it: none failed")

    def test_a_root_with_no_origin_runs_no_git_that_writes_and_prints_nothing_new(self):
        calls = []

        def run(command, **kwargs):
            if command[0] == "git":
                calls.append(command)
            return harnesses([], during=lambda a: self.note("n.md", "n", "- [N](n.md) — n")(memory_of(a)))(
                command, **kwargs)
        for repo in (False, True):
            if repo:
                subprocess.run(["git", "init", "-q", self.root("mini")], check=True)
                # A sync would refuse this; a root that does not sync never looks.
                self.put("mini", {"other/memory/auth.json": "{}"})
            with self.at("mini"), mock.patch.object(teammate.subprocess, "run", side_effect=run), \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                name = f"t{int(repo)}"
                self.assertEqual(teammate.new(name, "d", None, globally=True), 0)
                self.assertEqual(teammate.ask(name, "q?"), 0)
                teammate.answer_here(name, self.root("mini") / name / "PROFILE.md", "lesson: x -> y", None, "me")
                self.assertEqual(teammate.tidy(name), 0)
                self.assertEqual([t["name"] for t in teammate.listing()[0]], ["t0", "t1"][:repo + 1])
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(out.getvalue(), f"cos teammate: wrote {self.root('mini') / name / 'PROFILE.md'}\nnext: "
                                             f"cos teammate ask {name} \"<question>\"\nANSWER: 7\n\nthread: s-1\n"
                                             f"cos teammate: lesson logged for {name}; cos teammate tidy {name} checks "
                                             "it\nANSWER: 7\n")
        written = [c for c in calls if any(s in c for s in ("add", "commit", "init", "remote", "fetch", "push"))]
        self.assertEqual(written, [])
        self.assertFalse((self.root("mini") / ".sync.lock").exists())
        self.assertFalse((self.root("mini") / ".git" / "info" / "exclude").exists() and
                         "/*/*" in (self.root("mini") / ".git/info/exclude").read_text())
        head = subprocess.run(["git", "-C", self.root("mini"), "rev-parse", "-q", "--verify", "HEAD"],
                              capture_output=True)
        self.assertEqual(head.returncode, 1, "no commit")

    def test_an_entry_that_is_no_regular_file_or_a_secret_in_memory_is_refused_by_name_with_nothing_pushed(self):
        self.join()
        before = self.remote_files()
        outside = self.tmp / "outside.md"
        outside.write_text("outside\n")
        (self.root("mini") / "alice/memory/l.md").symlink_to(outside)
        _, err = self.sync("mini", rc=1)
        self.assertEqual(err, f"cos teammate sync: alice/memory/l.md in {self.root('mini')} is no regular file, and a "
                              "folder syncs regular files alone: it syncs once that is gone\n")
        (self.root("mini") / "alice/memory/l.md").unlink()
        commits = subprocess.run(["git", "-C", self.root("mini"), "rev-list", "--all"], capture_output=True,
                                 text=True).stdout
        for secret in ("alice/memory/.env", "bob/memory/keys/id_rsa", "alice/memory/repo/.git"):
            (self.root("mini") / secret).parent.mkdir(parents=True, exist_ok=True)
            (self.root("mini") / secret).write_text("TOKEN=x\n")
            _, err = self.sync("mini", rc=1)
            self.assertEqual(err, f"cos teammate sync: {self.root('mini') / secret} in a teammate's memory/ is a "
                                  "secret or a git checkout, which a teammates root never syncs: it syncs once that "
                                  "is gone\n")
            (self.root("mini") / secret).unlink()
        self.assertEqual(self.remote_files(), before)
        self.assertEqual(subprocess.run(["git", "-C", self.root("mini"), "rev-list", "--all"], capture_output=True,
                                        text=True).stdout, commits, "nothing committed either")

    def test_a_teammates_folder_or_memory_moved_and_linked_back_is_refused_with_nothing_deleted(self):
        self.join()
        self.sync("air")
        before = self.remote_files()
        for moved in ("alice", "alice/memory"):
            away = self.tmp / "moved" / moved
            away.parent.mkdir(parents=True, exist_ok=True)
            (self.root("mini") / moved).rename(away)
            (self.root("mini") / moved).symlink_to(away)
            _, err = self.sync("mini", rc=1)
            self.assertEqual(err, f"cos teammate sync: {self.root('mini') / moved} is a link, which git would push as "
                                  "its teammate's files deleted: a teammates root syncs once it holds each "
                                  "teammate's folder and memory/ themselves\n")
            self.assertEqual(self.remote_files(), before)
            (self.root("mini") / moved).unlink()
            away.rename(self.root("mini") / moved)
        self.assertEqual(self.sync("mini"), ("up to date\n", ""))
        self.assertEqual(self.sync("air"), ("up to date\n", ""))
        self.assertEqual(self.files("air")["alice/memory/n.md"], "n from mini")

    def test_an_answer_and_new_print_as_before_when_a_sync_raises_what_is_no_sync_failure(self):
        self.join()
        with open(self.root("mini") / ".git/info/exclude", "ab") as exclude:
            exclude.write(b"\xff\n")  # read as text, it raises UnicodeDecodeError
        rc, out, err = self.ask("mini", "alice", self.note("a.md", "a", "- [A](a.md) — a"))
        self.assertEqual((rc, out), (0, "ANSWER: 7\n\nthread: s-1\n"))
        lines = err.splitlines()
        self.assertEqual(len(lines), 2, err)
        for line in lines:
            self.assertRegex(line, rf"^cos teammate: warning: {re.escape(str(self.root('mini')))} not synced: "
                                   r"'utf-8' codec can't decode byte 0xff .*; the next sync pushes it$")
        self.assertEqual(self.files("mini")["alice/memory/a.md"], "a")
        with self.at("mini"), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(teammate.new("dora", "d", None, globally=True), 0)
        self.assertEqual(err.getvalue().count("\n"), 1, err.getvalue())
        self.assertIn("not synced: 'utf-8' codec can't decode", err.getvalue())

    def test_a_root_a_repos_git_tracks_through_a_link_or_in_another_case_is_refused(self):
        repo = self.tmp / "linked"
        write_profile(repo / "shared/alice/PROFILE.md", "description: d\n")
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(["git", "-C", repo, "add", "-A"], check=True)
        (repo / "teammates").symlink_to("shared")
        cases = [(repo, "shared")]
        upper = self.tmp / "upper"
        write_profile(upper / "Teammates/alice/PROFILE.md", "description: d\n")
        if (upper / "teammates").exists():  # a disk that ignores case
            subprocess.run(["git", "init", "-q", upper], check=True)
            subprocess.run(["git", "-C", upper, "add", "-A"], check=True)
            cases.append((upper, "Teammates"))
        for where, tracked in cases:
            with self.at("mini"):
                done = cos("teammate", "sync", "--remote", str(self.remote), cwd=where)
            self.assertEqual((done.returncode, done.stdout, done.stderr),
                             (1, "", f"cos teammate sync: {where / tracked / 'alice/PROFILE.md'} is tracked by the "
                                     f"repo at {where}, whose git already carries {tracked}/; cos teammate sync is "
                                     "for a root no repo tracks\n"), where)
            self.assertFalse((where / tracked / ".git").exists())
        self.assertEqual(self.remote_files(), {})

    def test_a_root_a_repos_own_git_tracks_is_refused_and_one_it_ignores_syncs(self):
        for ignored in (False, True):
            repo = self.tmp / f"repo{int(ignored)}"
            write_profile(repo / "teammates/alice/PROFILE.md", "description: d\n")
            subprocess.run(["git", "init", "-q", repo], check=True)
            if ignored:
                (repo / ".gitignore").write_text("teammates/\n")
            subprocess.run(["git", "-C", repo, "add", "-A"], check=True)
            with self.at("mini"):
                done = cos("teammate", "sync", "--remote", str(self.remote), cwd=repo)
            if ignored:
                self.assertEqual((done.returncode, done.stdout, done.stderr),
                                 (0, f"pushed {repo / 'teammates'} to origin\n", ""))
                self.assertEqual(sorted(self.remote_files()), ["alice/PROFILE.md"])
            else:
                self.assertEqual((done.returncode, done.stdout, done.stderr),
                                 (1, "", f"cos teammate sync: {repo / 'teammates/alice/PROFILE.md'} is tracked by the "
                                         f"repo at {repo}, whose git already carries teammates/; cos teammate sync is "
                                         "for a root no repo tracks\n"))
                self.assertFalse((repo / "teammates/.git").exists())

    def test_a_root_with_no_remote_says_so_and_sync_takes_no_other_arguments(self):
        self.put("mini", {"alice/PROFILE.md": "p"})
        self.assertEqual(self.sync("mini", rc=1), ("", f"cos teammate sync: {self.root('mini')} has no remote: "
                                                       "`cos teammate sync --remote <url> --global` gives it one\n"))
        for args in (["--remote"], ["--remote", ""], ["--global", "--global"], ["x"],
                     ["--remote", "a", "--remote", "b"]):
            with self.at("mini"):
                done = cos("teammate", "sync", *args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("cos teammate sync [--remote <url>] [--global]", done.stderr)


if __name__ == "__main__":
    unittest.main()
