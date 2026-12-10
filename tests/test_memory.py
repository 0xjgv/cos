import json
import os
import re
import subprocess
import sys
import tempfile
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

if __name__ == "__main__":
    unittest.main()
