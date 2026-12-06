import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COVERS = ROOT / "cos/bin/covers.py"
MARKERS = ("LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
           "ANTIGRAVITY_CONVERSATION_ID")
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


class Covers(unittest.TestCase):
    """Real git repos: a bare origin, a clone that moves main, and task a's worktree, whose PR head lives at
    refs/pull/1/head as on GitHub."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {k: v for k, v in os.environ.items() if k not in MARKERS}
        self.env.update(HOME=str(t / "home"), GIT_CONFIG_GLOBAL=str(t / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        (t / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n"
                                     "[init]\n\tdefaultBranch = main\n[advice]\n\tdetachedHead = false\n")
        self.git(t, "init", "-q", "--bare", "origin.git")
        self.git(t, "clone", "-q", "origin.git", "main")
        self.main = t / "main"
        for name in ("a.txt", "b.txt"):
            (self.main / name).write_text("".join(f"{name} line {i}\n" for i in range(1, 9)))
        self.git(self.main, "add", ".")
        self.git(self.main, "commit", "-qm", "init")
        self.git(self.main, "push", "-q", "origin", "main")
        self.head = self.task("a", 1)

    def git(self, where, *args):
        return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True,
                              env=self.env).stdout.strip()

    def covers(self, *args, env=None, cwd=None):
        return subprocess.run(["python3", str(COVERS), *args], capture_output=True, text=True, env=env or self.env,
                              cwd=cwd, timeout=120)

    def task(self, name, n):
        """Task name's worktree with one commit of its own on a.txt's first line, pushed as PR n's head."""
        wt = self.tmp / name
        self.git(self.tmp, "clone", "-q", "origin.git", name)
        self.git(wt, "checkout", "-qb", f"feat-{name}")
        self.edit(wt, "a.txt", 1, f"{name}'s change")
        return self.push(wt, n)

    def edit(self, wt, path, line, text):
        lines = (wt / path).read_text().splitlines(keepends=True)
        lines[line - 1] = text + "\n"
        (wt / path).write_text("".join(lines))
        self.git(wt, "add", path)
        self.git(wt, "commit", "-qm", f"{path}:{line}")

    def push(self, wt, n):
        self.git(wt, "push", "-qf", "origin", f"HEAD:refs/pull/{n}/head")
        return self.git(wt, "rev-parse", "HEAD")

    def base(self, path, line, text):
        """main moves: one commit on it, pushed."""
        self.edit(self.main, path, line, text)
        self.git(self.main, "push", "-q", "origin", "main")

    def merge_base(self, wt, n, resolve=None, also=None):
        """The lead merges main into its branch, resolving each conflicted path as resolve says, and, in an evil
        merge, also changing a path as also says ({path: (line, text)}); pushed as PR n's head."""
        self.git(wt, "fetch", "-q", "origin", "main")
        # Left open, conflicted or not, so an evil merge's extra change lands in the merge commit itself.
        subprocess.run(["git", "-C", str(wt), "merge", "-q", "--no-commit", "--no-ff", "origin/main"],
                       capture_output=True, env=self.env)
        for path, text in (resolve or {}).items():
            (wt / path).write_text(text)
            self.git(wt, "add", path)
        for path, (line, text) in (also or {}).items():
            lines = (wt / path).read_text().splitlines(keepends=True)
            lines[line - 1] = text + "\n"
            (wt / path).write_text("".join(lines))
            self.git(wt, "add", path)
        self.git(wt, "commit", "-q", "--no-edit")
        return self.push(wt, n)

    def plumb(self, parents, files, tree=None):
        """A commit in main's repo of parents, its tree tree's (else the first parent's) with files ({path: text, a
        100644 file, or (mode, bytes), or None to drop it}) set; plumbing alone, so a path need be no name this file
        system takes."""
        env = dict(self.env, GIT_INDEX_FILE=str(self.tmp / "plumb.index"))

        def git(*args, data=None):
            return subprocess.run(["git", "-C", str(self.main), *args], check=True, capture_output=True, env=env,
                                  input=data).stdout.decode().strip()
        git("read-tree", tree or parents[0])
        for path, text in files.items():
            if text is None:
                git("update-index", "--force-remove", path)
                continue
            mode, data = text if isinstance(text, tuple) else ("100644", text.encode())
            git("update-index", "--add", "--cacheinfo", mode, git("hash-object", "-w", "--stdin", data=data), path)
        return git("commit-tree", git("write-tree"), *(x for p in parents for x in ("-p", p)), "-m", "plumbed")

    def emptied(self, commit, parents):
        """A commit in main's repo of parents whose tree is commit's with an empty directory more, empty/, which an
        index (plumb's) never holds."""
        rows = self.git(self.main, "ls-tree", f"{commit}^{{tree}}") + f"\n040000 tree {EMPTY_TREE}\tempty\n"
        tree = subprocess.run(["git", "-C", str(self.main), "mktree"], input=rows, capture_output=True, text=True,
                              env=self.env, check=True).stdout.strip()
        return self.git(self.main, "commit-tree", tree, *(x for p in parents for x in ("-p", p)), "-m", "empty/")

    def test_covers_says_keep_or_void_from_git_alone_for_an_approved_head_and_a_later_one(self):
        # A lead's shell: agent markers, no terminal, no restate-server, no ledger; the repo is the one it runs in.
        lead = dict(self.env, CLAUDECODE="1", LEDGER_AS="a", COS_ROLE="lead", FAKE_PS_TTY="??",
                    COS_RESTATE_ADMIN="http://127.0.0.1:9", LEDGER_DIR="/nonexistent/x",
                    GIT_CEILING_DIRECTORIES=str(self.tmp))
        wt, c = self.tmp / "a", self.head

        def covers(*args, where=wt):
            r = self.covers(*args, env=lead, cwd=where)
            return r.returncode, r.stdout, r.stderr

        def keep(head, *args, where=wt, approved=c):
            self.assertEqual(covers(approved, head, *args, where=where),
                             (0, f"keep: {self.git(where, 'rev-parse', head)[:7]} keeps the approval at "
                                 f"{approved[:7]}\n", ""))

        def void(head, why, *args, where=wt, approved=c):
            self.assertEqual(covers(approved, head, *args, where=where), (1, f"void: {why}\n", ""))
        keep(c)
        self.base("b.txt", 8, "main's change")
        clean = self.merge_base(wt, 1)
        keep(clean)
        keep(clean, approved=c[:7])
        keep("HEAD", "--base", self.git(self.main, "rev-parse", "HEAD"))
        # The evil merge: it also changes a path with no conflict.
        self.base("b.txt", 7, "main's next change")
        evil = self.merge_base(wt, 1, also={"b.txt": (2, "slipped in")})
        void(evil, f"landing {evil[:7]} on origin/HEAD: b.txt is not as git merges {c[:7]} with origin/HEAD")
        self.git(wt, "checkout", "-q", "-B", "feat-a", clean)
        # A conflict beside the PR's change, resolved keeping both, keeps it; one in its own change does not.
        self.base("a.txt", 2, "main's change")
        beside = (self.tmp / "main/a.txt").read_text().replace("a.txt line 1", "a's change")
        resolved = self.merge_base(wt, 1, resolve={"a.txt": beside})
        keep(resolved)
        self.git(wt, "checkout", "-q", "-B", "feat-a", clean)
        self.base("a.txt", 1, "main's other change")
        both = (self.tmp / "main/a.txt").read_text().replace("main's other change", "both changes")
        rewritten = self.merge_base(wt, 1, resolve={"a.txt": both})
        void(rewritten, f"landing {rewritten[:7]} on origin/HEAD: a.txt conflicts where both sides change the same "
                         "lines")
        # A commit of the lead's own, even once its PR merged into the base.
        self.git(wt, "checkout", "-q", "-B", "feat-a", clean)
        self.edit(wt, "a.txt", 5, "a later change")
        own = self.push(wt, 1)
        void(own, f"its lead committed {own[:7]}")
        self.git(self.main, "fetch", "-q", "origin", "refs/pull/1/head")
        self.git(self.main, "merge", "-q", "--no-ff", "--no-edit", "-X", "ours", "FETCH_HEAD")
        self.git(self.main, "push", "-q", "origin", "main")
        self.git(wt, "fetch", "-q", "origin", "main")
        void(own, f"its lead committed {own[:7]}")
        # A replace ref in the lead's repo that dresses its own commit as a clean merge of the base changes nothing.
        fake = self.git(wt, "commit-tree", self.git(wt, "merge-tree", "--write-tree", clean, f"{clean}^2"),
                        "-p", clean, "-p", f"{clean}^2", "-m", "Merge main")
        self.git(wt, "replace", own, fake)
        void(own, f"its lead committed {own[:7]}")
        self.git(wt, "replace", "-d", own)
        # The PR's change, an insertion, kept as it was against the base but moved past a line of it: the base's
        # change, seen from the approved head, is not what the merge adds.
        x = self.plumb([self.git(self.main, "rev-parse", "HEAD")], {"f": "a\nb\n"})
        inserted, moved = self.plumb([x], {"f": "a\nP\nb\n"}), self.plumb([x], {"f": "a\nb\nM\n"})
        self.git(self.main, "update-ref", "refs/heads/m2", moved)
        honest = self.plumb([inserted, moved], {"f": "a\nP\nb\nM\n"})
        keep(honest, "--base", "m2", where=self.main, approved=inserted)
        shifted = self.plumb([inserted, moved], {"f": "a\nb\nP\nM\n"})
        void(shifted, f"landing {shifted[:7]} on m2: f is not as git merges {inserted[:7]} with m2", "--base", "m2",
             where=self.main, approved=inserted)
        # A commit the repo does not hold, as a review of a head force-pushed away.
        void(clean, f"fffffff is not in {clean[:7]}: its branch was rewritten", approved="f" * 40)
        # A base or head git cannot read, no repo here, or bad usage: 2.
        (self.tmp / "norepo").mkdir()
        for args, where in (((c, clean, "--base", "no-such-ref"), wt), ((c, "no-such-ref"), wt),
                            ((c, clean), self.tmp / "norepo"), ((c,), wt)):
            with self.subTest(args=args):
                code, out, err = covers(*args, where=where)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.strip(), args)

    def test_covers_keeps_a_merge_alone_that_is_gits_merge_and_both_sides_line_edits_where_git_conflicts(self):
        lead = dict(self.env, CLAUDECODE="1", FAKE_PS_TTY="??", GIT_CEILING_DIRECTORIES=str(self.tmp))
        root = self.git(self.main, "rev-parse", "HEAD")

        def fork(fork, pr, base):
            """The PR's head H and the base's commit M (refs/heads/m), each with its files set on a fork of main."""
            f = self.plumb([root], fork)
            h, m = self.plumb([f], pr), self.plumb([f], base)
            self.git(self.main, "update-ref", "refs/heads/m", m)
            return h, m

        def covers(h, m, files):
            """--covers' exit code and output for the PR at h and a merge of m into it, its tree h's with files set,
            what it lands on m: H for h's abbreviation."""
            c = self.plumb([h, m], files)
            r = self.covers(h, c, "--base", "m", env=lead, cwd=self.main)
            keep = f"keep: {c[:7]} keeps the approval at {h[:7]}\n"
            out = r.stdout.replace(keep, "keep\n").replace(f"void: landing {c[:7]} on m: ", "void: ")
            return r.returncode, out.replace(h[:7], "H"), r.stderr

        def conflicts(h, m):
            return subprocess.run(["git", "-C", str(self.main), "merge-tree", "--write-tree", h, m], capture_output=True,
                                  env=self.env).returncode == 1
        # The base adds a line inside an if the PR wraps in another: git's merge keeps it inside; a merge that moves
        # it one fi lower, out of the auth check, holds the same hunks once their line numbers go.
        auth = 'if [ "$authed" = 1 ]; then\nif [ "$admin" = 1 ]; then\ndrop_db\nfi\n'
        h, m = fork({"run.sh": auth + "fi\n"}, {"run.sh": 'if [ "$maintenance" = 0 ]; then\n' + auth + "fi\nfi\n"},
                    {"run.sh": auth + 'reset_password "$user"\nfi\n'})
        self.assertFalse(conflicts(h, m))
        wrapped = 'if [ "$maintenance" = 0 ]; then\n' + auth
        self.assertEqual(covers(h, m, {"run.sh": wrapped + 'reset_password "$user"\nfi\nfi\n'}), (0, "keep\n", ""))
        self.assertEqual(covers(h, m, {"run.sh": wrapped + 'fi\nreset_password "$user"\nfi\n'}),
                         (1, "void: run.sh is not as git merges H with m\n", ""))
        # The PR repeats a line the base adds another before: git puts the base's first.
        h, m = fork({"f": "a\n"}, {"f": "a\na\n"}, {"f": "b\na\n"})
        self.assertEqual(covers(h, m, {"f": "b\na\na\n"}), (0, "keep\n", ""))
        self.assertEqual(covers(h, m, {"f": "a\nb\na\n"}), (1, "void: f is not as git merges H with m\n", ""))
        # An evil merge: a path git merges cleanly changed, added or dropped.
        h, m = fork({"f": "1\n", "g": "x\n"}, {"f": "P\n"}, {"g": "y\n", "n": "new\n"})
        self.assertEqual(covers(h, m, {"g": "y\n", "n": "new\n"}), (0, "keep\n", ""))
        for files, path in (({"g": "z\n", "n": "new\n"}, "g"), ({"g": "y\n", "n": "new\n", "x": "\n"}, "x"),
                            ({"g": "y\n"}, "n")):
            with self.subTest(path=path):
                self.assertEqual(covers(h, m, files), (1, f"void: {path} is not as git merges H with m\n", ""))
        # Edits to adjacent lines, which git calls a conflict: both applied keep it, any other resolution voids.
        h, m = fork({"f": "1\n2\n3\n"}, {"f": "1\nP\n3\n"}, {"f": "1\n2\nM\n"})
        self.assertTrue(conflicts(h, m))
        self.assertEqual(covers(h, m, {"f": "1\nP\nM\n"}), (0, "keep\n", ""))
        for text in ("1\nP\n3\n", "1\n2\nM\n", "1\nM\nP\n", "1\nP\nM\n\n"):
            with self.subTest(text=text):
                self.assertEqual(covers(h, m, {"f": text}),
                                 (1, "void: f is not both sides' changes applied to their merge-base\n", ""))
        # Edits to the same line, or insertions at the same place, void however sensibly resolved.
        for pr, base, text in (("1\nP\n3\n", "1\nM\n3\n", "1\nP and M\n3\n"), ("1\nP\n3\n", "1\nM\n3\n", "1\nP\nM\n3\n"),
                               ("1\nP\n2\n3\n", "1\nM\n2\n3\n", "1\nP\nM\n2\n3\n")):
            with self.subTest(pr=pr, base=base):
                h, m = fork({"f": "1\n2\n3\n"}, {"f": pr}, {"f": base})
                self.assertTrue(conflicts(h, m))
                self.assertEqual(covers(h, m, {"f": text}),
                                 (1, "void: f conflicts where both sides change the same lines\n", ""))
        # A conflicted path whose mode one side or the merge changes, or that is not text, voids.
        shape = "void: f conflicts and is not a regular file of one mode in the merge-base, both sides and what lands\n"
        h, m = fork({"f": "1\n2\n3\n"}, {"f": ("100755", b"1\nP\n3\n")}, {"f": "1\n2\nM\n"})
        self.assertTrue(conflicts(h, m))
        for mode in ("100755", "100644"):
            with self.subTest(mode=mode):
                self.assertEqual(covers(h, m, {"f": (mode, b"1\nP\nM\n")}), (1, shape, ""))
        h, m = fork({"f": "1\n2\n3\n"}, {"f": "1\nP\n3\n"}, {"f": "1\n2\nM\n"})
        self.assertEqual(covers(h, m, {"f": ("100755", b"1\nP\nM\n")}), (1, shape, ""))
        h, m = fork({"f": ("100644", b"1\n2\n3\0\n")}, {"f": ("100644", b"1\nP\n3\0\n")}, {"f": ("100644", b"1\n2\nM\0\n")})
        self.assertTrue(conflicts(h, m))
        self.assertEqual(covers(h, m, {"f": ("100644", b"1\nP\nM\0\n")}),
                         (1, "void: f is in a conflict git reports as CONFLICT (binary)\n", ""))
        # A NUL byte past the first 8000, which git reads as text, voids by the line rule.
        nul = b"x" * 8100 + b"\0\n"
        h, m = fork({"f": ("100644", b"1\n2\n3\n" + nul)}, {"f": ("100644", b"1\nP\n3\n" + nul)},
                    {"f": ("100644", b"1\n2\nM\n" + nul)})
        self.assertTrue(conflicts(h, m))
        self.assertEqual(covers(h, m, {"f": ("100644", b"1\nP\nM\n" + nul)}),
                         (1, "void: f conflicts and is not text\n", ""))
        # A path both add, which no merge-base holds, voids.
        h, m = fork({}, {"f": "P\n"}, {"f": "M\n"})
        self.assertEqual(covers(h, m, {"f": "P\nM\n"}), (1, shape, ""))
        # Parents with two merge-bases (each merged the other's earlier commit) have no one base to merge lines from.
        f = self.plumb([root], {"f": "1\n2\n3\n4\n5\n"})
        h1, m1 = self.plumb([f], {"f": "P\n2\n3\n4\n5\n"}), self.plumb([f], {"f": "1\n2\n3\n4\nM\n"})
        both = {"f": "P\n2\n3\n4\nM\n"}
        h = self.plumb([self.plumb([h1, m1], both)], {"f": "P\nX\n3\n4\nM\n"})
        m = self.plumb([self.plumb([m1, h1], both)], {"f": "P\n2\nY\n4\nM\n"})
        self.git(self.main, "update-ref", "refs/heads/m", m)
        self.assertTrue(conflicts(h, m))
        self.assertEqual(covers(h, m, {"f": "P\nX\nY\n4\nM\n"}),
                         (1, "void: f conflicts and H and m have 2 merge-bases\n", ""))
        # A line the PR leaves with no newline at its end, and one the base adds after it: git conflicts, and the two
        # edits applied run them together into a line neither parent wrote.
        h, m = fork({"f": "old\n"}, {"f": "new"}, {"f": "old\nnext\n"})
        self.assertTrue(conflicts(h, m))
        self.assertEqual(covers(h, m, {"f": "newnext\n"}),
                         (1, "void: f conflicts where a line with no newline at its end would run into the next\n", ""))
        # The base splits a directory evenly between two others while the PR adds a file to it: git conflicts on where
        # that file goes, in no one file, and the merge is git's own tree, the file left where the PR put it.
        split = {"d/a": None, "d/b": None, "one/a": "1\n", "two/b": "2\n"}
        h, m = fork({"d/a": "1\n", "d/b": "2\n"}, {"d/c": "3\n"}, split)
        tree = subprocess.run(["git", "-C", str(self.main), "merge-tree", "--write-tree", "--name-only", "--no-messages",
                               h, m], capture_output=True, text=True, env=self.env)
        self.assertEqual((tree.returncode, tree.stdout.split()[1:]), (1, []))
        c = self.plumb([h, m], split)
        self.assertEqual(self.git(self.main, "rev-parse", f"{c}^{{tree}}"), tree.stdout.split()[0])
        unclear = "void: d is in a conflict git reports as CONFLICT(directory rename unclear split)\n"
        self.assertEqual(covers(h, m, split), (1, unclear, ""))
        # The same split beside a text conflict of its own, resolved keeping both sides: git names g alone conflicted,
        # and the split still voids.
        h, m = fork({"d/a": "1\n", "d/b": "2\n", "g": "1\n2\n3\n"}, {"d/c": "3\n", "g": "1\nP\n3\n"},
                    dict(split, g="1\n2\nM\n"))
        tree = subprocess.run(["git", "-C", str(self.main), "merge-tree", "--write-tree", "--name-only",
                               "--no-messages", h, m], capture_output=True, text=True, env=self.env)
        self.assertEqual((tree.returncode, tree.stdout.split()[1:]), (1, ["g"]))
        self.assertEqual(covers(h, m, dict(split, g="1\nP\nM\n")), (1, unclear, ""))

    def test_what_lands_is_judged_so_a_base_change_the_base_reverts_after_the_pr_merged_it_voids(self):
        # H turns colour red to blue and adds a note; the base's B1 turns it blue too, and B2 back to red. The PR
        # merges B1, then B2, each git's own merge: it lands red, where git's merge of H with B2 is blue.
        root = self.git(self.main, "rev-parse", "HEAD")
        x = self.plumb([root], {"colour": "red\n"})
        h, b1 = self.plumb([x], {"colour": "blue\n", "note": "n\n"}), self.plumb([x], {"colour": "blue\n"})
        h1 = self.plumb([h, b1], {"colour": "blue\n", "note": "n\n"})
        b2 = self.plumb([b1], {"colour": "red\n"})
        h2 = self.plumb([h1, b2], {"colour": "red\n", "note": "n\n"})

        def merge(a, b):
            return self.git(self.main, "merge-tree", "--write-tree", a, b)
        self.assertEqual([merge(h, b1), merge(h1, b2)], [self.git(self.main, "rev-parse", f"{c}^{{tree}}")
                                                         for c in (h1, h2)])
        self.assertEqual(self.git(self.main, "cat-file", "blob", f"{merge(h, b2)}:colour"), "blue")
        self.git(self.main, "update-ref", "refs/heads/m", b2)
        lead = dict(self.env, CLAUDECODE="1", FAKE_PS_TTY="??", GIT_CEILING_DIRECTORIES=str(self.tmp))
        why = f"landing {h2[:7]} on m: colour is not as git merges {h[:7]} with m"
        r = self.covers(h, h2, "--base", "m", env=lead, cwd=self.main)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (1, f"void: {why}\n", ""))

    def test_a_committed_merge_attribute_on_a_path_the_merge_touches_voids(self):
        # f is 1 2 3 4; the PR edits its line 2 and the base its line 3. Under a merge=union attribute git keeps both
        # sides of that hunk, where the line rule, which reads no attribute, applies both edits.
        lead = dict(self.env, CLAUDECODE="1", FAKE_PS_TTY="??", GIT_CEILING_DIRECTORIES=str(self.tmp))
        root = self.git(self.main, "rev-parse", "HEAD")
        why = "f: a committed merge attribute changes git's merge; merge it yourself"

        def landing(fork, pr):
            """(H, the line rule's merge of the base's commit M into H), on a fork of main that also holds fork's
            files, the PR's commit and the merge pr's too; M is refs/heads/m."""
            x = self.plumb([root], {"f": "1\n2\n3\n4\n", **fork})
            h, m = self.plumb([x], {"f": "1\nP\n3\n4\n", **pr}), self.plumb([x], {"f": "1\n2\nM\n4\n"})
            self.git(self.main, "update-ref", "refs/heads/m", m)
            return h, self.plumb([h, m], {"f": "1\nP\nM\n4\n", **pr})

        def covers(h, c):
            r = self.covers(h, c, "--base", "m", env=lead, cwd=self.main)
            return r.returncode, r.stdout.replace(c[:7], "C").replace(h[:7], "H"), r.stderr
        # No attribute, or one on a path the merge leaves alone: the line rule keeps it.
        for fork in ({}, {".gitattributes": "g merge=union\n", "g": "x\n"}):
            with self.subTest(fork=fork):
                self.assertEqual(covers(*landing(fork, {})), (0, "keep: C keeps the approval at H\n", ""))
        # One in the fork, so in each tree; one the PR adds; or a macro that unsets merge.
        for fork, pr in (({".gitattributes": "f merge=union\n"}, {}), ({}, {".gitattributes": "f merge=union\n"}),
                         ({".gitattributes": "* binary\n"}, {})):
            with self.subTest(fork=fork, pr=pr):
                self.assertEqual(covers(*landing(fork, pr)), (1, f"void: landing C on m: {why}\n", ""))

    def test_a_landing_tree_that_holds_more_than_git_merges_voids_though_every_file_is_as_git_merges_it(self):
        lead = dict(self.env, CLAUDECODE="1", FAKE_PS_TTY="??", GIT_CEILING_DIRECTORIES=str(self.tmp))
        x = self.plumb([self.git(self.main, "rev-parse", "HEAD")], {"f": "1\n"})
        h, m = self.plumb([x], {"f": "P\n"}), self.plumb([x], {"g": "M\n"})
        self.git(self.main, "update-ref", "refs/heads/m", m)
        clean = self.plumb([h, m], {"g": "M\n"})
        # git's merge with an empty subtree more, which ls-tree -r does not list.
        rows = self.git(self.main, "ls-tree", f"{clean}^{{tree}}") + "\n040000 tree " + EMPTY_TREE + "\tempty\n"
        tree = subprocess.run(["git", "-C", str(self.main), "mktree"], input=rows, capture_output=True, text=True,
                              env=self.env, check=True).stdout.strip()
        more = self.git(self.main, "commit-tree", tree, "-p", h, "-p", m, "-m", "an empty tree more")
        self.assertEqual(self.git(self.main, "ls-tree", "-r", more), self.git(self.main, "ls-tree", "-r", clean))
        for c, want in ((clean, (0, f"keep: {clean[:7]} keeps the approval at {h[:7]}\n", "")),
                        (more, (1, f"void: landing {more[:7]} on m: its tree is not as git merges {h[:7]} with m, "
                                   "though every file is\n", ""))):
            with self.subTest(c=c):
                r = self.covers(h, c, "--base", "m", env=lead, cwd=self.main)
                self.assertEqual((r.returncode, r.stdout, r.stderr), want)

    def test_an_empty_directory_on_every_side_stays_in_git_merge_beside_a_conflict(self):
        # The merge-base, the PR's head H and the base M each hold an empty directory, empty/; H edits f's line 2 and M
        # its line 3, which git calls a conflict. git's merge keeps empty/, so the resolution that keeps it keeps the
        # approval and the one that drops it voids.
        lead = dict(self.env, CLAUDECODE="1", FAKE_PS_TTY="??", GIT_CEILING_DIRECTORIES=str(self.tmp))
        root = self.git(self.main, "rev-parse", "HEAD")
        x = self.emptied(self.plumb([root], {"f": "1\n2\n3\n4\n"}), [root])
        h, m = (self.emptied(self.plumb([x], {"f": text}), [x]) for text in ("1\nP\n3\n4\n", "1\n2\nM\n4\n"))
        self.git(self.main, "update-ref", "refs/heads/m", m)
        # plumb's index holds no empty directory.
        dropped = self.plumb([h, m], {"f": "1\nP\nM\n4\n"})
        kept = self.emptied(dropped, [h, m])
        for c, want in ((kept, (0, f"keep: {kept[:7]} keeps the approval at {h[:7]}\n", "")),
                        (dropped, (1, f"void: landing {dropped[:7]} on m: its tree is not as git merges {h[:7]} with "
                                      "m, though every file is\n", ""))):
            with self.subTest(c=c):
                r = self.covers(h, c, "--base", "m", env=lead, cwd=self.main)
                self.assertEqual((r.returncode, r.stdout, r.stderr), want)

    def test_a_conflict_nested_deeper_than_pythons_recursion_limit_is_judged(self):
        # f sits 200 directories down, past a recursion limit of 150 (sitecustomize, so the run stays short; the
        # system python3's default is 1000); H edits its line 2 and the base M its line 3, which git calls a conflict,
        # so each tree over f is written again up to the root.
        (self.tmp / "site").mkdir()
        (self.tmp / "site/sitecustomize.py").write_text("import sys\nsys.setrecursionlimit(150)\n")
        lead = dict(self.env, CLAUDECODE="1", FAKE_PS_TTY="??", GIT_CEILING_DIRECTORIES=str(self.tmp),
                    PYTHONPATH=str(self.tmp / "site"))
        f = "d/" * 200 + "f"
        x = self.plumb([self.git(self.main, "rev-parse", "HEAD")], {f: "1\n2\n3\n4\n"})
        h, m = self.plumb([x], {f: "1\nP\n3\n4\n"}), self.plumb([x], {f: "1\n2\nM\n4\n"})
        self.git(self.main, "update-ref", "refs/heads/m", m)
        c = self.plumb([h, m], {f: "1\nP\nM\n4\n"})
        r = self.covers(h, c, "--base", "m", env=lead, cwd=self.main)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"keep: {c[:7]} keeps the approval at {h[:7]}\n", ""))

    def test_the_leads_attributes_and_merge_drivers_change_no_verdict(self):
        # main changes the PR's own line: a conflict, whatever the lead's repo says. Its info/attributes picks git's
        # union driver, which keeps both lines, or a driver of its config that keeps the PR's.
        wt = self.tmp / "a"
        self.base("a.txt", 1, "main's change")
        for attribute, config in (("* merge=union", None), ("* merge=keep", ("merge.keep.driver", "true"))):
            with self.subTest(attribute):
                self.git(wt, "checkout", "-q", "-B", "feat-a", self.head)
                (wt / ".git/info/attributes").write_text(attribute + "\n")
                if config:
                    self.git(wt, "config", *config)
                h2 = self.merge_base(wt, 1)
                r = self.covers(self.head, h2, cwd=wt)
                self.assertEqual((r.returncode, r.stdout, r.stderr),
                                 (1, f"void: landing {h2[:7]} on origin/HEAD: a.txt conflicts where both sides change "
                                     "the same lines\n", ""))

    def test_a_system_attributes_file_changes_no_verdict(self):
        # git reads the system attributes file at a path fixed when it was built (git var GIT_ATTR_SYSTEM), so a git
        # first on PATH stands in for that: unless GIT_ATTR_NOSYSTEM is 1, as git skips it then, it reads one that
        # picks the union driver, then runs the next git on PATH. The lead's merge keeps both changes to the PR's own
        # line, as union does.
        system, bin_ = self.tmp / "gitattributes", self.tmp / "sys"
        system.write_text("* merge=union\n")
        bin_.mkdir()
        stub(bin_, "git", f'[ "$GIT_ATTR_NOSYSTEM" = 1 ] || set -- -c core.attributesFile={system} "$@"; '
                          f'PATH=${{PATH#{bin_}:}}; export PATH; exec git "$@"')
        wt = self.tmp / "a"
        self.base("a.txt", 1, "main's change")
        (wt / ".git/info/attributes").write_text("* merge=union\n")
        h2 = self.merge_base(wt, 1)
        (wt / ".git/info/attributes").unlink()
        r = self.covers(self.head, h2, cwd=wt, env=dict(self.env, PATH=f"{bin_}:{self.env['PATH']}"))
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (1, f"void: landing {h2[:7]} on origin/HEAD: a.txt conflicts where both sides change the "
                             "same lines\n", ""))

    def test_a_merge_of_anything_but_the_base_voids(self):
        wt, main = self.tmp / "a", self.main
        # main merges a side branch, resolving b.txt's conflict; other, never in main, merges the same two commits
        # its own way: no commit of its own, and its change stays in the path that conflicts.
        self.git(main, "checkout", "-qb", "side")
        self.edit(main, "b.txt", 5, "side's change")
        self.git(main, "checkout", "-q", "main")
        self.edit(main, "b.txt", 5, "main's change")
        self.git(main, "branch", "other")
        for branch, text in (("main", "both changes"), ("other", "slipped in")):
            self.git(main, "checkout", "-q", branch)
            subprocess.run(["git", "-C", str(main), "merge", "-q", "side"], capture_output=True, env=self.env)
            (main / "b.txt").write_text("".join(f"{text}\n" if i == 5 else f"b.txt line {i}\n" for i in range(1, 9)))
            self.git(main, "add", "b.txt")
            self.git(main, "commit", "-q", "--no-edit")
        self.git(main, "push", "-q", "origin", "main", "other")
        self.git(main, "checkout", "-q", "main")
        self.git(wt, "fetch", "-q", "origin", "other", "main")
        # The PR merges other; then the PR merged into main's tip, so its first parent is main's, not the PR's.
        for where, merge in (("feat-a", "origin/other"), ("origin/main", "feat-a")):
            with self.subTest(merge):
                self.git(wt, "checkout", "-q", "--detach", where)
                self.git(wt, "merge", "-q", "--no-ff", "--no-edit", merge)
                h2 = self.push(wt, 1)
                r = self.covers(self.head, h2, cwd=wt)
                self.assertEqual((r.returncode, r.stdout, r.stderr),
                                 (1, f"void: merge {h2[:7]} merges something other than origin/HEAD\n", ""))

    def test_a_merge_that_moves_a_submodule_with_no_conflict_voids_whatever_the_leads_config(self):
        wt = self.tmp / "a"
        # main gains a submodule, at its first commit; the lead's merge of main also moves it, to the lead's head.
        first = self.git(self.main, "rev-list", "--max-parents=0", "HEAD")
        self.git(self.main, "update-index", "--add", "--cacheinfo", f"160000,{first},sub")
        self.git(self.main, "commit", "-qm", "sub")
        self.git(self.main, "push", "-q", "origin", "main")
        self.git(wt, "fetch", "-q", "origin", "main")
        subprocess.run(["git", "-C", str(wt), "merge", "-q", "--no-commit", "--no-ff", "origin/main"],
                       capture_output=True, env=self.env)
        self.git(wt, "update-index", "--cacheinfo", f"160000,{self.head},sub")
        self.git(wt, "commit", "-q", "--no-edit")
        h2 = self.push(wt, 1)
        self.git(wt, "config", "diff.ignoreSubmodules", "all")
        r = self.covers(self.head, h2, cwd=wt)
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (1, f"void: landing {h2[:7]} on origin/HEAD: sub is not as git merges {self.head[:7]} with "
                             "origin/HEAD\n", ""))

    def test_paths_compare_as_bytes_so_a_cr_hides_no_change_and_a_byte_not_utf8_is_judged(self):
        # main gains p<LF>, p<CR> and q<0xff>; one PR changes p<LF>, another q<0xff>, then main another file. The
        # first's merge of main also changes p<CR>, which neither side changed (read as text, a CR is a newline); the
        # second's is clean, its own change in a path that is not UTF-8.
        x = self.plumb([self.git(self.main, "rev-parse", "HEAD")], {b"p\n": "x\n", b"p\r": "x\n", b"q\xff": "x\n"})
        ha, hb = self.plumb([x], {b"p\n": "a\n"}), self.plumb([x], {b"q\xff": "b\n"})
        m = self.plumb([x], {b"m": "main\n"})
        ha2 = self.plumb([ha, m], {b"p\n": "a\n", b"p\r": "slipped in\n"}, tree=m)
        hb2 = self.plumb([hb, m], {b"q\xff": "b\n"}, tree=m)
        self.git(self.main, "update-ref", "refs/heads/m", m)
        # git quotes a path with a CR in it, as C does.
        r = self.covers(ha, ha2, "--base", "m", cwd=self.main)
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (1, f'void: landing {ha2[:7]} on m: "p\\r" is not as git merges {ha[:7]} with m\n', ""))
        r = self.covers(hb, hb2, "--base", "m", cwd=self.main)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"keep: {hb2[:7]} keeps the approval at {hb[:7]}\n",
                                                              ""))


if __name__ == "__main__":
    unittest.main()
