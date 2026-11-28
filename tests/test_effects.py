import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import effects  # noqa: E402
import prstate  # noqa: E402

AT = 1767225600  # 2026-01-01T00:00:00Z


def records(state, *extra):
    return [{"state": state, "updated_at": "2026-01-01T00:00:00Z"}, *extra]


class Classify(unittest.TestCase):
    def test_states_on_a_fixed_clock(self):
        self.assertEqual(effects.classify(records("blocked"), AT + 10 ** 6), "waiting_input")
        self.assertEqual(effects.classify(records("working"), AT + effects.HUNG_S - 1), "working")
        self.assertEqual(effects.classify(records("working"), AT + effects.HUNG_S), "hung")
        self.assertEqual(effects.classify(records("done"), AT), "idle")
        self.assertEqual(effects.classify(records("error"), AT), "error")
        self.assertEqual(effects.classify(records("odd"), AT), "unknown")

    def test_the_newest_record_dates_the_work(self):
        later = {"id": "sub", "state": "working", "updated_at": "2026-01-01T00:20:00Z"}
        self.assertEqual(effects.classify(records("working", later), AT + effects.HUNG_S), "working")


class RootLock(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def git(self, *args, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd or self.tmp,
                       check=True, capture_output=True)

    def commit(self, seed, name):
        (seed / name).write_text(name)
        self.git("add", name, cwd=seed)
        self.git("commit", "-qm", name, cwd=seed)
        self.git("push", "-q", "origin", "main", cwd=seed)

    def test_two_fast_forwards_at_once_take_turns(self):
        self.git("init", "-q", "--bare", "--initial-branch=main", "origin.git")
        self.git("clone", "-q", "origin.git", "seed")
        seed = self.tmp / "seed"
        self.git("checkout", "-qb", "main", cwd=seed)
        self.commit(seed, "a")
        self.git("clone", "-q", "origin.git", "root")
        self.commit(seed, "b")
        # A git that holds each fetch for half a second and logs its start and end.
        log, bin_dir = self.tmp / "fetches.log", self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "git").write_text(
            f'#!/bin/sh\ncase " $* " in *" fetch "*) echo start >> {log}; sleep 0.5; "{shutil.which("git")}" "$@"; '
            f'rc=$?; echo end >> {log}; exit $rc;; esac\nexec "{shutil.which("git")}" "$@"\n')
        (bin_dir / "git").chmod(0o755)
        got = []
        with mock.patch.dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}"):
            runs = [threading.Thread(target=lambda: got.append(effects.fast_forward(str(self.tmp / "root"))))
                    for _ in range(2)]
            for t in runs:
                t.start()
            for t in runs:
                t.join()
        self.assertEqual(got, ["", ""])
        self.assertEqual(log.read_text().split(), ["start", "end", "start", "end"])
        heads = [subprocess.run(["git", "-C", str(self.tmp / where), "rev-parse", "main"], capture_output=True,
                                text=True).stdout for where in ("root", "origin.git")]
        self.assertEqual(heads[0], heads[1])


# As wt-impl reruns: fast-forward the worktree to origin/<branch>, then copy the root's untracked files
# .worktreeinclude matches when missing or older. $STUB/wt-calls logs each run; $STUB/wt-down fails it.
WT_IMPL = """#!/bin/sh
echo "$(pwd -P) $*" >>"$STUB/wt-calls"
[ -e "$STUB/wt-down" ] && { echo "wt: fetch failed" >&2; exit 1; }
wt=$(git worktree list --porcelain | awk -v b="branch refs/heads/$1" '/^worktree /{p = substr($0, 10)} $0 == b {print p}')
git -C "$wt" merge --ff-only --quiet "origin/$1" 2>/dev/null
git ls-files --others --ignored --exclude-from=.worktreeinclude | while IFS= read -r f; do
  [ -e "$wt/$f" ] && [ ! "$f" -nt "$wt/$f" ] && continue
  cp "$f" "$wt/$f"
done
echo "$wt"
"""


