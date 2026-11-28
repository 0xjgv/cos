import fcntl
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
from test_durable_owner import Leads, conv_of

URL = "https://github.com/o/r/pull/{}"
LEDGER = f'PYTHONPATH="{ROOT}" exec "{sys.executable}" -c "import sys; from cos.ledger.cli import main; sys.exit(main())" "$@"'


def iso(at):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def push(n, task=None, sha="s1"):
    sub = {"conv": f"claude-code:c{n}", "address": f"me/s{n}", "worktree": f"/w/{n}", "via": "push",
           "push": {"sha": sha, "at": int(time.time())}}
    return dict(sub, task=task) if task else sub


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

    def subs(self, n):
        return self.h.state("PR", URL.format(n)).get("subscribers") or []

    def leads(self, n):
        return {s["owner"]: s for s in self.subs(n) if s.get("pinned")}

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
        for task in "abc":
            self.ledger(folder, "new", task, task.upper(), "--lead", task)
            self.ledger(folder, "set", task, f"conv=claude-code:w-{task}")
        self.ledger(folder, "set", "c", "state=active", f"pr={URL.format(3)}")
        self.start(folder)
        wait_until(lambda: self.leads(3))
        self.ledger(folder, "set", "a", "state=active", f"pr={URL.format(1).replace('o/r', 'O/R')}")
        self.ledger(folder, "set", "b", "state=active", f"pr={URL.format(2)}")
        slot = self.h.state("Ledger", "cos-bind")["slot"]
        wait_until(lambda: self.leads(1) and self.leads(2))
        for n, task in ((1, "a"), (2, "b"), (3, "c")):
            self.assertEqual([(s["owner"], s["conv"], s["via"], s["status"], s["task"]) for s in self.subs(n)],
                             [(f"claude-code:w-{task}",) * 2 + ("ledger", "active", {"ledger": "cos-bind", "id": task})],
                             "a pinned entry with no push yet")
        binds = [r["idempotency_key"] for r in self.invocations(f"PR/{URL.format(1)}/bind")]
        self.assertEqual(len(binds), 1)
        self.assertTrue(binds[0].startswith(f"bind:{URL.format(1)}:cos-bind/a:"), binds)
        self.assertLessEqual(int(binds[0].rsplit(":", 1)[1]), slot)
        wait_until(lambda: {URL.format(n) for n in (1, 2, 3)} <= set(self.h.state("Poller", "o").get("keys", [])))
        self.assertEqual(self.h.state("Ledger", "cos-bind")["bound"],
                         {t: {"pr": URL.format(n), "conv": f"claude-code:w-{t}"} for n, t in ((1, "a"), (2, "b"), (3, "c"))})
        self.ledger(folder, "set", "a", "state=done")
        self.ledger(folder, "set", "b", "state=dropped")
        wait_until(lambda: not self.leads(1) and not self.leads(2))
        self.assertEqual((self.subs(1), self.subs(2)), ([], []), "a ledger-made entry goes with its unbind")
        self.assertEqual(self.h.state("Ledger", "cos-bind")["bound"], {"c": {"pr": URL.format(3), "conv": "claude-code:w-c"}})
        time.sleep(2.5)
        self.assertEqual(len(self.invocations(f"PR/{URL.format(1)}/bind")), 1)
        self.assertEqual(len(self.invocations(f"PR/{URL.format(1)}/unbind")), 1)
        self.assertEqual(list(self.leads(3)), ["claude-code:w-c"])
        # A conversation the task names now moves its pin: the old entry goes, the new one is pinned.
        self.ledger(folder, "set", "c", "conv=claude-code:w-c2")
        wait_until(lambda: list(self.leads(3)) == ["claude-code:w-c2"])
        self.assertEqual([s["owner"] for s in self.subs(3)], ["claude-code:w-c2"])

    def test_a_push_naming_its_task_is_pinned_when_the_task_holds_the_pr_and_confirmed_by_the_tick(self):
        folder = self.folder("cos-push")
        self.ledger(folder, "new", "e", "E", "--lead", "e")
        self.ledger(folder, "set", "e", "state=active", f"pr={URL.format(4)}", "conv=claude-code:c4")
        self.ledger(folder, "new", "f", "F", "--lead", "f")
        self.ledger(folder, "new", "x", "X", "--lead", "x")
        self.ledger(folder, "set", "x", "state=active", f"pr={URL.format(20)}", "conv=claude-code:someone-else")
        task = lambda t: {"ledger": "cos-push", "id": t}
        self.h.call("PR", URL.format(4), "subscribe", {"sub": push(4, task("e"))})
        self.h.call("PR", URL.format(5), "subscribe", {"sub": push(5, task("f"))})
        self.h.call("PR", URL.format(20), "subscribe", {"sub": push(20, task("x"))})
        self.h.call("Branch", "o/r feat", "subscribe", {"sub": push(6, task("ghost"))})
        self.h.call("Branch", "o/r feat", "promote", {"url": URL.format(6)})
        wait_until(lambda: self.subs(6))
        self.assertEqual([(s["owner"], s["via"], s.get("pinned"), s.get("task")) for s in self.subs(4)],
                         [("claude-code:c4", "push", True, task("e"))], "e holds PR 4 and names c4")
        for n in (5, 20, 6):
            self.assertEqual([(s["owner"], s["conv"], s["via"], s["status"], "pinned" in s, "task" in s)
                              for s in self.subs(n)], [(f"claude-code:c{n}",) * 2 + ("push", "active", False, False)],
                             "no task, another PR, another conversation: a session entry")
        since = self.subs(4)[0]["since"]
        self.start(folder)
        wait_until(lambda: self.leads(4)["claude-code:c4"]["via"] == "ledger")
        self.assertEqual([(s["owner"], s["via"], s["since"]) for s in self.subs(4)], [("claude-code:c4", "ledger", since)])
        state = self.h.state("Ledger", "cos-push")
        self.assertEqual(state["bound"], {"e": {"pr": URL.format(4), "conv": "claude-code:c4"},
                                          "x": {"pr": URL.format(20), "conv": "claude-code:someone-else"}})
        self.assertNotIn("pushed", state)
        self.h.call("PR", URL.format(4), "subscribe", {"sub": push(4, task("e"), sha="s2")})
        self.assertEqual(self.leads(4)["claude-code:c4"]["via"], "ledger")
        # The task moved to another PR: the push-pinned entry it confirmed goes; a session's own entry stays.
        self.ledger(folder, "set", "e", f"pr={URL.format(21)}")
        wait_until(lambda: not self.leads(4) and self.leads(21))
        self.assertEqual(self.subs(4), [])
        self.assertEqual([s["owner"] for s in self.subs(20)], ["claude-code:someone-else", "claude-code:c20"])

    def test_a_ledger_directory_is_started_when_the_endpoint_starts(self):
        folder = self.folder("cos-boot")
        self.ledger(folder, "new", "g", "G", "--lead", "g")
        self.ledger(folder, "set", "g", "state=active", f"pr={URL.format(7)}", "conv=claude-code:w-g")
        self.ledger(folder, "set", "g", "state=review", f"pr={URL.format(8)}")
        self.h.restart_endpoint()
        wait_until(lambda: self.leads(8))
        self.assertEqual(self.h.state("Ledger", "cos-boot")["dir"], os.path.realpath(folder))
        self.assertEqual(self.leads(7), {})
        wait_until(lambda: {URL.format(7), URL.format(8)} <= set(self.h.state("Poller", "o").get("lifecycle", {})))
        self.assertEqual(self.h.state("Ledger", "cos-boot")["history"], [URL.format(7), URL.format(8)])

    def test_a_ledger_with_events_is_not_moved_to_another_directory(self):
        folder = self.folder("cos-home")
        self.ledger(folder, "new", "h", "H")
        other = Path(self.h.env["COS_STATE"]) / "elsewhere" / "cos-home"
        other.mkdir(parents=True)
        self.h.wait_completed(self.h.send("Ledger", "cos-home", "start", {"dir": str(other)}))
        self.assertIn(self.h.state("Ledger", "cos-home").get("dir"), (None, str(folder), os.path.realpath(folder)))
        self.assertFalse((other / "events.jsonl").exists())
        self.ledger(folder, "set", "h", "state=active")
        self.assertIn('"state": "active"', (folder / "events.jsonl").read_text())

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
        self.assertEqual(self.h.log("durable").count(f"cos: cannot write {stuck / 'wakes.jsonl'}"), 1)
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
                ("Ledger", "bad key", "task", {"id": "t"}),
                ("Ledger", "cos-x", "task", {"id": "t t"}),
                ("Ledger", "cos-x", "report", {"task": "t", "alerts": {}, "pr_ended": False, "resumable": True}),
                ("PR", URL.format(9), "bind", {"conv": "cos-x/t", "task": {"ledger": "cos-x", "id": "t"}}),
                ("PR", URL.format(9), "bind", {"conv": "claude-code:x", "task": {"ledger": "cos-x", "id": "t", "n": 1}}),
                ("PR", URL.format(9), "unbind", {"conv": "claude-code:x", "task": {"ledger": "cos-x"}}),
                ("PR", URL.format(9), "subscribe", {"sub": push(9, {"ledger": "cos-x", "id": "t t"})}),
                ("PR", URL.format(9), "subscribe", {"sub": push(9, {"ledger": "cos-x", "task": "t"})})):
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


