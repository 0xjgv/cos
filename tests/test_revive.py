"""`cos revive` (cos/bin/revive.py) run by hand: the text a resumed lead gets, the boot time it reads, and the
helpers it shares, effects.live_workers and deliver.popup. Rex, rex-agents, Reason and the ledger are patched; nothing
real runs."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import deliver  # noqa: E402
import effects  # noqa: E402
import revive  # noqa: E402

CHIEF = "claude-code:c0c0c0c0-2222-4333-8444-555555555555"
LEAD = "claude-code:1ead1ead-2222-4333-8444-555555555555"


class ByHand(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.ledger = self.tmp / "cos-x"
        self.ledger.mkdir()
        (self.ledger / "events.jsonl").write_text("")
        self.texts = []
        task = {"id": "a", "lead": "a", "state": "active", "updated": "2026-11-30T10:00:00Z",
                "fields": {"owner": CHIEF, "lead_conversation": LEAD, "parent_pane": "block:chief"}}
        patches = [
            mock.patch.dict(os.environ, {"COS_STATE": str(self.tmp), "LEDGER_DIR": str(self.ledger)}),
            mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []),
            mock.patch.object(effects, "read_board", lambda env=None: {"tasks": [task]}),
            mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: None),
            mock.patch.object(effects, "lead_pr", lambda t, timeout=30: (None, "NONE")),
            mock.patch.object(revive, "reopen", lambda ledger, t, pane, text, say: self.texts.append(text) or True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_a_lead_that_last_ran_before_the_boot_is_told_the_machine_restarted(self):
        boot = 1_000_000.0
        for last in (boot - 600, boot + 30):
            with mock.patch.object(revive, "written", lambda conv, last=last: (None, last)), \
                    mock.patch.object(revive, "booted", lambda: boot), redirect_stdout(io.StringIO()):
                self.assertEqual(revive.main([]), 0)
        self.assertEqual(len(self.texts), 2)
        for words in ("machine restarted", "died with it", "worktree", 'cos pr "$LEDGER_AS"',
                      'ledger show "$LEDGER_AS"'):
            self.assertIn(words, self.texts[0])
        self.assertEqual(self.texts[1], revive.TEXT, "one that ran since the boot gets the usual text")

    def test_auto_is_refused(self):
        with mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(revive.main(["--auto"]), 2)
        self.assertEqual(err.getvalue(), revive.USAGE + "\n")
        self.assertEqual(self.texts, [])


class Externals(unittest.TestCase):
    """live_workers, booted and popup against stub rex-agents and reason-network and this machine."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        reason = self.bin / "reason-network"
        reason.write_text('#!/bin/sh\necho "$*" >>"$BOX/reason.log"; case $1 in who) cat "$BOX/who.json" ;; '
                          'send) [ ! -e "$BOX/send-fails" ] ;; esac\n')
        reason.chmod(0o755)
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:{os.environ['PATH']}", "BOX": str(self.tmp)})
        (self.tmp / "who.json").write_text(json.dumps({"person": "me", "sessions": []}))
        env.start()
        self.addCleanup(env.stop)

    def test_live_workers_says_why_rex_agents_could_not_be_read(self):
        stub = self.bin / "rex-agents"
        for body, why in (("echo 'Error: rex is down' >&2; echo 'at /x' >&2; exit 3",
                           "exit status 3: Error: rex is down at /x"),
                          ("echo 'rex-agents 1.0'", "printed no worker list: 'rex-agents 1.0'"),
                          ("exec sleep 3", "timed out after 1 s")):
            stub.write_text(f"#!/bin/sh\n{body}\n")
            stub.chmod(0o755)
            with mock.patch.object(effects, "REX_STATUS_S", 1), mock.patch("sys.stderr", io.StringIO()) as err:
                self.assertIsNone(effects.live_workers())
            self.assertEqual(err.getvalue(), f"cos: rex-agents status --all {why}\n")
        stub.write_text("#!/bin/sh\necho '{\"workers\": [{\"name\": \"a\", \"owner\": \"h\"}, 7]}'\n")
        with mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(effects.live_workers(), [{"name": "a", "owner": "h", "session": "", "block": ""}])
        self.assertEqual(err.getvalue(), "")

    def test_booted_is_when_this_machine_booted_and_none_when_unread(self):
        import re
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "kern.boottime"], check=True, capture_output=True, text=True).stdout
            want = int(re.search(r"sec = (\d+)", out)[1])
        else:
            want = time.time() - float(Path("/proc/uptime").read_text().split()[0])
        self.assertAlmostEqual(revive.booted(), want, delta=2)
        with mock.patch.object(sys, "platform", "linux"), mock.patch("builtins.open", side_effect=OSError("denied")):
            self.assertIsNone(revive.booted())

    def test_popup_notifies_this_machines_person_and_reports_a_failed_send(self):
        with mock.patch.object(effects, "REASON", str(self.bin / "reason-network")), \
                mock.patch.object(deliver.machine, "notify_to", lambda: None):
            self.assertTrue(deliver.popup("cos: stuck"))
            (self.tmp / "send-fails").touch()
            self.assertFalse(deliver.popup("cos: stuck"))
        self.assertIn("send --notify me cos: stuck", (self.tmp / "reason.log").read_text())


if __name__ == "__main__":
    unittest.main()
