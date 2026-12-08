import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ingress, wait_until


class Stub(BaseHTTPRequestHandler):
    def reply(self):
        length = int(self.headers.get("content-length") or 0)
        self.server.seen.append((self.command, self.path, dict(self.headers), self.rfile.read(length)))
        status, body = self.server.replies.pop(0) if self.server.replies else (200, b"")
        self.send_response(status)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = reply

    def log_message(self, *args):
        pass


class IngressTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        self.server.seen, self.server.replies = [], []
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        base = f"http://127.0.0.1:{self.server.server_port}"
        patch = mock.patch.dict(os.environ, COS_RESTATE_INGRESS=base + "/", COS_RESTATE_ADMIN=base)
        patch.start()
        self.addCleanup(patch.stop)

    def test_defaults(self):
        with mock.patch.dict(os.environ, COS_RESTATE_INGRESS="", COS_RESTATE_ADMIN=""):
            self.assertEqual((ingress.ingress_url(), ingress.admin_url(), ingress.endpoint()),
                             ("http://127.0.0.1:18080", "http://127.0.0.1:19070", "http://127.0.0.1:19080"))

    def test_send_and_call_paths_bodies_and_headers(self):
        self.server.replies = [(202, b'{"status": "Accepted"}'), (202, b""), (200, b'{"n": 1}')]
        self.assertEqual(ingress.send("Branch", "o/r feat/x", "subscribe", {"sub": 1}, idem="k1", delay=1.5),
                         {"status": "Accepted"})
        self.assertIsNone(ingress.send("Poller", "o", "start"))
        self.assertEqual(ingress.call("PR", "https://github.com/o/r/pull/1", "get"), {"n": 1})
        (m1, p1, h1, b1), (m2, p2, h2, b2), (m3, p3, h3, b3) = self.server.seen
        self.assertEqual((m1, p1, json.loads(b1)), ("POST", "/restate/send/Branch/o%2Fr%20feat%2Fx/subscribe?delay=1500ms",
                                                  {"sub": 1}))
        self.assertEqual((h1.get("Content-Type"), h1.get("Idempotency-Key")), ("application/json", "k1"))
        self.assertEqual((m2, p2, b2, h2.get("Content-Type"), h2.get("Idempotency-Key")),
                         ("POST", "/restate/send/Poller/o/start", b"", None, None))
        self.assertEqual((p3, b3), ("/restate/call/PR/https%3A%2F%2Fgithub.com%2Fo%2Fr%2Fpull%2F1/get", b""))

    def test_admin_calls(self):
        self.server.replies = [(200, b'{"rows": [{"n": 2}]}'), (201, b'{"id": "dp_1"}'),
                               (200, b'{"deployments": [{"uri": "u"}]}'), (200, b"")]
        self.assertEqual(ingress.query("SELECT 1"), [{"n": 2}])
        self.assertEqual(ingress.register("http://127.0.0.1:1"), {"id": "dp_1"})
        self.assertEqual(ingress.deployments(), [{"uri": "u"}])
        self.assertIsNone(ingress.health())
        seen = [(m, p, h.get("Accept"), json.loads(b) if b else None) for m, p, h, b in self.server.seen]
        self.assertEqual(seen, [("POST", "/query", "application/json", {"query": "SELECT 1"}),
                                ("POST", "/deployments", None, {"uri": "http://127.0.0.1:1", "force": True}),
                                ("GET", "/deployments", None, None), ("GET", "/health", None, None)])

    def test_objects_groups_state_by_object_and_skips_bad_values_and_timeline_quotes_the_key(self):
        self.server.replies = [(200, json.dumps({"rows": [
            {"service_name": "PR", "service_key": "k", "key": "owner", "value_utf8": '"claude-code:a"'},
            {"service_name": "PR", "service_key": "k", "key": "bad", "value_utf8": "{"},
            {"service_name": "Branch", "service_key": "o/r b", "key": "subscribers", "value_utf8": "[]"},
            {"service_name": "PR", "key": "no service key"}]}).encode())]
        self.assertEqual(ingress.objects("PR", "Branch"), {("PR", "k"): {"owner": "claude-code:a"},
                                                         ("Branch", "o/r b"): {"subscribers": []}})
        self.assertIn("service_name IN ('PR', 'Branch') AND key IN ('subscribers', ", json.loads(self.server.seen[0][3])["query"])
        # An earlier build's entries: no owner, a lead's owner (read as its conversation's), a ledger's binding with
        # no conversation (dropped), and a second entry of one conversation (dropped).
        self.assertEqual([(s["owner"], s["conv"]) for s in ingress.subscribers({"subscribers": [
            {"conv": "c"}, {"conv": 1}, 5, {"owner": "l/t", "conv": None}, {"owner": "l/t", "conv": "d"},
            {"owner": None, "conv": "c"}]})], [("c", "c"), ("d", "d")])
        self.assertEqual((ingress.subscribers({"subscribers": 5}), ingress.subscribers({})), ([], []))
        self.assertEqual(ingress.timeline("Branch", "o/r b"), f"{ingress.admin_url()}/ui/virtual-objects/Branch/o%2Fr%20b")

    def test_errors_name_the_request(self):
        self.server.replies = [(500, b'{"message": "boom"}'), (200, b"not json"), (200, b'{"nope": 1}'),
                               (200, b"{}")]
        for call, want in ((lambda: ingress.send("PR", "k", "h", {}), "HTTP 500: {\"message\": \"boom\"}"),
                           (lambda: ingress.call("PR", "k", "get"), "not JSON: not json"),
                           (ingress.deployments, "no deployments in"), (lambda: ingress.query("x"), "no rows in")):
            with self.assertRaises(ingress.Error) as caught:
                call()
            self.assertIn(want, str(caught.exception))
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaises(ingress.Error) as caught:
            ingress.health()
        self.assertIn(f"GET {ingress.admin_url()}/health: ", str(caught.exception))


