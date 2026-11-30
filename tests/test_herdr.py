import json
import os
import re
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


class Terminal(unittest.TestCase):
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
                               "terminal.label": TERMINAL}
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_a_local_terminal_reads_by_its_id_and_a_remote_one_by_its_permanent_core_id(self):
        self.assertEqual(herdr.read_terminal(REQUEST)["routed_address"], "t1")
        self.server.results["machine.list"] = {"machines": [{"id": REMOTE, "name": "air", "state": "connected"}]}
        self.server.results["terminal.get"] = dict(TERMINAL, address="air/t1")
        got = herdr.read_terminal(dict(REQUEST, hc_machine=REMOTE))
        self.assertEqual((got["address"], got["routed_address"]), ("air/t1", f"{REMOTE}/t1"))

    def test_a_disconnected_or_misnamed_core_is_never_read_as_the_local_one(self):
        self.server.results["machine.list"] = {"machines": [{"id": REMOTE, "name": "air", "state": "unreachable"}]}
        with self.assertRaises(herdr.HerdrError) as caught:
            herdr.read_terminal(dict(REQUEST, hc_machine=REMOTE))
        self.assertEqual(caught.exception.kind, "machine_unknown")
        self.assertEqual([method for method, _ in self.server.calls], ["server.status", "machine.list"])
        self.server.calls.clear()
        self.server.results["server.status"]["core"]["name"] = REMOTE
        with self.assertRaises(herdr.HerdrError) as caught:
            herdr.read_terminal(dict(REQUEST, hc_machine=REMOTE))
        self.assertEqual(caught.exception.kind, "machine_unknown")
        self.assertEqual([method for method, _ in self.server.calls], ["server.status"])

    def test_another_conversation_or_launch_and_a_gone_terminal_are_gone(self):
        for row in (dict(TERMINAL, labels=dict(TERMINAL["labels"], **{"cos.conv": "codex:other"})),
                    dict(TERMINAL, name="somebody-else"), dict(TERMINAL, keep=True),
                    "not_found", dict(TERMINAL, state="finished")):
            with self.subTest(row=row):
                self.server.results["terminal.get"] = row
                with self.assertRaises(herdr.HerdrError) as caught:
                    herdr.read_terminal(REQUEST)
                self.assertIn(caught.exception.kind, herdr.GONE)

    def test_nothing_in_cos_types_into_a_terminal(self):
        # hc's terminal.send pastes over a person's draft and submits both as one message: WAKEs go over Reason.
        package = Path(herdr.__file__).resolve().parents[1]
        typed = [str(path.relative_to(package)) for path in sorted(package.rglob("*"))
                 if path.is_file() and path.suffix in ("", ".py", ".md", ".sh")
                 and re.search(r"terminal\.send|\bhc send\b", path.read_text(errors="replace"))]
        self.assertEqual(typed, [])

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
        herdr.label_conversation(REQUEST, conv)
        self.assertNotIn("terminal.label", [method for method, _ in self.server.calls])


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
                with self.assertRaises(herdr.HerdrError) as caught:
                    herdr.core_id()
                self.assertRegex(str(caught.exception), rf"^Herdr core could not be reached at {absent}: .+; "
                                                        r"`cos install-launchd` installs the job that runs it$")
                self.assertFalse(absent.exists())

    def test_supported_route_syntax_matches_hc(self):
        self.assertTrue(herdr.valid_hc_location(dict(REQUEST, hc_name="review.api", hc_terminal="t1b")))
        for patch_fields in ({"hc_name": "t1b"}, {"hc_name": "Reviewer"}, {"hc_name": "-x"},
                             {"hc_terminal": "tb"}, {"hc_terminal": "air/t1"}, {"hc_machine": "air"}):
            with self.subTest(patch_fields=patch_fields):
                self.assertFalse(herdr.valid_hc_location(dict(REQUEST, **patch_fields)))
