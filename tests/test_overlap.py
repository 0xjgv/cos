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
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))
import overlap  # noqa: E402
GIT = ("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")
# The fixture's git, and cos overlap, run in the folder they name, whatever git the caller's environment sets, and
# read no global or system config.
GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
GIT_ENV.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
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
        cls.env = {k: v for k, v in GIT_ENV.items() if k not in ("LEDGER_DIR", "LEDGER_AS", "XDG_STATE_HOME")}
        cls.env.update(PATH=f"{t / 'bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"))

        repo = cls.repo = t / "my repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        # As in a repo whose worktrees live in it: main's commits never take them in.
        (repo / ".git" / "info" / "exclude").write_text(".worktrees/\n")
        commit(repo, {"README.md": "r\n", "src/a.py": "a\n", "docs/guide.md": "g\n", "M.md": "m\n", "C.md": "c\n",
                      "E.md": "e\n", "X.md": "x\n", "D.md": "d\n", "S.md": "s\n"}, "init")
        # origin/HEAD names the default branch, which local main runs ahead of once main moves below.
        git(t, "clone", "-q", "--bare", str(repo), str(t / "origin.git"))
        git(repo, "remote", "add", "origin", str(t / "origin.git"))
        git(repo, "fetch", "-q", "origin")
        git(repo, "remote", "set-head", "origin", "main")
        cls.ledger = cls.make_ledger("cos-r", repo)
        cls.wt = {}

        def worktree(name, branch, files=None, orphan=False):
            where = cls.wt[name] = repo / ".worktrees" / name
            if orphan:
                # As `git worktree add --orphan` would, on a git older than 2.42 too.
                git(repo, "worktree", "add", "-q", "--detach", str(where))
                git(where, "checkout", "-q", "--orphan", branch)
                git(where, "rm", "-rfq", ".")
            else:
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
        # One whose folder stays but whose link to the repo is gone, which git marks prunable: git in that folder reads
        # the main checkout.
        (worktree("unlinked", "unlinked", {"unlinked.md": "u\n"}) / ".git").unlink()
        del cls.wt["stale"], cls.wt["pruned"], cls.wt["unlinked"]
        # A branch with no history in common with main, checked out: every file of its tip is its own.
        worktree("orphan", "orphan", {"orphan.md": "o\n"}, orphan=True)
        # A checkout of its own branch that a task's worktree field names though the task records another branch.
        (worktree("borrowed", "borrowed") / "borrowed.md").write_text("b\n")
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
        # A task whose worktree field names a folder of the main checkout, which is no worktree of the repo.
        task("plain", worktree=repo / "src")
        task("misled", branch="feat/misled", worktree=cls.wt["borrowed"])
        # main moves on, then the merging lead merges it: M.md comes in clean, D.md goes, C.md conflicts with the
        # lead's own, and once the merge stops the lead edits E.md, stages an exec bit on mode.md, and stages its own
        # staged.md before putting main's bytes back on disk.
        git(repo, "rm", "-q", "D.md")
        commit(repo, {"M.md": "m-main\n", "C.md": "c-main\n", "E.md": "e-main\n", "mode.md": "b\n",
                      "staged.md": "s-main\n"}, "main moves")
        cls.merge = subprocess.run([*GIT, "-C", str(merging), "merge", "main"], capture_output=True, text=True,
                                   env=GIT_ENV)
        (merging / "E.md").write_text("e-lead\n")
        (merging / "mode.md").chmod(0o755)
        (merging / "staged.md").write_text("s-lead\n")
        git(merging, "add", "mode.md", "staged.md")
        (merging / "staged.md").write_text("s-main\n")
        # The main checkout holds an edit no task's worktree does.
        (repo / "S.md").write_text("s2\n")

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
        self.assertIn("D  D.md", status.splitlines())
        self.assertLines(self.overlap("M.md", "D.md", "C.md"), 1, ["merging: C.md (committed, uncommitted)"])
        self.assertLines(self.overlap("E.md"), 1, ["merging: E.md (uncommitted)"])

    def test_a_merging_worktree_reports_an_incoming_file_whose_staged_mode_or_content_is_its_own(self):
        # Both files hold main's bytes on disk; the index holds the lead's exec bit on one and the lead's content in
        # the other.
        where = self.wt["merging"]
        self.assertEqual(git(where, "show", "MERGE_HEAD:staged.md"), (where / "staged.md").read_text())
        self.assertLines(self.overlap("mode.md", "staged.md"), 1,
                         ["merging: mode.md (uncommitted), staged.md (uncommitted)"])

    def test_a_merge_bringing_in_names_git_quotes_or_reads_as_pathspec_magic_still_reads(self):
        repo = self.tmp / "quoting repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, {"README.md": "q\n"}, "init")
        ledger = self.make_ledger("cos-quoting", repo)
        lead = repo / ".worktrees" / "lead"
        git(repo, "worktree", "add", "-q", "-b", "lead", str(lead))
        commit(lead, {"lead.md": "l\n"}, "lead")
        commit(repo, {'"quoted.md': "q\n", ":(bad)x.md": "b\n"}, "main moves")
        git(lead, "merge", "-q", "--no-ff", "--no-commit", "main")
        self.ledger_run("new", "--lead", "lead", "--", "lead", "Task lead", ledger=ledger)
        self.ledger_run("set", "lead", f"repo={repo}", "branch=lead", f"worktree={lead}", ledger=ledger)
        for paths in ("unrelated.md",), ('"quoted.md', ":(bad)x.md"):
            self.assertLines(self.overlap("--repo", str(repo), *paths), 0, [])

    def test_a_file_only_touched_is_no_uncommitted_file_and_its_index_stays(self):
        where = self.wt["comm"]
        index = Path(git(where, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())
        os.utime(where / "M.md", (1e9, 1e9))
        # Its stat no longer matches the index, so a diff that refreshes nothing names it.
        self.assertEqual(git(where, "-c", "diff.autoRefreshIndex=false", "diff", "--name-only", "HEAD"), "M.md\n")
        before = index.read_bytes()
        self.assertLines(self.overlap("M.md"), 0, [])
        self.assertEqual(index.read_bytes(), before)

    def test_a_task_worktree_that_is_no_worktree_of_the_repo_gives_nothing(self):
        self.assertIn(" M S.md", git(self.repo, "status", "--porcelain").splitlines())
        self.assertLines(self.overlap("S.md"), 0, [])

    def test_a_task_reads_only_a_worktree_on_its_branch_and_none_git_marks_prunable(self):
        # misled records branch feat/misled and names borrowed's checkout: that checkout is other, not misled's.
        self.assertLines(self.overlap("borrowed.md"), 1,
                         [f"other: borrowed at {self.wt['borrowed']}: borrowed.md (uncommitted)"])
        # unlinked's folder is there, but git marks it prunable, and git in it reads the main checkout's S.md.
        unlinked = self.repo / ".worktrees" / "unlinked"
        self.assertIn("prunable", git(self.repo, "worktree", "list", "--porcelain"))
        self.assertEqual(git(unlinked, "rev-parse", "--show-toplevel").strip(), str(self.repo))
        self.assertLines(self.overlap("unlinked.md", "S.md"), 0, [])

    def test_a_branch_with_no_history_in_common_with_main_gives_every_file_of_its_tip(self):
        self.assertEqual(git(self.repo, "merge-base", "main", "orphan", check=False), "")
        self.assertLines(self.overlap("orphan.md"), 1, [f"other: orphan at {self.wt['orphan']}: orphan.md (committed)"])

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
        # A caller's git context, a hook's say, names the other repo: the ledger and the work are still --repo's.
        context = dict(self.env, GIT_DIR=str(self.other / ".git"), GIT_WORK_TREE=str(self.other),
                       GIT_INDEX_FILE=str(self.other / ".git" / "index"), GIT_CEILING_DIRECTORIES=str(self.tmp))
        self.assertLines(self.overlap("--repo", str(self.repo), "README.md", cwd=self.tmp, env=context), 1, want)
        # So does config the caller passes on (git -c in a hook's environment), here one that hides untracked files.
        (self.tmp / "everything").write_text("*\n")
        hidden = dict(self.env, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.excludesfile",
                      GIT_CONFIG_VALUE_0=str(self.tmp / "everything"))
        self.assertEqual(subprocess.run([*GIT, "-C", str(self.wt["dirty"]), "status", "--porcelain"], env=hidden,
                                        capture_output=True, text=True).stdout, " M README.md\n")
        self.assertLines(self.overlap("notes", env=hidden), 1, ["dirty: notes/new.txt (uncommitted)"])

    def test_a_brief_gives_its_files_and_leaves_out_its_own_task(self):
        brief = self.tmp / "brief decl.md"
        got = self.overlap("--brief", os.path.relpath(brief, self.wt["dirty"]), cwd=self.wt["dirty"])
        self.assertLines(got, 0, [])
        mine = self.tmp / "new brief.md"
        mine.write_text(BRIEF + "files: `docs/`, ./X.md\n  README.md\n")
        got = self.overlap("--brief", str(mine))
        self.assertLines(got, 1, ["all: X.md (declared, committed, uncommitted)", "decl: docs (declared)",
                                  "dirty: README.md (uncommitted)", *self.readme_others()])

    def test_a_fenced_block_under_the_files_line_adds_nothing(self):
        brief = self.tmp / "fenced brief.md"
        brief.write_text(BRIEF + "files: real.md\n  ```\n  README.md\n  ```\n")
        self.assertLines(self.overlap("--brief", str(brief)), 0, [])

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

    def unread(self, name):
        """A repo with a ledger of its own and a worktree on branch lost that git cannot read, its .git file broken."""
        repo = self.tmp / name
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, {"README.md": "u\n"}, "init")
        lost = repo / ".worktrees" / "lost"
        git(repo, "worktree", "add", "-q", "-b", "lost", str(lost))
        (lost / ".git").write_text("gitdir: /nonexistent\n")
        return repo, self.make_ledger(f"cos-{name.replace(' ', '-')}", repo), lost

    def test_a_task_worktree_git_cannot_read_exits_2_naming_the_task(self):
        repo, ledger, lost = self.unread("unread repo")
        self.ledger_run("new", "--lead", "lost", "--", "lost", "Task lost", ledger=ledger)
        self.ledger_run("set", "lost", f"repo={repo}", "branch=lost", f"worktree={lost}", ledger=ledger)
        got = self.overlap("--repo", str(repo), "elsewhere.md")
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertTrue(got.stderr.startswith("cos overlap: task lost: git rev-parse "), got.stderr)
        self.assertIn(f" in {lost} failed: fatal: ", got.stderr)

    def test_a_worktree_no_task_names_that_git_cannot_read_is_left_out_with_a_warning(self):
        repo, ledger, lost = self.unread("skipped repo")
        worktree = repo / ".worktrees" / "edit"
        git(repo, "worktree", "add", "-q", "-b", "edit", str(worktree))
        (worktree / "README.md").write_text("e\n")
        got = self.overlap("--repo", str(repo), "README.md")
        self.assertEqual((got.returncode, got.stdout), (1, f"other: edit at {worktree}: README.md (uncommitted)\n"))
        self.assertTrue(got.stderr.startswith(f"cos overlap: cannot read worktree {lost} (lost): git rev-parse "),
                        got.stderr)
        self.assertEqual(len(got.stderr.splitlines()), 1, got.stderr)

    def test_a_shallow_clone_compares_no_branch_whose_merge_base_it_lacks(self):
        deep = self.tmp / "deep repo"
        deep.mkdir()
        git(deep, "init", "-q", "-b", "main")
        commit(deep, {"README.md": "d\n"}, "init")
        git(deep, "checkout", "-q", "-b", "peer")
        commit(deep, {"peer.py": "p\n"}, "peer")
        git(deep, "checkout", "-q", "main")
        commit(deep, {"main.md": "m\n"}, "main moves")
        shallow = self.tmp / "shallow repo"
        git(self.tmp, "clone", "-q", "--depth", "1", "--no-single-branch", deep.as_uri(), str(shallow))
        ledger = self.make_ledger("cos-shallow", shallow)
        self.ledger_run("new", "--lead", "peer", "--", "peer", "Task peer", ledger=ledger)
        self.ledger_run("set", "peer", f"repo={shallow}", "branch=peer", ledger=ledger)
        # Each tip is cut from its parents, so peer's tip holds README.md though peer never changed it.
        self.assertEqual(git(shallow, "merge-base", "origin/main", "origin/peer", check=False), "")
        self.assertIn("README.md", git(shallow, "ls-tree", "-r", "--name-only", "origin/peer"))
        got = self.overlap("--repo", str(shallow), "README.md")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "", (
            "cos overlap: branch peer has no merge base with main in this shallow clone: its commits are not "
            "compared\n")))

    def test_a_merge_that_ends_during_the_read_gives_what_the_worktree_holds_after_it(self):
        repo = self.tmp / "ending repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, {"README.md": "e\n", "own.md": "o\n"}, "init")
        lead = repo / ".worktrees" / "lead"
        git(repo, "worktree", "add", "-q", "-b", "lead", str(lead))
        commit(lead, {"lead.md": "l\n"}, "lead")
        commit(repo, {"main.md": "m\n"}, "main moves")
        git(lead, "merge", "-q", "--no-ff", "--no-commit", "main")
        (lead / "own.md").write_text("o2\n")
        real = overlap.git

        def ending(where, *args, **kwargs):
            # The lead commits its merge after the lookup saw MERGE_HEAD and before it reads the index against it.
            if args[:2] == ("diff", "--cached"):
                git(lead, "commit", "-q", "--no-edit")
            return real(where, *args, **kwargs)
        with mock.patch.dict(os.environ, GIT_ENV, clear=True), mock.patch.object(overlap, "git", ending):
            self.assertEqual(overlap.uncommitted(str(lead)), {"own.md"})
        self.assertEqual(git(lead, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False), "")

    def test_a_registered_worktree_another_repository_replaced_gives_nothing(self):
        repo = self.tmp / "swapped repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, {"README.md": "s\n"}, "init")
        ledger = self.make_ledger("cos-swapped", repo)
        for name in "swapped", "loose":
            where = repo / ".worktrees" / name
            git(repo, "worktree", "add", "-q", "-b", name, str(where))
            shutil.rmtree(where)
            where.mkdir()
            git(where, "init", "-q", "-b", "main")
            (where / "README.md").write_text("x\n")
        self.ledger_run("new", "--lead", "swapped", "--", "swapped", "Task swapped", ledger=ledger)
        self.ledger_run("set", "swapped", f"repo={repo}", "branch=swapped",
                        f"worktree={repo / '.worktrees' / 'swapped'}", ledger=ledger)
        self.assertNotIn("prunable", git(repo, "worktree", "list", "--porcelain"))
        got = self.overlap("--repo", str(repo), "README.md")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "", (
            f"cos overlap: cannot read worktree {repo / '.worktrees' / 'loose'} (loose): git there reads another "
            f"repository\n")))

    def test_a_worktree_registered_in_another_case_than_its_folder_is_still_read(self):
        repo = self.tmp / "case repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        commit(repo, {"README.md": "c\n"}, "init")
        (repo / "Peer").mkdir()
        if not (repo / "peer").exists():
            self.skipTest("this file system tells case apart")
        git(repo, "worktree", "add", "-q", "-b", "peer", "peer")
        (repo / "Peer" / "owned.py").write_text("x\n")
        self.make_ledger("cos-case", repo)
        got = self.overlap("--repo", str(repo), "owned.py")
        self.assertEqual((got.returncode, got.stderr), (1, ""))
        self.assertIn("other: peer at ", got.stdout)
        self.assertIn(": owned.py (uncommitted)", got.stdout)

    def test_the_variables_every_read_drops_hold_each_git_names_should_its_probe_fail(self):
        names = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, check=True,
                               env=GIT_ENV).stdout.split()
        self.assertLessEqual(set(names), set(overlap.CONTEXT))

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