class RootHub(unittest.TestCase):
    """A repo's root on main tracking a bare origin, teammate t served from it, an untracked notes.md, and lead b's
    worktree on feat-b; effects.fast_forward (a tracked PR's merge) and effects.refresh_includes (wt-impl rerun)."""

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root, self.wt, self.other = self.tmp / "root", self.tmp / "wt-b", self.tmp / "other"
        stub = self.tmp / "stub"
        stub.mkdir()
        (stub / "wt-impl").write_text(WT_IMPL)
        (stub / "wt-impl").chmod(0o755)
        env = mock.patch.dict(os.environ, PATH=f"{stub}{os.pathsep}{os.environ['PATH']}", STUB=str(stub),
                              GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                              GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        env.start()
        self.addCleanup(env.stop)
        self.stub = stub
        self.git("init", "-q", "-b", "main", str(self.root), cwd=self.tmp)
        (self.root / "teammates/t").mkdir(parents=True)
        (self.root / "teammates/t/PROFILE.md").write_text("role-1\n")
        (self.root / ".gitignore").write_text(".env\n.secret\n")
        (self.root / ".worktreeinclude").write_text(".env\n.secret\n")
        self.git("add", ".gitignore", ".worktreeinclude", "teammates")
        self.git("commit", "-qm", "one")
        self.git("clone", "-q", "--bare", str(self.root), str(self.tmp / "origin.git"), cwd=self.tmp)
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        self.git("fetch", "-q", "origin")
        self.git("branch", "-q", "-u", "origin/main")
        self.git("remote", "set-head", "origin", "main")
        (self.root / "notes.md").write_text("notes\n")
        self.git("worktree", "add", "-q", "-b", "feat-b", str(self.wt), "origin/main")
        (self.wt / "a.txt").write_text("work\n")
        self.git("add", "a.txt", cwd=self.wt)
        self.git("commit", "-qm", "a", cwd=self.wt)
        self.git("push", "-q", "-u", "origin", "feat-b", cwd=self.wt)
        self.git("clone", "-q", str(self.tmp / "origin.git"), str(self.other), cwd=self.tmp)

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, check=True, capture_output=True,
                              text=True).stdout

    def merged_upstream(self):
        """Another PR merged on origin: teammate t's new role."""
        (self.other / "teammates/t/PROFILE.md").write_text("role-2\n")
        self.git("commit", "-qam", "two", cwd=self.other)
        self.git("push", "-q", "origin", "main", cwd=self.other)

    def snap(self):
        """The root's bytes: every file outside .git, its HEAD, its branch and its branch refs."""
        files = {str(f.relative_to(self.root)): f.read_bytes() for f in sorted(self.root.rglob("*"))
                 if f.is_file() and ".git" not in f.relative_to(self.root).parts}
        refs = subprocess.run(["git", "symbolic-ref", "-q", "HEAD"], cwd=self.root, capture_output=True, text=True).stdout
        return files, refs, self.git("rev-parse", "HEAD"), self.git("for-each-ref", "refs/heads")

    def left(self, why):
        """fast_forward refuses with why and leaves every byte of the root as it was."""
        before = self.snap()
        got = effects.fast_forward(str(self.root))
        self.assertEqual(self.snap(), before)
        return self.assertRegex(got, f"^root {self.root} left alone: {why}")

    def test_a_merge_fast_forwards_a_clean_root_on_its_default_branch(self):
        self.merged_upstream()
        self.assertEqual(effects.fast_forward(str(self.root)), "")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "main", cwd=self.tmp / "origin.git"))
        self.assertEqual((self.root / "teammates/t/PROFILE.md").read_text(), "role-2\n")
        self.assertEqual((self.root / "notes.md").read_text(), "notes\n")
        self.assertEqual(effects.fast_forward(str(self.wt)), "", "a worktree's repo is its main checkout")

    def test_a_root_that_is_not_clean_on_its_default_branch_at_origin_is_left_byte_for_byte(self):
        self.merged_upstream()
        with open(self.root / "teammates/t/PROFILE.md", "a") as f:
            f.write("dirty\n")
        self.left("it has tracked changes$")
        self.git("checkout", "-q", "--", "teammates")
        self.git("switch", "-q", "-c", "side")
        self.left("on side, not main$")
        self.git("switch", "-q", "main")
        (self.root / "local.txt").write_text("local\n")
        self.git("add", "local.txt")
        self.git("commit", "-qm", "local")
        self.git("fetch", "-q", "origin")
        self.left("main has diverged from origin/main$")

    def test_a_failed_fetch_a_locked_index_or_a_tracked_ignored_file_leaves_the_root(self):
        self.merged_upstream()
        self.git("remote", "set-url", "origin", str(self.tmp / "gone.git"))
        self.left("git fetch origin main failed: ")
        self.git("remote", "set-url", "origin", str(self.tmp / "origin.git"))
        (self.root / ".git/index.lock").touch()  # another git process in the root
        self.left("git merge --ff-only failed: ")
        (self.root / ".git/index.lock").unlink()
        # origin starts tracking .env, which the root keeps as an ignored local file: the merge must not overwrite it.
        (self.root / ".env").write_text("local-secret\n")
        (self.other / ".env").write_text("upstream\n")
        self.git("add", "-f", ".env", cwd=self.other)
        self.git("commit", "-qm", "env", cwd=self.other)
        self.git("push", "-q", "origin", "main", cwd=self.other)
        self.left("git merge --ff-only failed: ")
        self.assertEqual((self.root / ".env").read_text(), "local-secret\n")

    def test_a_path_that_is_no_checkout_is_named(self):
        self.assertEqual(effects.fast_forward(str(self.tmp / "stub")), f"root {self.tmp / 'stub'} left alone: not a git checkout")

    def includes(self):
        """stale: the root's .env newer than the worktree's; newer: the worktree's .secret edited after the root's."""
        (self.root / ".env").write_text("root-new\n")
        (self.wt / ".env").write_text("wt-old\n")
        os.utime(self.wt / ".env", (AT, AT))
        (self.root / ".secret").write_text("root-old\n")
        os.utime(self.root / ".secret", (AT, AT))
        (self.wt / ".secret").write_text("wt-new\n")

    def refresh(self, live):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            effects.refresh_includes({"id": "b", "fields": {"worktree": str(self.wt), "branch": "feat-b"}}, live)
        calls = self.stub / "wt-calls"
        ran = calls.read_text().splitlines() if calls.exists() else []
        if calls.exists():
            calls.unlink()
        return ran, err.getvalue()

    def refreshed(self, live):
        self.assertEqual(self.refresh(live), ([f"{self.root} feat-b"], ""))
        self.assertEqual((self.wt / ".env").read_text(), "root-new\n", "the stale copy is replaced")
        self.assertEqual((self.wt / ".secret").read_text(), "wt-new\n", "the newer copy is kept")

    def untouched(self):
        self.assertEqual(self.refresh(True), ([], ""))
        self.assertEqual((self.wt / ".env").read_text(), "wt-old\n")

    def test_a_resume_reruns_wt_impl_from_the_root_keeping_the_leads_edits(self):
        self.includes()
        with open(self.wt / "a.txt", "a") as f:
            f.write("edit\n")
        (self.wt / "b.txt").write_text("new\n")
        self.refreshed(live=False)
        self.assertEqual(((self.wt / "a.txt").read_text(), (self.wt / "b.txt").read_text()), ("work\nedit\n", "new\n"))

    def test_a_failed_or_rootless_run_costs_one_stderr_line_and_raises_nothing(self):
        (self.stub / "wt-down").touch()
        ran, err = self.refresh(False)
        self.assertEqual(ran, [f"{self.root} feat-b"])
        self.assertEqual(err, f"cos: b: wt-impl feat-b failed in {self.root}: wt: fetch failed\n")
        (self.stub / "wt-down").unlink()
        shutil.rmtree(self.root)
        self.assertEqual(self.refresh(False), ([], ""))

    def test_a_live_lead_is_refreshed_only_when_clean_at_origin(self):
        self.includes()
        self.refreshed(live=True)
        self.includes()
        with open(self.wt / "a.txt", "a") as f:
            f.write("edit\n")
        self.untouched()
        self.git("commit", "-qam", "unpushed", cwd=self.wt)
        self.untouched()
        self.git("push", "-q", "origin", "feat-b", cwd=self.wt)
        self.git("fetch", "-q", "origin", cwd=self.other)
        self.git("switch", "-q", "feat-b", cwd=self.other)
        (self.other / "up.txt").write_text("up\n")
        self.git("add", "up.txt", cwd=self.other)
        self.git("commit", "-qm", "up", cwd=self.other)
        self.git("push", "-q", "origin", "feat-b", cwd=self.other)
        self.git("fetch", "-q", "origin", cwd=self.wt)
        self.untouched()
        self.assertFalse((self.wt / "up.txt").exists(), "origin ahead: the worktree did not move")


