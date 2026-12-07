import hashlib
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, arrived, ingress, wait_until
from test_durable_pr import URL, Wakes, conv, footer

import cos

AGENT = {"process": {"foreground": {"name": "2.1.332"}},
         "program_status": {"records": [{"state": "idle", "updated_at": "2026-11-28T14:45:00+01:00"}]}}


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class TwoMachineTests(Wakes, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            cls.far = durable_harness.Machine(cls.h, "far")
        except BaseException:
            cls.h.stop()
            raise

    def live_on_far(self, n, pane=True):
        (self.far.stubs / f"who-c{n}-1.json").write_text(json.dumps({"person": "far", "sessions": [
            {"is_me": True, "status": "online", "address": f"far/s{n}", "since": 1}]}))
        if pane:
            self.far.rex_shows(f"far-{n}", AGENT)

    def gone_on_far(self, n):
        transcript = self.far.home / ".claude" / "projects" / "-wt" / f"c{n}-1.jsonl"
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcript.write_text("{}\n")

    def subscribe_on_far(self, n):
        self.call(n, "subscribe", {"sub": {"conv": conv(n, 1), "worktree": str(self.far.cwd), "via": "push",
                                           "person": "far", "pane": f"block:far-{n}", "cwd": str(self.far.cwd)}})

    def delivery(self, n):
        return self.owner(n, 1)["delivery"]

    def arrived(self, machine, n):
        stubs = self.far.stubs if machine == "far" else self.h.stubs
        return [(to, text) for to, text in arrived(stubs) if re.search(re.escape(URL.format(n)) + r"(?!\d)", text)]

    def assert_a_wake(self, text, n):
        lines = text.split("\n")
        self.assertTrue(lines[0].startswith(f"WAKE ci-failed · PR #{n} @ aaaaaaa"), lines[0])
        self.assertEqual(lines[-3:], footer(n, "none"))

    def test_a_live_session_on_far_gets_its_wake_from_fars_host(self):
        self.live_on_far(701)
        self.subscribe_on_far(701)
        self.observe(701)
        got = self.delivery(701)
        self.assertEqual((got["to"], got["result"]), ("far", "delivered"), got)
        [(to, text)] = self.arrived("far", 701)
        self.assertEqual(to, "far/s701")
        self.assert_a_wake(text, 701)
        self.assertEqual(self.arrived("me", 701), [])
        self.assertEqual(self.state(701)["owner"], conv(701, 1))

    def test_a_gone_session_on_far_is_resumed_there_with_its_wake(self):
        self.gone_on_far(702)
        self.subscribe_on_far(702)
        self.observe(702)
        got = self.delivery(702)
        self.assertEqual((got["to"], got["result"]), ("far", "resumed"), got)
        [(to, text)] = self.arrived("far", 702)
        self.assertEqual(to, "claude --resume c702-1")
        self.assert_a_wake(text, 702)
        self.assertEqual(self.arrived("me", 702), [])
        self.assertEqual(self.state(702)["owner"], conv(702, 1))

    def test_an_earlier_builds_entry_with_no_person_is_woken_on_its_addresss_machine(self):
        self.live_on_far(703, pane=False)
        entry = {"owner": conv(703, 1), "conv": conv(703, 1), "address": "far/s703", "worktree": str(self.far.cwd),
                 "via": "watch", "status": "active", "since": "2026-11-01T00:00:00Z", "push": None, "offline": None}
        self.put(703, lambda st: st.update(subscribers=[entry]))
        self.observe(703)
        got = self.delivery(703)
        self.assertEqual((got["to"], got["result"]), ("far", "delivered"), got)
        self.assertEqual([to for to, _ in self.arrived("far", 703)], ["far/s703"])
        self.assertEqual(self.arrived("me", 703), [])

    def test_a_merged_prs_end_notice_reaches_its_push_only_session_on_far(self):
        self.live_on_far(704)
        self.subscribe_on_far(704)
        self.observe(704, state="MERGED", flags=())
        want = (f"cos: o/r#704 {URL.format(704)} merged; nothing more comes for it. "
                "Carry on with what waited on it, if anything.")
        self.assertEqual(self.arrived("far", 704), [("far/s704", want)])
        self.assertEqual(self.arrived("me", 704), [])
        st = self.state(704)
        self.assertEqual((list(st["told"]), "ended" in st), ([conv(704, 1)], True))

    def test_a_request_handed_to_fars_host_twice_acts_once(self):
        self.live_on_far(705)
        self.flag(self.far.hands_each_request_twice)
        self.subscribe_on_far(705)
        self.observe(705)
        got = self.delivery(705)
        wait_until(lambda: self.h.log("host-far").count(got["id"]) == 2)
        self.assertEqual((got["to"], got["result"]), ("far", "delivered"), got)
        self.assertEqual(len(self.arrived("far", 705)), 1)
        self.assertEqual(self.delivery(705), got)

    def doctor_on_far(self, commit):
        ps = self.h.dir / "far-ps" / "ps"
        ps.parent.mkdir(exist_ok=True)
        ps.write_text('#!/bin/sh\necho "9 ?? /far/.reason/bin/reason-network listen --as cos-actions --wait 60"\n')
        ps.chmod(0o755)
        code = (f"import sys, cos; cos.__commit__ = {commit!r}; from cos import cli; "
                "sys.exit(cli.main(['doctor', '--alert']))")
        return subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60,
                              env=dict(self.far.env, PATH=f"{ps.parent}:{self.far.env['PATH']}"))

    def test_far_on_another_commit_than_the_orchestrators_endpoint_says_so(self):
        self.assertEqual(ingress.build(), {"version": cos.__version__, "commit": cos.__commit__})
        same = self.doctor_on_far(cos.__commit__)
        self.assertEqual((same.returncode, same.stdout, same.stderr), (0, "", ""))
        other = self.doctor_on_far("f0f0f0f")
        want = (f"this machine runs cos {cos.__version__} (f0f0f0f) and the orchestrator cos {cos.__version__}: a "
                "deliver request or reply that changed between two builds can fail with no error, so wakes stop; "
                "install one build on both, the orchestrator first")
        self.assertEqual((other.returncode, other.stdout, other.stderr), (1, f"PROBLEM {want}\n", ""))
        self.assertIn(f"send --notify far cos doctor: {want}", (self.far.stubs / "reason-network.log").read_text())


