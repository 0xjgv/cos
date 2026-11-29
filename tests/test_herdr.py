import json
import os
import socketserver
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from cos.bin import herdr


LOCAL = "a" * 32
REMOTE = "b" * 32
REQUEST = {"id": "wake-1", "hc_name": "reviewer", "hc_terminal": "t1",
           "hc_machine": LOCAL, "hc_launch": "c" * 32, "conv": "codex:thread",
           "packet": "WAKE\nFix the check"}
TERMINAL = {"address": "t1", "state": "live", "name": "reviewer", "keep": False, "pid": 123,
            "labels": {"cos.launch": REQUEST["hc_launch"], "cos.conv": REQUEST["conv"]},
            "foreground": {"name": "codex", "pid": 123, "argv": ["/opt/bin/codex"]},
            "status": {"state": "done", "app": "codex"}}


class StubHandler(socketserver.StreamRequestHandler):
    def handle(self):
        for raw in self.rfile:
            request = json.loads(raw)
            params = request.get("params", {})
            method = request["method"]
            self.server.calls.append((method, params))
            result = self.server.results[method]
            if result is None:
                return
            if isinstance(result, str):
                data = {"error": {"code": -32000, "data": {"kind": result}}}
            else:
                data = {"result": result}
            self.wfile.write(json.dumps(dict(data, id=request["id"], jsonrpc="2.0")).encode() + b"\n")


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="hc-test-", dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.start_patch(patch.dict(os.environ, {"HC_SOCKET": f"{tmp.name}/hc.sock",
                                                "LEDGER_DIR": f"{tmp.name}/scratch-ledger"}))
        self.server = socketserver.ThreadingUnixStreamServer(os.environ["HC_SOCKET"], StubHandler)
        self.addCleanup(self.server.server_close)
        self.server.calls = []
        self.server.results = {"server.status": {"core": {"id": LOCAL}},
                               "machine.list": {"machines": []}, "terminal.get": TERMINAL,
                               "terminal.send": {"started": True, "turn": 7}, "terminal.label": TERMINAL}
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_done_terminal_without_view_and_replay(self):
        first = herdr.deliver_hc(REQUEST)
        self.assertEqual(first["result"], "delivered")
        self.assertEqual(self.server.calls[-1], ("terminal.send", {"terminal": "t1", "text": REQUEST["packet"]}))
        self.assertEqual(herdr.deliver_hc(REQUEST), first)
        self.assertEqual(herdr.deliver_hc(dict(REQUEST, conv="codex:other"))["result"], "failed")
        self.assertEqual([method for method, _ in self.server.calls],
                         ["server.status", "terminal.get", "terminal.send"])

    def test_remote_uses_permanent_id_and_atomic_idle_guard(self):
        self.server.results["machine.list"] = {"machines": [{"id": REMOTE, "name": "air", "state": "connected"}]}
        self.server.results["terminal.get"] = dict(TERMINAL, address="air/t1", status={"state": "idle"})
        remote = dict(REQUEST, hc_machine=REMOTE)
        self.assertEqual(herdr.read_terminal(remote)["address"], "air/t1")
        self.assertEqual(herdr.deliver_hc(remote)["result"], "delivered")
        self.assertEqual(self.server.calls[-1], ("terminal.send", {"terminal": f"{REMOTE}/t1", "if": "idle",
                                                                 "text": REQUEST["packet"]}))

    def test_disconnected_core_never_redirects_to_local(self):
        self.server.results["machine.list"] = {"machines": [{"id": REMOTE, "name": "air", "state": "unreachable"}]}
        self.assertEqual(herdr.deliver_hc(dict(REQUEST, hc_machine=REMOTE))["result"], "unknown")
        self.assertEqual([method for method, _ in self.server.calls], ["server.status", "machine.list"])

    def test_remote_id_must_not_resolve_as_the_local_name(self):
        self.server.results["server.status"]["core"]["name"] = REMOTE
        self.assertEqual(herdr.deliver_hc(dict(REQUEST, hc_machine=REMOTE))["result"], "unknown")
        self.assertEqual([method for method, _ in self.server.calls], ["server.status"])

    def test_identity_mismatch_and_gone_terminal_fail_without_sending(self):
        for index, row in enumerate((dict(TERMINAL, labels=dict(TERMINAL["labels"], **{"cos.conv": "codex:other"})),
                                     dict(TERMINAL, name="somebody-else"),
                                     dict(TERMINAL, keep=True),
                                     "not_found", dict(TERMINAL, state="finished"))):
            with self.subTest(row=row):
                self.server.results["terminal.get"] = row
                self.assertEqual(herdr.deliver_hc(dict(REQUEST, id=f"wake-{index}"))["result"], "failed")
        self.assertNotIn("terminal.send", [method for method, _ in self.server.calls])

    def test_confirmed_gone_reason_survives_replay(self):
        self.server.results["terminal.get"] = "not_found"
        first = herdr.deliver_hc(REQUEST)
        self.assertEqual(first["kind"], "not_found")
        self.assertEqual(herdr.deliver_hc(REQUEST), first)
        self.assertEqual([method for method, _ in self.server.calls], ["server.status", "terminal.get"])

    def test_different_foreground_and_blocked_agent_do_not_receive_input(self):
        for index, row in enumerate((dict(TERMINAL, foreground={"name": "zsh", "pid": 123}),
                                     dict(TERMINAL, foreground={"name": "codex", "pid": 124}),
                                     dict(TERMINAL, status={"state": "blocked"}))):
            with self.subTest(row=row):
                self.server.results["terminal.get"] = row
                self.assertEqual(herdr.deliver_hc(dict(REQUEST, id=f"wake-{index}"))["result"], "unknown")
        self.assertNotIn("terminal.send", [method for method, _ in self.server.calls])

    def test_send_error_or_malformed_success_is_unknown(self):
        for index, reply in enumerate(("status_mismatch", None, {"started": True})):
            with self.subTest(reply=reply):
                self.server.results["terminal.send"] = reply
                self.assertEqual(herdr.deliver_hc(dict(REQUEST, id=f"wake-{index}"))["result"], "unknown")

    def test_send_success_without_new_turn_uses_the_ack_timer(self):
        for index, observed in enumerate((False, None)):
            with self.subTest(observed=observed):
                self.server.results["terminal.send"] = {"started": observed, "turn": 7}
                request = dict(REQUEST, id=f"wake-{index}")
                reply = herdr.deliver_hc(request)
                self.assertEqual(reply["result"], "delivered")
                self.assertIn("Herdr did not observe a new agent turn", reply["why"])
                self.assertEqual(herdr.deliver_hc(request), reply)
        self.assertEqual([method for method, _ in self.server.calls].count("terminal.send"), 2)

    def test_terminal_control_codes_are_visible_text(self):
        packet = "WAKE\nlog:\t\x1b[201~cmd\r"
        self.assertEqual(herdr.deliver_hc(dict(REQUEST, packet=packet))["result"], "delivered")
        self.assertEqual(self.server.calls[-1][1]["text"], r"WAKE" + "\nlog:\t" + r"\x1b[201~cmd\r")

    def test_interrupted_attempt_will_not_send_again(self):
        with patch.object(herdr, "_send", side_effect=RuntimeError("simulated process death")):
            with self.assertRaisesRegex(RuntimeError, "simulated process death"):
                herdr.deliver_hc(REQUEST)
        self.assertEqual(herdr.deliver_hc(REQUEST)["result"], "unknown")
        self.assertEqual(self.server.calls, [])

    def test_concurrent_attempt_cannot_send_twice(self):
        entered, resume = threading.Event(), threading.Event()
        reply = []

        def send(_):
            entered.set()
            resume.wait(2)
            return "delivered", "first caller", None

        with patch.object(herdr, "_send", side_effect=send) as transport:
            t = threading.Thread(target=lambda: reply.append(herdr.deliver_hc(REQUEST)))
            t.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(herdr.deliver_hc(REQUEST)["result"], "unknown")
            finally:
                resume.set()
                t.join(2)
        transport.assert_called_once_with(REQUEST)
        self.assertEqual(reply[0]["result"], "delivered")
        self.assertEqual(herdr.deliver_hc(REQUEST), reply[0])

    def test_label_must_match_terminal_launch(self):
        conv = "codex:new-thread"
        with patch.object(herdr, "_root_caller", side_effect=AssertionError("same conversation needs no process scan")):
            herdr.label_conversation(REQUEST, REQUEST["conv"], session_start=True)
        with self.assertRaisesRegex(herdr.HerdrError, "already has another conversation"):
            herdr.label_conversation(REQUEST, conv)
        with patch.object(herdr, "_root_caller", return_value=False):
            with self.assertRaisesRegex(herdr.HerdrError, "does not belong to the root agent"):
                herdr.label_conversation(REQUEST, conv, session_start=True)
        with patch.object(herdr, "_root_caller", return_value=True):
            herdr.label_conversation(REQUEST, conv, session_start=True)
        self.assertEqual(self.server.calls[-1], ("terminal.label", {"terminal": "t1",
                                                                  "labels": {"cos.conv": conv}}))
        with self.assertRaisesRegex(herdr.HerdrError, "does not match"):
            herdr.label_conversation(dict(REQUEST, hc_launch="d" * 32), conv, session_start=True)
        self.assertEqual([method for method, _ in self.server.calls].count("terminal.label"), 1)

    def test_first_session_start_binds_only_the_foreground_harness(self):
        row = dict(TERMINAL, labels={"cos.launch": REQUEST["hc_launch"]})
        self.server.results["terminal.get"] = dict(row, foreground=None)
        with patch.object(herdr.time, "sleep") as wait:
            with self.assertRaisesRegex(herdr.HerdrError, "no verified foreground agent"):
                herdr.label_conversation(REQUEST, REQUEST["conv"], session_start=True)
        wait.assert_called_once()
        self.assertEqual([method for method, _ in self.server.calls].count("terminal.get"), 2)

        def foreground_arrived(_):
            self.server.results["terminal.get"] = row

        with patch.object(herdr.time, "sleep", side_effect=foreground_arrived), \
                patch.object(herdr, "_root_caller", return_value=True):
            herdr.label_conversation(REQUEST, REQUEST["conv"], session_start=True)
        self.assertEqual([method for method, _ in self.server.calls].count("terminal.label"), 1)

    def test_nested_session_start_cannot_claim_unlabeled_terminal(self):
        self.server.results["terminal.get"] = dict(TERMINAL, labels={"cos.launch": REQUEST["hc_launch"]})
        with patch.object(herdr, "_root_caller", return_value=False) as root:
            with self.assertRaisesRegex(herdr.HerdrError, "does not belong to the root agent"):
                herdr.label_conversation(REQUEST, "codex:nested-thread", session_start=True)
        root.assert_called_once_with(TERMINAL["pid"])
        self.assertEqual([method for method, _ in self.server.calls], ["server.status", "terminal.get"])

    def test_claude_can_report_its_version_as_foreground_name(self):
        conv = "claude-code:thread"
        self.server.results["terminal.get"] = dict(
            TERMINAL, labels=dict(TERMINAL["labels"], **{"cos.conv": conv}),
            foreground={"name": "2.1.332", "pid": 123, "argv": ["/opt/bin/claude"]})
        self.assertEqual(herdr.deliver_hc(dict(REQUEST, conv=conv))["result"], "delivered")