URL = "https://github.com/o/r/pull/{}"
COMPARE = "https://github.com/o/r/compare/main...feat#cos-x/t"


def sub(n, **more):
    return {"conv": f"claude-code:conv-{n}", "address": f"me/s{n}", "worktree": f"/w/{n}", "via": "watch", **more}


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class DurableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness()

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def test_the_harness_stubs_every_command_that_touches_this_machine(self):
        for name in ("gh", "cos-gh", "rex", "rex-agents", "reason-network"):
            self.assertEqual(shutil.which(name, path=self.h.env["PATH"]), str(self.h.bin / name), name)

    def subscribe(self, n, s, take=False, idem=None, obj="PR"):
        key = URL.format(n) if obj == "PR" else n
        arg = {"sub": s, "take": take} if obj == "PR" else {"sub": s}
        sent = self.h.send(obj, key, "subscribe", arg, idem or f"{obj}:{key}:{s['conv']}:{take}:{s.get('push')}")
        return sent, self.h.wait_completed(sent)

    def subs(self, n, obj="PR"):
        return self.h.state(obj, URL.format(n) if obj == "PR" else n).get("subscribers", [])

    def test_subscribe_appends_and_tells_the_poller(self):
        self.subscribe(1, sub(1))
        self.subscribe(1, sub(2))
        got = self.subs(1)
        self.assertEqual([(s["conv"], s["status"], s["via"], s["address"]) for s in got],
                         [("claude-code:conv-1", "active", "watch", "me/s1"), ("claude-code:conv-2", "active", "watch", "me/s2")])
        self.assertRegex(got[0]["since"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        wait_until(lambda: URL.format(1) in self.h.state("Poller", "o").get("keys", []))
        self.assertEqual(self.h.call("PR", URL.format(1), "get"), self.h.state("PR", URL.format(1)))

    def test_the_same_idempotency_key_twice_changes_nothing(self):
        first, _ = self.subscribe(2, sub(1), idem="watch:2:conv-1")
        before = self.h.state("PR", URL.format(2))
        again = self.h.send("PR", URL.format(2), "subscribe", {"sub": sub(1, address="me/moved")}, "watch:2:conv-1")
        self.assertEqual((again["status"], again["invocationId"]), ("PreviouslyAccepted", first["invocationId"]))
        self.assertEqual(self.h.state("PR", URL.format(2)), before)

    def test_a_new_key_for_the_same_conv_dedupes(self):
        self.subscribe(3, sub(1))
        before = self.h.state("PR", URL.format(3))
        _, row = self.subscribe(3, sub(1), idem="another")
        self.assertEqual(row["completion_result"], "success")
        self.assertEqual(self.h.state("PR", URL.format(3)), before)
        self.subscribe(3, sub(1, address="me/moved", worktree=""), idem="moved")
        self.assertEqual([(s["address"], s["worktree"]) for s in self.subs(3)], [("me/moved", "/w/1")])

    def test_take_moves_to_the_front_and_owns(self):
        for n in (1, 2, 3):
            self.subscribe(4, sub(n))
        self.subscribe(4, sub(3), take=True)
        self.assertEqual([s["conv"][-1] for s in self.subs(4)], ["3", "1", "2"])
        self.assertEqual(self.h.state("PR", URL.format(4))["owner"], "claude-code:conv-3")
        self.assertEqual(self.h.call("PR", URL.format(4), "subscribe", {"sub": sub(3), "take": True}),
                         {"changed": False})
        self.subscribe(41, sub(1))
        self.assertEqual(self.h.call("PR", URL.format(41), "subscribe", {"sub": sub(1), "take": True}),
                         {"changed": True})
        self.assertEqual(self.h.state("PR", URL.format(41))["owner"], "claude-code:conv-1")

    def test_decline_one_stays_declined_until_a_take(self):
        self.subscribe(5, sub(1))
        self.subscribe(5, sub(2), take=True)
        self.h.wait_completed(self.h.send("PR", URL.format(5), "decline", {"conv": "claude-code:conv-2"}, "decline:5:2"))
        self.assertEqual([(s["conv"][-1], s["status"]) for s in self.subs(5)], [("2", "declined"), ("1", "active")])
        self.assertNotIn("owner", self.h.state("PR", URL.format(5)))
        self.subscribe(5, sub(2, address="me/back"))
        self.assertEqual([(s["status"], s["address"]) for s in self.subs(5)][0], ("declined", "me/back"))
        self.subscribe(5, sub(2), take=True, idem="retake")
        self.assertEqual([(s["conv"][-1], s["status"]) for s in self.subs(5)], [("2", "active"), ("1", "active")])

    def test_decline_everyone_and_a_stranger(self):
        self.subscribe(6, sub(1))
        self.subscribe(6, sub(2))
        self.h.wait_completed(self.h.send("PR", URL.format(6), "decline", {"conv": "claude-code:conv-9"}))
        self.assertEqual([(s["conv"][-1], s["status"], s["via"]) for s in self.subs(6)][-1], ("9", "declined", "unwatch"))
        self.h.wait_completed(self.h.send("PR", URL.format(6), "decline", {"conv": None}))
        self.assertEqual({s["status"] for s in self.subs(6)}, {"declined"})
        self.subscribe(6, sub(9), idem="stranger")
        self.assertEqual(self.subs(6)[-1]["status"], "declined")

    def test_a_pr_subscriber_keeps_its_newest_push(self):
        self.subscribe(7, sub(1, push={"sha": "b", "at": 2}))
        self.subscribe(7, sub(1, push={"sha": "a", "at": 1}))
        self.assertEqual(self.subs(7)[0]["push"], {"sha": "b", "at": 2})
        self.subscribe(7, sub(1, push={"sha": "c", "at": 3}))
        self.assertEqual(self.subs(7)[0]["push"], {"sha": "c", "at": 3})

    def test_bad_input_fails_without_retrying(self):
        for key, arg in ((URL.format(8) + "/", {"sub": sub(1)}), (COMPARE, {"sub": sub(1)}),
                         (URL.format(8), {"sub": {"conv": "nobody"}}),
                         (URL.format(8), {"sub": sub(1, push={"sha": "a"})}),
                         (URL.format(8), {"sub": sub(1, address={"x": 1})}), (URL.format(8), {"sub": sub(1, via=2)})):
            with self.assertRaises(ingress.Error) as caught:
                self.h.call("PR", key, "subscribe", arg)
            self.assertIn("HTTP 500", str(caught.exception))
        with self.assertRaises(ingress.Error):
            self.h.call("PR", URL.format(8), "decline", {"conv": "nobody"})
        self.assertEqual((self.h.state("PR", URL.format(8)), self.h.state("PR", COMPARE)), ({}, {}))

    def test_an_owner_takes_a_formerly_accepted_pr_key_and_refuses_a_compare_key(self):
        # A delayed Owner.reap carries the key an earlier build accepted, a dotted owner's included, for 7 days.
        me = sub(1)["conv"]
        for handler, arg in (("reap", {"told": "2026-01-01T00:00:00Z"}), ("retire", {})):
            with self.subTest(handler):
                self.assertIsNone(self.h.call("Owner", me, handler, dict(arg, pr="https://github.com/o.x/r/pull/9")))
                with self.assertRaises(ingress.Error):
                    self.h.call("Owner", me, handler, dict(arg, pr=COMPARE))

    def test_branch_counts_each_push_once_per_subscriber(self):
        push = {"sha": "abc", "at": 100}
        self.subscribe("o/r feat", sub(1, via="push", push=push), obj="Branch")
        self.subscribe("o/r feat", sub(1, via="push", push=push, address="me/moved"), obj="Branch", idem="again")
        self.subscribe("o/r feat", sub(1, via="push", push={"sha": "old", "at": 50}), obj="Branch")
        self.subscribe("o/r feat", sub(2, via="push", push={"sha": "def", "at": 200}), obj="Branch")
        got = self.subs("o/r feat", obj="Branch")
        self.assertEqual([(s["conv"][-1], s["push"], s["address"]) for s in got],
                         [("1", push, "me/s1"), ("2", {"sha": "def", "at": 200}, "me/s2")])
        self.subscribe("o/r feat", sub(1, via="push", push={"sha": "new", "at": 300}), obj="Branch")
        self.assertEqual(self.subs("o/r feat", obj="Branch")[0]["push"], {"sha": "new", "at": 300})
        wait_until(lambda: "https://github.com/o/r/tree/feat" in self.h.state("Poller", "o").get("keys", []))
        prunes = [r["status"] for r in self.h.invocations("Branch/o/r feat/prune")]
        self.assertEqual(prunes, ["scheduled"] * 3)
        with self.assertRaises(ingress.Error):
            self.h.call("Branch", "o/r feat", "subscribe", {"sub": sub(3)})
        with self.assertRaises(ingress.Error):
            self.h.call("Branch", "O/r feat", "subscribe", {"sub": sub(3, push=push)})

    def test_poller_keys_and_a_restart_starts_each_poller(self):
        a, b = "https://github.com/p/r/pull/1", "https://github.com/p/r/tree/feat/x"
        self.h.wait_completed(self.h.send("Poller", "p", "add", {"key": b}))
        self.h.wait_completed(self.h.send("Poller", "p", "add", {"key": a}))
        self.h.wait_completed(self.h.send("Poller", "p", "add", {"key": a}))
        self.assertEqual(self.h.state("Poller", "p")["keys"], [a, b])
        self.h.wait_completed(self.h.send("Poller", "p", "remove", {"key": b}))
        self.assertEqual(self.h.state("Poller", "p")["keys"], [a])
        for bad in ("a", "https://github.com/P/r/pull/1/", "https://github.com/p/r/tree/", COMPARE.split("#")[0], None):
            with self.assertRaises(ingress.Error):
                self.h.call("Poller", "p", "add", {"key": bad})
        self.assertEqual(self.h.state("Poller", "p")["keys"], [a])
        self.h.restart_endpoint()
        wait_until(lambda: [r for r in self.h.invocations("Poller/p/start") if r["status"] == "completed"])

    def test_a_forced_register_drops_a_service_the_endpoint_no_longer_serves(self):
        # The endpoint an install replaces served a Ledger object at the same URI; restate-server 1.8.1 takes the
        # forced update and drops the service.
        self.h.endpoint.terminate()
        self.h.endpoint.wait(10)
        app = ("import asyncio, restate, sys\nledger = restate.VirtualObject('Ledger')\n"
               "@ledger.handler()\nasync def start(ctx: restate.ObjectContext) -> None:\n    return None\n"
               "asyncio.run(restate.serve(restate.app([ledger]), host='127.0.0.1', port=int(sys.argv[1])))\n")
        old = self.h.spawn("old", [*durable_harness.python_argv(), "-c", app, str(self.h.port)], self.h.env)
        uri = ingress.endpoint(self.h.port)
        wait_until(lambda: ingress.register(uri), timeout=60)
        self.assertIn("Ledger", self.services())
        old.terminate()
        old.wait(10)
        self.h.restart_endpoint()
        self.assertEqual(len(ingress.deployments()), 1)
        self.assertEqual(self.services(), {"PR", "Branch", "Poller", "Owner", "Cos"})
        with self.assertRaisesRegex(ingress.Error, "HTTP 404: .*service 'Ledger' not found"):
            self.h.send("Ledger", "cos-x", "start")

    def services(self):
        return {s["name"] for s in ingress.request(ingress.admin_url() + "/services", method="GET")["services"]}

    def cos(self, *args, **env):
        return subprocess.run([*durable_harness.python_argv(), "-m", "cos.cli", *args], cwd=durable_harness.ROOT,
                              env={k: v for k, v in dict(self.h.env, **env).items() if v is not None},
                              capture_output=True, text=True, timeout=120)

    def seed(self, obj, key, state):
        ingress.request(ingress.admin_url() + f"/services/{obj}/state", {"object_key": key, "new_state": {
            k: list(json.dumps(v).encode()) for k, v in state.items()}}, method="POST", timeout=10)
        wait_until(lambda: self.h.state(obj, key) == state)

    def stale(self):
        got = self.cos("durable", "status")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        return {m[1]: int(m[2]) for m in re.finditer(r"^stale (.+): (\d+) \(", got.stdout, re.M)}

    def test_status_counts_the_stored_values_each_upgrade_rule_still_reads(self):
        before = self.stale()
        old = {"conv": "claude-code:conv-1", "address": "far/s1", "worktree": "/w/1", "via": "watch", "status": "active",
               "since": "2026-11-01T00:00:00Z", "push": None, "offline": None}
        lead, binding = dict(old, owner="cos-x/t", conv="claude-code:conv-2"), dict(old, owner="cos-x/u", conv=None)
        now = dict(old, owner="claude-code:conv-3", conv="claude-code:conv-3", person="far", pane="", cwd="/w/1")
        self.seed("PR", URL.format(30), {"subscribers": [old, lead, binding, now], "popped": {"aaaaaaa1": "t"},
                                         "rerequested": {"alice": "aaaaaaa1"},
                                         "pending": {"key": "s/f/k", "to": "cos-x/t", "at": "t", "gen": "inv_old"}})
        self.seed("Branch", "o/r stale", {"subscribers": [old]})
        self.seed("PR", URL.format(31), {"subscribers": [now], "pending": {
            "key": "s/f/k", "to": now["conv"], "at": "t", "gen": "inv_new", "phase": "delivered", "tried": []}})
        after = self.stale()
        self.assertEqual({rule: n - before[rule] for rule, n in after.items()},
                         {"subscriber owner": 3, "subscriber person": 3, "subscriber cwd": 3, "subscriber dropped": 1,
                          "PR popped": 1, "PR rerequested": 1, "pending phase": 1, "pending tried": 1, "pending to": 1})

    def test_cos_watches_and_directory_show_a_subscriber_and_ui_opens_the_ui(self):
        url = URL.format(20)
        self.subscribe(20, sub(1), take=True)
        who = self.h.bin / "reason-network"
        self.addCleanup(who.write_text, who.read_text())
        self.h.stub("reason-network", "echo '" + json.dumps({"sessions": [
            {"is_me": True, "status": "online", "address": "me/s1"}]}) + "'")
        got = self.cos("watches", "--json")
        self.assertEqual(got.returncode, 0, got.stderr)
        data = json.loads(got.stdout)
        row = next(r for r in data["rows"] if r["url"] == url)
        self.assertEqual(data["restate"], "ok")
        self.assertEqual([(w["how"], w["conv"], w["subscription"], w["status"], w["owner"]) for w in row["watch"]],
                         [("restate:watch", "claude-code:conv-1", "active", "live", True)])
        timeline = row["durable"][0]["timeline"]
        self.assertEqual(timeline, f"{ingress.admin_url()}/ui/virtual-objects/PR/https%3A%2F%2Fgithub.com%2Fo%2Fr%2Fpull%2F20")
        with urllib.request.urlopen(timeline, timeout=10) as page:
            self.assertEqual((page.status, "Restate" in page.read().decode()), (200, True))
        # make test's junk LEDGER_DIR is no ledger: directory would fail on it.
        got = self.cos("directory", "--all", "--json", url, LEDGER_DIR=None)
        self.assertEqual(got.returncode, 0, got.stderr)
        pr, = json.loads(got.stdout)["restate"]["prs"]
        self.assertEqual([(p["conversation"]["id"], p["owner"], p["address"], p["detail"]) for p in pr["subscribers"]],
                         [("conv-1", True, "me/s1", None)])
        self.h.stub("browser", 'echo "$1" >>"$STUB/browser.log"')
        got = self.cos("durable", "ui", BROWSER=f"{self.h.bin / 'browser'} %s")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, ingress.admin_url() + "\n", ""))
        wait_until(lambda: (self.h.stubs / "browser.log").read_text() == ingress.admin_url() + "\n")
        with urllib.request.urlopen(ingress.admin_url() + "/", timeout=10) as page:
            self.assertEqual((page.status, "Restate" in page.read().decode()), (200, True))


if __name__ == "__main__":
    unittest.main()
