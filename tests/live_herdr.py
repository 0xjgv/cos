"""Run the CLI, Restate delivery and Herdr against a private terminal; see live_herdr.md."""
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from durable_harness import Harness, ROOT, wait_until
from test_durable_pr import pr_state
from cos.bin import herdr

# The foreground program reports Herdr's native status and records its actual terminal input.
RECEIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int main(int argc, char **argv) {
    int resume = 0;
    for (int i = 1; i < argc - 1; ++i) {
        if (strcmp(argv[i], "resume") == 0) resume = 1;
    }
    const char *path = resume ? getenv("COS_TEST_RESUMED") : argc > 1 ? argv[1] : NULL;
    FILE *record = path ? fopen(path, "w") : NULL;
    if (!record) return 1;
    if (resume) {
        fputs(argv[argc - 1], record);
        fflush(record);
    }
    fputs("\033]7501;state=idle:app=codex\033\\", stdout);
    fflush(stdout);
    int c;
    while ((c = getchar()) != EOF) {
        fputc(c, record);
        fflush(record);
        if (c == '\n') {
            fputs("\033]7501;state=working:app=codex\033\\", stdout);
            fflush(stdout);
            usleep(50000);
            fputs("\033]7501;state=done:app=codex\033\\", stdout);
            fflush(stdout);
        }
    }
    return 0;
}
"""


class LiveHerdr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = os.environ["COS_TEST_HC_BINARY"]
        if not Path(cls.native).is_absolute():
            raise ValueError("COS_TEST_HC_BINARY must be an absolute path")
        version = subprocess.check_output([cls.native, "--version"], text=True).strip()
        if sys.platform == "darwin" and version != "hc 0.1.22":
            raise RuntimeError(f"{version}: verify the foreground launch mode before running on macOS")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="cos-hc-", dir="/tmp")))
        self.receiver = self.root / "codex"
        subprocess.run(["cc", "-x", "c", "-o", str(self.receiver), "-"], input=RECEIVER, text=True, check=True)
        self.h = Harness({"COS_ACK_S": "300", "COS_SETTLE_MAX_MIN": "0"})
        self.addCleanup(self.h.stop)

    def start_core(self, root, endpoint, extra_env=None):
        root.mkdir(exist_ok=True)
        core_env = {"PATH": "/usr/bin:/bin", "HOME": str(root), "HC_SESSION": root.name,
                    "HC_LAUNCHD_DIRECT": str(os.getpid()),
                    "HC_SOCKET": str(endpoint), "XDG_STATE_HOME": str(root / "state"),
                    "XDG_CONFIG_HOME": str(root / "config"), "XDG_DATA_HOME": str(root / "data"),
                    "XDG_RUNTIME_DIR": str(root / "run"), "XDG_CACHE_HOME": str(root / "cache")}
        core_env.update(extra_env or {})
        Path(core_env["XDG_RUNTIME_DIR"]).mkdir(mode=0o700)
        # On macOS HC_LAUNCHD_DIRECT keeps this server in the fixture process group.
        core = self.h.spawn(root.name, [self.native, "serve"], core_env, cwd=root)
        wait_until(lambda: Path(core_env["HC_SOCKET"]).is_socket() or core.poll() is not None)
        self.assertIsNone(core.poll(), self.h.log(root.name))
        return core_env

    def test_local(self):
        core = self.start_core(self.root / "local", self.h.env["HC_SOCKET"])
        self.check_wake(core)

    def test_connected_core(self):
        local = self.start_core(self.root / "local", self.h.env["HC_SOCKET"])
        remote = self.start_core(self.root / "remote", self.root / "remote.sock")
        self.connect_core(local, remote)
        self.check_wake(remote)

    def connect_core(self, local, remote):
        # This adapter runs 'hc connect' against the remote fixture through Herdr's native machine protocol.
        adapter = self.root / "connect"
        adapter.write_text("#!/bin/sh\n" + "export " + " ".join(
            shlex.quote(f"{key}={value}") for key, value in remote.items()) +
            "\n[ -S \"$HC_SOCKET\" ] || exit 1\nexec " + shlex.quote(self.native) + " connect\n")
        adapter.chmod(0o700)
        with mock.patch.dict(os.environ, {"HC_SOCKET": local["HC_SOCKET"]}):
            herdr.rpc("machine.add", name="agent-host", via=str(adapter), temporary=True, timeout=20)
            wait_until(lambda: any(m.get("state") == "connected" for m in herdr.rpc("machine.list")["machines"]))

    def test_connected_core_recovers_an_ended_lead(self):
        h, root = self.h, self.root
        local = self.start_core(root / "local", h.env["HC_SOCKET"])
        remote_bin, state_dir = root / "remote-bin", root / "remote-ledgers"
        remote_bin.mkdir()
        ledger = state_dir / "cos-recovery"
        ledger.mkdir(parents=True)
        report, prior_input = root / "resumed", root / "prior"
        transcripts = root / "codex-home" / "sessions"
        transcripts.mkdir(parents=True)
        (transcripts / "rollout-herdr-test.jsonl").touch()
        (remote_bin / "codex").symlink_to(self.receiver)
        commands = {"cos": "-m cos.cli",
                    "ledger": "-c " + shlex.quote("from cos.ledger.cli import main; raise SystemExit(main())")}
        for name, args in commands.items():
            path = remote_bin / name
            path.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {args} \"$@\"\n")
            path.chmod(0o700)
        remote = self.start_core(root / "remote", root / "remote.sock", {
            "PATH": f"{remote_bin}:/usr/bin:/bin", "PYTHONPATH": str(ROOT), "COS_STATE": str(state_dir),
            "COS_TEST_RESUMED": str(report), **h.urls,
        })
        self.connect_core(local, remote)
        state = pr_state(982)
        url, conv, nonce = state["url"], "codex:herdr-test", "a" * 32
        with mock.patch.dict(os.environ, {"HC_SOCKET": remote["HC_SOCKET"]}):
            def cleanup_terminals():
                for row in herdr.rpc("terminal.list")["terminals"]:
                    herdr.rpc("terminal.kill", terminal=row["address"])

            try:
                machine = herdr.core_id()
                row = herdr.rpc("terminal.run", argv=[str(self.receiver), str(prior_input)], cwd=str(root),
                                name="review", no_parent=True,
                                labels={"cos.launch": nonce, "cos.conv": conv, "cos.task": "review",
                                        "cos.ledger": hashlib.sha256(str(ledger.resolve()).encode()).hexdigest()[:16]})
                old_address = row["address"]
                env = dict(remote, LEDGER_DIR=str(ledger), LEDGER_AS="driver")

                def ledger_command(*args):
                    return subprocess.run([str(remote_bin / "ledger"), *args], env=env, capture_output=True,
                                          text=True, check=True, timeout=10).stdout

                ledger_command("new", "review", "Review the change", "--lead", "review")
                ledger_command("set", "review", "state=active", "runner=hc", f"lead_machine={machine}",
                               f"lead_terminal={old_address}", f"lead_launch={nonce}", f"lead_conversation={conv}",
                               f"lead_home={transcripts.parent}", f"worktree={root}", "harness=codex:gpt-6.1-terra:low",
                               f"pr={url}")
                agent = dict(env, LEDGER_AS="review", COS_ROLE="lead", COS_HC_NAME="review", COS_HC_MACHINE=machine,
                             COS_HC_LAUNCH=nonce, HC_TERMINAL_ID=old_address, CODEX_THREAD_ID="herdr-test")
                self.wait_for_agent(old_address)
                watch = subprocess.run([str(remote_bin / "cos"), "watch", url], env=agent, cwd=root,
                                       capture_output=True, text=True, timeout=10)
                self.assertEqual(watch.returncode, 0, watch.stderr)
                herdr.rpc("terminal.kill", terminal=old_address)
                h.call("PR", url, "observe", {"s": state, "cycle": "check-recovery"})
                try:
                    wait_until(lambda: h.state("PR", url).get("pending", {}).get("phase") == "delivered")
                except AssertionError:
                    self.fail(f"remote recovery missing: {h.state('Owner', conv)}")
                wait_until(report.exists)
                self.assertEqual(report.read_text().count("WAKE ci-failed"), 1)
                recorded = json.loads(ledger_command("show", "--json", "review"))["fields"]
                self.assertNotEqual(recorded["lead_terminal"], old_address)
                self.assertEqual(recorded["lead_conversation"], conv)
                delivery = h.state("Owner", conv)["prs"][url]["delivery"]
                self.assertEqual(delivery["result"], "resumed")
                self.assertFalse((h.stubs / "deliver.jsonl").exists())
            finally:
                cleanup_terminals()

    def wait_for_agent(self, terminal):
        def ready():
            current = herdr.rpc("terminal.get", terminal=terminal)
            return (isinstance(current.get("pid"), int) and (current.get("foreground") or {}).get("pid") == current["pid"]
                    and (current.get("status") or {}).get("state") == "idle")
        try:
            wait_until(ready)
        except AssertionError:
            self.fail(f"fixture never reached foreground idle: {herdr.rpc('terminal.get', terminal=terminal)}")

    def check_wake(self, core_env):
        h, root, receiver = self.h, self.root, self.receiver
        with mock.patch.dict(os.environ, {"HC_SOCKET": core_env["HC_SOCKET"]}):
            nonce = "a" * 32
            record = root / "received"
            row = herdr.rpc("terminal.run", argv=[str(receiver), str(record)], cwd=str(root),
                            name="review", labels={"cos.launch": nonce, "cos.conv": "codex:herdr-test"}, no_parent=True)
            terminal = row["address"]
            try:
                self.wait_for_agent(terminal)
                env = dict(h.env, HC_SOCKET=core_env["HC_SOCKET"], COS_HC_NAME="review", COS_HC_LAUNCH=nonce, COS_HC_MACHINE=herdr.core_id(),
                           HC_TERMINAL_ID=terminal, CODEX_THREAD_ID="herdr-test")
                state = pr_state(981)
                url = state["url"]

                def cos(*args):
                    cmd = subprocess.run([sys.executable, "-m", "cos.cli", *args], env=env, cwd=ROOT,
                                         text=True, capture_output=True, timeout=30)
                    self.assertEqual(cmd.returncode, 0, cmd.stderr)

                cos("watch", url)
                h.call("PR", url, "observe", {"s": state, "cycle": "first"})
                wait_until(lambda: "WAKE ci-failed" in record.read_text())
                wait_until(lambda: h.state("PR", url).get("pending", {}).get("phase") == "delivered")
                cos("ack", url, "verified terminal delivery")
                self.assertFalse(h.state("PR", url).get("pending"))
                self.assertEqual(record.read_text().count("WAKE ci-failed"), 1)
                reason = h.stubs / "reason-network.log"
                self.assertNotIn("/cos-actions", reason.read_text() if reason.exists() else "")
            finally:
                herdr.rpc("terminal.kill", terminal=terminal)


if __name__ == "__main__":
    unittest.main()