class Connection(unittest.TestCase):
    def test_root_process_ancestry_refuses_a_nested_harness(self):
        processes = "123 1 /path/to/codex\n700 123 sh\n701 700 /path/to/claude\n702 701 sh\n"
        listing = subprocess.CompletedProcess([], 0, stdout=processes)
        with patch.object(herdr.subprocess, "run", return_value=listing):
            with patch.object(herdr.os, "getppid", return_value=700):
                self.assertTrue(herdr._root_caller(123))
            with patch.object(herdr.os, "getppid", return_value=702):
                self.assertFalse(herdr._root_caller(123))

    def test_socket_override_and_missing_core(self):
        with tempfile.TemporaryDirectory(prefix="hc-test-", dir="/tmp") as tmp:
            absent = Path(tmp) / "hc.sock"
            with patch.dict(os.environ, {"HC_SOCKET": str(absent)}):
                self.assertEqual(herdr.hc_env()["HC_SOCKET"], str(absent))
                with self.assertRaisesRegex(herdr.HerdrError, "Herdr core could not be reached"):
                    herdr.core_id()
                self.assertFalse(absent.exists())

    def test_supported_route_syntax_matches_hc(self):
        self.assertTrue(herdr.valid_hc_location(dict(REQUEST, hc_name="review.api", hc_terminal="t1b")))
        for patch_fields in ({"hc_name": "t1b"}, {"hc_name": "Reviewer"}, {"hc_name": "-x"},
                             {"hc_terminal": "tb"}, {"hc_terminal": "air/t1"}, {"hc_machine": "air"}):
            with self.subTest(patch_fields=patch_fields):
                self.assertFalse(herdr.valid_hc_location(dict(REQUEST, **patch_fields)))
