"""`cos overlap` (cos/bin/overlap.py's overlaps(), the lookup `cos start` refuses on): which open work of a repo shares
a path with a brief's files. The ledger is the real one over a temp state root; the repo, its branches and worktrees
are real git."""
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GIT = ("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")
# The fixture's git runs in the folder it names, whatever git context the caller's environment holds.
GIT_ENV = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
BRIEF = "## Goal\nShip it.\n\n## Done criteria\n- It works. proof: a test.\n\n## Open choices\n(none)\n\n## Scope\nThis repo.\n"


def git(where, *args, check=True):
    return subprocess.run([*GIT, "-C", str(where), *args], check=check, capture_output=True, text=True,
                          env=GIT_ENV).stdout


def commit(where, files, message):
    for name, text in files.items():
        path = Path(where) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", message)


class OverlapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="cos overlap ")
        cls.addClassCleanup(folder.cleanup)
        t = cls.tmp = Path(folder.name).resolve()
        (t / "bin").mkdir()
        ledger = t / "bin" / "ledger"
        ledger.write_text(f"#!/bin/sh\nPYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -c "
                          f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"\n")
        ledger.chmod(0o755)
        cls.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_DIR", "LEDGER_AS", "XDG_STATE_HOME")}
        cls.env.update(PATH=f"{t / 'bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"),
                       GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")

        repo = cls.repo = t / "my repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, {"README.md": "r\n", "src/a.py": "a\n", "docs/guide.md": "g\n", "M.md": "m\n", "C.md": "c\n",
                      "E.md": "e\n", "X.md": "x\n"}, "init")
        # origin/HEAD names the default branch, which local main runs ahead of once main moves below.
        git(t, "clone", "-q", "--bare", str(repo), str(t / "origin.git"))
        git(repo, "remote", "add", "origin", str(t / "origin.git"))
        git(repo, "fetch", "-q", "origin")
        git(repo, "remote", "set-head", "origin", "main")
        cls.ledger = cls.make_ledger("cos-r", repo)
        cls.wt = {}

        def worktree(name, branch, files=None):
            where = cls.wt[name] = repo / ".worktrees" / name
            git(repo, "worktree", "add", "-q", "-b", branch, str(where))
            if files:
                commit(where, files, name)
            return where

        def task(name, state="active", branch=None, worktree=None, brief=None, at=repo):
            cls.ledger_run("new", "--lead", name, "--", name, f"Task {name}")
            fields = [f"repo={at}"]
            if branch:
                fields.append(f"branch={branch}")
            if worktree:
                fields.append(f"worktree={worktree}")
            if brief is not None:
                path = t / f"brief {name}.md"
                path.write_text(BRIEF + brief)
                fields.append(f"brief={path}")
            cls.ledger_run("set", name, *fields)
            for step in dict.fromkeys(["active", state]):
                cls.ledger_run("set", name, f"state={step}")

        task("decl", brief="files: docs/ brand/new/\n")
        task("comm", branch="feat/comm",
             worktree=worktree("comm", "feat/comm", {"src/a.py": "a2\n", "src/b.py": "b\n"}))
        dirty = worktree("dirty", "feat/dirty")
        (dirty / "README.md").write_text("r2\n")
        (dirty / "notes").mkdir()
        (dirty / "notes" / "new.txt").write_text("n\n")
        task("dirty", state="review", branch="feat/dirty", worktree=dirty)
        every = worktree("all", "feat/all", {"X.md": "x2\n"})
        (every / "X.md").write_text("x3\n")
        task("all", state="blocked", branch="feat/all", worktree=every, brief="files: X.md\n")
        merging = worktree("merging", "feat/merging", {"C.md": "c-lead\n"})
        task("merging", branch="feat/merging", worktree=merging)
        # A branch only origin has, its local one deleted, still gives its task's commits.
        worktree("pushed", "feat/pushed", {"P.md": "p\n"})
        git(repo, "push", "-q", "origin", "feat/pushed")
        git(repo, "worktree", "remove", str(cls.wt.pop("pushed")))
        git(repo, "branch", "-q", "-D", "feat/pushed")
        task("pushed", branch="feat/pushed")
        # A task whose brief cos start --recover rewrote declares what that file does.
        task("recov", brief="files: R.md\n")
        (t / "brief recov.md.recover-1.md").write_text(BRIEF + "files: R.md\n")
        cls.ledger_run("set", "recov", f"brief={t / 'brief recov.md.recover-1.md'}")
        # Work no task names: worktrees on their own branches, which print as other, whether the branch has commits
        # main lacks (wip) or none and an edit (landed); a branch alone, and one whose worktree folder is gone, do not.
        worktree("wip", "wip", {"README.md": "r-wip\n", "wip-only.txt": "w\n"})
        (worktree("landed", "landed") / "README.md").write_text("r-landed\n")
        git(repo, "worktree", "remove", str(worktree("stale", "stale", {"README.md": "r-stale\n"})))
        shutil.rmtree(worktree("pruned", "pruned", {"README.md": "r-pruned\n"}))
        del cls.wt["stale"], cls.wt["pruned"]
        # What shares README.md but is no open task of this repo: another repo's (which names branch wip there, and
        # leaves this repo's wip worktree other), ended tasks, one that shares nothing, and one whose worktree field
        # names a checkout of the other repo, edited there.
        other = cls.other = t / "other repo"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        commit(other, {"README.md": "o\n"}, "init")
        (other / "README.md").write_text("o2\n")
        task("elsewhere", branch="wip", worktree=other, brief="files: README.md\n", at=other)
        task("finished", state="done", brief="files: README.md\n")
        task("gone", state="dropped", brief="files: README.md\n")
        task("apart", brief="files: lib/\n")
        task("astray", branch="feat/astray", worktree=other)
        # main moves on, then the merging lead merges it: M.md comes in clean, C.md conflicts with the lead's own, and
        # the lead edits E.md once the merge stops.
        commit(repo, {"M.md": "m-main\n", "C.md": "c-main\n", "E.md": "e-main\n"}, "main moves")
        cls.merge = subprocess.run([*GIT, "-C", str(merging), "merge", "main"], capture_output=True, text=True,
                                   env=GIT_ENV)
        (merging / "E.md").write_text("e-lead\n")

    @classmethod
    def make_ledger(cls, name, cwd):
        where = cls.tmp / "state" / name
        where.mkdir(parents=True)
        (where / "events.jsonl").write_text("")
        (where / "chief.json").write_text(json.dumps({"cwd": str(cwd), "procs": []}))
        return where

    @classmethod
    def ledger_run(cls, *args, ledger=None):
        subprocess.run(["ledger", *args], check=True, capture_output=True,
                       env=dict(cls.env, LEDGER_DIR=str(ledger or cls.ledger)))

    def overlap(self, *args, cwd=None, env=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({['overlap', *args]!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=cwd or self.repo,
                              env=env or self.env)

    def assertLines(self, got, code, lines):
        self.assertEqual((got.returncode, got.stdout.splitlines(), got.stderr), (code, lines, ""))

    def readme_others(self):
        """The other lines every README.md query prints: landed's uncommitted edit and wip's commit."""
        return [f"other: landed at {self.wt['landed']}: README.md (uncommitted)",
                f"other: wip at {self.wt['wip']}: README.md (committed)"]

    def test_each_source_is_named_and_what_is_no_open_task_of_the_repo_prints_nothing(self):
        got = self.overlap("README.md", "src", "notes", "X.md", "P.md")
        self.assertLines(got, 1, [
            "all: X.md (declared, committed, uncommitted)",
            "comm: src/a.py (committed), src/b.py (committed)",
            "dirty: README.md (uncommitted), notes/new.txt (uncommitted)",
            "pushed: P.md (committed)", *self.readme_others()])

    def test_a_directory_covers_the_files_under_it_and_a_new_path_matches_as_text(self):
        got = self.overlap("docs/guide.md", "brand/new/thing.py", "docsx")
        self.assertLines(got, 1, ["decl: brand/new/thing.py (declared), docs/guide.md (declared)"])
        self.assertLines(self.overlap("brand/old/thing.py", "lib2/x.py"), 0, [])

    def test_a_worktree_merging_the_default_branch_reports_none_of_its_files_it_holds_as_merged(self):
        self.assertEqual(self.merge.returncode, 1, self.merge.stdout)
        # git status there names main's M.md as changed, as the prototype read it; the merge's clean file is left out,
        # while the conflicted C.md the lead committed and is resolving, and its own edit to E.md, are its.
        status = git(self.wt["merging"], "status", "--porcelain")
        self.assertIn("M  M.md", status.splitlines())
        self.assertLines(self.overlap("M.md", "C.md"), 1, ["merging: C.md (committed, uncommitted)"])
        self.assertLines(self.overlap("E.md"), 1, ["merging: E.md (uncommitted)"])

    def test_a_worktree_on_a_branch_no_task_names_is_other_and_exits_1(self):
        self.assertLines(self.overlap("wip-only.txt"), 1, [f"other: wip at {self.wt['wip']}: wip-only.txt (committed)"])
        self.assertEqual(git(self.repo, "rev-list", "main..landed"), "")
        for branch in "stale", "pruned":
            self.assertIn("README.md", git(self.repo, "diff", "--name-only", f"main...{branch}"))

    def test_the_ledger_comes_from_the_repo_whatever_ledger_dir_says(self):
        want = ["dirty: README.md (uncommitted)", *self.readme_others()]
        self.assertLines(self.overlap("README.md", cwd=self.wt["comm"] / "src"), 1, want)
        decoy = self.tmp / "state" / "cos-decoy"
        decoy.mkdir()
        (decoy / "events.jsonl").write_text("")
        self.assertLines(self.overlap("--repo", str(self.repo), "README.md", cwd=self.tmp,
                                      env=dict(self.env, LEDGER_DIR=str(decoy))), 1, want)

    def test_a_brief_gives_its_files_and_leaves_out_its_own_task(self):
        brief = self.tmp / "brief decl.md"
        got = self.overlap("--brief", os.path.relpath(brief, self.wt["dirty"]), cwd=self.wt["dirty"])
        self.assertLines(got, 0, [])
        mine = self.tmp / "new brief.md"
        mine.write_text(BRIEF + "files: `docs/`, ./X.md\n  README.md\n")
        got = self.overlap("--brief", str(mine))
        self.assertLines(got, 1, ["all: X.md (declared, committed, uncommitted)", "decl: docs (declared)",
                                  "dirty: README.md (uncommitted)", *self.readme_others()])

    def test_a_brief_leaves_out_the_task_whose_brief_recover_rewrote_from_it(self):
        self.assertLines(self.overlap("R.md"), 1, ["recov: R.md (declared)"])
        self.assertLines(self.overlap("--brief", str(self.tmp / "brief recov.md")), 0, [])

    def test_refusals_exit_2(self):
        (self.tmp / "old brief.md").write_text(BRIEF)
        plain = self.tmp / "plain"
        plain.mkdir()
        no_chief, broken = self.tmp / "no chief", self.tmp / "broken"
        for where in no_chief, broken:
            where.mkdir()
            git(where, "init", "-q", "-b", "main")
        (self.make_ledger("cos-broken", broken) / "events.jsonl").write_text("not json\n")
        usage = "usage: cos overlap [--repo <dir>] --brief <file>\n       cos overlap [--repo <dir>] <path>...\n"
        for args, err in ((), usage), (("--brief", "b.md", "x"), usage), \
                (("/etc/hosts", "../up"), "cos overlap: \"files:\" names /etc/hosts, not a path inside the repo\n"
                                          "cos overlap: \"files:\" names ../up, not a path inside the repo\n"), \
                (("--brief", str(self.tmp / "old brief.md")),
                 f"cos overlap: {self.tmp / 'old brief.md'}: \"## Scope\" has no \"files:\" line\n"), \
                (("--brief", str(self.tmp / "nope.md")),
                 f"cos overlap: {self.tmp / 'nope.md'}: No such file or directory\n"), \
                (("--repo", str(plain), "README.md"), f"cos overlap: not a git repo: {plain}\n"), \
                (("--repo", str(broken), "README.md"),
                 f"cos overlap: the board of {self.tmp / 'state' / 'cos-broken'} cannot be read\n"):
            got = self.overlap(*args)
            self.assertEqual((got.returncode, got.stdout, got.stderr), (2, "", err), args)
        got = self.overlap("--repo", str(no_chief), "README.md")
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertTrue(got.stderr.startswith(f"cos overlap: no ledger for {no_chief} on this machine"), got.stderr)
        self.assertIn("run cos overlap there", got.stderr)

    def test_a_git_read_that_fails_exits_2_naming_the_task(self):
        repo, lost = self.tmp / "unread repo", self.tmp / "not a checkout"
        repo.mkdir()
        lost.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, {"README.md": "u\n"}, "init")
        ledger = self.make_ledger("cos-unread", repo)
        self.ledger_run("new", "--lead", "lost", "--", "lost", "Task lost", ledger=ledger)
        self.ledger_run("set", "lost", f"repo={repo}", "branch=lost", f"worktree={lost}", ledger=ledger)
        got = self.overlap("--repo", str(repo), "elsewhere.md")
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertTrue(got.stderr.startswith("cos overlap: task lost: git rev-parse "), got.stderr)
        self.assertIn(f" in {lost} failed: fatal: not a git repository", got.stderr)

    def test_it_writes_nothing(self):
        def snapshot():
            files = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted((self.tmp / "state").rglob("*")) if p.is_file()}
            trees = {str(w): git(w, "status", "--porcelain", "--ignored") for w in [self.repo, *self.wt.values()]
                     if w.is_dir()}
            return files, trees, git(self.repo, "for-each-ref"), git(self.repo, "worktree", "list", "--porcelain")
        before = snapshot()
        for args in (("README.md", "src", "M.md", "C.md"), ("--brief", str(self.tmp / "brief all.md"))):
            self.assertIn(self.overlap(*args).returncode, (0, 1))
        self.assertEqual(snapshot(), before)


if __name__ == "__main__":
    unittest.main()
