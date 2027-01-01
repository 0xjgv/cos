import json
import os
import shlex
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
for _key in ("LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)
from test_asker import FAKE_REX  # noqa: E402  (the stateful fake Rex the asker's pane meets)
import stubs  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "cos.cli"]
sys.path.insert(0, str(ROOT))
from cos.bin import profiles, terms  # noqa: E402


class ChiefTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos chief ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        PYTHONPATH=str(ROOT), LEDGER_DIR=str(self.root / "ledger"),
                        REX_SESSION="session:chief-tests", REX_BLOCK="block:first",
                        CLAUDE_CONFIG_DIR=str(self.root / "config"),
                        HOME=str(self.root / "home"))
        # A chief makes its repo's memory folder under the state root: this test's HOME holds it.
        for key in ("LEDGER_AS", "COS_CHIEF_FORCE", "COS_STATE", "XDG_STATE_HOME"):
            self.env.pop(key, None)
        (self.root / "home").mkdir()
        self.stub_reason()
        # Rex: the chief's tab holds its pane alone; each call is logged, and a split opens block:asker.
        self.script("rex", f"""#!{sys.executable} -S
import json, os, sys
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(root, "rex.log"), "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if "inspect" in sys.argv:
    print(json.dumps({{"session_id": "session:chief-tests", "windows": [{{"window_id": "window:1", "layers": [
        {{"blocks": [{{"block_id": "block:first", "label": "chief"}}]}}]}}]}}))
elif "split" in sys.argv:
    print(json.dumps({{"block_ids": ["block:asker"]}}))
""")
        self.script("claude", f"""#!{sys.executable} -S
import json, os, sys
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "--report" in sys.argv:
    print(json.dumps([sys.argv[1:], os.environ["LEDGER_DIR"], os.environ["LEDGER_AS"],
                      os.environ["COS_ROLE"], os.environ.get("COS_PROFILE"), os.environ.get("COS_TERMS")]))
    with open(os.path.join(root, "env.json"), "w") as f:
        json.dump({{k: os.environ.get(k) for k in ("CLAUDE_CONFIG_DIR", "COS_CHIEF_PROMPT")}}, f)
if "--hold" not in sys.argv:
    raise SystemExit(0)
conv = next(sys.argv[i + 1] for i, a in enumerate(sys.argv) if a in ("--session-id", "--resume"))
sessions = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "sessions")
os.makedirs(sessions, exist_ok=True)
with open(os.path.join(sessions, f"{{os.getpid()}}.json"), "w") as f:
    json.dump({{"sessionId": conv}}, f)
open(os.path.join(os.environ["LEDGER_DIR"], "ready"), "a").close()
print("ready", flush=True)
sys.stdin.readline()
""")

    def splits(self):
        log = self.root / "rex.log"
        return [a for a in map(json.loads, log.read_text().splitlines() if log.exists() else []) if "split" in a]

    def test_a_chief_in_rex_opens_its_asker_on_its_right(self):
        ledger = str((self.root / "ledger").resolve())
        env = dict(self.env, REX_BLOCK="block:chief")
        # The chief's state root, under its HOME: the asker reads the cos verify records there, whatever its pane's.
        state = f"COS_STATE={self.root / 'home/.local/state/cos'}"
        self.rex_tab()
        self.launched(self.cli("chief", "--report", env=env))
        asker, = self.rex_calls("split")
        # The chief keeps two thirds of its tab; the right third holds the asker.
        self.assertEqual(asker[asker.index("-b") + 1:asker.index("--cwd")],
                         ["block:chief", "--split=right", "--ratio", "33"])
        self.assertEqual(self.recorded()["pane"], "block:chief")
        # The asker runs in the chief's directory, which Claude Code already trusts.
        self.assertEqual([asker[asker.index(f) + 1] for f in ("--cwd", "--label")],
                         [str(self.root.resolve()), "cos-asker:ledger"])
        # The chief's Claude Code config reaches the asker: the pane's login shell would start it on ~/.claude.
        self.assertEqual(asker[asker.index("--"):], ["--", "env", f"CLAUDE_CONFIG_DIR={self.root / 'config'}",
                                                     state, f"LEDGER_DIR={ledger}", "cos", "asker"])
        # With none, the default account: one the pane's shell sets is unset.
        self.rex_tab()
        bare = {k: v for k, v in env.items() if k != "CLAUDE_CONFIG_DIR"}
        self.launched(self.cli("chief", "--report", env=bare))
        asker, = self.rex_calls("split")
        self.assertEqual(asker[asker.index("--"):], ["--", "env", "-u", "CLAUDE_CONFIG_DIR", state,
                                                     f"LEDGER_DIR={ledger}", "cos", "asker"])
        # Outside Rex, or --help first: no pane.
        self.rex_tab()
        self.launched(self.cli("chief", "--report", env=dict(env, REX_BLOCK="")))
        self.cli("chief", "--help", "--report", env=env)
        self.assertEqual(self.rex_calls("split"), [])

    def test_a_chief_opens_no_asker_while_the_ledgers_asker_runs_on_its_account_or_an_unrecorded_one(self):
        (self.root / "ledger").mkdir()
        bare = {k: v for k, v in self.env.items() if k != "CLAUDE_CONFIG_DIR"}
        # The chief's own account, spelled as it is or with a trailing slash, ~/.claude for the default; an
        # asker.json from before asker.json recorded one (no config key), or with a config that is no path.
        # On a disk that folds case, either in another case too: one folder is one account.
        for made in (self.root / "config", self.root / "home" / ".claude"):
            made.mkdir(parents=True, exist_ok=True)
        folded = [({"config": str(self.root / "CONFIG")}, self.env), ({"config": str(self.root / "home" / ".Claude")}, bare),
                  ({"config": str(self.root / "home" / ".claude")}, dict(bare, CLAUDE_CONFIG_DIR=str(self.root / "home" / ".CLAUDE")))]
        for config, env in (({"config": str(self.root / "config")}, self.env),
                            ({"config": f"{self.root / 'config'}/"}, self.env),
                            ({"config": str(self.root / "home" / ".claude")}, bare),
                            ({}, self.env), ({"config": {"dir": "x"}}, self.env),
                            *(folded if (self.root / "CONFIG").exists() else [])):
            with self.subTest(config=config):
                pid, start = self.detached()
                (self.root / "ledger" / "asker.json").write_text(json.dumps(
                    {"procs": [{"pid": pid, "start": start}], "conv": "c", "pane": "block:x", **config}))
                self.launched(self.cli("chief", "--report", "--fresh", env=env))
                self.assertEqual((self.splits(), self.ps_start(pid)), ([], start))

    def detached(self):
        """(pid, start time) of a stand-in asker no test process is the parent of, so it is gone once it exits; killed
        at cleanup while it is still that process."""
        pid = int(subprocess.run(["sh", "-c", "sleep 60 >/dev/null 2>&1 & echo $!"], capture_output=True,
                                 text=True).stdout)
        start = self.ps_start(pid)
        self.assertTrue(start)
        self.addCleanup(lambda: self.ps_start(pid) == start and os.kill(pid, 9))
        return pid, start

    def test_a_chief_opens_a_dead_asker_on_its_own_account_whatever_asker_json_records(self):
        ledger, work, personal = (str((self.root / "ledger").resolve()), str(self.root / "work-account"),
                                  str(self.root / "personal-account"))
        state = f"COS_STATE={self.root / 'home/.local/state/cos'}"
        (self.root / "ledger").mkdir()
        default = {k: v for k, v in self.env.items() if k != "CLAUDE_CONFIG_DIR"}
        # work -> personal, null (the default account) -> personal, work -> the default account, and an asker.json
        # from before it recorded an account -> personal.
        for recorded, env, want in (({"config": work}, dict(self.env, CLAUDE_CONFIG_DIR=personal),
                                     [f"CLAUDE_CONFIG_DIR={personal}"]),
                                    ({"config": None}, dict(self.env, CLAUDE_CONFIG_DIR=personal),
                                     [f"CLAUDE_CONFIG_DIR={personal}"]),
                                    ({"config": work}, default, ["-u", "CLAUDE_CONFIG_DIR"]),
                                    ({}, dict(self.env, CLAUDE_CONFIG_DIR=personal), [f"CLAUDE_CONFIG_DIR={personal}"])):
            with self.subTest(recorded=recorded, want=want):
                (self.root / "ledger" / "asker.json").write_text(json.dumps(
                    {"procs": [{"pid": 4194306, "start": "x"}], "conv": "c", "pane": "block:x", **recorded}))
                before = len(self.splits())
                self.launched(self.cli("chief", "--report", "--fresh", env=env))
                self.assertEqual(len(self.splits()), before + 1)
                asker = self.splits()[-1]
                self.assertEqual(asker[asker.index("--"):],
                                 ["--", "env", *want, state, f"LEDGER_DIR={ledger}", "cos", "asker"])

    def test_a_chief_moves_a_live_asker_on_another_account_to_its_own(self):
        ledger, work = str((self.root / "ledger").resolve()), str(self.root / "work-account")
        state = f"COS_STATE={self.root / 'home/.local/state/cos'}"
        pid, start = self.detached()
        (self.root / "ledger").mkdir()
        (self.root / "ledger" / "asker.json").write_text(json.dumps(
            {"procs": [{"pid": pid, "start": start}], "conv": "c", "pane": "block:old", "config": work}))
        self.rex_tab()
        blocks = {"block:chief": {"label": "chief", "fg": "claude"},
                  "block:old": {"label": "cos-asker:ledger", "fg": "claude"}}
        self.rex_state.write_text(json.dumps({"blocks": blocks, "log": []}))
        # While its hook records an answer (a merge's), it stays where it is.
        (self.root / "ledger" / "asks").mkdir()
        answering = self.root / "ledger" / "asks" / "c.json"
        answering.write_text(json.dumps({"cleared": ["t"], "answering": ["t"], "ids": {}, "asked": []}))
        result = self.cli("chief", "--report", "--fresh", env=dict(self.env, REX_BLOCK="block:chief"))
        self.launched(result)
        self.assertEqual((self.ps_start(pid), self.rex_calls("split")), (start, []))
        self.assertIn(f"cos chief: ledger's asker on {work} may be recording an answer, so it stays there; once "
                      f"it is done, exit that asker (`/exit` in its session) and run `cd {shlex.quote(str(self.root.resolve()))} && env "
                      f"{shlex.quote(f'CLAUDE_CONFIG_DIR={self.root}/config')} ", result.stderr)
        answering.unlink()
        result = self.cli("chief", "--report", "--fresh", env=dict(self.env, REX_BLOCK="block:chief"))
        self.launched(result)
        self.assertEqual(self.ps_start(pid), "")
        self.assertEqual(self.rex_calls("block", "close"), [["block", "close", "-s", "block:old", "block:old"]])
        asker, = self.rex_calls("split")
        self.assertEqual(asker[asker.index("-b") + 1:asker.index("--cwd")],
                         ["block:chief", "--split=right", "--ratio", "33"])
        self.assertEqual(asker[asker.index("--"):], ["--", "env", f"CLAUDE_CONFIG_DIR={self.root / 'config'}",
                                                     state, f"LEDGER_DIR={ledger}", "cos", "asker"])
        self.assertIn(f"cos chief: moved ledger's asker from {work} to {self.root / 'config'}\n", result.stderr)

    def test_an_asker_pane_rex_cannot_open_warns_and_the_chief_starts(self):
        self.script("rex", "#!/bin/sh\necho 'Error: block target \"block:first\" not found' >&2\nexit 1\n")
        result = self.cli("chief", "--report")
        self.launched(result)
        self.assertIn("cos chief: warning: no asker pane: ", result.stderr)
        # The line that starts it by hand runs it on the chief's account.
        command = ["env", f"CLAUDE_CONFIG_DIR={self.root / 'config'}", f"COS_STATE={self.root / 'home/.local/state/cos'}",
                   f"LEDGER_DIR={(self.root / 'ledger').resolve()}", "cos", "asker"]
        self.assertIn(f"`cd {shlex.quote(str(self.root.resolve()))} && {shlex.join(command)}` starts it", result.stderr)

    def rex_tab(self):
        """tests/test_asker.py's fake Rex: one tab holding the chief's pane, block:chief; each call is logged in its
        state."""
        self.rex_state = self.root / "rex.json"
        self.rex_state.write_text(json.dumps({"blocks": {"block:chief": {"label": "chief", "fg": "claude"}}, "log": []}))
        self.script("rex", FAKE_REX.format(python=sys.executable, state=str(self.rex_state)))

    def rex_calls(self, *verb):
        return [a for a in json.loads(self.rex_state.read_text())["log"] if a[:len(verb)] == list(verb)]

    def test_an_exited_chief_with_no_conversation_names_claudes_list(self):
        self.record(live=False, conv=None)
        result = self.cli("chief", "--report")
        self.launched(result)
        self.assertIn("`claude --resume` lists it", result.stderr)

    def test_a_chief_keeps_its_own_ledger_where_a_codex_or_agy_chief_recorded_the_repos_first(self):
        """With no LEDGER_DIR, cos-<repo> is the chief's unless a Codex or agy chief recorded it first, live or not;
        then the chief takes cos-<repo>.claude, and the record it found stays as it was."""
        state = self.root / "state"
        env = {k: v for k, v in self.env.items() if k != "LEDGER_DIR"}
        env["COS_STATE"] = str(state)

        def chief(repo):
            subprocess.run(["git", "init", "-q", self.root / repo], check=True)
            done = subprocess.run([*CLI, "chief", "--report"], env=env, cwd=self.root / repo, capture_output=True,
                                  text=True, timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done, Path(json.loads(done.stdout.splitlines()[-1])[1])
        for harness in ("codex", "agy"):
            with self.subTest(harness):
                name = f"{harness}-first"
                (state / f"cos-{name}").mkdir(parents=True)
                found = json.dumps({"procs": [{"pid": 1, "start": "then"}], "conv": "c", "harness": harness})
                (state / f"cos-{name}" / "chief.json").write_text(found)
                done, ledger = chief(name)
                self.assertEqual(ledger, state.resolve() / f"cos-{name}.claude")
                self.assertIn(f"cos-{name} is the {harness} chief's ledger; this claude chief keeps its own, "
                              f"cos-{name}.claude", done.stderr)
                self.assertEqual((state / f"cos-{name}" / "chief.json").read_text(), found)
        # A ledger whose chief this build cannot read (cos 0.9's chief.json or chief.lock, or tasks alone) is the
        # chief's own.
        for name, f, text in (("old-json", "chief.json", '{"pid": 1, "start": "then"}'), ("old-lock", "chief.lock", ""),
                              ("old-tasks", "events.jsonl", "")):
            (state / f"cos-{name}").mkdir(parents=True)
            (state / f"cos-{name}" / f).write_text(text)
            self.assertEqual(chief(name)[1], state.resolve() / f"cos-{name}", name)

    def test_harness_before_double_dash_is_refused_with_nothing_launched_or_recorded(self):
        for args in (["--harness", "codex"], ["--harness=agy"], ["--harness", "claude"], ["--harness"],
                     ["--fresh", "--harness", "codex"], ["--fresh", "--harness=agy"]):
            result = self.cli("chief", *args, "--report")
            self.assertEqual((result.returncode, result.stdout), (2, ""), args)
            self.assertEqual(result.stderr, "cos chief: a chief runs on Claude Code only: --harness is refused\n")
            self.assertFalse((self.root / "ledger").exists(), args)
            self.assertEqual(self.splits(), [], args)
        args = self.launched(self.cli("chief", "--report", "--", "--harness=codex"))
        self.assertEqual(args[args.index("--"):], ["--", "--harness=codex"])

    def test_no_side_before_double_dash_is_refused_and_after_it_goes_to_claude(self):
        for args in (["--report", "--no-side"], ["--fresh", "--no-side", "--report"]):
            result = self.cli("chief", *args)
            self.assertEqual((result.returncode, result.stdout), (2, ""), args)
            self.assertEqual(result.stderr, "cos chief: the chief opens no side pane: --no-side is refused\n")
            self.assertFalse((self.root / "ledger").exists(), args)
            self.assertEqual(self.splits(), [], args)
        args = self.launched(self.cli("chief", "--report", "--", "--no-side"))
        self.assertEqual(args[args.index("--"):], ["--", "--no-side"])

    def script(self, name, source):
        stubs.link(self.bin / name, source)

    def stop(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=5)

    def wait_for(self, check):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.03)
        self.fail("timed out waiting for process state")

    def cli(self, *args, env=None):
        return subprocess.run([*CLI, *args], env=self.env if env is None else env,
                              cwd=self.root, capture_output=True, text=True, timeout=30)

    def start(self, *args, env=None):
        proc = subprocess.Popen([*CLI, *args], env=self.env if env is None else env,
                                cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, proc)
        return proc

    def chief_ready(self):
        return (self.root / "ledger" / "ready").is_file()

    def test_default_name_ledger_and_claude_args(self):
        repo = self.root / ".my repo"
        subprocess.run(["git", "init", "-q", repo], check=True)
        (repo / "child").mkdir()
        env = dict(self.env, XDG_STATE_HOME=str(self.root / "state"))
        del env["LEDGER_DIR"]
        env["COS_PROFILE"] = env["COS_TERMS"] = "inherited"
        result = subprocess.run([*CLI, "chief", "--report", "--resume", "a b"],
                                env=env, cwd=repo / "child", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        args, ledger, actor, role, profile, launched = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(args[:9], ["--model", profiles.CLAUDE_MODELS["opus"], "--effort", "medium", "--name",
                                    "cos-myrepo", "--report", "--resume", "a b"])
        prompt = args[args.index("--append-system-prompt") + 1]
        self.assertIn("# Chief of staff", prompt)
        # The asker asks the human: the chief cannot open a dialog that would hold its turn.
        self.assertIn("--disallowedTools=AskUserQuestion", args)
        # The terms cos terms renders, and their digest, which its hook compares on a restart or compaction.
        self.assertEqual((prompt, launched), (terms.chief("claude-code"), terms.digest(prompt)))
        self.assertEqual(Path(ledger), self.root.resolve() / "state/cos/cos-myrepo")
        self.assertEqual(actor, "driver")
        self.assertEqual((role, profile), ("chief", None))

    def repo(self, name, remote=None):
        repo = self.root / name
        subprocess.run(["git", "init", "-q", repo], check=True)
        if remote:
            subprocess.run(["git", "-C", repo, "remote", "add", "origin", remote], check=True)
        return repo

    def test_a_claude_chiefs_memory_is_its_repos_folder_by_origin_else_by_ledger_name(self):
        state = self.root / "state"
        for i, (remote, key) in enumerate((("git@github.com:o/r.git", "o-r"), ("https://github.com/o/r", "o-r"),
                                           ("ssh://git@github.com:22/o/r.git/", "o-r"), (None, "cos-plain"))):
            with self.subTest(remote):
                repo = self.repo(f"r{i}" if remote else "plain", remote)
                done = subprocess.run([*CLI, "chief", "--report"], env=dict(self.env, COS_STATE=str(state)), cwd=repo,
                                      capture_output=True, text=True, timeout=30)
                args = self.launched(done)
                folder = state.resolve() / "memory" / key
                self.assertEqual(json.loads(args[args.index("--settings") + 1])["autoMemoryDirectory"], str(folder))
                self.assertTrue(folder.is_dir())

    def test_a_chief_in_a_worktree_of_a_repo_with_no_origin_shares_the_main_checkouts_memory(self):
        # Its leads read memory/cos-<main checkout dir> (terms.py), so the chief writes there too.
        state, repo = self.root / "state", self.repo("main")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", repo]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", "-b", "side", self.root / "side"], check=True)
        done = subprocess.run([*CLI, "chief", "--report"], env=dict(self.env, COS_STATE=str(state)),
                              cwd=self.root / "side", capture_output=True, text=True, timeout=8)
        args = self.launched(done)
        folder = state.resolve() / "memory" / "cos-main"
        self.assertEqual(json.loads(args[args.index("--settings") + 1])["autoMemoryDirectory"], str(folder))

    def test_a_chief_whose_memory_folder_cannot_be_made_starts_without_it(self):
        state = self.root / "state-file"
        state.write_text("not a folder")
        done = subprocess.run([*CLI, "chief", "--report"], env=dict(self.env, COS_STATE=str(state)),
                              cwd=self.repo("nomem", None), capture_output=True, text=True, timeout=30)
        self.assertIn("cos chief: warning: no shared memory folder: ", done.stderr)
        args = self.launched(done)
        self.assertNotIn("autoMemoryDirectory", json.loads(args[args.index("--settings") + 1]))

    def synced_repo(self):
        """A repo whose memory syncs: this machine's folder (the state root under HOME) joined to a bare remote that
        another machine, its own state root, pushed o.md to; (the repo, this machine's folder, the remote)."""
        remote, other = self.root / "remote.git", self.root / "other-state"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", remote], check=True)
        repo = self.repo("synced", "git@github.com:o/r.git")
        folder = self.root / "home" / ".local" / "state" / "cos" / "memory" / "o-r"
        for state in (None, other):
            env = dict(self.env, **({"COS_STATE": str(state)} if state else {}))
            if state:
                (state / "memory" / "o-r").mkdir(parents=True)
                (state / "memory" / "o-r" / "o.md").write_text("o from the other machine")
            done = subprocess.run([*CLI, "memory", "sync", "--remote", str(remote)], env=env, cwd=repo,
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertFalse((folder / "o.md").exists())
        return repo, folder, remote

    def test_a_chief_brings_the_remotes_notes_into_its_folder_before_claude_starts(self):
        repo, folder, _ = self.synced_repo()
        self.script("claude", f"""#!{sys.executable}
import json, sys
from pathlib import Path
print(json.dumps([sys.argv[1:], Path({str(folder / "o.md")!r}).read_text()]))
""")
        done = subprocess.run([*CLI, "chief", "--report"], env=self.env, cwd=repo, capture_output=True, text=True,
                              timeout=30)
        self.assertEqual(json.loads(done.stdout.splitlines()[-1])[1], "o from the other machine",
                         "in the folder when claude starts")
        self.assertIn(f"cos chief: pulled origin into {folder.resolve()}\n", done.stdout)
        self.assertEqual(done.stderr, "")

    def test_a_chief_whose_sync_cannot_finish_warns_and_starts_within_the_bound(self):
        repo, folder, _ = self.synced_repo()
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl, sys, time\n"
                                   f"f = open({str(folder / '.MEMORY.md.lock')!r}, 'a')\n"
                                   "fcntl.flock(f, fcntl.LOCK_EX)\nprint('held', flush=True)\ntime.sleep(60)\n"],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, holder)
        self.assertEqual(holder.stdout.readline(), "held\n")
        started = time.monotonic()
        done = subprocess.run([*CLI, "chief", "--report"], env=self.env, cwd=repo, capture_output=True, text=True,
                              timeout=60)
        took = time.monotonic() - started
        self.launched(done)
        self.assertEqual(done.stderr, f"cos chief: warning: memory not synced: another cos memory command holds "
                                      f"{folder.resolve() / '.MEMORY.md.lock'}\n")
        self.assertTrue(15 <= took < 25, took)
        self.assertFalse((folder / "o.md").exists())

    def test_a_sync_that_raises_no_oserror_still_starts_the_chief(self):
        repo, folder, _ = self.synced_repo()
        (folder / ".git" / "info" / "exclude").write_bytes(b"\xff\n")  # sync reads it as text: UnicodeDecodeError
        done = subprocess.run([*CLI, "chief", "--report"], env=self.env, cwd=repo, capture_output=True, text=True,
                              timeout=30)
        self.launched(done)
        self.assertRegex(done.stderr, r"^cos chief: warning: memory not synced: 'utf-8' codec can't decode byte 0xff"
                                      r"[^\n]*\n$")

    def test_the_stop_hook_pushes_a_chiefs_unsynced_note_and_with_none_makes_no_network_call(self):
        repo, folder, remote = self.synced_repo()
        self.script("cos", f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -m cos.cli \"$@\"\n")
        args = self.launched(subprocess.run([*CLI, "chief", "--report"], env=self.env, cwd=repo, capture_output=True,
                                            text=True, timeout=30))
        [stop] = json.loads(args[args.index("--settings") + 1])["hooks"]["Stop"]
        command = stop["hooks"][0]["command"]
        (folder / "c.md").write_text("c from this chief")
        done = subprocess.run(["bash", "-c", command], env=self.env, cwd=self.root, capture_output=True, text=True,
                              timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        shown = subprocess.run(["git", "--git-dir", remote, "show", "main:c.md"], capture_output=True, text=True)
        self.assertEqual(shown.stdout, "c from this chief")
        remote.rename(self.root / "away.git")
        done = subprocess.run(["bash", "-c", command], env=self.env, cwd=self.root, capture_output=True, text=True,
                              timeout=30)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), "no fetch of the remote that is gone")
        (folder / "d.md").write_text("d")
        done = subprocess.run(["bash", "-c", command], env=self.env, cwd=self.root, capture_output=True, text=True,
                              timeout=30)
        self.assertEqual(done.returncode, 1, "a failed push is a hook error the human sees")
        self.assertIn("cos memory sync: git fetch failed: ", done.stderr)

    def test_a_chief_whose_memory_has_no_origin_runs_no_git_that_writes_and_prints_no_line(self):
        repo = self.repo("plainmem", "git@github.com:o/r.git")
        done = subprocess.run([*CLI, "chief", "--report"], env=self.env, cwd=repo, capture_output=True, text=True,
                              timeout=30)
        self.launched(done)
        folder = self.root / "home" / ".local" / "state" / "cos" / "memory" / "o-r"
        self.assertEqual((done.stderr, len(done.stdout.splitlines())), ("", 1))
        self.assertEqual(list(folder.iterdir()), [])

    def stub_reason(self, live_convs=()):
        """Reason's `who` lists each conversation in live_convs online."""
        self.script("reason", f"""#!{sys.executable} -S
import json, os
# A Claude Code session's address is me/<id>@mini, a Codex or agy one's codex/<id>@mini or agy/<id>@mini.
who, me = next(((w, os.environ[k]) for k, w in (("CLAUDE_CODE_SESSION_ID", "me"), ("CODEX_THREAD_ID", "codex"),
                ("ANTIGRAVITY_CONVERSATION_ID", "agy")) if os.environ.get(k)), (None, None))
print(json.dumps({{"sessions": [{{"is_me": True, "status": "online", "address": who + "/" + me + "@mini", "since": 1}}]
                  if me in {list(live_convs)!r} else []}}))
""")
        self.env["REASON_NETWORK"] = str(self.bin / "reason")

    def ps_start(self, pid):
        return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                              env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()

    def record(self, live=True, conv="old-chief", transcript=True, **more):
        """A chief record: live names this test's own process with its start time, dead the same pid with another;
        transcript: its Claude Code transcript exists under its config, as once the chief took a turn."""
        (self.root / "ledger").mkdir(exist_ok=True)
        if transcript and conv:
            (Path(more.get("config") or self.root / "config") / "projects" / "p").mkdir(parents=True, exist_ok=True)
            (Path(more.get("config") or self.root / "config") / "projects" / "p" / f"{conv}.jsonl").write_text("{}\n")
        rec = {"procs": [{"pid": os.getpid(),
                          "start": self.ps_start(os.getpid()) if live else "Mon Jan  1 00:00:00 2001"}],
               "conv": conv, "pane": "block:old", "session": "session:chief", "cwd": str(self.root),
               "config": str(self.root / "config"), "args": [], **more}
        (self.root / "ledger" / "chief.json").write_text(json.dumps(rec))

    def recorded(self):
        return json.loads((self.root / "ledger" / "chief.json").read_text())

    def reported(self):
        """The environment the stub claude ran with, as --report wrote it."""
        return json.loads((self.root / "env.json").read_text())

    def launched(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])[0]

    def test_a_new_chief_gets_a_session_id_and_is_recorded(self):
        result = self.cli("chief", "--report")
        args = self.launched(result)
        # cos's hook on every event it reads, the tool events on Bash only: the asker, not the chief, asks the human.
        # And cos terms on SessionStart, which points it at changed terms after a restart or compaction. PreCompact's
        # hook steers the compaction summary.
        hook = {"type": "command", "command": "cos claim-hook --harness claude-code || true"}
        reload = {"type": "command", "command": "cos terms --hook || true", "timeout": 30}
        self.assertEqual(json.loads(args[args.index("--settings") + 1])["hooks"], {
            **{e: [{"matcher": "Bash", "hooks": [hook]}] for e in ("PreToolUse", "PostToolUse")},
            **{e: [{"hooks": [hook]}] for e in ("SessionEnd", "PreCompact")},
            "SessionStart": [{"hooks": [hook]}, {"hooks": [reload]},
                             {"hooks": [{"type": "command", "command": "ledger _hook session-start --channel-only || true"}]}],
            "Stop": [{"hooks": [{"type": "command", "timeout": 30, "command":
                                 f"cd {shlex.quote(os.path.realpath(self.root))} && cos memory sync --if-changed || exit 1"}]}]})
        rec = self.recorded()
        self.assertEqual(rec["conv"], args[args.index("--session-id") + 1])
        self.assertEqual(rec["args"], args[args.index("--name") + 2:args.index("--settings")], "its own flags")
        self.assertEqual((rec["pane"], rec["session"], rec["cwd"], rec["previous"]),
                         ("block:first", "session:chief-tests", os.path.realpath(self.root), None))
        self.assertTrue(rec["procs"][0]["start"])
        self.assertNotIn("asks", rec)

    def test_a_second_chief_is_refused_while_the_first_runs_and_starts_once_it_exits(self):
        self.stub_reason(live_convs=["held"])
        first = self.start("chief", "--hold", "--session-id", "held")
        self.wait_for(lambda: self.chief_ready() or first.poll() is not None)
        self.assertIsNone(first.poll())
        self.assertEqual([p["pid"] for p in self.recorded()["procs"]], [first.pid])
        second = self.cli("chief", "--report", env=dict(self.env, REX_BLOCK="block:second", TZ="Asia/Tokyo"))
        self.assertEqual((second.returncode, second.stdout), (1, ""))
        for want in ("already has a live chief", f"pid {first.pid}", "conversation held", "me/held@mini",
                     "Rex session session:chief-tests, pane block:first", "claude --resume held",
                     f"LEDGER_DIR={shlex.quote(os.path.realpath(self.root / 'ledger'))} cos chief --resume held"):
            self.assertIn(want, second.stderr)
        first.communicate("\n", timeout=5)
        third = self.cli("chief", "--report", "--fresh", env=dict(self.env, REX_BLOCK="block:second"))
        self.launched(third)
        self.assertIn("cos chief --resume held", third.stderr)
        self.assertEqual((self.recorded()["pane"], self.recorded()["previous"]), ("block:second", "held"))

    def test_the_refusal_names_the_conversation_after_clear(self):
        self.record()
        self.session_record("cleared")
        result = self.cli("chief", "--report")
        self.assertEqual(result.returncode, 1)
        self.assertIn("conversation cleared", result.stderr)
        self.assertIn(f"CLAUDE_CONFIG_DIR={shlex.quote(str(self.root / 'config'))} claude --resume cleared",
                      result.stderr)
        self.assertEqual(self.recorded()["conv"], "cleared")
        self.assertEqual(self.cli("chief", "--report", "--resume", "old-chief").returncode, 1)
        self.launched(self.cli("chief", "--report", "--resume", "cleared"))

    def test_a_program_in_the_old_pane_does_not_block(self):
        self.script("rex", "#!/bin/sh\necho '{\"foreground\": {\"name\": \"vim\"}}'\n")
        self.record(live=False, previous="older")
        result = self.cli("chief", "--report", "--fresh")
        self.launched(result)
        self.assertIn("cos chief --resume old-chief", result.stderr)
        self.assertIn("cos chief --resume older", result.stderr)

    def test_unreadable_liveness_warns_and_starts(self):
        self.record()
        self.script("ps", "#!/bin/sh\nexit 2\n")
        result = self.cli("chief", "--report")
        self.launched(result)
        self.assertIn("warning: cannot read", result.stderr)
        self.assertNotIn("COS_CHIEF_FORCE", result.stderr)
        self.assertEqual(self.recorded()["procs"][0]["pid"], os.getpid())

    def session_record(self, conv, pid=None):
        (self.root / "config" / "sessions").mkdir(parents=True, exist_ok=True)
        (self.root / "config" / "sessions" / f"{pid or os.getpid()}.json").write_text(json.dumps({"sessionId": conv}))

    def test_resuming_the_ledgers_chief_is_allowed_and_keeps_a_live_record(self):
        self.record()
        self.session_record("old-chief")
        args = self.launched(self.cli("chief", "--report", "--resume", "old-chief"))
        self.assertNotIn("--session-id", args)
        self.assertEqual(self.recorded()["pane"], "block:old")
        self.assertEqual(len(self.recorded()["procs"]), 2)

    def test_a_second_process_of_the_chiefs_conversation_keeps_the_ledger_after_the_first_exits(self):
        first = self.start("chief", "--hold", "--session-id", "held")
        self.wait_for(lambda: self.chief_ready() or first.poll() is not None)
        (self.root / "ledger" / "ready").unlink()
        second = self.start("chief", "--hold", "--resume", "held")
        self.wait_for(lambda: self.chief_ready() or second.poll() is not None)
        self.assertIsNone(second.poll())
        first.communicate("\n", timeout=5)
        self.assertEqual(self.cli("chief", "--report").returncode, 1)
        second.communicate("\n", timeout=5)
        self.launched(self.cli("chief", "--report"))

    def test_resuming_an_exited_chief_records_it(self):
        self.record(live=False)
        self.launched(self.cli("chief", "--report", "--resume", "old-chief"))
        self.assertEqual((self.recorded()["conv"], self.recorded()["pane"], self.recorded()["previous"]),
                         ("old-chief", "block:first", None))

    def ended(self, conv, kind="claude-code", ledger=None):
        """The clean-exit mark the chief's own SessionEnd hook leaves, under the LEDGER_DIR it runs with."""
        from cos.bin import claim
        with mock.patch.dict(os.environ, {"LEDGER_DIR": str(ledger or self.root / "ledger")}):
            mark = claim.end_mark(f"{kind}:{conv}")
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("prompt_input_exit")

    def test_a_chief_that_exited_uncleanly_is_resumed(self):
        self.record(live=False)
        result = self.cli("chief", "--report")
        args = self.launched(result)
        self.assertEqual(args[args.index("--resume"):args.index("--resume") + 2], ["--resume", "old-chief"])
        self.assertNotIn("--session-id", args)
        self.assertIn("last chief (old-chief) has exited; resuming it. `cos chief --fresh` starts a new "
                      "conversation.", result.stderr)
        self.assertNotIn("Starting a new chief", result.stderr)
        self.assertEqual((self.recorded()["conv"], self.recorded()["pane"]), ("old-chief", "block:first"))

    def test_a_chief_that_died_before_its_first_turn_starts_a_new_conversation(self):
        self.record(live=False, transcript=False)
        args = self.launched(self.cli("chief", "--report"))
        self.assertNotIn("--resume", args)
        self.assertEqual(self.recorded()["previous"], "old-chief")

    def test_a_chief_that_exited_cleanly_is_resumed_too(self):
        self.record(live=False)
        self.ended("old-chief")
        result = self.cli("chief", "--report")
        args = self.launched(result)
        self.assertEqual(args[args.index("--resume"):args.index("--resume") + 2], ["--resume", "old-chief"])
        self.assertNotIn("Starting a new chief", result.stderr)

    def test_fresh_starts_a_new_conversation_and_is_not_passed_on(self):
        self.record(live=False)
        args = self.launched(self.cli("chief", "--report", "--fresh"))
        self.assertNotIn("--resume", args)
        self.assertNotIn("--fresh", args)
        rec = self.recorded()
        self.assertEqual((rec["conv"], rec["previous"]), (args[args.index("--session-id") + 1], "old-chief"))
        self.assertNotIn("--fresh", rec["args"])

    def test_a_conversation_named_in_the_args_is_the_one_started_after_an_unclean_exit(self):
        for given, conv in ((["--resume", "other"], "other"), (["-r", "other"], "other"),
                            (["--resume=other"], "other"), (["--session-id", "mine"], "mine"), (["--continue"], None)):
            with self.subTest(given):
                self.record(live=False)
                args = self.launched(self.cli("chief", "--report", *given))
                self.assertNotIn("old-chief", args)
                self.assertEqual(self.recorded()["conv"], conv)

    def test_a_codex_or_agy_chiefs_record_is_never_resumed_nor_named_for_claude(self):
        # As an earlier cos recorded them: their conversation is not claude's, though a transcript of that id exists.
        self.stub_reason(live_convs=["t-1"])
        for harness in ("codex", "agy"):
            with self.subTest(harness):
                self.record(live=True, conv="t-1", harness=harness, config=None)
                result = self.cli("chief", "--report")
                self.assertEqual(result.returncode, 1)
                self.assertIn("ledger already has a live chief: ", result.stderr)
                self.assertIn(f"Reason: {harness}/t-1@mini", result.stderr)
                self.assertNotIn("--resume", result.stderr)
                for live in (True, False):
                    self.record(live=live, conv="t-1", harness=harness, config=None)
                    found = (self.root / "ledger" / "chief.json").read_text()
                    result = self.cli("chief", "--report", "--resume", "t-1")
                    self.assertEqual((result.returncode, result.stdout), (2, ""), live)
                    self.assertEqual(result.stderr, f"cos chief: t-1 is the {harness} chief's conversation, which claude "
                                                    "cannot resume: --resume is refused\n", live)
                    self.assertEqual((self.root / "ledger" / "chief.json").read_text(), found, live)
                result = self.cli("chief", "--report")
                args = self.launched(result)
                self.assertNotIn("t-1", args)
                self.assertNotIn("--resume", result.stderr)
                self.assertIn("Starting a new chief", result.stderr)
                rec = self.recorded()
                self.assertEqual((rec["previous"], "harness" in rec), (None, False))
                # A claude chief that took over the ledger resumes as before.
                (self.root / "config" / "projects" / "p").mkdir(parents=True, exist_ok=True)
                (self.root / "config" / "projects" / "p" / f"{rec['conv']}.jsonl").write_text("{}\n")
                args = self.launched(self.cli("chief", "--report", "--resume", rec["conv"]))
                self.assertEqual(args[args.index("--resume"):][:2], ["--resume", rec["conv"]])

    def test_a_record_from_before_cos_kept_its_flags_is_resumed(self):
        self.record(live=False)
        rec = self.recorded()
        del rec["args"]
        (self.root / "ledger" / "chief.json").write_text(json.dumps(rec))
        self.assertIn("old-chief", self.launched(self.cli("chief", "--report")))

    def test_a_last_chief_on_another_account_is_left_there_and_the_caller_starts_a_new_one_on_its_own(self):
        work, default = self.root / "work", self.root / "home" / ".claude"
        ledger = shlex.quote(str((self.root / "ledger").resolve()))
        bare = {k: v for k, v in self.env.items() if k != "CLAUDE_CONFIG_DIR"}
        # work -> the default account, then the default account -> work.
        for old, env, home, account, given in ((work, bare, f"CLAUDE_CONFIG_DIR={shlex.quote(str(work))}", work, None),
                                                (default, dict(self.env, CLAUDE_CONFIG_DIR=str(work)),
                                                 "env -u CLAUDE_CONFIG_DIR", "the default account", str(work))):
            with self.subTest(old=old):
                self.record(live=False, config=str(old))
                result = self.cli("chief", "--report", env=env)
                args = self.launched(result)
                self.assertNotIn("--resume", args)
                self.assertNotEqual(self.recorded()["conv"], "old-chief")
                # The caller's account, untouched; its asker opens there too.
                self.assertEqual(self.reported()["CLAUDE_CONFIG_DIR"], given)
                self.assertEqual(self.recorded()["config"], given)
                self.assertIn(f"CLAUDE_CONFIG_DIR={given}" if given else "-u", self.splits()[-1])
                self.assertIn(f"cos chief: ledger's last chief, on {account}, has exited; `cd {shlex.quote(str(self.root))}"
                              f" && {home} LEDGER_DIR={ledger} cos chief --resume old-chief` reopens it. "
                              "Starting a new chief.\n", result.stderr)
                self.assertEqual(result.stderr.count("last chief"), 1)
        # On the caller's own account it resumes, as before.
        self.record(live=False, config=str(work))
        result = self.cli("chief", "--report", env=dict(self.env, CLAUDE_CONFIG_DIR=str(work)))
        self.assertEqual(self.launched(result)[self.launched(result).index("--resume") + 1], "old-chief")
        self.assertIn("ledger's last chief (old-chief) has exited; resuming it.", result.stderr)
        self.assertIn(f"CLAUDE_CONFIG_DIR={work}", self.splits()[-1])
        # As it does when the caller spells that account in another case, on a disk that folds case.
        if (self.root / "WORK").exists():
            self.record(live=False, config=str(work))
            result = self.cli("chief", "--report", env=dict(self.env, CLAUDE_CONFIG_DIR=str(self.root / "WORK")))
            self.assertEqual(self.launched(result)[self.launched(result).index("--resume") + 1], "old-chief")

    def test_a_default_account_chief_records_and_exports_no_config_dir(self):
        # CLAUDE_CONFIG_DIR=~/.claude is not the default: claude then keeps its state in ~/.claude/.claude.json, not
        # ~/.claude.json, and loses the user's MCP servers.
        default = str(self.root / "home" / ".claude")
        Path(default).mkdir(parents=True, exist_ok=True)
        folds = (self.root / "home" / ".CLAUDE").exists()  # ~/.Claude is ~/.claude on a disk that folds case
        for given in (None, default, *([str(self.root / "home" / ".Claude")] if folds else [])):
            with self.subTest(given):
                (self.root / "ledger" / "chief.json").unlink(missing_ok=True)
                env = {k: v for k, v in self.env.items() if k != "CLAUDE_CONFIG_DIR"}
                self.launched(self.cli("chief", "--report", "--fresh",
                                       env=env if given is None else dict(env, CLAUDE_CONFIG_DIR=given)))
                self.assertIsNone(self.recorded()["config"])
        # A record from before this fix holds the default's path: its reopen lines export nothing either.
        self.record(config=default)
        refused = self.cli("chief", "--report")
        self.assertIn("cos chief --resume old-chief", refused.stderr)
        self.assertNotIn("CLAUDE_CONFIG_DIR=", refused.stderr)

    def test_a_reopen_prompt_from_the_environment_goes_last_to_claude_and_never_into_the_record(self):
        self.record(live=False)
        env = dict(self.env, COS_CHIEF_PROMPT="cos: read the inbox")
        args = self.launched(self.cli("chief", "--report", "--model", "fable", "--effort", "high", "--resume",
                                      "old-chief", env=env))
        self.assertEqual(args[-1], "cos: read the inbox")
        # claude takes the last --model and --effort: the caller's own follow cos's defaults and win.
        self.assertEqual(args[:4], ["--model", profiles.CLAUDE_MODELS["opus"], "--effort", "medium"])
        self.assertEqual(args[6:11], ["--report", "--model", "fable", "--effort", "high"])
        self.assertEqual(self.recorded()["args"], ["--report", "--model", "fable", "--effort", "high", "--resume",
                                                   "old-chief"])
        self.assertIsNone(self.reported()["COS_CHIEF_PROMPT"])

    def test_a_reopen_by_hand_keeps_the_recorded_model_and_effort_and_the_callers_win(self):
        self.record(live=False, args=["--session-id", "old-chief", "--model", "fable", "--effort=high", "--chrome",
                                      "summarize last week"])
        args = self.launched(self.cli("chief", "--report"))
        # cos's defaults, then the chief's model and effort; no other recorded flag nor its first prompt.
        self.assertEqual(args[:4], ["--model", profiles.CLAUDE_MODELS["opus"], "--effort", "medium"])
        self.assertEqual(args[6:13], ["--model", "fable", "--effort", "high", "--resume", "old-chief", "--report"])
        self.assertNotIn("summarize last week", args)
        first = self.recorded()["args"]
        self.assertEqual(first, ["--model", "fable", "--effort", "high", "--resume", "old-chief", "--report"])
        # A plain reopen, then cos restart-stale's line, which passes the recorded flags itself.
        restart = ["--report", "--model", "fable", "--effort", "high", "--resume", "old-chief"]
        for reopen, want in ((["--report"], first), (restart, restart)):
            with self.subTest(reopen=reopen):
                self.record(live=False, args=first)
                args = self.launched(self.cli("chief", *reopen))
                self.assertEqual(args[6:6 + len(want)], want, "a reopen adds no second copy")
                self.assertEqual(self.recorded()["args"], want)
        self.record(live=False, args=first)
        args = self.launched(self.cli("chief", "--report", "--effort", "low", "--resume", "old-chief"))
        self.assertEqual(args[6:11], ["--model", "fable", "--report", "--effort", "low"])
        self.assertEqual(self.recorded()["args"][:5], ["--model", "fable", "--report", "--effort", "low"])

    def test_resuming_another_conversation_keeps_no_recorded_model(self):
        self.record(live=False, args=["--model", "fable"])
        self.assertNotIn("fable", self.launched(self.cli("chief", "--report", "--resume", "other")))
        for fresh in (("--fresh",), ("--fresh", "--resume", "old-chief")):
            self.record(live=False, args=["--model", "fable"])
            self.assertNotIn("fable", self.launched(self.cli("chief", "--report", *fresh)))

    def test_a_malformed_record_is_ignored_and_a_callers_flags_reach_claude_as_given(self):
        self.record(live=False, args=["--model", "fable", None])
        self.assertNotIn("fable", self.launched(self.cli("chief", "--report")))
        self.record(live=False, args=["--model", "fable", "--effort", "high"])
        given = ["--report", "--model=", "--model", "sonnet", "--effort=", "--resume", "old-chief"]
        args = self.launched(self.cli("chief", *given))
        self.assertEqual(args[6:13], given)
        self.assertNotIn("high", args)
        self.assertEqual(self.recorded()["args"], given)
        # A word after `--`, --session-id even, names no new conversation.
        self.record(live=False, args=["--model", "fable"])
        args = self.launched(self.cli("chief", "--report", "--resume", "old-chief", "--", "--session-id"))
        self.assertEqual(args[6:8], ["--model", "fable"])

    def test_a_fresh_reopen_records_its_new_conversation_and_gives_its_prompt_last(self):
        # The line `cos restart-me --fresh` has typed: the chief's flags, then --fresh, its first prompt in the env.
        self.record(live=False)
        env = dict(self.env, COS_CHIEF_PROMPT="cos: fresh start; the conversation before this one is old-chief.")
        args = self.launched(self.cli("chief", "--report", "--model", "fable", "--fresh", env=env))
        self.assertEqual(args[-1], "cos: fresh start; the conversation before this one is old-chief.")
        rec = self.recorded()
        self.assertEqual((rec["conv"], rec["previous"]), (args[args.index("--session-id") + 1], "old-chief"))
        self.assertEqual(rec["args"], ["--session-id", rec["conv"], "--report", "--model", "fable"])

    def test_anything_else_is_refused_while_the_chief_runs(self):
        self.record()
        self.session_record("old-chief")
        for args in (["--resume", "other"], ["-r", "other"], ["--resume=other"], ["--continue"], ["--resume"],
                     ["--name", "-p"], [], ["-p", "hi"], ["--resume", "old-chief", "--resume", "other"], ["--resume", "old-chief", "-rother"]):
            self.assertEqual(self.cli("chief", "--report", *args).returncode, 1, args)

    def test_print_and_help_first_neither_check_nor_record(self):
        self.record()
        for args in (["--help"], ["-v"]):
            self.assertNotIn("--session-id", self.launched(self.cli("chief", *args, "--report")))
        self.assertEqual(self.recorded()["conv"], "old-chief")

    def test_continue_after_an_exited_chief_starts_unnamed(self):
        self.record(live=False)
        self.launched(self.cli("chief", "--report", "--continue"))
        self.assertEqual((self.recorded()["conv"], self.recorded()["previous"]), (None, "old-chief"))

    def test_a_failed_launch_restores_the_record(self):
        self.record(live=False)
        before = (self.root / "ledger" / "chief.json").read_text()
        env = dict(self.env, PATH=f"{self.root / 'empty'}:/usr/bin:/bin")
        result = self.cli("chief", "--report", "--resume", "typo", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.root / "ledger" / "chief.json").read_text(), before)

    def test_a_malformed_record_does_not_block(self):
        (self.root / "ledger").mkdir()
        (self.root / "ledger" / "chief.json").write_text('{"procs": [{"pid": "1", "start": 2}]}')
        self.launched(self.cli("chief", "--report"))

    def test_a_prompt_after_double_dash_is_not_read_as_options(self):
        args = self.launched(self.cli("chief", "--report", "--", "--resume old"))
        # claude reads no option after `--`: every one cos gives comes before it, and the prompt stays last.
        end = args.index("--")
        for option in ("--session-id", "--settings", "--append-system-prompt", "--dangerously-skip-permissions",
                       "--disallowedTools=AskUserQuestion"):
            self.assertLess(args.index(option), end, option)
        self.assertEqual(args[end:], ["--", "--resume old"])
        conv = args[args.index("--session-id") + 1]
        self.assertEqual((self.recorded()["conv"], self.recorded()["args"]),
                         (conv, ["--session-id", conv, "--report", "--", "--resume old"]))

    def test_forking_the_chief_gets_its_own_session_id(self):
        args = self.launched(self.cli("chief", "--report", "--resume", "old", "--fork-session"))
        self.assertEqual(self.recorded()["conv"], args[args.index("--session-id") + 1])

    def test_the_override_starts_a_second_chief_that_holds_the_ledger_too(self):
        self.record()
        args = self.launched(self.cli("chief", "--report", env=dict(self.env, COS_CHIEF_FORCE="1")))
        self.assertIn("--session-id", args)
        self.assertEqual(self.recorded()["conv"], "old-chief")
        self.assertEqual(len(self.recorded()["procs"]), 2)

    def test_a_search_term_resume_does_not_join_without_claudes_record(self):
        self.record(conv="some words")
        self.assertEqual(self.cli("chief", "--report", "--resume", "some words").returncode, 1)

    def test_background_launches_are_refused(self):
        for flag in ("--bg", "--background"):
            result = self.cli("chief", "--report", flag)
            self.assertEqual(result.returncode, 1)
            self.assertIn("foreground", result.stderr)
        # After `--` it is the prompt's text.
        args = self.launched(self.cli("chief", "--report", "--", "--background"))
        self.assertEqual(args[args.index("--"):], ["--", "--background"])