class Act(unittest.TestCase):
    """effects.act: a machine action by name, run here for this machine and its failure for any other."""

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "machine.json").write_text('{"reason": "mini", "rex": "https://mini"}')
        env = mock.patch.dict(os.environ, COS_STATE=str(self.tmp))
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LEDGER_DIR", None)

    def test_a_tasks_machine_is_none_here_else_its_name(self):
        self.assertEqual([effects.machine_of(f) for f in ({}, {"machine": "mini"}, {"machine": "laptop"})],
                         [None, None, "laptop"])
        (self.tmp / "machine.json").unlink()
        self.assertEqual(effects.machine_of({"machine": "mini"}), "mini", "with no machine.json, every name is another's")

    def test_a_verb_runs_here_and_another_machines_gives_its_failure_with_one_line(self):
        calls = []
        verbs = {"workers": (lambda: calls.append("workers") or [], lambda *a: None),
                 "fast-forward": (effects.VERBS["fast-forward"][0], effects.VERBS["fast-forward"][1])}
        with mock.patch.dict(effects.VERBS, verbs):
            self.assertEqual(effects.act(None, "workers"), [])
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertIsNone(effects.act("laptop", "workers"))
                self.assertEqual(effects.act("laptop", "fast-forward", "/r"),
                                 "root /r left alone: laptop cannot be reached from here")
        self.assertEqual(calls, ["workers"], "nothing runs here for another machine")
        self.assertEqual(err.getvalue().splitlines(), ["cos: workers on laptop: no transport to that machine yet",
                                                       "cos: fast-forward on laptop: no transport to that machine yet"])

    def test_every_verb_fails_for_another_machine_without_running(self):
        args = {"workers": (), "pane": ({"session": "s", "block": "b"},), "status": ({"id": "t"}, "claude-code:c"),
                "resume": ("/l", {"id": "t", "fields": {}}, "text"), "refresh-includes": ({"id": "t"}, True),
                "fast-forward": ("/r",), "evidence": ("/l", "t"), "close": ("/l", "t")}
        self.assertEqual(set(args), set(effects.VERBS))
        with contextlib.redirect_stderr(io.StringIO()), mock.patch.object(effects, "run", side_effect=AssertionError):
            got = {name: effects.act("laptop", name, *a) for name, a in args.items()}
        self.assertEqual(got, {"workers": None, "pane": None, "status": False, "resume": False,
                               "refresh-includes": None, "fast-forward": "root /r left alone: laptop cannot be reached "
                               "from here", "evidence": {"ok": False, "out": "", "err": "laptop cannot be reached from "
                               "here"}, "close": {"ok": False, "out": "", "err": "laptop cannot be reached from here"}})


