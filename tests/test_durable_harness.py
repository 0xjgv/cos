import itertools
import os
import shutil
import signal
import socket
import subprocess
import sys
import unittest
from unittest import mock

import durable_harness
from cos.bin import ingress

# A child Python builds a Harness, prints its directory and the pids it spawned, then waits for orders on stdin.
HOLDER = ("import sys; sys.path.insert(0, 'tests'); import durable_harness as d; h = d.Harness(); "
          "print(h.dir, flush=True); print(*(p.pid for p in h.procs), flush=True); "
          "sys.stdin.readline() and h.stop(); print('stopped', flush=True); sys.stdin.readline()")


def tree(pids):
    out = list(pids)
    for pid in pids:
        kids = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
        out += tree([int(k) for k in kids])
    return out


def alive(pids):
    return [p for p in pids if subprocess.run(["kill", "-0", str(p)], capture_output=True).returncode == 0]


class RequiredTests(unittest.TestCase):
    """CI sets COS_REQUIRE_DURABLE=1: a machine that cannot run the durable tests fails them there, never skips them."""

    def reason(self, **env):
        # An empty PATH holds no restate-server, wherever this machine keeps one.
        code = "import sys; sys.path.insert(0, 'tests'); import durable_harness; print(durable_harness.skip_reason())"
        return subprocess.run([sys.executable, "-c", code], cwd=durable_harness.ROOT, capture_output=True, text=True,
                              env={"PATH": "/nonexistent", **env}, timeout=60)

    def test_without_restate_server_the_tests_skip_but_raise_when_required(self):
        skipped = self.reason()
        self.assertEqual((skipped.returncode, skipped.stdout), (0, "restate-server is not on PATH\n"), skipped.stderr)
        required = self.reason(COS_REQUIRE_DURABLE="1")
        self.assertEqual(required.returncode, 1, required.stdout)
        self.assertIn("RuntimeError: COS_REQUIRE_DURABLE=1, but restate-server is not on PATH", required.stderr)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class HarnessChildrenTests(unittest.TestCase):
    def spawned(self):
        holder = subprocess.Popen([sys.executable, "-c", HOLDER], cwd=durable_harness.ROOT, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: holder.poll() is None and (holder.kill(), holder.wait()))
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.stdin.close)
        self.addCleanup(shutil.rmtree, holder.stdout.readline().strip(), True)
        pids = tree([int(p) for p in holder.stdout.readline().split()])
        self.assertGreaterEqual(len(pids), 2, "restate-server and cos durable serve")
        # Only the processes this test started, should the harness leave one.
        self.addCleanup(lambda: [os.kill(p, signal.SIGKILL) for p in alive(pids)])
        return holder, pids

    def test_every_process_the_harness_spawned_dies_with_a_sigkilled_test(self):
        holder, pids = self.spawned()
        holder.kill()
        holder.wait()
        durable_harness.wait_until(lambda: not alive(pids), timeout=10)

    def test_stop_ends_every_process_the_harness_spawned(self):
        holder, pids = self.spawned()
        holder.stdin.write("stop\n")
        holder.stdin.flush()
        self.assertEqual(holder.stdout.readline(), "stopped\n")
        durable_harness.wait_until(lambda: not alive(pids), timeout=5)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class HarnessPortTests(unittest.TestCase):
    def taken(self, starts):
        """A port a socket listens on, and a free_port that hands it out as the ingress port of the first starts
        starts."""
        held = socket.socket()
        self.addCleanup(held.close)
        held.bind(("127.0.0.1", 0))
        held.listen()
        calls, real = itertools.count(), durable_harness.free_port
        port = held.getsockname()[1]
        return port, lambda: port if (n := next(calls)) % 4 == 0 and n < 4 * starts else real()

    def test_a_port_taken_before_restate_server_binds_it_starts_again_on_fresh_ports(self):
        port, free_port = self.taken(1)
        with mock.patch.object(durable_harness, "free_port", free_port):
            h = durable_harness.Harness()
        self.addCleanup(h.stop)
        self.assertNotEqual(h.urls["COS_RESTATE_INGRESS"], f"http://127.0.0.1:{port}")
        self.assertEqual(len(ingress.deployments()), 1)

    def test_three_starts_on_a_taken_port_raise_with_restate_servers_log(self):
        port, free_port = self.taken(3)
        with mock.patch.object(durable_harness, "free_port", free_port), self.assertRaises(AssertionError) as raised:
            durable_harness.Harness()
        self.assertEqual(str(raised.exception).count("restate-server exited 1"), 3)
        self.assertIn(f"failed binding to address '127.0.0.1:{port}'", str(raised.exception))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class HarnessReadyTests(unittest.TestCase):
    def test_an_admin_query_right_after_start_answers(self):
        # No endpoint, whose start takes seconds: a loaded machine can start every partition later than that.
        with mock.patch.object(durable_harness.Harness, "start_endpoint", lambda self: None):
            h = durable_harness.Harness()
        self.addCleanup(h.stop)
        self.assertEqual(h.state("PR", "https://github.com/o/r/pull/1"), {})
