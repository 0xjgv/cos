import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, ingress, lit, wait_until

URL = "https://github.com/o/r/pull/{}"
LEDGER = f'PYTHONPATH="{ROOT}" exec "{sys.executable}" -c "import sys; from cos.ledger.cli import main; sys.exit(main())" "$@"'


def iso(at):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def push(n, lead=None, sha="s1"):
    sub = {"conv": f"claude-code:c{n}", "address": f"me/s{n}", "worktree": f"/w/{n}", "via": "push",
           "push": {"sha": sha, "at": int(time.time())}}
    return dict(sub, lead=lead) if lead else sub


class Ledgers:
    ENV = {}

    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness(cls.ENV)
        cls.h.stub("ledger", LEDGER)

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def folder(self, name):
        path = Path(self.h.env["COS_STATE"]) / name
        path.mkdir(parents=True)
        (path / "events.jsonl").touch()
        return path

    def ledger(self, folder, *args):
        env = {k: v for k, v in self.h.env.items() if k != "LEDGER_AS"}
        subprocess.run(["ledger", *args], env=dict(env, LEDGER_DIR=str(folder)), check=True, capture_output=True,
                       timeout=30)

    def start(self, folder):
        self.h.wait_completed(self.h.send("Ledger", folder.name, "start", {"dir": str(folder)}))

    def leads(self, n):
        return self.h.state("PR", URL.format(n)).get("leads") or {}

    def invocations(self, target):
        return ingress.query(f"SELECT id, status, idempotency_key, completion_result, completion_failure "
                             f"FROM sys_invocation WHERE target = {lit(target)}")

    def status(self, invocation):
        rows = ingress.query(f"SELECT status, completion_result FROM sys_invocation WHERE id = {lit(invocation)}")
        return (rows[0]["status"], rows[0].get("completion_result")) if rows else (None, None)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class BindTests(Ledgers, unittest.TestCase):
    ENV = {"COS_LEDGER_S": "1", "COS_POLL_S": "3600"}

    def test_a_tasks_pr_is_bound_within_one_tick_and_unbound_when_it_ends(self):
        folder = self.folder("cos-bind")
        self.ledger(folder, "new", "a", "A", "--lead", "a")
        self.ledger(folder, "new", "b", "B", "--lead", "b")
        self.ledger(folder, "new", "c", "C", "--lead", "c")
        self.ledger(folder, "set", "c", "state=active", f"pr={URL.format(3)}")
        self.start(folder)
        wait_until(lambda: self.leads(3))
        self.ledger(folder, "set", "a", "state=active", f"pr={URL.format(1).replace('o/r', 'O/R')}")
        self.ledger(folder, "set", "b", "state=active", f"pr={URL.format(2)}")
        slot = self.h.state("Ledger", "cos-bind")["slot"]
        wait_until(lambda: self.leads(1) and self.leads(2))
        for n, task in ((1, "a"), (2, "b"), (3, "c")):
            self.assertEqual(list(self.leads(n)), [f"cos-bind/{task}"])
            self.assertEqual(self.leads(n)[f"cos-bind/{task}"]["via"], "ledger")
        binds = [r["idempotency_key"] for r in self.invocations(f"PR/{URL.format(1)}/bind")]
        self.assertEqual(len(binds), 1)
        self.assertTrue(binds[0].startswith(f"bind:{URL.format(1)}:cos-bind/a:"), binds)
        self.assertLessEqual(int(binds[0].rsplit(":", 1)[1]), slot)
        wait_until(lambda: {URL.format(n) for n in (1, 2, 3)} <= set(self.h.state("Poller", "o").get("keys", [])))
        self.assertEqual(self.h.state("Ledger", "cos-bind")["bound"],
                         {"a": URL.format(1), "b": URL.format(2), "c": URL.format(3)})
        self.ledger(folder, "set", "a", "state=done")
        self.ledger(folder, "set", "b", "state=dropped")
        wait_until(lambda: not self.leads(1) and not self.leads(2))
        self.assertEqual(self.h.state("Ledger", "cos-bind")["bound"], {"c": URL.format(3)})
        time.sleep(2.5)
        self.assertEqual(len(self.invocations(f"PR/{URL.format(1)}/bind")), 1)
        self.assertEqual(len(self.invocations(f"PR/{URL.format(1)}/unbind")), 1)
        self.assertEqual(list(self.leads(3)), ["cos-bind/c"])

    def test_a_push_binding_is_confirmed_by_its_task_or_unbound(self):
        folder = self.folder("cos-push")
        self.ledger(folder, "new", "e", "E", "--lead", "e")
        self.ledger(folder, "set", "e", "state=active", f"pr={URL.format(4)}")
        self.ledger(folder, "new", "f", "F", "--lead", "f")
        self.h.call("PR", URL.format(4), "subscribe", {"sub": push(4, {"ledger": "cos-push", "task": "e"})})
        self.h.call("PR", URL.format(5), "subscribe", {"sub": push(5, {"ledger": "cos-push", "task": "f"})})
        # A second PR pushed by the same task before a tick must not orphan the first binding.
        self.h.call("PR", URL.format(19), "subscribe", {"sub": push(19, {"ledger": "cos-push", "task": "f"})})
        self.h.call("Branch", "o/r feat", "subscribe", {"sub": push(6, {"ledger": "cos-push", "task": "ghost"})})
        self.h.call("Branch", "o/r feat", "promote", {"url": URL.format(6)})
        wait_until(lambda: sum(map(len, self.h.state("Ledger", "cos-push").get("pushed", {}).values())) == 4)
        self.assertEqual(self.h.state("Ledger", "cos-push")["pushed"],
                         {"e": [URL.format(4)], "f": [URL.format(19), URL.format(5)], "ghost": [URL.format(6)]})
        for n, task in ((4, "e"), (5, "f"), (19, "f"), (6, "ghost")):
            self.assertEqual(list(self.leads(n)), [f"cos-push/{task}"])
            self.assertEqual(self.leads(n)[f"cos-push/{task}"]["via"], "push")
        since = self.leads(4)["cos-push/e"]["since"]
        self.assertEqual([s["conv"] for s in self.h.state("PR", URL.format(6))["subscribers"]], ["claude-code:c6"])
        self.start(folder)
        wait_until(lambda: not self.leads(5) and not self.leads(19) and not self.leads(6)
                   and self.leads(4)["cos-push/e"]["via"] == "ledger")
        self.assertEqual(self.leads(4), {"cos-push/e": {"via": "ledger", "since": since}})
        state = self.h.state("Ledger", "cos-push")
        self.assertEqual((state["bound"], "pushed" in state), ({"e": URL.format(4)}, False))
        self.h.call("PR", URL.format(4), "subscribe", {"sub": push(4, {"ledger": "cos-push", "task": "e"}, sha="s2")})
        self.assertEqual(self.leads(4)["cos-push/e"]["via"], "ledger")

    def test_a_ledger_directory_is_started_when_the_endpoint_starts(self):
        folder = self.folder("cos-boot")
        self.ledger(folder, "new", "g", "G", "--lead", "g")
        self.ledger(folder, "set", "g", "state=active", f"pr={URL.format(7)}")
        self.ledger(folder, "set", "g", "state=review", f"pr={URL.format(8)}")
        self.h.restart_endpoint()
        wait_until(lambda: self.leads(8))
        self.assertEqual(self.h.state("Ledger", "cos-boot")["dir"], os.path.realpath(folder))
        self.assertEqual(self.leads(7), {})
        wait_until(lambda: {URL.format(7), URL.format(8)} <= set(self.h.state("Poller", "o").get("lifecycle", {})))
        self.assertEqual(self.h.state("Ledger", "cos-boot")["history"], [URL.format(7), URL.format(8)])

    def test_log_appends_each_record_in_order_after_cutting_a_torn_tail(self):
        folder = self.folder("cos-log")
        self.start(folder)
        at = iso(time.time())
        old = {"v": 1, "kind": "wake", "id": "old", "at": at}
        (folder / "wakes.jsonl").write_text(json.dumps(old) + '\n{"v":1,"kind":"wa')
        wake = {"v": 1, "kind": "wake", "id": "w1", "at": at, "task": "t"}
        out = {"v": 1, "kind": "outcome", "wake": "w1", "at": at, "after_s": 3}
        self.assertIs(self.h.call("Ledger", "cos-log", "log", {"records": [wake, out]}), True)
        self.assertEqual([json.loads(line) for line in (folder / "wakes.jsonl").read_text().splitlines()],
                         [old, wake, out])
        stuck = self.folder("cos-stuck")
        (stuck / "wakes.jsonl").mkdir()
        self.start(stuck)
        self.assertIs(self.h.call("Ledger", "cos-stuck", "log", {"records": [wake]}), False)
        self.assertEqual(self.h.log("durable").count(f"cos-heartbeat: cannot write {stuck / 'wakes.jsonl'}"), 1)
        for arg in ({"records": []}, {"record": wake}, {"records": [dict(wake, v=2)]}, {"records": [dict(out, wake="")]}):
            with self.subTest(arg=arg), self.assertRaises(ingress.Error):
                self.h.call("Ledger", "cos-log", "log", arg)
        with self.assertRaises(ingress.Error):
            self.h.call("Ledger", "cos-never", "log", {"records": [wake]})

    def test_each_tick_prunes_an_idle_ledgers_wake_log(self):
        folder = self.folder("cos-prune")
        log = folder / "wakes.jsonl"
        old = iso(time.time() - 91 * 86400)
        log.write_text("".join(json.dumps({"v": 1, "kind": "wake", "id": f"old{n}", "at": old}) + "\n" for n in (1, 2))
                       + json.dumps({"v": 1, "kind": "wake", "id": "recent", "at": iso(time.time() - 86400)}) + "\n")
        self.start(folder)
        wait_until(lambda: [json.loads(line)["id"] for line in log.read_text().splitlines()] == ["recent"])
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name.startswith(".wakes.")), [])
        before = (log.stat().st_ino, log.read_bytes())
        time.sleep(2.5)
        self.assertEqual((log.stat().st_ino, log.read_bytes()), before)
        at = iso(time.time() - 3600)
        log.write_text("".join(json.dumps({"v": 1, "kind": "wake", "id": f"seed-{n}", "at": at}) + "\n"
                               for n in range(1, 20002)))
        wait_until(lambda: len(log.read_text().splitlines()) == 20000)
        self.assertEqual(json.loads(log.read_text().splitlines()[0])["id"], "seed-2")

    def test_bad_input_fails_terminally(self):
        for obj, key, handler, arg in (
                ("Ledger", "cos-x", "start", {"dir": "relative/cos-x"}),
                ("Ledger", "cos-x", "start", {"dir": "/tmp/cos-y"}),
                ("Ledger", "bad key", "start", {"dir": "/tmp/bad key"}),
                ("Ledger", "cos-x", "pushed", {"task": "t", "pr": "https://github.com/O/r/pull/1"}),
                ("PR", URL.format(9), "bind", {"lead": "no-slash"}),
                ("PR", URL.format(9), "unbind", {"lead": "a/b/c"}),
                ("PR", URL.format(9), "subscribe", {"sub": push(9, {"ledger": "cos-x", "task": "t t"})})):
            with self.subTest(handler=handler, arg=arg), self.assertRaises(ingress.Error):
                self.h.call(obj, key, handler, arg)
        self.assertEqual(self.h.state("Ledger", "cos-x"), {})
        self.assertEqual(self.h.state("PR", URL.format(9)), {})


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class StopTests(Ledgers, unittest.TestCase):
    ENV = {"COS_LEDGER_S": "3600", "COS_POLL_S": "3600", "RESTATE_DEFAULT_RETRY_POLICY__MAX_ATTEMPTS": "2",
           "RESTATE_DEFAULT_RETRY_POLICY__INITIAL_INTERVAL": "100ms"}

    def test_stop_cancels_the_scheduled_tick_and_a_start_resumes_the_slots(self):
        folder = self.folder("cos-stop")
        self.start(folder)
        wait_until(lambda: self.h.state("Ledger", "cos-stop").get("slot") == 2)
        scheduled = self.h.state("Ledger", "cos-stop")["next_id"]
        self.assertEqual(self.status(scheduled)[0], "scheduled")
        self.h.wait_completed(self.h.send("Ledger", "cos-stop", "stop"))
        # restate-server 1.8.1 drops a cancelled scheduled invocation: it never runs.
        wait_until(lambda: self.status(scheduled) == (None, None))
        self.assertEqual({k for k in self.h.state("Ledger", "cos-stop") if k in ("due", "next_id")}, set())
        self.start(folder)
        wait_until(lambda: self.h.state("Ledger", "cos-stop").get("slot") == 4)
        ticks = sorted(r["idempotency_key"] for r in self.invocations("Ledger/cos-stop/tick"))
        self.assertEqual(ticks, [f"ltick:cos-stop:{n}" for n in (1, 3, 4)])

    def test_a_paused_exclusive_invocation_holds_its_key(self):
        """Settles design risk 2 for restate-server 1.8.1: a paused invocation keeps its virtual object locked."""
        self.h.endpoint.terminate()
        self.h.endpoint.wait(10)
        paused = self.h.send("Ledger", "cos-held", "stop")["invocationId"]
        wait_until(lambda: self.status(paused)[0] == "paused", timeout=60)
        (self.h.dir / "durable.log").write_text("")
        self.h.start_endpoint()
        waiting = self.h.send("Ledger", "cos-held", "stop")["invocationId"]
        self.h.wait_completed(self.h.send("Ledger", "cos-free", "stop"))
        time.sleep(2)
        self.assertEqual((self.status(paused)[0], self.status(waiting)[0]), ("paused", "pending"))
        ingress.request(f"{self.h.urls['COS_RESTATE_ADMIN']}/invocations/{paused}/kill", method="PATCH")
        wait_until(lambda: self.status(waiting)[0] == "completed")
        self.assertEqual(self.status(waiting), ("completed", "success"))


if __name__ == "__main__":
    unittest.main()