def task(name, state="active", owner="claude-code:c1", **more):
    return {"id": name, "lead": name, "state": state, "title": name, "updated": "2026-01-01T00:00:00Z",
            "fields": {"owner": owner} if owner else {}, **more}


def pane(name, owner="claude-code:c1"):
    return {"name": name, "owner": effects.owner_hash(owner), "session": "s1", "block": f"p-{name}"}


class LeadRules(unittest.TestCase):
    def test_gone_together_needs_more_than_half_of_the_resumable_leads_and_two(self):
        rows = [[task(n), "-", "-", "none"] for n in ("a", "b", "c")]
        self.assertEqual(effects.gone_together(rows, [], lambda t: False), {"a", "b", "c"})
        self.assertEqual(effects.gone_together(rows, [pane("c")], lambda t: False), {"a", "b"})
        self.assertEqual(effects.gone_together(rows, [pane("b"), pane("c")], lambda t: False), set())
        self.assertEqual(effects.gone_together(rows[:1], [], lambda t: False), set())
        # A task already resumed, waiting, with no owner, not active, or on another conversation's pane is not counted.
        self.assertEqual(effects.gone_together(rows, [pane("c")], lambda t: t["id"] == "a"), set())
        held = [[task("a"), "-", "b", "waiting"], [task("b", owner=None), "-", "-", "none"],
                [task("c", state="todo"), "-", "-", "none"], [task("d"), "-", "-", "none"], [task("e"), "-", "-", "none"]]
        self.assertEqual(effects.gone_together(held, [pane("d", "claude-code:other")], lambda t: False), set())
        self.assertEqual(effects.gone_together(held, [], lambda t: False), {"d", "e"})

    def test_lead_panes_match_the_lead_name_then_the_owner(self):
        t = task("a")
        self.assertEqual(effects.lead_panes(t, [pane("a"), pane("a", "claude-code:x"), pane("b")]),
                         ([pane("a"), pane("a", "claude-code:x")], [pane("a")]))
        self.assertEqual(effects.lead_panes(task("a", owner=None), [pane("a")]), ([pane("a")], []))

    def test_due_reminders_skip_the_sent_and_the_future(self):
        t = task("a", reminders=[{"n": 1, "due": "2026-01-01T00:00:00Z", "text": "now"},
                                 {"n": 2, "due": "2026-01-01T01:00:00Z", "text": "later"},
                                 {"n": 3, "due": "2025-12-31T00:00:00Z", "text": "sent"}])
        self.assertEqual(effects.due_reminders(t, AT, lambda n: n == 3), [(1, "now")])
        with self.assertRaises(ValueError):
            effects.due_reminders(task("a", reminders=[{"n": 1, "due": "junk", "text": "x"}]), AT, lambda n: False)

    def test_row_problem_names_what_the_tick_cannot_read(self):
        self.assertIsNone(effects.row_problem(task("a")))
        self.assertIsNone(effects.row_problem(task("a", state="todo", updated="junk")))
        self.assertEqual(effects.row_problem(task("a", updated="garbage")), "updated 'garbage' is not a time")
        self.assertEqual(effects.row_problem(dict(task("a"), fields=["x"])), "fields is not an object")
        self.assertEqual(effects.row_problem(dict(task("a"), fields={"owner": 1})), "a field is not text")
        for bad in ([{"n": 1, "due": "junk", "text": "x"}], [{"due": "2026-01-01T00:00:00Z", "text": "x"}], "x"):
            with self.subTest(reminders=bad):
                self.assertEqual(effects.row_problem(task("a", reminders=bad)), "a reminder is not {n, due, text}")

    def test_open_rows_give_each_open_tasks_after_and_wait(self):
        def waits(*tasks):
            return {t["id"]: (after, status) for t, after, _, status in effects.open_rows({"tasks": list(tasks)})}
        def t(name, state="active", **fields):
            row = task(name, state=state)
            row["fields"].update(fields)
            return row
        self.assertEqual(waits(t("a"), t("d", state="done")), {"a": ("-", "none")})
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b")), {"a": ("-", "waiting"), "b": ("-", "none")})
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b", "done"))["a"], ("-", "ready"))
        for why, rows in (("a dropped dependency", [t("a", "blocked", wait_for="b"), t("b", "dropped")]),
                          ("a missing one", [t("a", "blocked", wait_for="x")]),
                          ("a wait on a task that is not blocked", [t("a", wait_for="b"), t("b")]),
                          ("a self wait", [t("a", "blocked", wait_for="a")]),
                          ("a cycle", [t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="a")]),
                          ("a chain to an invalid wait", [t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="x")])):
            with self.subTest(why):
                self.assertEqual(waits(*rows)["a"], ("-", "invalid"))
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="c"), t("c"))["a"],
                         ("-", "waiting"))
        self.assertEqual(waits(t("a", after="b"), t("b"))["a"], ("b", "none"))
        self.assertEqual(waits(t("a", after="b"), t("b", "done"))["a"], ("-", "none"), "an after on a done task is over")

    def test_ci_round_counts_a_shared_failed_check_for_the_same_owner(self):
        def red(sha, *checks, flags=("ci-failed",)):
            return {"sha": sha, "flags": list(flags), "checks": {"failed": [{"name": c} for c in checks]}}
        first = effects.ci_round(None, "pr", "o", red("s1", "unit", "lint"))
        self.assertEqual(first, {"pr": "pr", "owner": "o", "sha": "s1", "failed": ["lint", "unit"], "round": 1})
        self.assertIs(effects.ci_round(first, "pr", "o", red("s1", "unit")), first, "the same head counts once")
        self.assertEqual(effects.ci_round(first, "pr", "o", red("s2", "unit"))["round"], 2)
        self.assertEqual(effects.ci_round(first, "pr", "o", red("s2", "e2e"))["round"], 1, "another check starts over")
        self.assertEqual(effects.ci_round(first, "pr", "o2", red("s2", "unit"))["round"], 1, "a new owner starts over")
        vague = effects.ci_round(None, "pr", "o", red("s1", "checks failed"))
        self.assertEqual(effects.ci_round(vague, "pr", "o", red("s2", "checks failed"))["round"], 1)
        self.assertIsNone(effects.ci_round(first, "pr", "o", red("s2", flags=("conflict",))), "a conflict wake")

    def test_alert_line_puts_decisions_first(self):
        self.assertEqual(effects.alert_line({"owner:a", "waiting:b", "evidence:c", "silent:a"}),
                         "decision: evidence:c waiting:b ops: owner:a silent:a")
        self.assertEqual(effects.alert_line({"owner:a"}), "ops: owner:a")


