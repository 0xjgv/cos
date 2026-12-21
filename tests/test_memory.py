import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "cos.cli"]
sys.path.insert(0, str(ROOT))
from cos.bin.identities import lstart  # noqa: E402


class RepoTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos memory ")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        self.home, self.state, self.repo = self.tmp / "home", self.tmp / "state", self.tmp / "repo"
        self.home.mkdir()
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(["git", "-C", self.repo, "remote", "add", "origin", "git@github.com:o/r.git"], check=True)
        self.folder = self.state / "memory" / "o-r"
        self.env = {k: v for k, v in os.environ.items() if k not in ("XDG_STATE_HOME", "LEDGER_DIR", "COS_LEAD_CONFIG")}
        self.env.update(HOME=str(self.home), COS_STATE=str(self.state), PYTHONPATH=str(ROOT),
                        CLAUDE_CONFIG_DIR=str(self.home / ".claude-work"))


class MigrateTests(RepoTest):
    def old(self, config):
        """Claude Code's own memory folder for the repo in a config dir: projects/<the repo's path, each character
        but a letter or digit a dash>/memory."""
        return self.home / config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(self.repo)) / "memory"

    def write(self, folder, files):
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (folder / name).write_text(text)

    def read(self, folder):
        """Each file in folder and its text, less the lock each cos write of MEMORY.md takes."""
        return {p.name: p.read_text() for p in folder.iterdir() if p.name != ".MEMORY.md.lock"}

    def migrate(self, *args):
        return subprocess.run([*CLI, "memory", "migrate", *args], cwd=self.repo, env=self.env, capture_output=True,
                              text=True, timeout=30)

    def tree(self):
        """Every path under HOME and the state root, with its text or link target."""
        found = {}
        for top in (self.home, self.state):
            for parent, dirs, files in os.walk(top):
                for name in dirs + files:
                    p = Path(parent) / name
                    found[str(p)] = os.readlink(p) if p.is_symlink() else p.read_text() if p.is_file() else None
        return found

    def test_migrate_merges_each_accounts_folder_into_the_repos_and_links_it_there_once(self):
        claude = {"MEMORY.md": "# Memory\n- [A](a.md) — a\n- [Same](same.md) — s\n- [Clash](clash.md) — c\n",
                  "a.md": "A\n", "same.md": "S\n", "clash.md": "from claude\n"}
        work = {"MEMORY.md": "# Memory\n- [B](b.md) — b\n- [Same](same.md) — s\n- [Clash](clash.md) — c\n",
                "b.md": "B\n", "same.md": "S\n", "clash.md": "from work\n"}
        self.write(self.old(".claude"), claude)
        self.write(self.old(".claude-work"), work)
        # An earlier memory.pre-cos keeps its name; a config dir with no projects/ is no account.
        self.write(self.old(".claude").with_name("memory.pre-cos"), {"x.md": "earlier\n"})
        (self.home / ".claude-empty").mkdir()
        self.write(self.old(".claude-work.bak"), {"a.md": "stale\n"})
        done = self.migrate()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        # CLAUDE_CONFIG_DIR's account first, then each ~/.claude*: a differing file of a later one is kept beside the
        # first's, named for its config dir, and MEMORY.md takes each line it lacks, pointing at that copy.
        self.assertEqual(self.read(self.folder), {
            "MEMORY.md": "# Memory\n- [B](b.md) — b\n- [Same](same.md) — s\n- [Clash](clash.md) — c\n"
                         "- [A](a.md) — a\n- [Clash](clash.claude.md) — c\n",
            "a.md": "A\n", "b.md": "B\n", "same.md": "S\n", "clash.md": "from work\n", "clash.claude.md": "from claude\n"})
        self.assertIn(f"kept both: {self.old('.claude') / 'clash.md'} differs from {self.folder / 'clash.md'}; "
                      f"copied it as {self.folder / 'clash.claude.md'}\n", done.stdout)
        for config, files, kept in ((".claude", claude, "memory.pre-cos-2"), (".claude-work", work, "memory.pre-cos")):
            old = self.old(config)
            self.assertEqual(os.readlink(old), str(self.folder))
            self.assertEqual(self.read(old.with_name(kept)), files)
        self.assertEqual(self.read(self.old(".claude").with_name("memory.pre-cos")), {"x.md": "earlier\n"})
        self.assertEqual(self.read(self.old(".claude-work.bak")), {"a.md": "stale\n"})
        before = self.tree()
        again = self.migrate()
        self.assertEqual((again.returncode, again.stdout, again.stderr), (0, "nothing to migrate\n", ""))
        self.assertEqual(self.tree(), before)

    def test_migrate_in_a_worktree_finds_the_main_checkouts_folder(self):
        # Claude Code keys every worktree's memory by the main checkout's path.
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                        "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        tree = self.tmp / "tree"
        subprocess.run(["git", "-C", self.repo, "worktree", "add", "-q", tree], check=True)
        self.write(self.old(".claude-work"), {"a.md": "A\n"})
        done = subprocess.run([*CLI, "memory", "migrate"], cwd=tree, env=self.env, capture_output=True, text=True,
                              timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.read(self.folder), {"a.md": "A\n"})
        self.assertEqual(os.readlink(self.old(".claude-work")), str(self.folder))

    def test_a_failed_copy_exits_1_leaving_the_old_folder_and_a_link_elsewhere_is_skipped(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        self.old(".claude").parent.mkdir(parents=True)
        self.old(".claude").symlink_to(elsewhere)
        self.write(self.old(".claude-work"), {"MEMORY.md": "- [A](a.md) — a\n", "a.md": "A\n"})
        (self.old(".claude-work") / "a.md").chmod(0)
        done = self.migrate("--config", str(self.home / ".claude"), "--config", str(self.home / ".claude-work"))
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"skipped {self.old('.claude')}: a link to {elsewhere}", done.stdout)
        self.assertRegex(done.stderr, r"cos memory migrate: .*a\.md")
        self.assertEqual(os.readlink(self.old(".claude")), str(elsewhere))
        self.assertFalse(self.old(".claude-work").is_symlink())
        self.assertEqual(sorted(p.name for p in self.old(".claude-work").parent.iterdir()), ["memory"])
        # Once the file reads, a rerun finishes the job.
        (self.old(".claude-work") / "a.md").chmod(0o644)
        self.assertEqual(self.migrate().returncode, 0)
        self.assertEqual(self.read(self.folder), {"MEMORY.md": "- [A](a.md) — a\n", "a.md": "A\n"})
        self.assertEqual(os.readlink(self.old(".claude-work")), str(self.folder))

    def test_a_link_to_the_folder_spelled_in_another_case_is_no_link_elsewhere(self):
        # COS_STATE typed in another case than when the link was made names the same folder.
        self.assertEqual(self.migrate("--config", str(self.home / ".claude")).returncode, 0)
        if not (self.state.parent / self.state.name.upper()).exists():
            self.skipTest("this disk keeps case apart")
        self.old(".claude").parent.mkdir(parents=True)
        self.old(".claude").symlink_to(self.folder)
        done = subprocess.run([*CLI, "memory", "migrate", "--config", str(self.home / ".claude")], cwd=self.repo,
                              env=dict(self.env, COS_STATE=str(self.state.parent / self.state.name.upper())),
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertNotIn("skipped", done.stdout)

    def test_a_lock_migrate_cannot_take_exits_1_with_the_cause(self):
        self.folder.mkdir(parents=True)
        (self.folder / ".MEMORY.md.lock").mkdir()  # open() of a folder fails
        done = self.migrate()
        self.assertEqual(done.returncode, 1)
        self.assertTrue(done.stderr.startswith("cos memory migrate: [Errno 21]"), done.stderr)

    def test_anything_but_migrate_with_config_dirs_prints_the_usage(self):
        for args in ([], ["bogus"], ["migrate", "--config"], ["migrate", "x"]):
            done = subprocess.run([*CLI, "memory", *args], cwd=self.repo, env=self.env, capture_output=True,
                                  text=True, timeout=30)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("usage: cos memory migrate", done.stderr)


class PruneTests(RepoTest):
    INDEX = ("# Memory\n- [A](a.md) — a\n- [B](b.md) — b, unlike [A](a.md)\n- [C](./c.md) — c\n"
             '- [E](<e.md> "old") — e\n- [F](<f g.md>) — f\n- [D](d.md) — torn')

    def setUp(self):
        super().setUp()
        self.folder.mkdir(parents=True)
        for name in ("a.md", "b.md", "c.md", "d.md", "e.md", "f g.md", "ab.md"):
            (self.folder / name).write_text(name)
        (self.folder / "MEMORY.md").write_text(self.INDEX)
        stubs = self.tmp / "stubs"
        stubs.mkdir()
        (stubs / "ledger").write_text(f'#!/bin/sh\ncd "{self.tmp}"\nprintf "%s|" "$@" >>ledger.log\necho >>ledger.log\n'
                                      '[ -e ledger.fail ] && { echo "no ledger here" >&2; exit 3; }\nexit 0\n')
        (stubs / "ledger").chmod(0o755)
        self.env.update(PATH=f"{stubs}:{self.env['PATH']}")

    def prune(self, *args, **env):
        return subprocess.run([*CLI, "memory", "prune", *args], cwd=self.repo, env={**self.env, **env},
                              capture_output=True, text=True, timeout=30)

    def posts(self):
        log = self.tmp / "ledger.log"
        return log.read_text().splitlines() if log.exists() else []

    def files(self):
        return {p.name: p.read_text() for p in self.folder.iterdir() if p.is_file() and p.name != ".MEMORY.md.lock"}

    def chief(self, name, procs):
        """A ledger under the state root whose chief, in the repo, has procs ([] for none live)."""
        ledger = self.state / name
        ledger.mkdir()
        (ledger / "events.jsonl").write_text("")
        (ledger / "chief.json").write_text(json.dumps({"procs": procs or [{"pid": 1, "start": "gone"}],
                                                       "cwd": str(self.repo)}))
        return ledger

    def test_prune_removes_each_file_and_the_index_line_of_each_and_posts_why(self):
        done = self.prune("a.md", str(self.folder / "c.md"), "e.md", "a.md", "f g.md", "--why", "main changed")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout, f"removed 4 lines of {self.folder / 'MEMORY.md'}\nremoved {self.folder / 'a.md'}\n"
                                      f"removed {self.folder / 'c.md'}\nremoved {self.folder / 'e.md'}\n"
                                      f"removed {self.folder / 'f g.md'}\n")
        self.assertEqual(self.files(), {"b.md": "b.md", "d.md": "d.md", "ab.md": "ab.md",
                                        "MEMORY.md": "# Memory\n- [B](b.md) — b, unlike [A](a.md)\n- [D](d.md) — torn"},
                         "b.md's line, which only mentions a.md, ab.md and the torn last line stay; a name given "
                         "twice is pruned once")
        self.assertEqual(self.posts(), ["post|memory pruned a.md, c.md, e.md, f g.md: main changed|"])

    def test_prune_finds_the_folder_by_any_spelling_of_its_path_and_keeps_other_bytes(self):
        (self.folder / "MEMORY.md").write_bytes("- [A](a.md) — a\n- [B](b.md) — b\u2028more\r\n".encode())
        link = self.tmp / "link"
        link.symlink_to(self.folder)
        self.assertEqual(self.prune(str(link / "a.md"), "--why", "w").returncode, 0)
        self.assertNotIn("a.md", self.files())
        self.assertEqual((self.folder / "MEMORY.md").read_bytes(), "- [B](b.md) — b\u2028more\r\n".encode())

    def test_prune_refuses_a_name_that_is_no_plain_fact_file_and_changes_nothing(self):
        (self.tmp / "a.md").write_text("outside")
        (self.folder / "dir").mkdir()
        (self.folder / "link.md").symlink_to(self.folder / "b.md")
        before = self.files()
        for name in ("../a.md", str(self.tmp / "a.md"), "MEMORY.md", "dir", "link.md", "gone.md", ".", ".."):
            done = self.prune("b.md", name, "--why", "w")
            self.assertEqual(done.returncode, 1, name)
            self.assertTrue(done.stderr.startswith("cos memory prune: "), done.stderr)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.posts(), [])

    def test_prune_refuses_while_another_chief_of_the_repo_is_live(self):
        me = {"pid": os.getpid(), "start": lstart(os.getpid())}
        self.chief("cos-dead", [])
        other = self.chief("cos-other", [me])
        before = self.files()
        refused = (1, f"cos memory prune: another chief of this repo is live (cos-other pid {os.getpid()}); prune "
                      f"once it exits\n")
        done = self.prune("a.md", "--why", "w")
        self.assertEqual((done.returncode, done.stderr), refused)
        done = self.prune("a.md", "--why", "w", LEDGER_DIR=str(other))
        self.assertEqual((done.returncode, done.stderr), refused, "a caller of the ledger that is no chief")
        # A chief that only registered, with no event yet, counts too.
        (other / "events.jsonl").unlink()
        self.assertEqual(self.prune("a.md", "--why", "w").returncode, 1)
        # ps cannot be read: the chief counts as live, even the caller's own.
        stubs = self.tmp / "noread"
        stubs.mkdir()
        (stubs / "ps").write_text("#!/bin/sh\nexit 2\n")
        (stubs / "ps").chmod(0o755)
        done = self.prune("a.md", "--why", "w", COS_ROLE="chief", LEDGER_DIR=str(other),
                          PATH=f"{stubs}:{self.env['PATH']}")
        self.assertEqual((done.returncode, done.stderr), (1, "cos memory prune: another chief of this repo is live "
                                                             "(cos-dead pid unknown, cos-other pid unknown); prune once it exits\n"))
        self.assertEqual((self.files(), self.posts()), (before, []))
        # The caller's own chief is no other, but a second chief that joined its record is.
        self.assertEqual(self.prune("a.md", "--why", "w", COS_ROLE="chief", LEDGER_DIR=str(other)).returncode, 0)
        second = subprocess.Popen(["sleep", "60"])
        self.addCleanup(second.wait)
        self.addCleanup(second.kill)
        joined = {"pid": second.pid, "start": lstart(second.pid)}
        (other / "chief.json").write_text(json.dumps({"procs": [me, joined], "cwd": str(self.repo)}))
        self.assertEqual(self.prune("b.md", "--why", "w", COS_ROLE="chief", LEDGER_DIR=str(other)).returncode, 1)
        self.assertIn("b.md", self.files())

    def test_a_post_the_ledger_refuses_changes_nothing(self):
        (self.tmp / "ledger.fail").write_text("")
        done = self.prune("a.md", "--why", "w")
        self.assertEqual((done.returncode, done.stderr),
                         (1, "cos memory prune: ledger post failed, so nothing was removed: no ledger here\n"))
        self.assertEqual(self.files()["MEMORY.md"], self.INDEX)
        self.assertIn("a.md", self.files())

    def test_prune_without_a_file_or_a_reason_prints_the_usage(self):
        for args in ([], ["a.md"], ["a.md", "--why"], ["a.md", "--why", " "], ["--why", "w"],
                     ["a.md", "--why", "w", "--why", "x"]):
            done = self.prune(*args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("cos memory prune <file>... --why <reason>", done.stderr)
        self.assertIn("a.md", self.files())


class SyncTests(RepoTest):
    """Two machines, mini and air: two state roots, each naming itself in machine.json, sharing one bare remote. HOME's
    git config signs every commit with a program that fails and names no user, which no sync may depend on."""
    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True)
        self.states = {}
        for name in ("mini", "air"):
            state = self.tmp / name
            state.mkdir()
            (state / "machine.json").write_text(json.dumps({"reason": name}))
            self.states[name] = state
        # air's state root by another spelling of the same folder, as /var is /private/var on macOS.
        if str(self.tmp).startswith("/private/var/") and Path("/var").is_symlink():
            self.states["air"] = Path(str(self.states["air"])[len("/private"):])
        (self.home / ".gitconfig").write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = false\n"
                                              "[user]\n\tuseConfigOnly = true\n")
        stubs = self.tmp / "stubs"
        stubs.mkdir()
        (stubs / "ledger").write_text("#!/bin/sh\nexit 0\n")
        (stubs / "ledger").chmod(0o755)
        self.env.update(PATH=f"{stubs}:{self.env['PATH']}")
        self.env.pop("GIT_CONFIG_GLOBAL", None)

    def at(self, machine):
        return self.states[machine] / "memory" / "o-r"

    def put(self, machine, files):
        for name, text in files.items():
            path = self.at(machine) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def append(self, machine, line):
        with open(self.at(machine) / "MEMORY.md", "a") as out:
            out.write(line + "\n")

    def cos(self, machine, *args, cwd=None, **env):
        return subprocess.run([*CLI, "memory", *args], cwd=cwd or self.repo, capture_output=True, text=True,
                              timeout=60, env={**self.env, "COS_STATE": str(self.states[machine]), **env})

    def sync(self, machine, *args, **env):
        done = self.cos(machine, "sync", *args, **env)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        return done.stdout

    def notes(self, machine):
        """Each file in the machine's folder and its text, outside .git and less the lock."""
        top = self.at(machine)
        return {p.relative_to(top).as_posix(): p.read_bytes().decode() for p in sorted(top.rglob("*"))
                if p.is_file() and ".git" not in p.relative_to(top).parts and p.name != ".MEMORY.md.lock"}

    def remote_notes(self):
        git = ["git", "--git-dir", str(self.remote)]
        names = subprocess.run([*git, "ls-tree", "-r", "-z", "--name-only", "main"], capture_output=True,
                               check=True).stdout.decode().split("\0")
        return {n: subprocess.run([*git, "show", f"main:{n}"], capture_output=True, text=True, check=True).stdout
                for n in names if n}

    def clean(self, machine):
        """No conflict marker in any note, no merge in progress, nothing left to commit."""
        for name, text in self.notes(machine).items():
            self.assertNotRegex(text, r"(?m)^(<<<<<<<|=======|>>>>>>>)", f"{machine} {name}")
        self.assertFalse((self.at(machine) / ".git" / "MERGE_HEAD").exists())
        status = subprocess.run(["git", "-C", self.at(machine), "status", "--porcelain"], capture_output=True,
                                text=True, check=True, env={**self.env, "GIT_CONFIG_GLOBAL": os.devnull}).stdout
        self.assertEqual(status, "", machine)

    def lines(self, machine):
        return (self.at(machine) / "MEMORY.md").read_text().splitlines()

    def join(self):
        """mini pushes a.md and its line first; air joins it with b.md."""
        self.put("mini", {"a.md": "a from mini", "MEMORY.md": "- [A](a.md) — a\n"})
        self.sync("mini", "--remote", str(self.remote))
        self.put("air", {"b.md": "b from air", "MEMORY.md": "- [B](b.md) — b\n"})
        self.sync("air", "--remote", str(self.remote))
        self.sync("mini")

    def test_a_first_push_leaves_every_note_on_an_empty_remote_whatever_the_humans_git_config(self):
        self.put("mini", {"a.md": "a from mini", "sub/c.md": "c from mini", "MEMORY.md": "- [A](a.md) — a\n"})
        (self.at("mini") / ".MEMORY.md.lock").write_text("")
        (self.at("mini") / ".x.md.partial").write_text("in flight")
        done = self.sync("mini", "--remote", str(self.remote))
        self.assertEqual(done, f"pushed {self.at('mini')} to origin\n")
        self.assertEqual(self.remote_notes(), {"a.md": "a from mini", "sub/c.md": "c from mini",
                                               "MEMORY.md": "- [A](a.md) — a\n"})
        log = subprocess.run(["git", "--git-dir", str(self.remote), "log", "--format=%an %G?", "main"],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(log, "mini N\n", "authored by the machine's name, unsigned")
        self.assertEqual(self.sync("mini"), "up to date\n")

    def test_a_first_join_keeps_every_note_of_both_and_both_versions_of_a_shared_name(self):
        self.put("mini", {"a.md": "a from mini", "n.md": "n from mini", "same.md": "same",
                          "MEMORY.md": "# Memory\n- [S](same.md) — s\n- [A](a.md) — a\n- [N](n.md) — mini's n\n"})
        self.sync("mini", "--remote", str(self.remote))
        self.put("air", {"b.md": "b from air", "n.md": "n from air", "same.md": "same",
                         "MEMORY.md": "# Memory\n- [B](b.md) — b\n- [S](same.md) — s\n- [N](n.md) — air's n\n"})
        refused = self.cos("air", "sync")
        self.assertEqual((refused.returncode, refused.stderr), (1, f"cos memory sync: {self.at('air').resolve()} has no "
                                                                   "remote: `cos memory sync --remote <url>` gives it one\n"))
        done = self.sync("air", "--remote", str(self.remote))
        self.assertEqual(done, f"kept both: n.md differs on mini; its version is n.mini.md\n"
                               f"merged origin into {self.at('air').resolve()} and pushed it\n")
        self.assertEqual(self.sync("mini"), f"pulled origin into {self.at('mini')}\n")
        want = {"a.md": "a from mini", "b.md": "b from air", "n.md": "n from air", "n.mini.md": "n from mini",
                "same.md": "same",
                "MEMORY.md": "# Memory\n- [B](b.md) — b\n- [S](same.md) — s\n- [N](n.md) — air's n\n- [A](a.md) — a\n"
                             "- [n.mini.md](<n.mini.md>) — mini's version of n.md, kept beside it by cos memory sync\n"}
        for machine in ("mini", "air"):
            self.assertEqual(self.notes(machine), want, machine)
            self.clean(machine)
        self.assertEqual(self.remote_notes(), want)

    def test_no_source_of_the_humans_git_setup_reaches_a_local_git_call(self):
        # Beside setUp's ~/.gitconfig: the XDG config, ignore and attributes files, a system config file, and git's
        # variables that carry -c or name another index, each of which alone changes a note's bytes or fails a
        # commit. GIT_DIR is left out: it moves cos's discovery of the folder itself (profiles.repo_memory).
        xdg = self.home / ".config" / "git"
        xdg.mkdir(parents=True)
        (xdg / "config").write_text("[commit]\n\tgpgsign = true\n")
        (xdg / "ignore").write_text("scratch.md\n")
        (xdg / "attributes").write_text("* text eol=crlf\n")
        (self.tmp / "system.gitconfig").write_text("[core]\n\thooksPath = /nonexistent\n[commit]\n\tgpgsign = true\n")
        env = {"GIT_CONFIG_SYSTEM": str(self.tmp / "system.gitconfig"), "GIT_INDEX_FILE": "/nonexistent/index",
               "GIT_CONFIG_PARAMETERS": "'core.autocrlf'='true'",
               "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "true"}
        self.put("mini", {"scratch.md": "scratch on mini\n", "a.md": "a\n"})
        self.sync("mini", "--remote", str(self.remote), **env)
        self.put("air", {"scratch.md": "scratch on air\n"})
        self.assertIn("kept both: scratch.md differs on mini; its version is scratch.mini.md\n",
                      self.sync("air", "--remote", str(self.remote), **env))
        self.sync("mini", **env)
        for machine in ("mini", "air"):
            self.assertEqual(self.notes(machine), {"a.md": "a\n", "scratch.md": "scratch on air\n",
                                                   "scratch.mini.md": "scratch on mini\n",
                                                   "MEMORY.md": "- [scratch.mini.md](<scratch.mini.md>) — mini's version of scratch.md, kept beside it by cos memory sync" + "\n"}, machine)

    def test_cos_adds_its_info_lines_to_a_clone_made_by_hand_and_keeps_the_rules_there(self):
        self.join()
        subprocess.run(["git", "clone", "-q", self.remote, self.tmp / "clone"], check=True)
        (self.tmp / "clone" / ".git" / "info" / "exclude").write_text("secret.md")
        shutil.rmtree(self.at("air"))
        (self.tmp / "clone").rename(self.at("air"))
        self.put("air", {"secret.md": "never pushed", ".MEMORY.md.lock": "", ".x.md.partial": "in flight",
                         "c.md": "c"})
        self.sync("air")
        self.assertEqual((self.at("air") / ".git" / "info" / "exclude").read_text(),
                         "secret.md\n.MEMORY.md.lock\n.MEMORY.md.tmp\n.*.partial\n")
        self.assertEqual((self.at("air") / ".git" / "info" / "attributes").read_text(), "* -merge\n")
        self.assertEqual(sorted(self.remote_notes()), ["MEMORY.md", "a.md", "b.md", "c.md"])
        self.sync("air")
        self.assertEqual((self.at("air") / ".git" / "info" / "exclude").read_text().count(".*.partial"), 1)

    def test_a_new_empty_remote_gets_the_folders_notes(self):
        self.join()
        other = self.tmp / "other.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", other], check=True)
        self.assertEqual(self.sync("mini", "--remote", str(other)), f"pushed {self.at('mini')} to origin\n")
        git = ["git", "--git-dir", str(other), "ls-tree", "-r", "--name-only", "main"]
        self.assertEqual(subprocess.run(git, capture_output=True, text=True, check=True).stdout,
                         "MEMORY.md\na.md\nb.md\n")

    def test_a_plain_sync_refuses_to_join_an_unrelated_history(self):
        self.put("mini", {"a.md": "a"})
        self.sync("mini", "--remote", str(self.remote))
        self.put("air", {"b.md": "b"})
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.tmp / "other.git"], check=True)
        self.sync("air", "--remote", str(self.tmp / "other.git"))
        subprocess.run(["git", "-C", self.at("air"), "remote", "set-url", "origin", self.remote], check=True)
        done = self.cos("air", "sync")
        self.assertEqual((done.returncode, done.stderr),
                         (1, f"cos memory sync: {self.at('air').resolve()} and origin share no history: "
                             "`cos memory sync --remote <url>` joins them\n"))
        self.assertEqual(self.notes("air"), {"b.md": "b"})

    def test_a_round_trip_carries_a_note_and_keeps_the_index_lines_both_machines_appended(self):
        self.join()
        self.put("mini", {"m.md": "m from mini"})
        self.append("mini", "- [M](m.md) — m")
        self.sync("mini")
        self.put("air", {"w.md": "w from air"})
        self.append("air", "- [W](w.md) — w")
        self.sync("air")
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertEqual(self.lines(machine), ["- [B](b.md) — b", "- [A](a.md) — a", "- [W](w.md) — w",
                                                   "- [M](m.md) — m"], machine)
            self.assertEqual(self.notes(machine)["m.md"], "m from mini")
            self.assertEqual(self.notes(machine)["w.md"], "w from air")
            self.clean(machine)

    def test_a_merge_keeps_a_duplicate_line_ours_held_and_ours_other_bytes(self):
        self.join()
        with open(self.at("air") / "MEMORY.md", "ab") as out:
            out.write("- [A](a.md) — a\n- [X](x.md) — x\u2028more\r\n- [Y](y.md) — torn".encode())
        self.put("mini", {"m.md": "m"})
        self.append("mini", "- [M](m.md) — m\u2028more")
        self.sync("mini")
        self.sync("air")
        self.assertEqual((self.at("air") / "MEMORY.md").read_bytes(),
                         "- [B](b.md) — b\n- [A](a.md) — a\n- [A](a.md) — a\n- [X](x.md) — x\u2028more\r\n"
                         "- [Y](y.md) — torn\n- [M](m.md) — m\u2028more\n".encode(), "a U+2028 in mini's new line too")

    def test_a_prune_travels_even_when_the_other_machine_appended_the_next_line(self):
        self.join()
        done = self.cos("mini", "prune", "a.md", "--why", "gone")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertTrue(done.stdout.endswith(f"pushed {self.at('mini')} to origin\n"), done.stdout)
        self.put("air", {"c.md": "c from air"})
        self.append("air", "- [C](c.md) — c")
        self.sync("air")
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertNotIn("a.md", self.notes(machine))
            self.assertEqual(self.lines(machine), ["- [B](b.md) — b", "- [C](c.md) — c"], machine)
            self.clean(machine)

    def test_a_line_one_side_edits_for_a_file_the_other_prunes_goes_with_the_file(self):
        self.join()
        self.assertEqual(self.cos("mini", "prune", "a.md", "--why", "gone").returncode, 0)
        lines = (self.at("air") / "MEMORY.md").read_text().replace("— a", "— a, said better")
        (self.at("air") / "MEMORY.md").write_text(lines)
        self.sync("air")
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertEqual(self.lines(machine), ["- [B](b.md) — b"], machine)

    def test_a_file_whose_version_stays_keeps_the_index_line_of_the_side_it_came_from(self):
        self.join()
        self.put("mini", {"x.md": "x", "y.md": "y", "z.md": "z", "w.md": "w"})
        for name in "xyzw":
            self.append("mini", f"- [{name.upper()}]({name}.md) — {name}")
        self.sync("mini")
        self.sync("air")
        # mini prunes x and edits y, z and w, and z's line; air edits x, y and z, and its prune of w merges them.
        self.assertEqual(self.cos("mini", "prune", "x.md", "--why", "gone").returncode, 0)
        self.put("mini", {"y.md": "y on mini", "z.md": "z on mini", "w.md": "w on mini"})
        index = (self.at("mini") / "MEMORY.md").read_text().replace("— z", "— z, said better")
        (self.at("mini") / "MEMORY.md").write_text(index)
        self.sync("mini")
        self.put("air", {"x.md": "x on air", "y.md": "y on air", "z.md": "z on air"})
        done = self.cos("air", "prune", "w.md", "--why", "gone")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertEqual({k: v for k, v in self.notes(machine).items() if k[0] in "xyzw"},
                             {"x.md": "x on air", "w.md": "w on mini", "y.md": "y on air", "y.mini.md": "y on mini",
                              "z.md": "z on air", "z.mini.md": "z on mini"}, machine)
            self.assertEqual(self.lines(machine), ["- [B](b.md) — b", "- [A](a.md) — a", "- [X](x.md) — x",
                                                   "- [Y](y.md) — y", "- [Z](z.md) — z", "- [W](w.md) — w",
                                                   "- [y.mini.md](<y.mini.md>) — mini's version of y.md, kept beside it by cos memory sync",
                                                   "- [z.mini.md](<z.mini.md>) — mini's version of z.md, kept beside it by cos memory sync"],
                             machine)
            self.clean(machine)

    def test_a_clean_merge_gives_a_kept_file_no_line_indexes_its_line_back_and_never_a_second_one(self):
        self.join()
        self.put("mini", {"c.md": "c"})
        self.append("mini", "- [C](c.md) — c")
        self.sync("mini")
        self.sync("air")
        # mini drops a's line and keeps a.md, and edits c's line; air edits a.md and c.md. No path conflicts.
        index = (self.at("mini") / "MEMORY.md").read_text().replace("- [A](a.md) — a\n", "").replace("— c", "— c2")
        (self.at("mini") / "MEMORY.md").write_text(index)
        self.sync("mini")
        self.put("air", {"a.md": "a on air", "c.md": "c on air"})
        self.sync("air")
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertEqual(self.lines(machine), ["- [B](b.md) — b", "- [A](a.md) — a", "- [C](c.md) — c2"], machine)
            self.assertEqual((self.notes(machine)["a.md"], self.notes(machine)["c.md"]), ("a on air", "c on air"))
            self.clean(machine)

    def test_a_note_edited_on_both_keeps_both_versions_and_names_them(self):
        self.join()
        self.put("mini", {"a.md": "a, as mini has it"})
        self.sync("mini")
        self.put("air", {"a.md": "a, as air has it"})
        done = self.sync("air")
        self.assertEqual(done, f"kept both: a.md differs on mini; its version is a.mini.md\n"
                               f"merged origin into {self.at('air').resolve()} and pushed it\n")
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertEqual({k: v for k, v in self.notes(machine).items() if k.startswith("a.")},
                             {"a.md": "a, as air has it", "a.mini.md": "a, as mini has it"}, machine)
            self.assertEqual(self.lines(machine), ["- [B](b.md) — b", "- [A](a.md) — a",
                                                   "- [a.mini.md](<a.mini.md>) — mini's version of a.md, kept beside it by cos memory sync"], machine)
            self.clean(machine)

    def test_a_folder_holding_a_linked_note_does_not_sync_until_the_link_is_gone(self):
        self.join()
        outside = self.tmp / "outside.md"
        outside.write_text("outside\n")
        (self.at("mini") / "l.md").symlink_to(outside)
        self.append("mini", "- [L](l.md) — l")
        before = self.remote_notes()
        refused = self.cos("mini", "sync")
        self.assertEqual((refused.returncode, refused.stdout, refused.stderr),
                         (1, "", f"cos memory sync: l.md in {self.at('mini').resolve()} is no regular file, and a "
                                 "folder syncs regular files alone: it syncs once that is gone\n"))
        self.assertEqual(self.remote_notes(), before)
        self.assertEqual(outside.read_text(), "outside\n")
        (self.at("mini") / "l.md").unlink()
        self.sync("mini")
        self.assertIn("- [L](l.md) — l\n", self.remote_notes()["MEMORY.md"])

    def test_a_linked_index_on_the_remote_stops_a_sync_before_it_changes_anything(self):
        # A clone no cos made pushes MEMORY.md as a link.
        self.join()
        clone = self.tmp / "clone"
        subprocess.run(["git", "clone", "-q", self.remote, clone], check=True, env=self.env)
        (clone / "MEMORY.md").unlink()
        (clone / "MEMORY.md").symlink_to("../index.md")
        for args in (["add", "-A"], ["-c", "user.name=x", "-c", "user.email=x@y", "-c", "commit.gpgsign=false",
                                     "commit", "-qm", "link"], ["push", "-q", "origin", "HEAD:main"]):
            subprocess.run(["git", "-C", clone, *args], check=True, env=self.env)
        self.put("mini", {"c.md": "c"})
        before = self.notes("mini")
        refused = self.cos("mini", "sync")
        self.assertEqual((refused.returncode, refused.stderr),
                         (1, "cos memory sync: MEMORY.md in origin is no regular file, and a folder syncs regular "
                             "files alone: it syncs once that is gone\n"))
        self.assertEqual(self.notes("mini"), before)
        self.assertFalse((self.at("mini") / "MEMORY.md").is_symlink())

    def test_a_label_from_the_remote_is_reduced_before_it_names_a_file(self):
        self.join()
        # A commit on the remote that no cos made, by an author whose name is no file name.
        clone = self.tmp / "clone"
        subprocess.run(["git", "clone", "-q", self.remote, clone], check=True)
        (clone / "a.md").write_text("a, from a clone")
        subprocess.run(["git", "-C", clone, "-c", "user.name=a/b\u001b[2J", "-c", "user.email=x@y", "-c",
                        "commit.gpgsign=false", "commit", "-qam", "edit"], check=True)
        subprocess.run(["git", "-C", clone, "push", "-q", "origin", "main"], check=True)
        self.put("air", {"a.md": "a, as air has it"})
        self.assertIn("kept both: a.md differs on ab2J; its version is a.ab2J.md\n", self.sync("air"))
        self.assertEqual(self.notes("air")["a.ab2J.md"], "a, from a clone")

    def test_an_index_line_edited_on_one_machine_replaces_the_old_one_on_both(self):
        self.join()
        lines = (self.at("mini") / "MEMORY.md").read_text().replace("— a", "— a, said better")
        (self.at("mini") / "MEMORY.md").write_text(lines)
        self.sync("mini")
        self.append("air", "- [C](c.md) — c")
        self.put("air", {"c.md": "c"})
        self.sync("air")
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertEqual(self.lines(machine), ["- [B](b.md) — b", "- [C](c.md) — c",
                                                   "- [A](a.md) — a, said better"], machine)

    def test_a_rule_after_cos_that_lets_git_merge_text_leaves_no_conflict_marker(self):
        self.join()
        with open(self.at("air") / ".git" / "info" / "attributes", "a") as out:
            out.write("*.md merge\n")
        self.put("mini", {"a.md": "a, as mini has it"})
        self.sync("mini")
        self.put("air", {"a.md": "a, as air has it"})
        self.sync("air")
        self.assertEqual({k: v for k, v in self.notes("air").items() if k.startswith("a.")},
                         {"a.md": "a, as air has it", "a.mini.md": "a, as mini has it"})
        self.clean("air")

    def test_a_name_git_quotes_keeps_its_bytes_and_prints_escaped(self):
        self.join()
        name, copy = "q\nx\x1b[2J\u202e\u00e9.md", "q\nx\x1b[2J\u202e\u00e9.mini.md"
        (self.at("mini") / name).write_text("q from mini")
        self.sync("mini")
        (self.at("air") / name).write_text("q from air")
        self.assertIn(f"kept both: {json.dumps(name)} differs on mini; its version is {json.dumps(copy)}\n",
                      self.sync("air"))
        self.sync("mini")
        for machine in ("mini", "air"):
            self.assertEqual((self.notes(machine)[name], self.notes(machine)[copy]), ("q from air", "q from mini"))
            self.clean(machine)

    def test_a_failure_exits_1_with_gits_cause_and_leaves_the_files_as_they_were(self):
        self.join()
        self.put("air", {"w.md": "w"})
        self.sync("air")
        self.put("mini", {"m.md": "m"})
        before = self.notes("mini")
        self.remote.rename(self.tmp / "away.git")
        done = self.cos("mini", "sync")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stderr, r"^cos memory sync: git fetch failed: fatal: '[^']*remote\.git' does not appear "
                                      r"to be a git repository; .*\n$")
        self.assertEqual(self.notes("mini"), before)
        (self.tmp / "away.git").rename(self.remote)
        # The remote refuses the push of a merge: the folder never saw it.
        subprocess.run(["git", "--git-dir", self.remote, "config", "receive.maxInputSize", "1"], check=True)
        done = self.cos("mini", "sync")
        self.assertEqual(done.returncode, 1)
        self.assertTrue(done.stderr.startswith("cos memory sync: git push failed: "), done.stderr)
        self.assertEqual(self.notes("mini"), before)
        self.assertNotIn("w.md", self.notes("mini"))
        self.assertFalse((self.at("mini") / ".git" / "MERGE_HEAD").exists())
        subprocess.run(["git", "--git-dir", self.remote, "config", "--unset", "receive.maxInputSize"], check=True)
        self.assertIn("merged origin", self.sync("mini"))
        self.assertEqual(self.notes("mini")["w.md"], "w")

    def test_a_sync_with_no_git_on_path_exits_1_with_the_cause(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertEqual(self.cos("mini", "sync", "--remote", str(self.remote), cwd=plain).returncode, 0)
        folder = self.states["mini"] / "memory" / "cos-plain"
        (folder / "n.md").write_text("n")
        nogit = self.tmp / "nogit"
        nogit.mkdir()
        for tool in ("ledger",):
            (nogit / tool).symlink_to(self.tmp / "stubs" / tool)
        done = self.cos("mini", "sync", cwd=plain, PATH=str(nogit))
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stderr, r"^cos memory sync: git \w+: \[Errno 2\] No such file or directory: 'git'\n$")
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name != ".git"), [".MEMORY.md.lock", "n.md"])

    def test_two_syncs_of_one_folder_take_turns_on_the_lock(self):
        self.join()
        self.put("mini", {"m.md": "m"})
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl, sys, time\n"
                                   f"f = open({str(self.at('mini') / '.MEMORY.md.lock')!r}, 'a')\n"
                                   "fcntl.flock(f, fcntl.LOCK_EX)\nprint('held', flush=True)\ntime.sleep(2)\n"],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.assertEqual(holder.stdout.readline(), "held\n")
        started = time.monotonic()
        self.assertEqual(self.sync("mini"), f"pushed {self.at('mini')} to origin\n")
        self.assertGreater(time.monotonic() - started, 1.5, "it waited for the holder")
        holder.stdout.close()

    def test_if_changed_pushes_an_unsynced_note_and_with_none_makes_no_network_call(self):
        self.join()
        self.put("mini", {"m.md": "m"})
        self.assertEqual(self.sync("mini", "--if-changed"), f"pushed {self.at('mini')} to origin\n")
        self.assertEqual(self.remote_notes()["m.md"], "m")
        self.remote.rename(self.tmp / "away.git")
        self.assertEqual(self.sync("mini", "--if-changed"), "", "no fetch: the remote is gone and nothing failed")

    def test_a_folder_with_no_origin_runs_no_git_that_writes_and_prints_nothing_new(self):
        self.put("mini", {"a.md": "a", "b.md": "b", "MEMORY.md": "- [A](a.md) — a\n- [B](b.md) — b\n"})
        done = self.cos("mini", "prune", "a.md", "--why", "w")
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (0, f"removed 1 lines of {self.at('mini') / 'MEMORY.md'}\nremoved {self.at('mini') / 'a.md'}\n",
                          ""))
        self.assertFalse((self.at("mini") / ".git").exists())
        # A git repo with no origin: still nothing committed.
        subprocess.run(["git", "init", "-q", self.at("mini")], check=True)
        done = self.cos("mini", "prune", "b.md", "--why", "w")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.count("\n"), 2)
        head = subprocess.run(["git", "-C", self.at("mini"), "rev-parse", "-q", "--verify", "HEAD"],
                              capture_output=True, text=True)
        self.assertEqual(head.returncode, 1, "no commit")
        done = self.cos("mini", "migrate", "--config", str(self.home / ".claude-none"))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "nothing to migrate\n", ""))

    def test_a_prune_whose_sync_fails_warns_and_exits_0(self):
        self.join()
        self.remote.rename(self.tmp / "away.git")
        done = self.cos("mini", "prune", "a.md", "--why", "w")
        self.assertEqual(done.returncode, 0)
        self.assertRegex(done.stderr, r"^cos memory prune: warning: not synced: git fetch failed: .*; the next sync "
                                      r"pushes it\n$")
        self.assertNotIn("a.md", self.notes("mini"))
        (self.tmp / "away.git").rename(self.remote)
        self.assertEqual(self.sync("mini"), f"pushed {self.at('mini')} to origin\n")
        self.assertNotIn("a.md", self.remote_notes())

    def test_sync_takes_no_other_arguments(self):
        for args in (["--remote"], ["--remote", ""], ["--if-changed", "--remote", "x"], ["x"]):
            done = self.cos("mini", "sync", *args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("cos memory sync [--remote <url> | --if-changed]", done.stderr)


def draw(rnd):
    """One generated merge of MEMORY.md: (base files, base lines, [(ours files, lines), (theirs files, lines)]), files
    as {name: version}. The index holds a heading, a URL, an absolute link and a line that mentions a second note after
    its own; each side prunes, edits (sometimes alike), re-lines, drops or doubles lines and adds notes. Some draws
    are a first join (no base, the same lines on both), hold a retired copy n0.mini.md that one side prunes while both
    edit n0.md, hold a copy n0.mini.md whose bytes theirs' new n0.md matches, so the merge reuses it, or have ours
    unindex a note both edit."""
    files = {f"n{i}.md": 0 for i in range(rnd.randint(1, 8))}
    lines = ["# Memory", "- [S](https://example.com/search?q=n0.md) — search", "- [Abs](/etc/n1.md) — abs"]
    for name in files:
        lines += [f"- [{name}]({name}) — {name}"] * rnd.choice((1, 1, 1, 2))
        if rnd.random() < 0.2:
            lines.append(f"- [{name}]({name}) — {name}, again, unlike [x](n0.md)")
    case, pruner = rnd.choice(("plain", "plain", "join", "retired", "reused", "unindexed")), rnd.choice(("ours", "theirs"))
    if case == "reused":
        files["n0.mini.md"] = "kept"
        if rnd.random() < 0.7:
            lines.append("- [n0.mini.md](n0.mini.md) — n0, as mini had it")
    if case == "retired":
        files["n0.mini.md"] = 0
        lines.append("- [n0.mini.md](n0.mini.md) — retired")
    sides = []
    for label in ("ours", "theirs"):
        have, text = dict(files), list(lines)
        if case == "join":
            have = {name: label for name in have}
        if case == "retired":
            have["n0.md"] = label
            if label == pruner:
                del have["n0.mini.md"]
                text = [line for line in text if "](n0.mini.md)" not in line]
        if case == "reused":
            have["n0.md"] = "kept" if label == "theirs" else label
        if case == "unindexed":
            have["n0.md"] = label
            if label == "ours":
                text = [line for line in text if "](n0.md)" not in line]
        for step in range(rnd.randint(0, 5)):
            op, name = rnd.choice(("prune", "edit", "reline", "drop", "double", "add", "same")), rnd.choice(
                sorted(have) or ["n0.md"])
            mine = [i for i, line in enumerate(text) if f"]({name})" in line]
            if op == "prune" and name in have:
                del have[name]
                text = [line for line in text if f"]({name})" not in line]
            elif op == "edit" and name in have:
                have[name] = f"{label}{step}"
            elif op == "same" and name in have:
                have[name] = "same"
            elif op == "reline" and mine:
                text[rnd.choice(mine)] = f"- [{name}]({name}) — {name} as {label} says"
            elif op == "drop" and mine:
                del text[rnd.choice(mine)]
            elif op == "double" and mine:
                i = rnd.choice(mine)
                text.insert(i, text[i])
            elif op == "add":
                new = f"{label}{step}.md"
                have[new] = 0
                text.append(f"- [{new}]({new}) — new on {label}")
        sides.append((have, text))
    return ({}, []) if case == "join" else (files, lines), sides


def merge_files(base, ours, theirs):
    """git's merge tree of the fact paths, with cos's rule for a path both changed: (the tree, {path: its copy, named
    as place names it, the first name free in the tree or holding theirs' version})."""
    tree, both = {}, []
    for name in set(base) | set(ours) | set(theirs):
        b, o, t = base.get(name), ours.get(name), theirs.get(name)
        if o is not None and t is not None and b not in (o, t) and o != t:
            both.append(name)
        kept = t if b == o else o if b == t or o == t else o if o is not None else t
        if kept is not None:
            tree[name] = kept
    copies = {}
    for name in sorted(both):
        copies[name] = next(c for c in (name.replace(".md", f".mini{n}.md") for n in ("", "-2", "-3"))
                            if tree.get(c, theirs[name]) == theirs[name] and c not in copies.values())
    return set(tree), copies


def check_draws(seed, count, dirs=("",)):
    """Draw count merges from seed, one index in each of dirs (prefixes of one tree: "" is a chief's folder, else
    each a teammate's memory/ in a teammates root), merge them together through memory.indexes, and check each
    dir's against the promises of index() and the copy lines merged adds; returns the count checked."""
    import random
    from unittest import mock
    from cos.memory import CHIEF, copy_line, indexes
    from cos.teammate import SYNC
    kind = CHIEF if dirs == ("",) else SYNC
    rnd = random.Random(seed)
    for n in range(count):
        drawn, facts, texts, renamed = {}, (set(), set(), set(), set()), {}, {}
        for d in dirs:
            (files, lines), ((ours, o), (theirs, t)) = draw(rnd)
            tree, copies = merge_files(files, ours, theirs)
            drawn[d] = (files, lines, ours, o, theirs, t, tree, copies)
            for i, (side, text) in enumerate(((files, lines), (ours, o), (theirs, t), (tree, None))):
                facts[i].update({d + name for name in side} | ({d + "MEMORY.md"} if i or lines else set()))
                if text is not None:
                    texts[i, d + "MEMORY.md"] = ("\n".join(text) + "\n" if text else "").encode()
            renamed.update({d + name: d + copy for name, copy in copies.items()})
        with mock.patch("os.stat", side_effect=AssertionError("stat")), \
                mock.patch("os.lstat", side_effect=AssertionError("lstat")):
            merged = indexes(facts, lambda i, path: texts[i, path], renamed, "mini", kind)
        assert sorted(merged) == sorted(dirs), f"indexes merged {sorted(merged)}, not {sorted(dirs)}"
        for d, (files, lines, ours, o, theirs, t, tree, copies) in drawn.items():
            check_draw(f"draw {n} of seed {seed} in {d or 'the top'}", files, lines, ours, o, theirs, t, tree,
                       copies, merged[d].decode().splitlines(), {copy: copy_line(name, copy, "mini", kind.verb)
                                                                 for name, copy in copies.items()})
    return count


def check_draw(at, files, lines, ours, o, theirs, t, tree, copies, out, cos):
    """One drawn index merged (out) against the promises of index() and the copy lines (cos) merged adds."""
    from cos.memory import entry
    facts = (set(files), set(ours), set(theirs), tree)
    where = f"{at}: base {files} {lines}, ours {ours} {o}, theirs {theirs} {t} -> {out}"
    known = set().union(*facts)
    for line in out:
        assert line in o or line in t or line in cos.values(), f"a line was rewritten: {line!r}; {where}"
        assert entry(line) not in known - tree - set(copies.values()), \
            f"a line names a file the result lacks: {line!r}; {where}"
    for copy in copies.values():
        mine = [x for x in out if entry(x) == copy]
        assert mine == [cos[copy]] if cos[copy] in out else mine and all(x in o or x in t for x in mine), \
            f"{copy} has not exactly one line of cos's, nor only the lines a side held; {where}"
    for name in tree:
        told = any(entry(line) == name for line in o) or name not in copies and any(
            entry(line) == name for line in t)
        assert not told or any(entry(line) == name for line in out), f"{name} lost its line; {where}"
    kept = [line for line in o if line in out]
    assert out[:len(kept)] == kept, f"ours' lines moved; {where}"
    for line in set(o):
        assert out.count(line) in (0, o.count(line)), f"{line!r} lost a copy; {where}"
    for line in set(lines) & set(out):
        assert out.count(line) <= max(o.count(line), 1), f"{line!r} doubled; {where}"
        assert line in o or entry(line) in tree and [entry(x) for x in out].count(entry(line)) == 1, \
            f"{line!r}, which ours removed, came back beside another line of its file; {where}"
    for name in copies:
        assert all(line in o for line in out if entry(line) == name), f"{name} got theirs' line; {where}"


class IndexDrawTests(unittest.TestCase):
    """index(), MEMORY.md's line merge, on generated merges (check_draws), and its speed on 5,000 notes. A larger
    draw by hand: python3.13 -c 'import tests.test_memory as t; print(t.check_draws(<seed>, <count>))', with a third
    argument ("alice/memory/", "bob/memory/") for a teammates root's."""
    def test_generated_merges_keep_every_promise(self):
        self.assertEqual(check_draws(8921, 2000), 2000)

    def test_generated_merges_of_two_teammates_indexes_in_one_tree_keep_every_promise_in_each(self):
        # Two draws at once, each a teammate's memory/ with the same file names and its own lines and versions, so
        # a fact, a line or a copy that crosses from one dir to the other breaks a promise of one of them.
        self.assertEqual(check_draws(4417, 2000, ("alice/memory/", "bob/memory/")), 2000)

    def test_5000_notes_merge_in_under_2_s(self):
        from cos.memory import index
        names = [f"n{i}.md" for i in range(5000)]
        base = "".join(f"- [{n}]({n}) — {n}\n" for n in names)
        ours = base.replace("— n7.md\n", "— n7, said again\n") + "- [m](m.md) — m\n"
        # theirs drops every line, so each of ours' is weighed against the files no other line indexes
        theirs = "- [t](t.md) — t\n"
        facts = (set(names), set(names) | {"m.md"}, set(names) | {"t.md"}, set(names) | {"m.md", "t.md"})
        started = time.monotonic()
        out = index(base.encode(), ours.encode(), theirs.encode(), facts, {"n3.md"}).decode()
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(out, ours + "- [t](t.md) — t\n", "every note stays, so its line does")


if __name__ == "__main__":
    unittest.main()
