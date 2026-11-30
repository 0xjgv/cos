import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from herdr_harness import herdr_server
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

    def test_a_live_herdr_lead_on_far_gets_its_wake_over_reason_from_fars_host_and_nothing_is_typed(self):
        n, core_id = 706, "a" * 32
        route = {"hc_name": "far-lead", "hc_terminal": "t4", "hc_machine": core_id, "hc_launch": "b" * 32}
        _, core = herdr_server(self, self.far.env["HC_SOCKET"])
        core.results.update({"server.status": {"core": {"id": core_id}}, "terminal.get": {
            "address": "t4", "state": "live", "name": "far-lead", "keep": False, "pid": 7,
            "labels": {"cos.launch": route["hc_launch"], "cos.conv": conv(n, 1)},
            "foreground": {"name": "claude", "pid": 7}}})
        self.live_on_far(n, pane=False)
        self.call(n, "subscribe", {"sub": {"conv": conv(n, 1), "worktree": str(self.far.cwd), "via": "push",
                                           "person": "far", "pane": "far-lead", "cwd": str(self.far.cwd), **route}})
        self.observe(n)
        got = self.delivery(n)
        self.assertEqual((got["to"], got["result"]), ("far", "delivered"), got)
        [(to, text)] = self.arrived("far", n)
        self.assertEqual(to, f"far/s{n}")
        self.assert_a_wake(text, n)
        self.assertEqual(self.arrived("me", n), [])
        self.assertEqual({r["method"] for r in core.requests}, {"server.status", "terminal.get"})

    def doctor_on_far(self, commit, socket):
        ps = self.h.dir / "far-ps" / "ps"
        ps.parent.mkdir(exist_ok=True)
        ps.write_text('#!/bin/sh\necho "9 ?? /far/.reason/bin/reason-network listen --as cos-actions --wait 60"\n')
        ps.chmod(0o755)
        code = (f"import sys, cos; cos.__commit__ = {commit!r}; from cos import cli; "
                "sys.exit(cli.main(['doctor', '--alert']))")
        return subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60,
                              env=dict(self.far.env, HC_SOCKET=socket, PATH=f"{ps.parent}:{self.far.env['PATH']}"))

    def test_far_on_another_commit_than_the_orchestrators_endpoint_says_so(self):
        self.assertEqual(ingress.build(), {"version": cos.__version__, "commit": cos.__commit__})
        socket, _ = herdr_server(self)
        same = self.doctor_on_far(cos.__commit__, socket)
        self.assertEqual((same.returncode, same.stdout, same.stderr), (0, "", ""))
        other = self.doctor_on_far("f0f0f0f", socket)
        want = (f"this machine runs cos {cos.__version__} (f0f0f0f) and the orchestrator cos {cos.__version__}: a "
                "deliver request or reply that changed between two builds can fail with no error, so wakes stop; "
                "install one build on both, the orchestrator first")
        self.assertEqual((other.returncode, other.stdout, other.stderr), (1, f"PROBLEM {want}\n", ""))
        self.assertIn(f"send --notify far cos doctor: {want}", (self.far.stubs / "reason-network.log").read_text())


if __name__ == "__main__":
    unittest.main()
