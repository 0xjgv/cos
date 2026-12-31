import fcntl
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "test.py"
PAIR = """import unittest
def ran(test):
    with open("ran.txt", "a") as f:
        f.write(test.id() + "\\n")
class PassTests(unittest.TestCase):
    def test_one(self):
        ran(self)
    def test_two(self):
        ran(self)
class FailTests(unittest.TestCase):
    def test_fails(self):
        self.fail("the failing class's message")
"""
# Each import, discovery's and the unit's, adds the environment it saw as a line of env.jsonl.
ENV_PROBE = """import json, os, unittest
with open("env.jsonl", "a") as f:
    f.write(json.dumps(dict(os.environ)) + "\\n")
class EnvTests(unittest.TestCase):
    def test_env(self):
        pass
"""
# Its EXIT trap runs on SIGTERM, never on SIGKILL; a sleep a broken runner leaks ends in 30 s.
SLEEPER = "trap 'kill $!; echo trapped >trapped.txt' EXIT\nsleep 30 &\necho $$ >sleeper.pid\nwait\n"
# A unit that prints, then hangs on two children it starts: one dies of SIGTERM, one ignores it, as its own child does.
# Its EXIT trap kills neither, so only a kill of the unit's process group ends them.
HANGER = ("echo hanger-output-so-far\ntrap 'echo trapped >trapped.txt' EXIT\n"
          "sleep 30 &\necho $! >child.pid\n"
          "sh -c 'trap \"\" TERM; echo $$ >stubborn.pid; sleep 30' &\n"
          "while [ ! -s stubborn.pid ]; do sleep 0.05; done\necho $$ >sleeper.pid\nwait\n")
# The unit after one that ended: it lists in alive.txt each .pid file of the earlier one that names a process still
# running.
AFTER = "for f in *.pid; do kill -0 \"$(cat \"$f\")\" 2>/dev/null && echo \"$f\"; done >alive.txt\ntrue\n"


def module(cls, tests):
    """A test module whose one class holds tests passing tests."""
    return f"import unittest\nclass {cls}(unittest.TestCase):\n" + "".join(
        f"    def test_{i}(self):\n        pass\n" for i in range(tests))


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


