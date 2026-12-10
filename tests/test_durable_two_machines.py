import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, arrived, ingress, wait_until
from test_durable_pr import URL, Wakes, conv, footer

import cos
from cos.bin import prstate
from cos.bin.ingress import lit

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
# <owner hash> [<session> <block>]" of far/stub/panes (cleanup --name drops the caller's worker of that name, logged
# to rex-agents.log), gh reading the PR's state from far/stub/pr-state, and wt-impl removing the branch's worktree.
FAR_CLOSE = {
    "ledger": f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
              f'from cos.ledger.cli import main; sys.exit(main())" "$@"',
    "rex-agents": """
if [ "$1 $2" = "status --all" ]; then
  jq -Rn '[inputs | select(length > 0) | split(" ") | {name: .[0], owner: .[1], session: .[2], block: .[3]}]
    | {workers: .}' "$STUB/panes"; exit
fi
echo "$*" >>"$STUB/rex-agents.log"
me=$(printf 'claude-code:%s' "$CLAUDE_CODE_SESSION_ID" | shasum -a 256 | cut -c 1-16)
[ "$1 $2" = "cleanup --name" ] || exit 2
awk -v n="$3" -v o="$me" '!($1 == n && $2 == o)' "$STUB/panes" >"$STUB/panes.new"; mv "$STUB/panes.new" "$STUB/panes"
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


def shows(state, ago=0):
    """A lead's Rex pane whose agent status record reads state, written ago seconds back."""
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))
    return dict(AGENT, program_status={"records": [{"state": state, "updated_at": at}]})