def node(**more):
    """A GraphQL PR node: open, mergeable, approved and green at head s1 on base b1, pushed at 01:00."""
    pr = {"state": "OPEN", "number": 1, "headRefOid": "s1", "baseRefOid": "b1", "mergeable": "MERGEABLE",
          "reviewDecision": "APPROVED", "author": {"login": "lead"},
          "commits": {"nodes": [{"commit": {"committedDate": "2026-01-01T01:00:00Z", "statusCheckRollup": {
              "state": "SUCCESS", "contexts": {"nodes": [{"name": "unit", "conclusion": "SUCCESS"}]}}}}]}}
    return {**pr, **more}


class PrState(unittest.TestCase):
    def test_a_ready_pr_has_no_flag_and_an_approvals_body_is_none(self):
        self.assertEqual((prstate.derive(node())["flags"], prstate.derive(node())["ready"]), ([], True))
        approved = prstate.derive(node(reviews={"nodes": [{"id": "r1", "author": {"login": "human"}, "state": "APPROVED",
                                                           "body": "LGTM", "submittedAt": "2026-01-01T02:00:00Z"}]}))
        self.assertEqual((approved["flags"], approved["ready"]), ([], True))
        asked = prstate.derive(node(comments={"nodes": [{"id": "c1", "author": {"login": "human"}, "body": "why?",
                                                         "createdAt": "2026-01-01T02:00:00Z"}]}))
        self.assertEqual((asked["flags"], asked["ready"]), (["pr-comments"], False))
        conflict = prstate.derive(node(mergeable="CONFLICTING"))
        self.assertEqual((conflict["flags"], conflict["ready"]), (["conflict"], False))

    def test_the_base_sha_is_in_a_conflicts_wake_key_alone(self):
        key = lambda **more: prstate.derive(node(**more))["wake_key"]
        self.assertNotEqual(key(mergeable="CONFLICTING"), key(mergeable="CONFLICTING", baseRefOid="b2"))
        self.assertTrue(key(mergeable="CONFLICTING").endswith("/b1"))
        red = {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
            {"name": "unit", "conclusion": "FAILURE"}]}}}}]}}
        self.assertEqual(key(**red), key(**red, baseRefOid="b2"))


if __name__ == "__main__":
    unittest.main()