class RunnerTests(unittest.TestCase):
    def tree(self, files):
        """A temp root holding the runner as scripts/test.py and files in tests/; HOME is its home/, so the runner
        takes its slots there, never from the machine's."""
        root = Path(tempfile.mkdtemp(prefix="cos-runner-"))
        self.addCleanup(shutil.rmtree, root, True)
        for d in ("scripts", "tests", "home"):
            (root / d).mkdir()
        self.enterContext(mock.patch.dict(os.environ, HOME=str(root / "home")))
        shutil.copy(RUNNER, root / "scripts" / "test.py")
        for name, text in files.items():
            (root / "tests" / name).write_text(text)
        return root

    def start(self, root, *args, **kw):
        runner = subprocess.Popen([sys.executable, "scripts/test.py", *(args or ("-j", "2"))], cwd=root,
                                  stdout=subprocess.PIPE, text=True, **kw)
        self.addCleanup(runner.stdout.close)
        self.addCleanup(lambda: runner.poll() is None and (runner.kill(), runner.wait()))
        return runner

    def sleeper(self, root, name="sleeper"):
        """The pid a unit wrote to <name>.pid, once it has: tests/sleeper.sh's unit, once it runs."""
        path, deadline = root / f"{name}.pid", time.monotonic() + 10
        while not (path.exists() and path.read_text().endswith("\n")):
            self.assertLess(time.monotonic(), deadline, f"the {name} unit never started")
            time.sleep(0.05)
        return int(path.read_text())

    def test_each_class_a_broken_module_and_each_sh_file_run_as_units_and_failures_print(self):
        root = self.tree({"test_pair.py": PAIR, "test_broken.py": "import no_such_module_here\n",
                          "ok.sh": "echo fine\n"})
        run = subprocess.run([sys.executable, "scripts/test.py", "-j", "4"], cwd=root, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertEqual(sorted(re.findall(r"^(ok|FAIL) +[\d.]+s (\S+)$", run.stdout, re.M)),
                         [("FAIL", "test_broken"), ("FAIL", "test_pair.FailTests"), ("ok", "ok.sh"),
                          ("ok", "test_pair.PassTests")])
        self.assertEqual(sorted((root / "ran.txt").read_text().splitlines()),
                         ["test_pair.PassTests.test_one", "test_pair.PassTests.test_two"])
        self.assertIn("===== FAIL test_pair.FailTests (exit 1)\n", run.stdout)
        self.assertIn("the failing class's message", run.stdout)
        self.assertIn("===== FAIL test_broken (exit 1)\n", run.stdout)
        self.assertIn("No module named 'no_such_module_here'", run.stdout)

    def test_a_unit_sees_only_the_allowlist_the_junk_and_a_home_of_its_own(self):
        root = self.tree({"test_env.py": ENV_PROBE})
        real = Path.home() / ".local" / "state" / "cos"
        env = {"PATH": os.environ["PATH"], "HOME": str(Path.home()), "LEDGER_AS": "cos-real-lead",
               "LEDGER_DIR": str(real / "cos-cos"), "REASON_NETWORK": str(Path.home() / ".local" / "bin" / "reason"),
               "COS_INVOKED_AS": "cos verify", "COS_SOME_NEW_VAR": str(real), "COS_REQUIRE_DURABLE": "1"}
        run = subprocess.run([sys.executable, "scripts/test.py"], cwd=root, env=env, capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        imports = [json.loads(line) for line in (root / "env.jsonl").read_text().splitlines()]
        self.assertEqual(len(imports), 2, "discovery's import and the unit's")
        uv = shutil.which("uv")
        for seen in imports:
            self.assertEqual(sorted(seen.keys() - {"__CF_USER_TEXT_ENCODING", "LC_CTYPE"}),
                             sorted(["BUMP", "COS_RESTATE_ADMIN",
                                     "COS_ROLE", "HOME",
                                     "LEDGER_AS", "LEDGER_DIR", "PATH", "PYTHONUSERBASE", "REASON_NETWORK",
                                     *(["UV_CACHE_DIR"] if uv else [])]))
            self.assertEqual((seen["LEDGER_AS"], seen["LEDGER_DIR"], seen["REASON_NETWORK"]),
                             ("leaked-ledger-as", "/nonexistent/leaked-ledger-dir",
                              "/nonexistent/leaked-reason-network"))
            self.assertNotIn(str(Path.home()), seen["HOME"])
            self.assertFalse(Path(seen["HOME"]).exists(), "a temp HOME outlived its process")
            # The packages and cache the runner's HOME holds stay in reach, so no unit downloads a package again.
            self.assertEqual(seen["PYTHONUSERBASE"], subprocess.run(
                [sys.executable, "-c", "import site; print(site.getuserbase())"], env=env, text=True,
                capture_output=True).stdout.strip())
            if uv:
                self.assertEqual(seen["UV_CACHE_DIR"], subprocess.run([uv, "cache", "dir"], env=env, text=True,
                                                                      capture_output=True).stdout.strip())

    def test_a_unit_starts_only_once_a_slot_of_the_machine_s_budget_is_free(self):
        # As another runner whose units hold every slot, one per core.
        root = self.tree({"ok.sh": "echo ran >ran.txt\n"})
        slots = root / "home" / ".cache" / "cos-test-slots"
        slots.mkdir(parents=True)
        held = []
        for i in range(os.cpu_count()):
            f = (slots / str(i)).open("w")
            self.addCleanup(f.close)
            fcntl.flock(f, fcntl.LOCK_EX)
            held.append(f)
        runner = self.start(root)
        time.sleep(1.5)
        self.assertFalse((root / "ran.txt").exists(), "a unit started while every slot was held")
        held[-1].close()
        self.assertEqual(runner.wait(30), 0)
        self.assertTrue((root / "ran.txt").exists())

    def test_sh_files_start_first_then_classes_by_their_test_count(self):
        root = self.tree({"z.sh": "true\n", "test_few.py": module("FewTests", 1), "test_many.py": module("ManyTests", 3)})
        run = subprocess.run([sys.executable, "scripts/test.py", "-j", "1"], cwd=root, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(re.findall(r"^ok +[\d.]+s (\S+)$", run.stdout, re.M),
                         ["z.sh", "test_many.ManyTests", "test_few.FewTests"])

    def test_a_filter_naming_a_unit_runs_that_unit_alone_and_another_runs_each_unit_holding_it(self):
        root = self.tree({"claim.sh": "true\n", "xclaim.sh": "true\n"})

        def ran(*filters):
            run = subprocess.run([sys.executable, "scripts/test.py", *filters], cwd=root, capture_output=True,
                                 text=True, timeout=60)
            return sorted(re.findall(r"^ok +[\d.]+s (\S+)$", run.stdout, re.M))
        self.assertEqual(ran("claim.sh"), ["claim.sh"])
        self.assertEqual(ran("laim"), ["claim.sh", "xclaim.sh"])
        self.assertEqual(ran("xclaim.sh", "claim.sh", "laim"), ["claim.sh", "xclaim.sh"])
        # make test passes UNITS to the runner, so one unit runs as make test runs them all.
        make = subprocess.run(["make", "-n", "test", "UNITS=claim.sh typo"], cwd=RUNNER.parents[1],
                              capture_output=True, text=True, timeout=60)
        self.assertIn("scripts/test.py claim.sh typo\n", make.stdout)

    def test_a_filter_that_keeps_no_unit_is_refused_beside_one_that_keeps_some_and_nothing_runs(self):
        root = self.tree({"claim.sh": "touch ran.txt\n", "xclaim.sh": "touch ran.txt\n"})
        # claim.sh.x holds the name of a unit and is held by none; Claim differs from claim.sh in case alone.
        for args, unmatched in ((["claim.sh", "typo"], "typo"), (["typo"], "typo"),
                                (["--list", "laim", "typo"], "typo"),
                                (["typo", "claim.sh", "claim.sh.x", "Claim"], "typo claim.sh.x Claim")):
            run = subprocess.run([sys.executable, "scripts/test.py", *args], cwd=root, capture_output=True, text=True,
                                 timeout=60)
            self.assertEqual((run.returncode, run.stdout), (2, ""), args)
            self.assertEqual(run.stderr.splitlines()[-1], f"test.py: error: no unit matches {unmatched}", args)
        self.assertFalse((root / "ran.txt").exists(), "a unit ran beside a filter that keeps none")

    def test_list_prints_each_units_name_of_its_root_and_runs_nothing(self):
        root = self.tree({"test_pair.py": PAIR, "test_broken.py": "import no_such_module_here\n",
                          "ok.sh": "touch ran.sh\n"})
        other = self.tree({"b.sh": "true\n", "test_one.py": module("OneTests", 1)})

        def listed(*args):
            run = subprocess.run([sys.executable, "scripts/test.py", "--list", *args], cwd=root, capture_output=True,
                                 text=True, timeout=60)
            self.assertEqual((run.returncode, run.stderr), (0, ""), args)
            return run.stdout
        self.assertEqual(listed(), "ok.sh\ntest_broken\ntest_pair.FailTests\ntest_pair.PassTests\n")
        self.assertEqual(listed("pair"), "test_pair.FailTests\ntest_pair.PassTests\n")
        self.assertEqual(listed("--root", str(other)), "b.sh\ntest_one.OneTests\n")
        self.assertFalse((root / "ran.txt").exists() or (root / "ran.sh").exists() or (other / "ran.txt").exists())
        self.assertEqual([*root.rglob("__pycache__"), *other.rglob("__pycache__")], [], "listing wrote bytecode")
        run = subprocess.run([sys.executable, "scripts/test.py", "--root", str(other)], cwd=root, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(run.returncode, 2)
        self.assertIn("--root needs --list", run.stderr)

    def pids(self, root, *names):
        return [int((root / f"{name}.pid").read_text()) for name in names]

    def gone(self, pids, why):
        deadline = time.monotonic() + 5
        while any(map(alive, pids)):
            self.assertLess(time.monotonic(), deadline, f"{why}: {[p for p in pids if alive(p)]} of {pids} live")
            time.sleep(0.05)

    def test_sigterm_ends_the_running_units_groups_and_prints_the_failures_and_the_running_units_output(self):
        # Two units at a time: a-fails.sh ends, hanger.sh and idle.sh hang, and z-never.sh waits for its turn.
        root = self.tree({"a-fails.sh": "echo a-fails-output\nexit 1\n", "hanger.sh": HANGER,
                          "idle.sh": "echo idle-output-so-far\necho $$ >idle.pid\nexec sleep 30\n",
                          "z-never.sh": "touch never.txt\n"})
        runner = self.start(root)
        self.assertRegex(runner.stdout.readline(), r"^FAIL +[\d.]+s a-fails\.sh$")
        self.sleeper(root)
        self.sleeper(root, "idle")
        started = self.pids(root, "sleeper", "child", "stubborn", "idle")
        # Signals in a row, as a closed terminal or a tree kill sends: those after the first change nothing.
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            runner.send_signal(sig)
        out = runner.stdout.read()
        self.assertEqual(runner.wait(10), 130)
        self.assertIn("===== FAIL a-fails.sh (exit 1)\na-fails-output\n", out)
        self.assertRegex(out, r"\n===== INTERRUPTED hanger\.sh \(after [\d.]+s\)\nhanger-output-so-far\n")
        self.assertRegex(out, r"\n===== INTERRUPTED idle\.sh \(after [\d.]+s\)\nidle-output-so-far\n")
        self.assertIn("\n1 units (interrupted: 2 running, 1 not started), 1 failed, ", out)
        self.assertIn("\nFAILED: a-fails.sh\nINTERRUPTED: hanger.sh idle.sh\n", out)
        self.assertTrue((root / "trapped.txt").exists(), "the unit got SIGKILL, not SIGTERM")
        self.assertFalse((root / "never.txt").exists())
        # The unit's children too: the one SIGTERM ends and the one only SIGKILL ends.
        self.gone(started, "an interrupted unit's process group outlived the runner")

    def test_a_unit_that_ended_before_the_interrupt_reached_the_runner_fails_or_passes_as_it_ended(self):
        # The runner is stopped while both units run, they end, and only then does it get its SIGTERM: neither was
        # running when the interrupt came, though the runner had not yet seen either end.
        wait = "echo $$ >{0}.pid\nwhile [ ! -e go ]; do sleep 0.05; done\necho {0}-output\n"
        root = self.tree({"fails.sh": wait.format("fails") + "exit 1\n", "passes.sh": wait.format("passes")})
        runner = self.start(root)
        units = [self.sleeper(root, "fails"), self.sleeper(root, "passes")]
        runner.send_signal(signal.SIGSTOP)
        (root / "go").touch()
        deadline = time.monotonic() + 10
        while "".join(subprocess.run(["ps", "-o", "stat=", "-p", ",".join(map(str, units))], capture_output=True,
                                     text=True).stdout.split()).strip("Z+"):
            self.assertLess(time.monotonic(), deadline, "the units never ended")
            time.sleep(0.05)
        runner.send_signal(signal.SIGTERM)
        runner.send_signal(signal.SIGCONT)
        out = runner.stdout.read()
        self.assertEqual(runner.wait(10), 130)
        self.assertEqual(sorted(re.findall(r"^(ok|FAIL) +[\d.]+s (\S+)$", out, re.M)),
                         [("FAIL", "fails.sh"), ("ok", "passes.sh")])
        self.assertIn("\n===== FAIL fails.sh (exit 1)\nfails-output\n", out)
        self.assertIn("\n2 units (interrupted: 0 running, 0 not started), 1 failed, ", out)
        self.assertTrue(out.endswith("\nFAILED: fails.sh\n"), out)
        self.assertNotIn("INTERRUPTED", out)

    def test_no_unit_starts_after_a_signal_that_comes_while_a_pass_fills_the_slots(self):
        # The runner's own run(), with three slots free and a signal that lands as the first unit starts: a window of
        # milliseconds in a real run, so the units and the slots here are stand-ins.
        runner = types.ModuleType("cos_test_runner")  # compiled here: an import would write bytecode beside it
        runner.__file__ = str(RUNNER)
        exec(compile(RUNNER.read_text(), str(RUNNER), "exec"), runner.__dict__)
        told, started = [], []

        class Unit:
            def __init__(self, name, argv, env, held):
                self.name, self.start = name, time.monotonic()
                self.proc = types.SimpleNamespace(poll=lambda: None, wait=lambda timeout=None: 0)
                started.append(name)
                told.append(signal.SIGTERM)

            def signal(self, sig):
                pass

            def kill(self):
                pass

            def close(self):
                return f"{self.name}-output"

        todo, done, cut = [("a.sh", []), ("b.sh", []), ("c.sh", [])], [], []
        with mock.patch.object(runner, "Unit", Unit), mock.patch.object(runner, "slot", lambda: 0):
            runner.run(todo, 3, done, cut, {}, 900, told)
        self.assertEqual((started, [name for name, _ in todo], done), (["a.sh"], ["b.sh", "c.sh"], []))
        self.assertEqual([(name, output) for name, _, output in cut], [("a.sh", "a.sh-output")])

    def test_a_unit_past_the_timeout_when_the_interrupt_comes_fails_as_timed_out(self):
        # stuck.sh ignores SIGTERM, so the runner is waiting out its timeout's stop when the interrupt comes.
        root = self.tree({"stuck.sh": "trap '' TERM\necho stuck-output\necho $$ >stuck.pid\nsleep 30\n",
                          "z-never.sh": "touch never.txt\n"})
        runner = self.start(root, "-j", "1", "--timeout", "1")
        stuck = self.sleeper(root, "stuck")
        time.sleep(2.5)
        runner.send_signal(signal.SIGTERM)
        out = runner.stdout.read()
        self.assertEqual(runner.wait(10), 130)
        self.assertRegex(out, r"^FAIL +[\d.]+s stuck\.sh \(timed out after 1 s\)\n")
        self.assertIn("\n===== FAIL stuck.sh (timed out after 1 s)\nstuck-output\n", out)
        self.assertIn("\n1 units (interrupted: 0 running, 1 not started), 1 failed, ", out)
        self.assertTrue(out.endswith("\nFAILED: stuck.sh\n"), out)
        self.assertFalse((root / "never.txt").exists())
        self.gone([stuck], "the unit that ignored SIGTERM")

    def test_a_unit_past_the_timeout_is_killed_with_its_group_fails_as_timed_out_and_frees_its_slot(self):
        root = self.tree({"hanger.sh": HANGER, "z-after.sh": AFTER})
        # Every slot but one is another runner's, so z-after.sh starts only on the slot hanger.sh held, which is free
        # only once nothing of hanger.sh's group runs.
        slots = root / "home" / ".cache" / "cos-test-slots"
        slots.mkdir(parents=True)
        for i in range(1, os.cpu_count()):
            f = (slots / str(i)).open("w")
            self.addCleanup(f.close)
            fcntl.flock(f, fcntl.LOCK_EX)
        run = subprocess.run([sys.executable, "scripts/test.py", "-j", "2", "--timeout", "1.5"], cwd=root,
                             capture_output=True, text=True, timeout=25)
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertEqual(re.findall(r"^(?:ok|FAIL) +[\d.]+s (.+)$", run.stdout, re.M),
                         ["hanger.sh (timed out after 1.5 s)", "z-after.sh"])
        self.assertIn("\n===== FAIL hanger.sh (timed out after 1.5 s)\nhanger-output-so-far\n", run.stdout)
        self.assertIn("\n2 units, 1 failed, ", run.stdout)
        self.assertIn("\nFAILED: hanger.sh\n", run.stdout)
        self.assertTrue((root / "trapped.txt").exists(), "the unit got SIGKILL, not SIGTERM")
        self.assertEqual((root / "alive.txt").read_text(), "", "the unit's slot was free before its group ended")
        # The default is 900 s, and no timeout at all is refused.
        text = subprocess.run([sys.executable, "scripts/test.py", "--help"], cwd=root, capture_output=True,
                              text=True, timeout=60).stdout
        self.assertIn("a unit running longer is killed and fails (default: 900)", " ".join(text.split()))
        (root / "alive.txt").unlink()
        for bad in ("0", "-1", "nan"):
            run = subprocess.run([sys.executable, "scripts/test.py", "--timeout", bad], cwd=root,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 2, bad)
            self.assertIn("--timeout must be over 0", run.stderr)
        self.assertFalse((root / "alive.txt").exists(), "a unit ran with no timeout")

    def test_a_unit_that_ends_leaves_no_process_of_its_group_behind(self):
        # A passing unit whose child outlives it, as a server a test forgot to stop.
        root = self.tree({"leaver.sh": "sleep 30 &\necho $! >left.pid\n", "z-after.sh": AFTER})
        run = subprocess.run([sys.executable, "scripts/test.py", "-j", "1"], cwd=root, capture_output=True, text=True,
                             timeout=25)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(re.findall(r"^ok +[\d.]+s (\S+)$", run.stdout, re.M), ["leaver.sh", "z-after.sh"])
        self.assertEqual((root / "alive.txt").read_text(), "", "a child the unit left ran on beside the next unit")

    def test_a_kill_of_the_runners_process_group_ends_its_units_groups(self):
        # As `cos verify` ends an interrupted check that outlives its SIGTERM: os.killpg on its group. The units run in
        # groups of their own, which the kill does not reach.
        root = self.tree({"hanger.sh": HANGER})
        runner = self.start(root, process_group=0)
        self.sleeper(root)
        started = self.pids(root, "sleeper", "child", "stubborn")
        os.killpg(runner.pid, signal.SIGKILL)
        runner.wait()
        self.gone(started, "the unit's process group outlived its runner's")

    def test_cached_timings_order_slowest_units_first_and_corrupt_or_list_leaves_order_alone(self):
        slow = "import time, unittest\nclass SlowTests(unittest.TestCase):\n    def test_0(self):\n        time.sleep(0.35)\n"
        root = self.tree({"a.sh": "true\n", "test_fast.py": module("FastTests", 2), "test_slow.py": slow})
        cache = root / "home" / ".cache" / "cos-test-times.json"
        # --list writes no timing cache.
        listed = subprocess.run([sys.executable, "scripts/test.py", "--list"], cwd=root, capture_output=True, text=True,
                                timeout=60)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertFalse(cache.exists())
        # First run uses the default order and writes passing elapsed times.
        first = subprocess.run([sys.executable, "scripts/test.py", "-j", "1"], cwd=root, capture_output=True, text=True,
                               timeout=60)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(re.findall(r"^ok +[\d.]+s (\S+)$", first.stdout, re.M),
                         ["a.sh", "test_fast.FastTests", "test_slow.SlowTests"])
        saved = json.loads(cache.read_text())
        self.assertGreater(saved["test_slow.SlowTests"], saved["a.sh"])
        # Second run in the same HOME starts the slowest cached unit first.
        second = subprocess.run([sys.executable, "scripts/test.py", "-j", "1"], cwd=root, capture_output=True, text=True,
                                timeout=60)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(re.findall(r"^ok +[\d.]+s (\S+)$", second.stdout, re.M)[0], "test_slow.SlowTests")
        # A failing unit is not saved into the cache.
        (root / "tests" / "fail.sh").write_text("exit 1\n")
        failed = subprocess.run([sys.executable, "scripts/test.py", "fail.sh"], cwd=root, capture_output=True, text=True,
                                timeout=60)
        self.assertEqual(failed.returncode, 1)
        self.assertNotIn("fail.sh", json.loads(cache.read_text()))
        (root / "tests" / "fail.sh").unlink()
        # A corrupt, non-dict, or overflowing cache falls back cleanly to the default order.
        for bad in ("{not json", "[]", f'{{"a.sh": {"9" * 400}}}'):
            cache.write_text(bad)
            again = subprocess.run([sys.executable, "scripts/test.py", "-j", "1"], cwd=root, capture_output=True,
                                   text=True, timeout=60)
            self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
            self.assertEqual(re.findall(r"^ok +[\d.]+s (\S+)$", again.stdout, re.M),
                             ["a.sh", "test_fast.FastTests", "test_slow.SlowTests"])
        # Concurrent updates serialize on the cache lock so an update made while waiting is preserved.
        lock_path = cache.with_name(f"{cache.name}.lock")
        with open(lock_path, "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            runner = self.start(root, "-j", "1", "a.sh")
            deadline, seen = time.monotonic() + 10, ""
            while "ok" not in seen:
                remaining = deadline - time.monotonic()
                self.assertGreater(remaining, 0, "runner never finished a.sh before deadline")
                ready, _, _ = select.select([runner.stdout], [], [], remaining)
                self.assertTrue(ready, "runner produced no output before deadline")
                chunk = os.read(runner.stdout.fileno(), 4096).decode(errors="replace")
                self.assertTrue(chunk, f"runner exited before finishing a.sh: {seen!r}")
                seen += chunk
            cache.write_text(json.dumps({"other.sh": 12.5}))
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        self.assertEqual(runner.wait(10), 0)
        merged = json.loads(cache.read_text())
        self.assertEqual(merged.get("other.sh"), 12.5)
        self.assertIn("a.sh", merged)

    def test_uv_cache_dir_from_environment_is_reused_without_calling_uv(self):
        root = self.tree({"test_env.py": ENV_PROBE})
        stub_bin = root / "stub-bin"
        stub_bin.mkdir()
        called = root / "uv-called"
        uv_stub = stub_bin / "uv"
        uv_stub.write_text(f"#!/bin/sh\ntouch {called}\nexit 1\n")
        uv_stub.chmod(0o755)
        cache = root / "my-uv-cache"
        env = {"PATH": f"{stub_bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(root / "home"),
               "UV_CACHE_DIR": str(cache)}
        run = subprocess.run([sys.executable, "scripts/test.py"], cwd=root, env=env, capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertFalse(called.exists(), "runner spawned uv even though UV_CACHE_DIR was already set")
        imports = [json.loads(line) for line in (root / "env.jsonl").read_text().splitlines()]
        self.assertEqual([seen["UV_CACHE_DIR"] for seen in imports], [str(cache), str(cache)])