class FarLeads(Wakes):
    """far with a ledger of lead tasks, whose host runs the real `cos close` on them."""
    DELIVER_S = "30"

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
        """Lead task t<n> of PR n on far, its worktree checked out, its lead c<n>-1 a live worker of the chief in pane
        block:far-<n>-1 with its rex-agents record."""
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
            f.write(f"lead-{n} {chief} session:p block:far-{n}-1\n")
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

    def on_far(self, n, k, live=True, pane=AGENT):
        if live:
            (self.far.stubs / f"who-c{n}-{k}.json").write_text(json.dumps({"person": "far", "sessions": [
                {"is_me": True, "status": "online", "address": f"far/s{n}-{k}", "since": 1}]}))
            self.far.rex_shows(f"far-{n}-{k}", pane)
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

    def asked(self, n):
        """The kind of each close request for PR n's lead that went to far's cos-actions, in order."""
        sent = [json.loads(e.split(" ", 2)[2]) for e in self.sends(n) if e.startswith("send far/cos-actions ")]
        return [k for r in sent if r["conv"] == conv(n, 1) for k in ("close", "close_idle") if k in r]

    def reaps(self, n):
        """Each Owner.reap of PR n's lead: its invocation id, idempotency key and status, when it was sent (epoch
        seconds) and the seconds it was sent to wait."""
        # Restate 1.8 fills scheduled_start_at in a SELECT * only, not when the column is named.
        rows = ingress.query(f"SELECT * FROM sys_invocation WHERE target = {lit(f'Owner/{conv(n, 1)}/reap')} "
                             "ORDER BY created_at")
        return [{"id": r["id"], "key": r["idempotency_key"], "status": r["status"], "at": prstate.epoch(r["created_at"]),
                 "wait": prstate.epoch(r["scheduled_start_at"]) - prstate.epoch(r["created_at"])
                 if r.get("scheduled_start_at") else 0} for r in rows]

    def args(self, inv):
        """The arg the invocation inv ran with, then the arg of each one-way call it sent, from its journal."""
        rows = ingress.query(f"SELECT * FROM sys_journal WHERE id = {lit(inv)} "
                             "AND entry_type IN ('Command: Input', 'Command: OneWayCall')")
        cmds = [json.loads(r["entry_json"])["Command"] for r in sorted(rows, key=lambda r: int(r["index"]))]
        return [json.loads(bytes(c["Input"]["payload"] if "Input" in c else c["OneWayCall"]["request"]["parameter"]))
                for c in cmds]

    def told(self, n, k=1):
        return self.state(n)["told"][conv(n, k)]

    def answered(self, n):
        """(kind, result, the time it came) of each close request for PR n's lead the stub answered on me."""
        return [(next(k for k in ("close", "close_idle") if k in r["request"]), r["reply"]["result"], r["at"])
                for r in self.deliveries(n, close=True)]

    def busy_on_me(self, n):
        """PR n merged, its lead's machine me, the stub, whose close_idle answer is busy (the file that holds it), and
        its first busy retry scheduled."""
        answer = self.h.stubs / f"close_idle-c{n}-1"
        answer.write_text("busy: its pane reads working")
        self.addCleanup(answer.unlink, missing_ok=True)
        self.subscribe(n, 1)
        self.observe(n, state="MERGED", flags=())
        wait_until(lambda: [r for r in self.reaps(n) if r["status"] == "scheduled"], timeout=60)
        return answer

    def reap(self, n, **arg):
        """An Owner.reap of PR n's lead, as a retry, or an earlier build's reap, sends it."""
        return self.h.wait_completed(self.h.send("Owner", conv(n, 1), "reap",
                                                 {"pr": URL.format(n), "notice": "delivered", **arg}))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class CloseAtOnceTests(FarLeads, unittest.TestCase):
    """A lead's ledger task closed on its machine, far, as soon as its pane reads that its turn is over after it was
    told its PR ended; the bound, an ack delay (COS_ACK_S) after that, is 600 s here, so no close waits it out."""
    ACK_S = "600"

    def test_a_merged_prs_idle_lead_is_closed_right_after_its_end_notice_and_its_watcher_is_not(self):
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
        lead = self.closes(801, 1)
        self.assertEqual((lead["to"], lead["result"]), ("far", "delivered"), lead)
        self.assertEqual(lead["why"], f"closed t801: {URL.format(801)} MERGED, state=done")
        self.assertLess(lead["at"] - prstate.epoch(self.told(801)), 60, "closed right after its notice, not 600 s on")
        self.assertEqual(self.asked(801), ["close_idle"])
        self.assertEqual((self.show(801)["state"], self.panes(801), wt.exists()), ("done", [], False))
        self.assertEqual((self.far.stubs / "rex-agents.log").read_text().count("cleanup --name lead-801"), 1)
        self.assertEqual(len([p for p in (self.far.stubs / "panes").read_text().splitlines()
                              if p.startswith("decoy-801 ")]), 1, "the chief's other worker stays")
        watcher = self.closes(801, 2)
        self.assertEqual((watcher["result"], watcher["why"]), (
            "delivered", f"no open task here has {conv(801, 2)} as the lead of {URL.format(801)}; nothing to close"))
        self.assertEqual(self.items(801), [])
        [item] = self.told_items(801)
        self.assertEqual((item["from"], item["key"], item["text"]), (
            "heartbeat", f"auto-close:t801:{self.told(801)}",
            f"{URL.format(801)} ended and cos closed its lead lead-801 (t801): {lead['why']}"))
        self.assertIn(f"{conv(801, 1)}: delivered: closed t801", self.h.log("host-far"))
        # A second trigger for the same end asks nothing again.
        self.reap_again(801)
        self.assertEqual(self.closes(801, 1), lead)
        self.assertEqual((self.far.stubs / "rex-agents.log").read_text().count("cleanup --name lead-801"), 1)
        self.assertEqual(self.told_items(801), [item])

    def test_a_lead_waiting_on_a_prompt_or_in_error_is_closed_at_once_too(self):
        for n, state in ((807, "blocked"), (808, "error")):
            with self.subTest(state=state):
                self.task(n)
                (self.far.stubs / "pr-state").write_text("MERGED\n")
                self.on_far(n, 1, pane=shows(state))
                self.observe(n, state="MERGED", flags=())
                got = self.closes(n, 1)
                self.assertEqual((got["result"], got["why"]), ("delivered", f"closed t{n}: {URL.format(n)} MERGED, "
                                                                            "state=done"))
                self.assertLess(got["at"] - prstate.epoch(self.told(n)), 60)
                self.assertEqual(self.asked(n), ["close_idle"])

    def test_a_working_hung_or_unread_lead_is_busy_and_asked_again_a_minute_later(self):
        # A record with no time breaks Rex's schema, so cos board reads nothing of that pane.
        unread = dict(AGENT, program_status={"records": [{"state": "working"}]})
        for n, pane, state in ((810, shows("working"), "working"), (811, shows("working", ago=2 * 3600), "hung"),
                               (812, unread, "unread")):
            with self.subTest(state=state):
                wt = self.task(n)
                (self.far.stubs / "pr-state").write_text("MERGED\n")
                self.on_far(n, 1, pane=pane)
                self.observe(n, state="MERGED", flags=())
                [retry] = wait_until(lambda: [r for r in self.reaps(n) if r["status"] == "scheduled"], timeout=60)
                self.assertEqual(retry["key"], f"reap:{URL.format(n)}:{conv(n, 1)}:{self.told(n)}:1:busy1")
                self.assertAlmostEqual(retry["wait"], 60, delta=1)
                self.assertIn(f"{conv(n, 1)}: busy: lead-{n}'s pane reads {state}, so cos close waits for its turn "
                              "to end", self.h.log("host-far"))
                self.assertEqual(self.asked(n), ["close_idle"])
                self.assertEqual((self.show(n)["state"], len(self.panes(n)), wt.is_dir(), self.items(n)),
                                 ("review", 1, True, []))
                self.assertNotIn("close", self.owner(n, 1) or {}, "a busy answer is not kept")

    def test_a_busy_chain_ends_once_the_lead_is_told_again_or_its_pr_reopens(self):
        self.task(813)
        (self.far.stubs / "pr-state").write_text("CLOSED\n")
        self.on_far(813, 1, pane=shows("working"))
        self.observe(813, state="CLOSED", flags=())
        wait_until(lambda: [r for r in self.reaps(813) if r["status"] == "scheduled"], timeout=60)
        told = self.told(813)
        retry = lambda at: self.h.wait_completed(self.h.send("Owner", conv(813, 1), "reap", {
            "pr": URL.format(813), "told": at, "busy": 1}))
        # The retry of an earlier end, then the retry of this one once the PR reopened, asks nothing.
        retry("2026-01-01T00:00:00Z")
        self.observe(813, "c2")
        self.assertNotIn("told", self.state(813))
        retry(told)
        self.assertEqual(self.asked(813), ["close_idle"])
        self.assertNotIn("close", self.owner(813, 1) or {})

    def test_a_retry_closes_at_the_bound_it_carries_not_one_rebuilt_from_told(self):
        self.busy_on_me(817)
        # A busy retry late in its chain: its bound is 2 s off, while told and the ack delay put one 600 s off.
        by = time.time() + 2
        self.reap(817, told=self.told(817), busy=1, by=by)
        got = self.closes(817, 1)
        self.assertEqual((got["to"], got["result"]), ("me", "delivered"))
        self.assertEqual([(k, result) for k, result, _ in self.answered(817)],
                         [("close_idle", "busy"), ("close_idle", "busy"), ("close", "delivered")])
        self.assertGreaterEqual(self.answered(817)[-1][2], by, "no close before the bound")
        # A reap with no bound is one an earlier build scheduled an ack delay after told, so it is due: it closes,
        # though told here is seconds back.
        self.busy_on_me(818)
        self.reap(818, told=self.told(818))
        self.assertEqual([(k, result) for k, result, _ in self.answered(818)],
                         [("close_idle", "busy"), ("close", "delivered")])
        self.assertEqual((self.owner(818, 1)["close"]["told"], self.owner(818, 1)["close"]["result"]),
                         (self.told(818), "delivered"))

    def test_the_first_reap_carries_the_bound_an_ack_delay_after_pr_report_took_the_notice(self):
        self.busy_on_me(822)
        first, retry = self.reaps(822)
        arg, sent = self.args(first["id"])
        told = prstate.epoch(self.told(822))
        # told is the report's time to the second; the bound, set by the reap's sender, is that time plus 600 s.
        self.assertTrue(told + 600 <= arg["by"] < told + 601, (arg, self.told(822)))
        self.assertEqual((sent["by"], sent["busy"], retry["status"]), (arg["by"], 1, "scheduled"),
                         "the busy retry carries the same bound")

    def test_a_reap_whose_by_is_no_finite_number_is_refused_before_any_request(self):
        self.busy_on_me(823)
        asked = self.answered(823)
        # The handler's own refusal (a TerminalError, answered at once), whose message the ingress cuts to 300 bytes.
        for by in (False, "", 1e300, 10 ** 400):
            with self.subTest(by=by), self.assertRaisesRegex(ingress.Error, r'HTTP 500: .*"message":"Owner\.reap: \{'):
                self.h.call("Owner", conv(823, 1), "reap",
                            {"pr": URL.format(823), "told": self.told(823), "notice": "delivered", "busy": 1, "by": by})
        self.assertEqual(self.answered(823), asked)

    def test_a_resumed_answer_to_close_idle_is_unknown_and_asked_again_at_a_far_bound(self):
        answer = self.busy_on_me(821)
        answer.write_text("resumed: a session resumed")
        # A bound farther off than an ack delay (600 s here), as one set before COS_ACK_MIN was cut.
        by = time.time() + 1200
        self.reap(821, told=self.told(821), busy=1, by=by)
        got = self.owner(821, 1)["close"]
        self.assertEqual((got["result"], got["why"], got["try"]), ("unknown", "me/cos-actions sent no deliver reply", 1))
        [retry] = [r for r in self.reaps(821) if r["key"] == f"reap:{URL.format(821)}:{conv(821, 1)}:{self.told(821)}:2"]
        self.assertAlmostEqual(retry["at"] + retry["wait"], by, delta=2, msg="at the bound, not an ack delay on")
        self.assertEqual(self.popups(821), [])

    def test_an_unknown_answer_before_the_bound_is_asked_again_at_the_bound_not_an_ack_delay_on(self):
        answer = self.busy_on_me(819)
        answer.write_text("unknown: no ledger here")
        by = time.time() + 3
        self.reap(819, told=self.told(819), busy=1, by=by)
        got = self.closes(819, 1)
        self.assertEqual((got["result"], got["try"]), ("delivered", 2))
        key = f"reap:{URL.format(819)}:{conv(819, 1)}:{self.told(819)}"
        [retry] = [r for r in self.reaps(819) if r["key"] == f"{key}:2"]
        self.assertLessEqual(retry["wait"], 4, "at the bound, not an ack delay (600 s) on")
        self.assertEqual([(k, result) for k, result, _ in self.answered(819)],
                         [("close_idle", "busy"), ("close_idle", "unknown"), ("close", "delivered")])
        self.assertGreaterEqual(self.answered(819)[-1][2], by, "no close before the bound")
        self.assertEqual(self.popups(819), [])


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class AutoCloseTests(FarLeads, unittest.TestCase):
    """A lead's ledger task closed on its machine, far, after it was told its PR ended, at the bound, an ack delay
    (COS_ACK_S, 4 s here) after that, at the latest."""
    ACK_S = "4"

    def test_a_working_lead_is_closed_at_the_bound_whatever_its_pane_reads(self):
        wt = self.task(814)
        (self.far.stubs / "pr-state").write_text("MERGED\n")
        self.on_far(814, 1, pane=shows("working"))
        self.observe(814, state="MERGED", flags=())
        got = self.closes(814, 1)
        self.assertEqual((got["result"], got["why"]),
                         ("delivered", f"closed t814: {URL.format(814)} MERGED, state=done"))
        self.assertGreaterEqual(got["at"], prstate.epoch(self.told(814)) + 4)
        first, *_, last = self.reaps(814)
        self.assertGreaterEqual(last["at"] + last["wait"], self.args(first["id"])[0]["by"],
                                "the plain close's reap starts at the bound PR.report set, or later")
        self.assertEqual(self.asked(814), ["close_idle", "close"])
        self.assertIn(f"{conv(814, 1)}: busy: lead-814's pane reads working", self.h.log("host-far"))
        self.assertEqual((self.show(814)["state"], self.panes(814), wt.exists()), ("done", [], False))

    def test_an_older_host_that_refuses_close_idle_is_asked_to_close_at_the_bound(self):
        # A host from before close_idle reads a request with no close key as a deliver request, which needs a cwd.
        (self.h.stubs / "close_idle-c815-1").write_text("failed: bad request: cwd must be an absolute path")
        self.addCleanup((self.h.stubs / "close_idle-c815-1").unlink)
        self.subscribe(815, 1)
        self.observe(815, state="MERGED", flags=())
        got = self.closes(815, 1)
        self.assertEqual((got["result"], got["why"]), ("delivered", "the stub closes nothing"))
        asked = self.answered(815)
        self.assertEqual([(k, result) for k, result, _ in asked], [("close_idle", "failed"), ("close", "delivered")])
        self.assertGreaterEqual(asked[1][2], prstate.epoch(self.told(815)) + 4, "no close before the bound")
        self.assertEqual(self.popups(815), [])

    def test_busy_answers_close_idle_only_and_use_up_no_try(self):
        # busy to a plain close is no deliver reply, which the Owner reads as unknown.
        for kind in ("close_idle", "close"):
            (self.h.stubs / f"{kind}-c816-1").write_text("busy: its pane reads working")
            self.addCleanup((self.h.stubs / f"{kind}-c816-1").unlink)
        self.subscribe(816, 1)
        self.observe(816, state="MERGED", flags=())
        wait_until(lambda: [r["status"] for r in self.reaps(816)] == ["completed"] * 4, timeout=60)
        key = f"reap:{URL.format(816)}:{conv(816, 1)}:{self.told(816)}"
        self.assertEqual([r["key"] for r in self.reaps(816)], [key, f"{key}:1:busy1", f"{key}:2", f"{key}:3"])
        self.assertEqual([k for k, _, _ in self.answered(816)], ["close_idle", "close", "close", "close"])
        self.assertEqual((self.owner(816, 1)["close"]["result"], self.owner(816, 1)["close"]["try"]), ("unknown", 3))
        [popup] = self.popups(816)
        self.assertIn(f"{URL.format(816)} ended, and the task {conv(816, 1)} leads on it was not closed on me: "
                      "me/cos-actions sent no deliver reply", popup)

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
        why = (f"cos-close: t803: worktree {wt} has uncommitted changes, the human's to keep or drop: ledger ask - "
               '"<question naming t803>" --to human --option "<your pick, keep or drop>: <desc>" --option "<the other>: <desc>"')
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

    def test_an_entry_that_names_no_machine_at_the_bound_pops_up_the_human_instead_of_closing_on_the_orchestrator(self):
        self.call(806, "subscribe", {"sub": {"conv": conv(806, 1), "worktree": "/w", "via": "push"}})
        self.observe(806, state="MERGED", flags=())
        wait_until(lambda: [r["status"] for r in self.reaps(806)] == ["completed"] * 2, timeout=30)
        key = f"reap:{URL.format(806)}:{conv(806, 1)}:{self.told(806)}"
        self.assertEqual([r["key"] for r in self.reaps(806)], [key, f"{key}:1:busy1"])
        self.assertAlmostEqual(self.reaps(806)[1]["wait"], 4, delta=1, msg="the first waits for the bound")
        self.assertEqual(self.owner(806, 1)["close"]["why"], "its subscriber entry names no machine")
        self.assertEqual(self.deliveries(806, close=True), [])
        [popup] = self.popups(806)
        self.assertIn(f"{URL.format(806)} ended, and the task {conv(806, 1)} leads on it was not closed on its machine",
                      popup)

    def test_a_machine_a_subscribe_names_before_the_bound_gets_the_close(self):
        self.call(820, "subscribe", {"sub": {"conv": conv(820, 1), "worktree": "/w", "via": "push"}})
        self.observe(820, state="MERGED", flags=())
        wait_until(lambda: [r["status"] for r in self.reaps(820)] == ["completed", "scheduled"], timeout=30)
        self.assertEqual(((self.owner(820, 1) or {}).get("close"), self.popups(820)), (None, []),
                         "before the bound, no machine keeps nothing and pops up no one")
        self.subscribe(820, 1)
        got = self.closes(820, 1)
        self.assertEqual((got["to"], got["result"]), ("me", "delivered"))
        self.assertEqual([k for k, _, _ in self.answered(820)], ["close"])
        self.assertEqual(self.popups(820), [])


if __name__ == "__main__":
    unittest.main()
