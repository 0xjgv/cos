import base64
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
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
    worktree on feat-b; effects.refresh_includes (wt-impl rerun)."""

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

    def includes(self):
        """stale: the root's .env newer than the worktree's; newer: the worktree's .secret edited after the root's."""
        (self.root / ".env").write_text("root-new\n")
        (self.wt / ".env").write_text("wt-old\n")
        os.utime(self.wt / ".env", (AT, AT))
        (self.root / ".secret").write_text("root-old\n")
        os.utime(self.root / ".secret", (AT, AT))
        (self.wt / ".secret").write_text("wt-new\n")

    def refresh(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            effects.refresh_includes({"id": "b", "fields": {"worktree": str(self.wt), "branch": "feat-b"}})
        calls = self.stub / "wt-calls"
        ran = calls.read_text().splitlines() if calls.exists() else []
        if calls.exists():
            calls.unlink()
        return ran, err.getvalue()

    def refreshed(self):
        self.assertEqual(self.refresh(), ([f"{self.root} feat-b"], ""))
        self.assertEqual((self.wt / ".env").read_text(), "root-new\n", "the stale copy is replaced")
        self.assertEqual((self.wt / ".secret").read_text(), "wt-new\n", "the newer copy is kept")

    def test_a_resume_reruns_wt_impl_from_the_root_keeping_the_leads_edits(self):
        self.includes()
        with open(self.wt / "a.txt", "a") as f:
            f.write("edit\n")
        (self.wt / "b.txt").write_text("new\n")
        self.refreshed()
        self.assertEqual(((self.wt / "a.txt").read_text(), (self.wt / "b.txt").read_text()), ("work\nedit\n", "new\n"))

    def test_a_failed_or_rootless_run_costs_one_stderr_line_and_raises_nothing(self):
        (self.stub / "wt-down").touch()
        ran, err = self.refresh()
        self.assertEqual(ran, [f"{self.root} feat-b"])
        self.assertEqual(err, f"cos: b: wt-impl feat-b failed in {self.root}: wt: fetch failed\n")
        (self.stub / "wt-down").unlink()
        shutil.rmtree(self.root)
        self.assertEqual(self.refresh(), ([], ""))


def task(name, state="active", owner="claude-code:c1", **more):
    return {"id": name, "lead": name, "state": state, "title": name, "updated": "2026-01-01T00:00:00Z",
            "fields": {"owner": owner} if owner else {}, **more}


def pane(name, owner="claude-code:c1"):
    return {"name": name, "owner": effects.owner_hash(owner), "session": "s1", "block": f"p-{name}"}


class LeadRules(unittest.TestCase):
    def test_lead_panes_match_the_lead_name_then_the_owner(self):
        t = task("a")
        self.assertEqual(effects.lead_panes(t, [pane("a"), pane("a", "claude-code:x"), pane("b")]),
                         ([pane("a"), pane("a", "claude-code:x")], [pane("a")]))
        self.assertEqual(effects.lead_panes(task("a", owner=None), [pane("a")]), ([pane("a")], []))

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


class HerdrLead(unittest.TestCase):
    def setUp(self):
        self.ledger = "/tmp/ledger"
        self.core = "a" * 32
        self.nonce = "b" * 32
        self.task = task("lead-a", fields={"runner": "hc", "lead_machine": self.core, "lead_terminal": "t4",
                                           "lead_launch": self.nonce, "lead_conversation": "codex:conversation-1"})
        self.terminal = {"address": "t4", "name": "lead-a", "state": "live",
                         "labels": effects.leadpane.launch_labels(self.ledger, self.task, self.nonce),
                         "status": {"state": "working"}}
        address = mock.patch.object(effects.herdr, "terminal_address", return_value="t4")
        self.rpc = mock.Mock(return_value=self.terminal)
        client = mock.patch.object(effects.herdr, "client", side_effect=lambda: contextlib.nullcontext(self.rpc))
        self.address = address.start()
        client.start()
        self.addCleanup(address.stop)
        self.addCleanup(client.stop)

    def test_a_live_agent_does_not_need_a_rex_view(self):
        got, row = effects.herdr_lead(self.ledger, self.task)
        self.assertEqual((got, row["routed_address"], effects.herdr_activity(row)), ("live", "t4", ("working", None)))
        self.address.assert_called_once_with(self.core, "t4", call=self.rpc)
        self.rpc.assert_called_once_with("terminal.get", terminal="t4", timeout=effects.PANE_READ_S)

    def test_a_reused_name_is_a_conflict_and_an_unreadable_core_is_unknown(self):
        missing = effects.herdr.HerdrError("not_found", "no such terminal")
        self.rpc.side_effect = [missing, dict(self.terminal, address="t5")]
        self.assertEqual(effects.herdr_lead(self.ledger, self.task), ("conflict", None))
        self.rpc.side_effect = [missing, missing]
        self.assertEqual(effects.herdr_lead(self.ledger, self.task), ("gone", None))
        self.rpc.side_effect = effects.herdr.HerdrError("unavailable", "offline")
        self.assertEqual(effects.herdr_lead(self.ledger, self.task), ("unknown", None))

    def test_close_kills_only_the_verified_id_and_requires_the_terminal_to_be_gone(self):
        with mock.patch.object(effects.herdr, "core_id", return_value=self.core):
            self.rpc.side_effect = [dict(self.terminal, labels={})]
            with self.assertRaisesRegex(effects.leadpane.Error, "is conflict"):
                effects.close_herdr(self.ledger, self.task)
            self.assertEqual(self.rpc.call_count, 1)
            self.rpc.reset_mock()
            ended = dict(self.terminal, state="finished")
            self.rpc.side_effect = [self.terminal, ended, ended, ended]
            effects.close_herdr(self.ledger, self.task)
            self.assertEqual(self.rpc.call_args_list[1], mock.call("terminal.kill", terminal="t4"))
            self.assertEqual(self.rpc.call_args_list[3].kwargs["terminal"], "lead-a")

    def test_resume_uses_the_owning_core_after_a_confirmed_exit(self):
        with mock.patch.object(effects.herdr, "core_id", return_value=self.core), \
                mock.patch.object(effects, "refresh_includes") as refresh, \
                mock.patch.object(effects.leadpane, "resume_hc", return_value={"hc_terminal": "t5"}) as resume:
            self.assertFalse(effects.resume_lead(self.ledger, self.task, "reopen"))
            resume.assert_not_called()
            self.rpc.side_effect = effects.herdr.HerdrError("not_found", "no such terminal")
            self.assertTrue(effects.resume_lead(self.ledger, self.task, "reopen"))
            resume.assert_called_once_with(self.ledger, self.task, "reopen")
            refresh.assert_called_once_with(self.task)

    def test_recovery_in_progress_counts_as_live_only_after_its_own_verified_spawn(self):
        nonce = "f" * 32
        self.task["fields"]["lead_resume"] = json.dumps(
            {"launch": nonce, "prompt": effects.leadpane.prompt_digest("reopen"), "at": int(time.time())})
        labels = dict(effects.leadpane.launch_labels(self.ledger, self.task, nonce),
                      **{"cos.conv": self.task["fields"]["lead_conversation"]})
        new = dict(self.terminal, address="t5", pid=101, labels=labels)
        core_info = {"core": {"id": self.core}}
        self.rpc.side_effect = [core_info, {"terminals": []}, core_info, {"terminals": [new]}]
        self.assertEqual(effects.herdr_lead(self.ledger, self.task), ("unknown", None))
        self.assertEqual(effects.herdr_lead(self.ledger, self.task), ("live", dict(new, routed_address="t5")))

    def test_an_abandoned_recovery_reads_the_recorded_terminal_so_close_can_finish(self):
        self.task["fields"]["lead_resume"] = json.dumps(
            {"launch": "f" * 32, "prompt": effects.leadpane.prompt_digest("reopen"),
             "at": int(time.time()) - effects.leadpane.RESUME_ATTEMPT_S})
        missing = effects.herdr.HerdrError("not_found", "no such terminal")
        core_info = {"core": {"id": self.core}}
        self.rpc.side_effect = [core_info, {"terminals": []}, missing, missing]
        self.assertEqual(effects.herdr_lead(self.ledger, self.task), ("gone", None))
        self.rpc.side_effect = [{"terminals": []}, missing, missing]
        with mock.patch.object(effects.herdr, "core_id", return_value=self.core):
            effects.close_herdr(self.ledger, self.task)


class HerdrWake(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.ledger = str(Path(self.home.name) / "ledger")
        patcher = mock.patch.dict(os.environ, {"LEDGER_DIR": self.ledger})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.task = task("lead-a", fields={"runner": "hc", "lead_machine": "a" * 32, "lead_terminal": "t4",
                                           "lead_launch": "b" * 32, "lead_conversation": "codex:thread-1"})
        self.request = dict(effects.herdr_route(self.task), id="wake-1", packet="WAKE ci-failed\nFix the check",
                            resume=True)
        self.call = mock.Mock(return_value={"terminals": []})
        self.patch(effects.herdr, "client", side_effect=lambda: contextlib.nullcontext(self.call))

    def patch(self, module, name, **values):
        patcher = mock.patch.object(module, name, **values)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_only_a_confirmed_ended_terminal_triggers_recovery(self):
        send = self.patch(effects.herdr, "deliver_hc")
        core = self.patch(effects.herdr, "terminal_address", return_value="t4")
        reopen = self.patch(effects, "resume_herdr_wake", return_value={"id": "wake-1", "result": "resumed"})
        for state, kind in (("unknown", "unavailable"), ("failed", "identity"), ("delivered", None)):
            send.return_value = {"id": "wake-1", "result": state, "why": "observed", "kind": kind}
            self.assertEqual(effects.deliver_herdr_wake(self.request), send.return_value)
        send.return_value = {"id": "wake-1", "result": "failed", "why": "gone", "kind": "finished"}
        self.assertEqual(effects.deliver_herdr_wake(dict(self.request, resume=False)), send.return_value)
        core.assert_not_called()
        reopen.assert_not_called()
        self.assertEqual(effects.deliver_herdr_wake(self.request)["result"], "resumed")
        reopen.assert_called_once_with(self.request)

    def test_recovery_matches_the_old_assignment_under_lock_and_replays_the_reply(self):
        self.patch(effects.herdr, "core_id", return_value=self.request["hc_machine"])
        self.patch(effects, "ledgers", return_value=(self.home.name, [self.ledger]))
        self.patch(effects, "read_board", return_value={"tasks": [self.task]})
        self.patch(effects, "read_herdr_lead", return_value=("gone", None))
        lock = self.patch(effects.leadpane, "lock", side_effect=lambda *args, **kw: contextlib.nullcontext())
        reread = self.patch(effects.leadpane, "ledger_call", return_value=json.dumps(self.task))
        reopen = self.patch(effects.leadpane, "resume_hc", return_value={"hc_terminal": "t5"})
        first = effects.resume_herdr_wake(self.request)
        self.assertEqual(first, {"id": "wake-1", "result": "resumed", "why": "reopened lead-a at t5"})
        self.assertEqual(effects.resume_herdr_wake(self.request), first)
        lock.assert_called_once_with(self.ledger, wait=8)
        self.call.assert_called_once_with("terminal.list", labels={"cos.conv": "codex:thread-1"})
        reopen.assert_called_once_with(self.ledger, self.task, self.request["packet"], locked=True)
        reread.return_value = json.dumps(dict(self.task, fields=dict(self.task["fields"], lead_terminal="t5")))
        self.assertEqual(effects.resume_herdr_wake(dict(self.request, id="wake-2"))["kind"], "identity")
        self.assertEqual(reopen.call_count, 1)

    def test_wake_recovery_reconciles_a_staged_launch_before_checking_the_old_terminal(self):
        self.task["fields"]["lead_resume"] = "staged"
        self.patch(effects.herdr, "core_id", return_value=self.request["hc_machine"])
        self.patch(effects, "ledgers", return_value=(self.home.name, [self.ledger]))
        self.patch(effects, "read_board", return_value={"tasks": [self.task]})
        check = self.patch(effects, "read_herdr_lead", return_value=("live", None))
        self.patch(effects.leadpane, "lock", side_effect=lambda *args, **kw: contextlib.nullcontext())
        self.patch(effects.leadpane, "ledger_call", return_value=json.dumps(self.task))
        reopen = self.patch(effects.leadpane, "resume_hc", return_value={"hc_terminal": "t5"})
        self.assertEqual(effects.resume_herdr_wake(self.request)["result"], "resumed")
        check.assert_not_called()
        reopen.assert_called_once_with(self.ledger, self.task, self.request["packet"], locked=True)

    def test_remote_recovery_uses_fixed_argv_and_checks_the_receipt(self):
        self.patch(effects.herdr, "deliver_hc", return_value={"id": "wake-1", "result": "failed",
                                                              "why": "gone", "kind": "not_found"})
        core = self.request["hc_machine"]
        self.patch(effects.herdr, "terminal_address", return_value=f"{core}/t4")
        got = {"id": "wake-1", "result": "resumed", "why": "resumed remotely"}
        self.call.return_value = {"code": 0, "timed_out": False, "truncated": False,
                                  "stdout": base64.b64encode(json.dumps(got).encode()).decode()}
        self.assertEqual(effects.deliver_herdr_wake(self.request), got)
        self.assertEqual(self.call.call_args.args, ("machine.exec",))
        args = self.call.call_args.kwargs
        self.assertEqual((args["argv"], args["on"]), (["cos", "herdr-resume-wake"], core))
        self.assertNotIn("line", args)
        self.assertEqual(json.loads(base64.b64decode(args["input"])), self.request)
        self.call.return_value["timed_out"] = True
        self.assertEqual(effects.deliver_herdr_wake(self.request)["result"], "unknown")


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

    def test_a_branch_read_asks_for_its_prs_heads_alone(self):
        tree, sent = "https://github.com/o/r/tree/feat", []
        pr = {"state": "OPEN", "number": 7, "url": "https://github.com/o/r/pull/7", "headRefName": "feat",
              "headRefOid": "s1", "headRepository": {"nameWithOwner": "o/r"}}

        def gh(url, *args, **kwargs):
            sent.append(args[-1])
            return json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequests": {"nodes": [pr]}},
                                        "p1": {"pullRequest": node(url=pr["url"])}}})
        with mock.patch.object(prstate, "gh", gh):
            got = prstate.states([tree, pr["url"]])
        self.assertEqual(got[tree], {"state": "OPEN", "number": 7, "url": pr["url"], "branch": "feat", "sha": "s1",
                                     "head_repo": "o/r", "viewer": "me"})
        self.assertEqual(got[pr["url"]]["checks"]["rollup"], "SUCCESS")
        branch, one = sent[0].split("p0:")[1].split("p1:")
        self.assertNotIn("...pr", branch, "ten PRs of a branch at the full fragment cost 21 points a read")
        self.assertIn("...pr", one)
        with mock.patch.object(prstate, "gh", gh):
            prstate.states([tree])
        self.assertNotIn("fragment", sent[1], "GraphQL refuses a fragment no alias uses")

    def test_the_base_sha_is_in_a_conflicts_wake_key_alone(self):
        key = lambda **more: prstate.derive(node(**more))["wake_key"]
        self.assertNotEqual(key(mergeable="CONFLICTING"), key(mergeable="CONFLICTING", baseRefOid="b2"))
        self.assertTrue(key(mergeable="CONFLICTING").endswith("/b1"))
        red = {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
            {"name": "unit", "conclusion": "FAILURE"}]}}}}]}}
        self.assertEqual(key(**red), key(**red, baseRefOid="b2"))


if __name__ == "__main__":
    unittest.main()