OWNER_HINT = "no owner field, or its lead's pane is another conversation's or not one: ledger show it"


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class AlertTests(Leads, unittest.TestCase):
    """Ledger.tick delivers its Leads' alerts and its own."""
    ENV = {"COS_HUMAN_WAIT_S": "1", "COS_LAUNCH_S": "3"}

    def items(self, folder, to="driver"):
        return [i for i in json.loads(self.run_ledger(folder, "inbox", "--all", "--json"))
                if i["to"] == to and i["from"] == "heartbeat" and i["text"].startswith(("owner:", "bad-data:", "vanished:"))]

    def stranger(self, task, unwritable=False):
        """task's lead, whose pane is another conversation's: an owner:<task> alert each tick. An unwritable log
        fails the tick's ask of its alert."""
        self.pane(task, owner="claude-code:other")
        return self.lead(task, 300 + ord(task[-1]), where="owner", unwritable=unwritable)

    def mend(self, task):
        self.unpane(task)
        self.pane(task)

    def test_an_alert_is_asked_and_rung_once_answered_cleared_when_it_goes_and_asked_again_when_back(self):
        key, folder = self.stranger("ga")
        wait_until(lambda: self.popups("cos-ga no chief is live"))
        [item] = self.items(folder)
        self.assertEqual(item["text"], f"owner:ga: {OWNER_HINT}")
        self.assertEqual(self.popups("cos-ga no chief is live"),
                         [f"me cos-ga no chief is live: ops: owner:ga; ledger inbox #{item['n']}"])
        self.ticks(folder, 3)
        self.assertEqual((len(self.items(folder)), len(self.popups("cos-ga"))), (1, 1))
        self.mend("ga")
        wait_until(lambda: json.loads(self.run_ledger(folder, "show", f"#{item['n']}", "--json"))["status"] == "answered")
        self.assertEqual(json.loads(self.run_ledger(folder, "show", f"#{item['n']}", "--json"))["answer"], "cleared")
        self.unpane("ga")
        self.pane("ga", owner="claude-code:other")
        wait_until(lambda: len(self.popups("cos-ga no chief is live")) == 2)
        # The pop-up runs mid-tick; the tick's state lands when it completes.
        wait_until(lambda: self.h.state("Ledger", "cos-ga")["alerts"]["owner:ga"]["count"] == 2)
        self.assertEqual(len([i for i in self.items(folder) if i["status"] == "open"]), 1)

    def test_a_failed_ask_still_rings_then_is_retried_with_no_second_bell(self):
        key, folder = self.stranger("gb", unwritable=True)
        wait_until(lambda: self.popups("cos-gb no chief is live"))
        self.assertEqual(self.popups("cos-gb"), ["me cos-gb no chief is live: ops: owner:gb"])
        (folder / "events.jsonl").chmod(0o644)
        wait_until(lambda: self.items(folder))
        self.ticks(folder, 2)
        self.assertEqual((len(self.items(folder)), len(self.popups("cos-gb"))), (1, 1))

    def test_a_failed_bell_is_retried(self):
        self.flag("fail---notify")
        key, folder = self.stranger("gc")
        wait_until(lambda: self.items(folder))
        self.ticks(folder, 2)
        self.flag("fail---notify", False)
        wait_until(lambda: self.h.state("Ledger", "cos-gc")["alerts"]["owner:gc"].get("rang"))
        self.assertEqual(len(self.items(folder)), 1)

    def test_a_live_chief_is_rung_and_one_with_no_address_names_that_to_the_human(self):
        key, folder = self.stranger("gd")
        self.chief(folder, "me/chief-gd")
        wait_until(lambda: self.sends("me/chief-gd"))
        [item] = self.items(folder)
        self.assertEqual(self.sends("me/chief-gd"), [f"cos cos-gd: ops: owner:gd (ledger inbox #{item['n']})"])
        self.assertEqual(self.popups("cos-gd"), [])
        key, folder = self.stranger("ge")
        lock = open(folder / "chief.lock", "a")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX)
        wait_until(lambda: self.popups("cos-ge"))
        self.assertTrue(self.popups("cos-ge")[0].startswith("me cos-ge the chief has no Reason address: ops: owner:ge;"))

    def test_a_leads_item_waiting_on_the_driver_is_told_once(self):
        key, folder = self.lead("dw", 290)
        self.run_ledger(folder, "ask", "dw", "QUESTION: which base?", "--to", "driver", "--as", "dw")
        wait_until(lambda: self.popups("from dw waits"))
        self.ticks(folder, 3)
        [n] = [i["n"] for i in self.inbox(folder) if i["from"] == "dw"]
        self.assertEqual(self.popups("from dw waits"), [f"me cos-dw no chief is live: #{n} from dw waits: QUESTION: which base?"])
        slot = self.h.state("Ledger", folder.name)["slot"]
        (folder / "events.jsonl").chmod(0)  # the tick's reads fail
        wait_until(lambda: self.h.state("Ledger", folder.name)["slot"] > slot + 2, timeout=60)
        (folder / "events.jsonl").chmod(0o644)
        self.ticks(folder, 2)
        self.assertEqual(len(self.popups("from dw waits")), 1)
        self.chief(folder, "me/chief-dw")
        self.run_ledger(folder, "ask", "dw", "DONE: x", "--to", "driver", "--as", "dw")
        wait_until(lambda: self.sends("me/chief-dw"))
        self.ticks(folder, 3)
        self.assertEqual(self.sends("me/chief-dw"), [f"cos cos-dw: #{n + 1} from dw has waited 0m in your inbox: DONE: x"])

    def test_an_item_waiting_on_the_human_is_reminded_once_in_a_ledger_with_no_task(self):
        folder = Path(self.h.env["COS_STATE"]) / "cos-hw"
        folder.mkdir(parents=True)
        (folder / "events.jsonl").touch()
        self.run_ledger(folder, "ask", "-", "Merge?", "--to", "human", "--as", "driver")
        self.h.wait_completed(self.h.send("Ledger", folder.name, "start", {"dir": str(folder)}))
        self.addCleanup(self.h.send, "Ledger", folder.name, "stop")
        wait_until(lambda: self.popups("cos-hw"))
        self.ticks(folder, 3)
        self.assertEqual(self.popups("cos-hw"), ["me cos-hw #1 waits on you: Merge?"])
        self.assertEqual(self.inbox(folder), [])

    def team(self, name, tasks, base):
        """Ledger name with a live lead for each of tasks, each on its own PR from base."""
        folder = Path(self.h.env["COS_STATE"]) / name
        folder.mkdir(parents=True)
        (folder / "events.jsonl").touch()
        for n, task in enumerate(tasks):
            owner = f"claude-code:own-{task}"
            self.run_ledger(folder, "new", task, f"title {task}", "--lead", task)
            self.run_ledger(folder, "set", task, "state=active", f"pr={URL.format(base + n)}", f"owner={owner}",
                            f"conv={conv_of(task)}")
            self.worker(owner, task)
            self.live(f"conv-{task}", f"me/{task}")
            self.pane(task)
        return folder

    def start(self, folder):
        self.h.wait_completed(self.h.send("Ledger", folder.name, "start", {"dir": str(folder)}))
        self.addCleanup(self.h.send, "Ledger", folder.name, "stop")

    def test_leads_that_vanish_together_are_alerted_and_not_resumed_until_rex_lists_them_again(self):
        folder = self.team("cos-va", ["va", "vb"], 500)
        self.start(folder)
        wait_until(lambda: all((self.seen(conv_of(t)).get("where") == "live") for t in ("va", "vb")))
        self.unpane("va")
        self.unpane("vb")
        wait_until(lambda: {"vanished:va", "vanished:vb"} <= set(self.h.state("Ledger", "cos-va").get("alerts") or {}))
        self.assertEqual([i["text"].split(":")[0:2] for i in self.items(folder)], [["vanished", "va"], ["vanished", "vb"]])
        self.ticks(folder, 2)
        self.assertEqual([r for r in self.resumed() if r.split()[0] in ("va", "vb")], [])
        self.assertEqual(self.seen(conv_of("va"))["where"], "vanished")
        self.pane("va")
        wait_until(lambda: "vb own-vb" in self.resumed())
        self.assertNotIn("va own-va", self.resumed())
        wait_until(lambda: self.items(folder) == [])

    def test_a_task_naming_no_conversation_is_launching_until_cos_own_and_one_conversation_works_one_task(self):
        folder = Path(self.h.env["COS_STATE"]) / "cos-own"
        folder.mkdir(parents=True)
        (folder / "events.jsonl").touch()
        for task, conv in (("l1", ""), ("l2", "claude-code:shared"), ("l3", "claude-code:shared")):
            self.run_ledger(folder, "new", task, f"title {task}", "--lead", task)
            self.run_ledger(folder, "set", task, "state=active", f"pr={URL.format(520 + int(task[1]))}",
                            f"owner=claude-code:own-{task}", *([f"conv={conv}"] if conv else []))
        written = time.time()
        self.start(folder)

        def raised():
            return set(self.h.state("Ledger", "cos-own").get("alerts") or {})
        wait_until(lambda: "owner:l3" in raised())
        self.assertEqual(self.h.state("Ledger", "cos-own")["tasks"], {"l2": "claude-code:shared"})
        self.assertNotIn("no-worker:l1", raised(), "a task with no record or conv is launching")
        wait_until(lambda: "no-worker:l1" in raised())
        self.assertGreaterEqual(time.time() - written, 2, "COS_LAUNCH_S, less the second its updated time drops")
        self.assertEqual(self.entries(521), {}, "a launching task pins nobody")
        # cos own: this session takes the task, so the tick names its Owner and pins it on the task's PR.
        env = {k: v for k, v in self.h.env.items() if k != "LEDGER_AS"}
        got = subprocess.run([sys.executable, "-m", "cos.cli", "own", "l1"], cwd=ROOT, capture_output=True, text=True,
                             env=dict(env, LEDGER_DIR=str(folder), CLAUDE_CODE_SESSION_ID="adopter"), timeout=60)
        self.assertEqual((got.returncode, got.stdout), (0, "l1: conv=claude-code:adopter\n"), got.stderr)
        wait_until(lambda: (self.h.state("Owner", "claude-code:adopter").get("task") or {}).get("id") == "l1"
                   and self.entries(521).get("claude-code:adopter", {}).get("pinned"))
        # Taking l2 from shared retires shared's hold on it, and shared works l3 now.
        got = subprocess.run([sys.executable, "-m", "cos.cli", "own", "l2"], cwd=ROOT, capture_output=True, text=True,
                             env=dict(env, LEDGER_DIR=str(folder), CLAUDE_CODE_SESSION_ID="adopter2"), timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr)
        wait_until(lambda: self.h.state("Ledger", "cos-own")["tasks"] == {
            "l1": "claude-code:adopter", "l2": "claude-code:adopter2", "l3": "claude-code:shared"})
        wait_until(lambda: (self.h.state("Owner", "claude-code:shared").get("task") or {}).get("id") == "l3")
        wait_until(lambda: list(self.entries(522)) == ["claude-code:adopter2"])
        no_conv = subprocess.run([sys.executable, "-m", "cos.cli", "own", "l1"], cwd=ROOT, capture_output=True,
                                 text=True, env=dict(env, LEDGER_DIR=str(folder), CLAUDE_CODE_SESSION_ID=""), timeout=60)
        self.assertEqual(no_conv.returncode, 1)
        self.assertIn("no conversation id", no_conv.stderr)

    def test_a_conv_cleared_by_hand_stays_cleared_across_ticks(self):
        key, folder = self.lead("cl", 540)
        self.run_ledger(folder, "set", "cl", "conv=")
        wait_until(lambda: "cl" not in (self.h.state("Ledger", folder.name).get("tasks") or {}))
        self.ticks(folder, 3)
        self.assertNotIn("conv", self.board_task(folder, "cl")["fields"], "its worker record names it, yet it stays")
        self.assertEqual(self.h.state("Ledger", folder.name).get("tasks") or {}, {})
        wait_until(lambda: "task" not in self.h.state("Owner", key))
        self.assertEqual(self.entries(540), {})

    def test_a_task_with_bad_data_gets_an_alert_and_no_check_while_the_rest_act(self):
        folder = self.team("cos-bd", ["bx", "bo"], 510)
        self.run_ledger(folder, "remind", "bx", "--in", "1m", "x")
        events = folder / "events.jsonl"
        lines = events.read_text().splitlines()
        tmp = folder / "events.next"
        tmp.write_text("\n".join([*lines[:-1], json.dumps(dict(json.loads(lines[-1]), due="junk"))]) + "\n")
        os.replace(tmp, events)
        self.start(folder)
        wait_until(lambda: self.items(folder))
        [item] = self.items(folder)
        self.assertEqual(item["text"], "bad-data:bx: a reminder is not {n, due, text}; "
                                       "a field it reads is malformed: ledger show it and fix the field")
        self.assertEqual(self.h.state("Owner", conv_of("bx")), {})
        wait_until(lambda: self.seen(conv_of("bo")).get("where") == "live")
        self.assertIn("cos: cos-bd: bx: skipped, bad data: a reminder is not {n, due, text}", self.h.log("durable"))


if __name__ == "__main__":
    unittest.main()