# far's commands for a real `cos close`: this tree's ledger, rex-agents whose live workers are the lines "<name>
# <owner hash>" of far/stub/panes (cleanup --name drops the caller's worker of that name, logged to
# rex-agents.log), gh reading the PR's state from far/stub/pr-state, and wt-impl removing the branch's worktree.
FAR_CLOSE = {
    "ledger": f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
              f'from cos.ledger.cli import main; sys.exit(main())" "$@"',
    "rex-agents": """
if [ "$1 $2" = "status --all" ]; then
  jq -Rn '{workers: [inputs | select(length > 0) | split(" ") | {name: .[0], owner: .[1]}]}' "$STUB/panes"; exit
fi
echo "$*" >>"$STUB/rex-agents.log"
me=$(printf 'claude-code:%s' "$CLAUDE_CODE_SESSION_ID" | shasum -a 256 | cut -c 1-16)
[ "$1 $2" = "cleanup --name" ] || exit 2
grep -vxF "$3 $me" "$STUB/panes" >"$STUB/panes.new"; mv "$STUB/panes.new" "$STUB/panes"
""",
    "gh": '[ "$1 $2" = "api graphql" ] && jq -nc --arg s "$(cat "$STUB/pr-state")" '
          '\'{data: {p0: {pullRequest: {state: $s, headRefOid: "a1"}}}}\'; [ "$1 $2" != "auth token" ]',
    "wt-impl": """
[ "$1" = rm ] || exit 2
wt=$(git worktree list --porcelain | awk -v b="branch refs/heads/$2" '/^worktree /{w=substr($0, 10)} $0 == b {print w}')
git worktree remove "$wt"
""",
}
CHIEF = "claude-code:chief-1"


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class AutoCloseTests(Wakes, unittest.TestCase):
    """A lead's ledger task closed on its machine, far, an ack delay after it was told its PR ended."""
    ACK_S, DELIVER_S = "4", "30"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            cls.far = durable_harness.Machine(cls.h, "far")
        except BaseException:
            cls.h.stop()
            raise
        bin_dir = cls.far.stubs.parent / "bin"
        for name, body in FAR_CLOSE.items():
            path = bin_dir / name
            path.write_text(f"#!/bin/sh\nSTUB={str(cls.far.stubs)!r}\n"
                            f"export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1\n{body}\n")
            path.chmod(0o755)
        cls.ledger_dir = Path(cls.far.env["COS_STATE"]) / "far-ledger"
        cls.repo = cls.far.stubs.parent / "repo"
        git = lambda *a: subprocess.run(["git", "-C", str(cls.repo), *a], check=True, capture_output=True,
                                        env=dict(cls.far.env, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1"))
        cls.repo.mkdir()
        git("init", "-q", "-b", "main")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
        cls.git = staticmethod(git)

    def ledger(self, *args):
        got = subprocess.run(["ledger", *args], capture_output=True, text=True, timeout=30,
                             env=dict(self.far.env, LEDGER_DIR=str(self.ledger_dir)))
        self.assertEqual(got.returncode, 0, got.stderr)
        return got.stdout

    def task(self, n, state="review"):
        """Lead task t<n> of PR n on far, its worktree checked out, its lead c<n>-1 a live worker of the chief with
        its rex-agents record."""
        wt = self.repo / ".worktrees" / f"feat-{n}"
        self.git("worktree", "add", "-q", "-b", f"feat-{n}", str(wt))
        self.ledger("new", f"t{n}", f"task {n}", "--lead", f"lead-{n}")
        self.ledger("set", f"t{n}", "state=active")
        if state != "active":
            self.ledger("set", f"t{n}", f"state={state}")
        self.ledger("set", f"t{n}", f"pr={URL.format(n)}", f"branch=feat-{n}", f"worktree={wt}",
                    f"owner={CHIEF}")
        self.ledger("set", f"t{n}", f"lead_conversation={conv(n, 1)}")
        chief = hashlib.sha256(CHIEF.encode()).hexdigest()[:16]
        with (self.far.stubs / "panes").open("a") as f:
            f.write(f"lead-{n} {chief}\n")
        # The worker record cos start leaves, which names its ledger, task and worktree.
        record = Path(self.far.env["XDG_STATE_HOME"]) / "rex-agents" / "workers" / chief / f"lead-{n}.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"kind": "claude", "id": f"c{n}-1", "cwd": str(wt),
                                      "env": [f"LEDGER_DIR={self.ledger_dir}", f"LEDGER_AS=t{n}"]}))
        return wt

    def show(self, n):
        return json.loads(self.ledger("show", "--json", f"t{n}"))

    def items(self, n):
        return [e for e in self.show(n)["history"] if e["kind"] == "ask"]

    def told_items(self, n):
        """The open driver items on no task that name PR n."""
        return [i for i in json.loads(self.ledger("inbox", "--all", "--json"))
                if i["task"] is None and i["to"] == "driver" and URL.format(n) in i["text"]]

    def panes(self, n):
        return [line for line in (self.far.stubs / "panes").read_text().splitlines() if line.startswith(f"lead-{n} ")]

    def on_far(self, n, k, live=True):
        if live:
            (self.far.stubs / f"who-c{n}-{k}.json").write_text(json.dumps({"person": "far", "sessions": [
                {"is_me": True, "status": "online", "address": f"far/s{n}-{k}", "since": 1}]}))
            self.far.rex_shows(f"far-{n}-{k}", AGENT)
        self.call(n, "subscribe", {"sub": {"conv": conv(n, k), "worktree": str(self.far.cwd), "via": "push" if k == 1
                                           else "watch", "person": "far", "pane": f"block:far-{n}-{k}",
                                           "cwd": str(self.far.cwd)}})

    def reap_again(self, n):
        """A second trigger for the lead's reap, at the told time it was scheduled with."""
        told = self.state(n)["told"][conv(n, 1)]
        self.h.wait_completed(self.h.send("Owner", conv(n, 1), "reap", {"pr": URL.format(n), "told": told}))

    def closes(self, n, k):
        """The close reply the Owner keeps, once its machine answered it."""
        return wait_until(lambda: ((self.owner(n, k) or {}).get("close") or {}).get("result") not in (None, "unknown")
                          and self.owner(n, k)["close"], timeout=60)

    def test_a_merged_prs_lead_is_closed_after_its_end_notice_and_its_watcher_is_not(self):
        wt = self.task(801)
        with (self.far.stubs / "panes").open("a") as f:
            f.write(f"decoy-801 {hashlib.sha256(CHIEF.encode()).hexdigest()[:16]}\n")
        (self.far.stubs / "pr-state").write_text("MERGED\n")
        self.on_far(801, 1)
        self.on_far(801, 2)
        self.observe(801, state="MERGED", flags=())
        notice = (f"cos: o/r#801 {URL.format(801)} merged; nothing more comes for it. "
                  "Carry on with what waited on it, if anything.")
        got = [(to, text) for to, text in arrived(self.far.stubs) if URL.format(801) in text]
        self.assertEqual(sorted(got), [("far/s801-1", notice), ("far/s801-2", notice)])
        sends = [line for line in (self.far.stubs / "reason-network.log").read_text().splitlines()
                 if line.startswith("send ") and URL.format(801) in line]
        self.assertEqual(sorted(sends), [f"send --fyi far/s801-1 {notice}", f"send far/s801-2 {notice}"],
                         "the lead's notice starts no turn; the watcher's wakes it")
        self.assertEqual((self.show(801)["state"], len(self.panes(801)), wt.is_dir()), ("review", 1, True),
                         "the lead's task stays open through its ack delay")
        lead = self.closes(801, 1)
        self.assertEqual((lead["to"], lead["result"]), ("far", "delivered"), lead)
        self.assertEqual(lead["why"], f"closed t801: {URL.format(801)} MERGED, state=done")
        self.assertEqual((self.show(801)["state"], self.panes(801), wt.exists()), ("done", [], False))
        self.assertEqual((self.far.stubs / "rex-agents.log").read_text().count("cleanup --name lead-801"), 1)
        self.assertEqual(len([p for p in (self.far.stubs / "panes").read_text().splitlines()
                              if p.startswith("decoy-801 ")]), 1, "the chief's other worker stays")
        watcher = self.closes(801, 2)
        self.assertEqual((watcher["result"], watcher["why"]), (
            "delivered", f"no open task here has {conv(801, 2)} as the lead of {URL.format(801)}; nothing to close"))
        self.assertEqual(self.items(801), [])
        [item] = self.told_items(801)
        told = self.state(801)["told"][conv(801, 1)]
        self.assertEqual((item["from"], item["key"], item["text"]), (
            "heartbeat", f"auto-close:t801:{told}",
            f"{URL.format(801)} ended and cos closed its lead lead-801 (t801): {lead['why']}"))
        self.assertIn(f"{conv(801, 1)}: delivered: closed t801", self.h.log("host-far"))
        # A second trigger for the same end asks nothing again.
        self.reap_again(801)
        self.assertEqual(self.closes(801, 1), lead)
        self.assertEqual((self.far.stubs / "rex-agents.log").read_text().count("cleanup --name lead-801"), 1)
        self.assertEqual(self.told_items(801), [item])

    def test_a_closed_prs_gone_lead_is_dropped_after_the_fallback(self):
        wt = self.task(802, state="blocked")
        (self.far.stubs / "pr-state").write_text("CLOSED\n")
        self.on_far(802, 1, live=False)
        self.observe(802, state="CLOSED", flags=())
        self.assertEqual(self.state(802)["told"].keys(), {conv(802, 1)}, "a gone lead counts as told")
        got = self.closes(802, 1)
        self.assertEqual(got["why"], f"closed t802: {URL.format(802)} CLOSED, state=dropped")
        self.assertEqual((self.show(802)["state"], self.panes(802), wt.exists()), ("dropped", [], False))

    def test_a_dirty_worktree_stays_and_the_driver_gets_one_item_naming_why(self):
        wt = self.task(803)
        (wt / "wip.txt").write_text("unsaved\n")
        (self.far.stubs / "pr-state").write_text("MERGED\n")
        self.on_far(803, 1)
        self.observe(803, state="MERGED", flags=())
        got = self.closes(803, 1)
        why = f"cos-close: t803: worktree {wt} has uncommitted changes"
        self.assertEqual((got["result"], got["why"]), ("failed", why))
        self.assertEqual((self.show(803)["state"], len(self.panes(803)), wt.is_dir()), ("review", 1, True))
        [item] = self.items(803)
        told = self.state(803)["told"][conv(803, 1)]
        self.assertEqual((item["to"], item["actor"], item["key"]), ("driver", "heartbeat", f"auto-close:t803:{told}"))
        self.assertIn(why, item["text"])
        self.assertEqual(self.told_items(803), [], "a refusal adds no item saying it closed")
        self.reap_again(803)
        self.assertEqual((self.owner(803, 1)["close"], len(self.items(803))), (got, 1),
                         "a second trigger for the same end reruns no refused close")

    def test_a_close_its_machine_cannot_answer_reaps_again_then_pops_up_the_human(self):
        bad = Path(self.far.env["COS_STATE"]) / "unreadable"
        bad.mkdir()
        (bad / "events.jsonl").write_text("not json\n{}\n")
        self.addCleanup(shutil.rmtree, bad)
        (self.far.stubs / "pr-state").write_text("MERGED\n")
        self.on_far(804, 1)
        self.observe(804, state="MERGED", flags=())
        reaps = lambda: [r["status"] for r in self.h.invocations(f"Owner/{conv(804, 1)}/reap")]
        wait_until(lambda: reaps() == ["completed"] * 3, timeout=60)
        popup = [e for e in self.sends(804) if e.startswith("send --notify me ")]
        self.assertEqual(len(popup), 1)
        self.assertIn(f"{URL.format(804)} ended, and the task {conv(804, 1)} leads on it was not closed on far: "
                      "a ledger board could not be read", popup[0])
        # A reap from an earlier end, after the PR reopened and ended again, does nothing.
        self.h.wait_completed(self.h.send("Owner", conv(804, 1), "reap", {"pr": URL.format(804), "told": "stale"}))
        self.assertEqual(len([e for e in self.sends(804) if e.startswith("send --notify me ")]), 1)

    def test_a_live_lead_its_end_notice_did_not_reach_goes_to_the_driver_unclosed(self):
        wt = self.task(805)
        (self.far.stubs / "pr-state").write_text("MERGED\n")
        self.on_far(805, 1)
        fail = self.far.stubs / "fail-far_s805-1"
        fail.touch()
        self.addCleanup(fail.unlink, missing_ok=True)
        self.observe(805, state="MERGED", flags=())
        self.assertIn(conv(805, 1), self.state(805)["told"], "a failed notice is given up, as before")
        got = self.closes(805, 1)
        why = (f"{conv(805, 1)} did not get the end notice of {URL.format(805)}; look at what it is doing, then run "
               "cos close t805 when it is safe")
        self.assertEqual((got["result"], got["why"]), ("failed", why))
        self.assertEqual((self.show(805)["state"], len(self.panes(805)), wt.is_dir()), ("review", 1, True))
        [item] = self.items(805)
        self.assertIn(why, item["text"])

    def test_an_entry_that_names_no_machine_pops_up_the_human_instead_of_closing_on_the_orchestrator(self):
        self.call(806, "subscribe", {"sub": {"conv": conv(806, 1), "worktree": "/w", "via": "push"}})
        self.observe(806, state="MERGED", flags=())
        reaps = lambda: [r["status"] for r in self.h.invocations(f"Owner/{conv(806, 1)}/reap")]
        wait_until(lambda: reaps() == ["completed"], timeout=30)
        self.assertEqual(self.owner(806, 1)["close"]["why"], "its subscriber entry names no machine")
        self.assertEqual([r for r in self.deliveries(806) if "close" in r["request"]], [])
        [popup] = [e for e in self.sends(806) if e.startswith("send --notify me ")]
        self.assertIn(f"{URL.format(806)} ended, and the task {conv(806, 1)} leads on it was not closed on its machine",
                      popup)


if __name__ == "__main__":
    unittest.main()
