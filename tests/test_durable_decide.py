import json
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, ingress, wait_until
from test_durable_poller import GH, checks, node

MERGE = r'''
import json, os, sys
if sys.argv[1:3] == ["pr", "merge"]:
    with open(os.environ["STUB"] + "/merged.log", "a") as f:
        f.write(" ".join(sys.argv[3:]) + "\n")
    sys.exit(0)
if any("viewerDefaultMergeMethod" in a for a in sys.argv):
    # Asked for PR n, its base and head as the poller's fixture holds them.
    vals = dict(a.split("=", 1) for a in sys.argv[3:] if "=" in a and not a.startswith("query="))
    try:
        with open(f"{os.environ['STUB']}/pr-{vals['o']}-{vals['r']}-{vals['n']}.json") as f:
            pr = json.load(f)
    except (KeyError, OSError):
        pr = None
    print(json.dumps({"data": {"repository": {"viewerDefaultMergeMethod": "SQUASH", "pullRequest": pr}}}))
    sys.exit(0)
'''


def url(n):
    return f"https://github.com/dc/r/pull/{n}"


def ready(n, sha):
    return node("dc", n, sha=sha, reviewDecision="APPROVED", commits={"nodes": [{"commit": {
        "committedDate": "2026-11-26T08:00:00Z",
        "statusCheckRollup": {"state": "SUCCESS", "contexts": {"nodes": [{"name": "unit", "conclusion": "SUCCESS"}]}}}}]})


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class DecideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_ACK_S": "600", "COS_NO_CHECKS_S": "2"})
        (cls.h.dir / "gh.py").write_text(MERGE + GH)
        cls.h.stub("gh", f'exec python3 "{cls.h.dir / "gh.py"}" "$@"')
        cls.env = {k: v for k, v in cls.h.env.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        # The fixture's ps shows a human's terminal to the human check (human.py).
        cls.env["PATH"] = f"{ROOT / 'tests/fixtures/bin'}:{cls.env['PATH']}"

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def fixture(self, n, data):
        (self.h.stubs / f"pr-dc-r-{n}.json").write_text(json.dumps(data))

    def live(self, sid, address):
        (self.h.stubs / f"who-{sid}.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def sends(self, key):
        try:
            log = (self.h.stubs / "reason-network.log").read_text()
        except OSError:
            return []
        return [e.rstrip("\n") for e in re.split(r"^(?=(?:send|who) )", log, flags=re.M)
                if e.startswith("send ") and re.search(re.escape(key) + r"(?!\d)", e)]

    def popups(self, key):
        return [e for e in self.sends(key) if e.startswith("send --notify me ")]

    def cos(self, *args, sid=None, code=0):
        env = dict(self.env, **({"CLAUDE_CODE_SESSION_ID": sid} if sid else {}))
        got = subprocess.run([*durable_harness.python_argv(), "-m", "cos.cli", *args], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=300)
        self.assertEqual(got.returncode, code, got.stdout + got.stderr)
        return got

    def queue(self, key):
        return [(i["id"], i["sha"]) for i in json.loads(self.cos("queue", "--json").stdout) if i["pr"] == key]

    def decisions(self, key):
        return [(d["sha"], d["verdict"], d["reason"], d["told"]) for d in self.h.state("PR", key).get("decisions", [])]

    def test_a_cos_watch_pr_pops_up_once_per_head_and_is_decided_once_per_head(self):
        key, item = url(1), "watch:ready:dc/r#1"
        self.fixture(1, ready(1, "d1"))
        self.live("w-1", "me/w1")
        self.cos("watch", key, sid="w-1")
        wait_until(lambda: self.popups(key))
        popup = (f"send --notify me cos dc/r#1: PR 1 {key} is ready to merge (review APPROVED, checks green); "
                 "cos queue lists it")
        self.assertEqual(self.popups(key), [popup])
        self.assertEqual(self.h.state("PR", key)["ready"]["sha"], "d1")
        time.sleep(3)
        self.assertEqual(self.popups(key), [popup])
        self.assertEqual(self.queue(key), [(item, "d1")])

        out = self.cos("decide", item, "reject", "--reason", "split it").stdout
        self.assertEqual(out, f"recorded in {key}'s PR object: reject {item}\ntold me/w1\n")
        rejected = (f"send me/w1 cos decide: the human rejected your PR {key} @ d1: split it\n"
                    "Treat it as a review that requested changes: fix what it names, push once, then end your turn.")
        self.assertEqual([e for e in self.sends(key) if not e.startswith("send --notify")], [rejected])
        self.assertEqual(self.decisions(key), [("d1", "reject", "split it", "me/w1")])
        before = self.h.state("PR", key)
        again = self.h.call("PR", key, "decide", {"sha": "d1", "verdict": "reject", "reason": "split it"},
                            idem=f"decide:{key}:d1:reject")
        self.assertEqual(again, {"recorded": True, "told": "me/w1"})
        self.assertEqual(len(ingress.query("SELECT id FROM sys_invocation WHERE target = "
                                           f"'PR/{key}/decide'")), 1)
        replay = self.h.call("PR", key, "decide", {"sha": "d1", "verdict": "approve", "reason": ""}, idem="other")
        self.assertEqual((replay["recorded"], replay["decided"]["verdict"]), (False, "reject"))
        self.assertEqual((self.h.state("PR", key)["decisions"], len(self.sends(key))), (before["decisions"], 2))
        self.assertEqual(self.queue(key), [])
        self.assertIn("is not in the queue", self.cos("decide", item, "approve", code=1).stderr)

        self.fixture(1, ready(1, "d2"))
        wait_until(lambda: len(self.popups(key)) == 2)
        self.assertEqual(self.queue(key), [(item, "d2")])
        out = self.cos("decide", item, "approve").stdout
        self.assertEqual(out, f"recorded in {key}'s PR object: approve {item}\nmerged {key} at d2 (squash)\n")
        self.assertEqual((self.h.stubs / "merged.log").read_text(), f"{key} --squash --match-head-commit d2\n")
        self.assertEqual(self.decisions(key)[1:], [("d2", "approve", "", None)])
        self.assertEqual(self.queue(key), [])

    def test_a_pushed_pr_pops_up_only_once_its_session_runs_cos_watch(self):
        key = url(3)
        self.fixture(3, ready(3, "f1"))
        self.live("p-3", "me/p3")
        self.h.call("PR", key, "subscribe", {"sub": {"conv": "claude-code:p-3", "via": "push",
                                                     "push": {"sha": "f1", "at": 1}}})
        wait_until(lambda: self.h.state("PR", key).get("ready"))
        time.sleep(2)
        self.assertEqual((self.popups(key), self.queue(key)), ([], []))
        self.cos("watch", key, sid="p-3")
        self.assertEqual([s["via"] for s in self.h.state("PR", key)["subscribers"]], ["watch"])
        wait_until(lambda: self.popups(key))
        self.assertEqual(self.queue(key), [("watch:ready:dc/r#3", "f1")])

    def test_a_pr_with_no_checks_is_ready_after_the_grace_once_per_head(self):
        key = url(4)
        self.fixture(4, node("dc", 4, sha="g1", reviewDecision="APPROVED"))
        self.live("n-4", "me/n4")
        self.cos("watch", key, sid="n-4")
        since = wait_until(lambda: (self.h.state("PR", key).get("last") or {}).get("no_checks_since"))
        self.assertEqual((self.h.state("PR", key)["last"]["sha"], "ready" in self.h.state("PR", key)), ("g1", False))
        wait_until(lambda: self.popups(key))
        self.assertEqual(self.popups(key), [f"send --notify me cos dc/r#4: PR 4 {key} is ready to merge (review APPROVED, "
                                            "no checks); cos queue lists it"])
        self.assertEqual(self.h.state("PR", key)["last"]["no_checks_since"], since)
        self.assertEqual(self.queue(key), [("watch:ready:dc/r#4", "g1")])
        self.fixture(4, node("dc", 4, sha="g2", reviewDecision="APPROVED"))
        # A state read can land mid-invocation, after last is written for g2 and before ready is cleared.
        got = wait_until(lambda: (st := self.h.state("PR", key))["last"]["sha"] == "g2" and "ready" not in st and st)
        self.assertEqual(got["last"]["sha"], "g2")
        wait_until(lambda: len(self.popups(key)) == 2)
        time.sleep(2)
        self.assertEqual(len(self.popups(key)), 2)

    def test_a_pop_up_goes_to_the_person_machine_json_names_as_notify(self):
        key = url(5)
        machine = Path(self.env["COS_STATE"]) / "machine.json"
        machine.parent.mkdir(parents=True, exist_ok=True)
        machine.write_text(json.dumps({"reason": "mini", "person": "me", "orchestrator": "me", "notify": "phone"}))
        self.addCleanup(machine.unlink)
        self.fixture(5, ready(5, "h1"))
        self.live("t-5", "me/t5")
        self.cos("watch", key, sid="t-5")
        pops = lambda: [e for e in self.sends(key) if e.startswith("send --notify ")]
        wait_until(pops)
        self.assertEqual(pops(), [f"send --notify phone/cos-actions cos dc/r#5: PR 5 {key} is ready to merge (review APPROVED, "
                                  "checks green); cos queue lists it"])

    def test_decide_validates_and_a_reject_reaching_nobody_still_records(self):
        key = url(2)
        # A check still running: with none, the PR reads ready COS_NO_CHECKS_S after its first read, and its ready pop-up
        # would join the sends a loaded machine reaches the last assertion after.
        self.fixture(2, node("dc", 2, sha="e1", **checks({"name": "unit", "status": "IN_PROGRESS"})))
        self.h.call("PR", key, "subscribe", {"sub": {"conv": "claude-code:gone-2", "via": "watch"}})
        for bad in ({"sha": "", "verdict": "approve", "reason": ""}, {"sha": "e1", "verdict": "maybe", "reason": ""},
                    {"sha": "e1", "verdict": "note", "reason": " "}):
            with self.assertRaises(ingress.Error):
                self.h.call("PR", key, "decide", bad)
        self.assertEqual(self.h.call("PR", key, "decide", {"sha": "e1", "verdict": "reject", "reason": "no"}),
                         {"recorded": True, "told": None})
        for reason in ("first", "second", "first"):
            self.h.call("PR", key, "decide", {"sha": "e1", "verdict": "note", "reason": reason})
        self.assertEqual(self.decisions(key), [("e1", "reject", "no", None), ("e1", "note", "first", None),
                                               ("e1", "note", "second", None)])
        self.assertEqual(self.sends(key), [])
        self.h.call("PR", key, "subscribe", {"sub": {"conv": "claude-code:gone-2b", "address": "me/g2b", "via": "watch"}})
        self.assertEqual(self.h.call("PR", key, "decide", {"sha": "e1", "verdict": "reject", "reason": "no"}),
                         {"recorded": False, "decided": self.h.state("PR", key)["decisions"][0]})
        self.assertEqual(self.h.call("PR", key, "decide", {"sha": "e2", "verdict": "reject", "reason": "queued"}),
                         {"recorded": True, "told": "me/g2b"})
        self.assertEqual([e.split(" ", 2)[1] for e in self.sends(key)], ["me/g2b"])


if __name__ == "__main__":
    unittest.main()
