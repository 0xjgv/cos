import os
import shutil
import signal
import subprocess
import sys
import unittest

import durable_harness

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
