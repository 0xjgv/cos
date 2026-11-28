import calendar
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import durable_harness  # noqa: E402
from cos.ledger import model  # noqa: E402
from cos.ledger.store import Store  # noqa: E402
LEDGER = [sys.executable, "-c",
          f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos.ledger.cli import main; sys.exit(main())"]


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class Ledger(unittest.TestCase):
    """Every verb through a real restate-server and cos durable serve: the Ledger object keeps each ledger in
    <COS_STATE>/<name>, and a repo's ledger is named after its main checkout."""

    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness()
        cls.state = Path(cls.h.env["COS_STATE"])
        cls.state.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_AS", "LEDGER_DIR", "LEDGER")}

    def test_env_strips_ledger_vars(self):
        with unittest.mock.patch.dict(os.environ, LEDGER_AS="ana", LEDGER_DIR="/live/store"):
            self.setUp()
        self.assertFalse({"LEDGER_AS", "LEDGER_DIR"} & self.env.keys())

    def run_l(self, *argv, who=None, ok=True, cwd=None):
        env = dict(self.env, LEDGER_AS=who) if who else self.env
        r = subprocess.run([*LEDGER, *argv], cwd=cwd or self.repo, env=env,
                           capture_output=True, text=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def json(self, *argv, who=None):
        return json.loads(self.run_l(*argv, "--json", who=who).stdout)

    def path(self):
        return self.state / self.repo.resolve().name / "events.jsonl"

    def log(self):
        return [json.loads(line) for line in self.path().read_text().splitlines()]

    def test_task_lifecycle(self):
        self.run_l("new", "login", "Fix login", "--lead", "ana")
        self.run_l("set", "login", "state=active", "branch=fix-login", who="ana")
        self.run_l("say", "login", "found the bug", who="ana")
        self.run_l("set", "login", "state=review", who="ana")
        self.run_l("set", "login", "state=done")
        t = self.json("show", "login")
        self.assertEqual((t["state"], t["lead"], t["fields"]), ("done", "ana", {"branch": "fix-login"}))
        self.assertEqual([e["actor"] for e in t["history"]], ["driver", "ana", "ana", "ana", "driver"])
        self.assertEqual(self.json("board")["tasks"], [])
        self.assertEqual(len(self.json("board", "--all")["tasks"]), 1)

    def test_transitions_are_checked(self):
        self.run_l("new", "x", "X")
        r = self.run_l("set", "x", "state=done", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("x is todo; it can move to: active, dropped.", r.stderr)
        self.assertIn("States:", self.run_l("set", "x", "state=nope", ok=False).stderr)
        self.assertIn("Unknown task", self.run_l("set", "y", "state=active", ok=False).stderr)
        self.assertIn("exists", self.run_l("new", "x", "again", ok=False).stderr)
        self.assertIn("key=value", self.run_l("set", "x", "oops", ok=False).stderr)
        self.assertEqual(len(self.log()), 1)

    def test_blocking_from_review_is_not_a_rework(self):
        self.run_l("new", "x", "X")
        for state in ("active", "review", "blocked", "review", "blocked", "done"):
            self.run_l("set", "x", f"state={state}")
        self.assertEqual(self.json("show", "x")["state"], "done")
        t = self.json("stats")["tasks"][0]
        self.assertEqual((t["reworks"], t["blocks"]), (0, 2))

    def test_wait_for_must_name_another_live_task(self):
        self.run_l("new", "a", "A")
        self.run_l("new", "b", "B")
        self.run_l("new", "gone", "Gone")
        self.run_l("set", "gone", "state=dropped")
        for dep, msg in (("nope", "Unknown task: nope"), ("a", "cannot wait for itself"),
                         ("gone", "gone is dropped")):
            r = self.run_l("set", "a", f"wait_for={dep}", ok=False)
            self.assertEqual(r.returncode, 1)
            self.assertIn(msg, r.stderr)
        self.run_l("set", "a", "state=active")
        self.run_l("set", "a", "state=blocked", "wait_for=nope", ok=False)
        self.assertEqual(self.json("show", "a")["state"], "active")
        self.assertEqual(len(self.log()), 5)
        self.run_l("set", "a", "state=blocked", "wait_for=b")
        self.assertEqual(self.json("show", "a")["fields"], {"wait_for": "b"})
        self.run_l("set", "a", "wait_for=b")
        self.assertEqual(self.json("show", "a")["fields"], {"wait_for": "b"})
        self.run_l("set", "a", "wait_for=")
        self.assertEqual(self.json("show", "a")["fields"], {})

    def test_same_state_is_allowed(self):
        self.run_l("new", "x", "X")
        self.run_l("set", "x", "state=active")
        self.run_l("set", "x", "state=active")
        self.assertEqual(self.json("show", "x")["state"], "active")

    def test_field_clears(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        self.run_l("set", "x", "pr=12", "lead=")
        self.run_l("set", "x", "pr=")
        t = self.json("show", "x")
        self.assertEqual((t["lead"], t["fields"]), (None, {}))

    def test_set_if_checks_conditions_before_writing(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        self.run_l("new", "y", "Y")
        self.run_l("set", "x", "state=active", "wait_for=y")
        self.run_l("set", "x", "state=blocked")
        before = len(self.log())
        self.run_l("set", "x", "--if", "wait_for=y", "--if", "state=blocked", "--if", "lead=ana",
                   "--if", "title=X", "--if", "pr=", "state=active", "wait_for=")
        t = self.json("show", "x")
        self.assertEqual((t["state"], t["fields"]), ("active", {}))
        self.assertEqual(len(self.log()), before + 1)
        for cond in ("wait_for=y", "state=blocked", "lead=bob", "title=Y"):
            r = self.run_l("set", "x", "--if", "state=active", "--if", cond, "pr=1", ok=False)
            self.assertEqual(r.returncode, 1)
            self.assertIn("nothing set", r.stderr)
        self.assertEqual(json.loads(self.run_l("set", "x", "--if", "wait_for=y", "pr=1", "--json", ok=False).stderr)["error"],
                         "condition_failed")
        self.assertEqual((len(self.log()), self.json("show", "x")["fields"]), (before + 1, {}))
        self.assertIn("key=value", self.run_l("set", "x", "--if", "oops", "pr=1", ok=False).stderr)

    def test_inbox_routes_and_answers(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        self.run_l("ask", "x", "which db?", who="ana")
        self.run_l("ask", "-", "merge?", "--to", "human", "--option", "merge: ship it", "--option", "hold")
        self.assertEqual([i["text"] for i in self.json("inbox")], ["which db?"])
        human = self.json("inbox", "--for", "human")
        self.assertEqual(human[0]["options"], ["merge: ship it", "hold"])
        self.assertEqual(len(self.json("inbox", "--all")), 2)
        self.assertEqual(self.json("board")["inbox"], {"driver": 1, "human": 1})
        self.run_l("answer", "#2", "postgres")
        self.assertIn("is answered: postgres", self.run_l("answer", "2", "again", ok=False).stderr)
        self.assertEqual(self.json("show", "2")["by"], "driver")
        self.assertEqual(self.json("inbox"), [])
        self.assertIn("inbox empty for driver", self.run_l("inbox").stdout)

    def test_answers_return_to_the_asker_once(self):
        self.run_l("new", "x", "X")
        self.run_l("ask", "x", "merge?", "--to", "human")
        self.run_l("answer", "2", "yes", who="human")
        r = self.run_l("inbox")
        self.assertIn("answered by human: yes", r.stdout)
        self.assertEqual(self.json("inbox"), [])
        self.assertEqual(self.json("inbox", "--all"), [])

    def test_ending_a_task_closes_its_items(self):
        self.run_l("new", "x", "X")
        self.run_l("ask", "x", "q?", "--to", "human")
        self.run_l("set", "x", "state=dropped")
        self.assertEqual(self.json("inbox", "--all"), [])
        self.assertIn("is dropped", self.run_l("ask", "x", "late?", ok=False).stderr)

    def test_remind_lists_open_reminders_on_the_task(self):
        self.run_l("new", "x", "X")
        self.run_l("new", "y", "Y")
        before = time.time()
        e = self.json("remind", "x", "--in", "90m", "check the deploy", who="ana")
        self.assertEqual((e["kind"], e["task"], e["text"], e["actor"]), ("remind", "x", "check the deploy", "ana"))
        self.assertAlmostEqual(calendar.timegm(time.strptime(e["due"], "%Y-%m-%dT%H:%M:%SZ")),
                               before + 90 * 60, delta=5)
        self.run_l("remind", "x", "--in", "2h", "second")
        rows = {t["id"]: t for t in self.json("board")["tasks"]}
        self.assertEqual([(r["n"], r["text"]) for r in rows["x"]["reminders"]], [(e["seq"], "check the deploy"),
                                                                                (e["seq"] + 1, "second")])
        self.assertEqual(set(rows["x"]["reminders"][0]), {"n", "due", "text"})
        self.assertEqual(rows["y"]["reminders"], [])
        self.assertIn("remind", self.run_l("show", "x").stdout)
        self.run_l("set", "x", "state=dropped")
        self.assertEqual(self.json("board", "--all")["tasks"][0]["reminders"], [])
        self.assertIn("is dropped", self.run_l("remind", "x", "--in", "5m", "late", ok=False).stderr)

    def test_remind_refuses_bad_input(self):
        self.run_l("new", "x", "X")
        for argv, want in ((("nope", "--in", "5m", "t"), "Unknown task"), (("x", "--in", "5", "t"), "bad_in"),
                           (("x", "--in", "0m", "t"), "bad_in"), (("x", "--in", "5d", "t"), "bad_in"),
                           (("x", "--in=-5m", "t"), "bad_in"), (("x", "--in", "99999h", "t"), "bad_in"),
                           (("x", "--in", "5m", "  "), "empty_text")):
            r = self.run_l("remind", *argv, "--json", ok=False)
            self.assertEqual(r.returncode, 1, argv)
            self.assertIn(want, r.stderr)
        self.assertIn("required", self.run_l("remind", "x", "t", ok=False).stderr)
        self.assertEqual([e["kind"] for e in self.log()], ["new"])

    def test_wait_flags_are_gone(self):
        self.run_l("new", "x", "X")
        for argv in (("ask", "x", "go?", "--wait"), ("inbox", "--wait"), ("inbox", "--after", "1"),
                     ("ask", "x", "go?", "--timeout", "1")):
            r = self.run_l(*argv, ok=False)
            self.assertEqual(r.returncode, 2, argv)
            self.assertIn("unrecognized arguments", r.stderr)
        self.assertEqual([e["kind"] for e in self.log()], ["new"])

    def test_head(self):
        self.assertEqual(self.run_l("inbox").stdout, "inbox empty for driver\nhead: 0\n")
        self.run_l("new", "x", "X")
        self.run_l("say", "x", "hi")
        self.assertTrue(self.run_l("inbox").stdout.endswith("head: 2\n"))
        self.assertEqual(self.json("board")["head"], self.log()[-1]["seq"])
        self.assertIsInstance(self.json("inbox"), list)

    def test_ledger_dir(self):
        store = self.state / f"store-{self.repo.name}"
        self.env["LEDGER_DIR"] = str(store)
        plain = Path(tempfile.mkdtemp())
        self.run_l("new", "x", "X", "--lead", "ana", cwd=plain)
        self.assertTrue((store / "events.jsonl").exists())
        other = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        self.assertEqual([t["id"] for t in self.json("board")["tasks"]], ["x"])
        self.assertEqual([t["id"] for t in json.loads(self.run_l("board", "--json", cwd=other).stdout)["tasks"]], ["x"])
        self.assertFalse((self.repo / ".git/ledger").exists() or (other / ".git/ledger").exists())
        hook = [*LEDGER, "_hook", "session-start"]
        r = subprocess.run(hook, input=json.dumps({"cwd": str(other)}), env=dict(self.env, LEDGER_AS="ana"),
                           capture_output=True, text=True)
        self.assertIn("Your tasks: x (todo)", r.stdout)
        for bad in ("rel/store", str(plain / "missing/store")):
            self.env["LEDGER_DIR"] = bad
            r = self.run_l("board", "--json", ok=False)
            self.assertEqual((r.returncode, json.loads(r.stderr)["error"]), (1, "bad_dir"))
        self.assertFalse((plain / "missing").exists())

    def test_bad_names_refused(self):
        self.assertIn("Bad name", self.run_l("board", "--as", "Bad Name", ok=False).stderr)
        self.assertIn("lowercase", self.run_l("new", "Bad", "X", ok=False).stderr)
        r = self.run_l("new", "Bad", "X", "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "bad_id")

    def test_torn_tail_repaired_and_gap_refused(self):
        self.run_l("new", "x", "X")
        log = self.path()
        with open(log, "ab") as fh:
            fh.write(b'{"seq": 2, "half')
        self.run_l("new", "y", "Y")
        self.assertEqual([e["seq"] for e in self.log()], [1, 2])
        log.write_text(log.read_text().replace('"seq": 2', '"seq": 5'))
        self.assertIn("sequence gap", self.run_l("board", ok=False).stderr)

    def test_an_event_that_is_not_v3_is_refused(self):
        self.run_l("new", "x", "X")
        log = self.path()
        with open(log, "a") as fh:
            fh.write(json.dumps({"seq": 2, "at": "2026-11-09T00:00:00Z", "kind": "close", "task": "x"}) + "\n")
        r = self.run_l("board", "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "corrupt_log")
        self.assertIn("line 2 (seq 2) is not a v3 event", r.stderr)

    def test_hook(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        self.run_l("ask", "x", "q?", "--to", "ana")
        hook = [*LEDGER, "_hook", "session-start"]
        payload = json.dumps({"cwd": str(self.repo)})
        r = subprocess.run(hook, input=payload, env=dict(self.env, LEDGER_AS="ana"), capture_output=True, text=True)
        text = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("you are ana. Your tasks: x (todo). Open inbox items for you: 1", text)
        r = subprocess.run(hook, input=payload, env=self.env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def write_log(self, events):
        self.path().parent.mkdir()
        self.path().write_text(
            "".join(json.dumps({"seq": n, "v": 3, "actor": "driver", **e}) + "\n" for n, e in enumerate(events, 1)))

    def test_stats(self):
        def at(minutes):
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start + minutes * 60))

        def move(minutes, task, **fields):
            return {"at": at(minutes), "kind": "set", "task": task, "fields": fields}
        start = time.time() // 60 * 60 - 3600
        self.write_log([
            {"at": at(0), "kind": "new", "task": "a", "title": "A", "lead": "x"},
            move(1, "a", state="active", sha="s1"),
            move(3, "a", state="blocked"),
            move(4, "a", state="active"),
            move(10, "a", state="review"),
            move(12, "a", state="active"),
            move(15, "a", state="review"),
            {"at": at(16), "kind": "ask", "task": "a", "to": "human", "text": "merge?"},
            {"at": at(20), "kind": "answer", "item": 8, "task": "a", "text": "yes", "actor": "human"},
            move(21, "a", state="done"),
            {"at": at(5), "kind": "new", "task": "b", "title": "B", "lead": "y"},
            move(6, "b", state="active", sha="s2"),
            {"at": at(7), "kind": "ask", "task": "b", "to": "human", "text": "db?"},
            {"at": at(9), "kind": "answer", "item": 13, "task": "b", "text": "pg", "actor": "human"},
            {"at": at(8), "kind": "ask", "task": None, "to": "driver", "text": "unanswered"},
        ])
        out = self.json("stats")
        a, b = out["tasks"]
        self.assertEqual((a["ended"], a["cycle_s"], a["reworks"], a["blocks"]), (at(21), 21 * 60, 1, 1))
        self.assertEqual(a["in_state"], {"todo": 60, "active": 11 * 60, "blocked": 60, "review": 8 * 60,
                                         "done": 0, "dropped": 0})
        self.assertIsNone(b["ended"])
        self.assertTrue(55 * 60 <= b["cycle_s"] < 57 * 60, b["cycle_s"])
        self.assertEqual(sum(b["in_state"].values()), b["cycle_s"])
        self.assertEqual({to: [w["wait_s"] for w in ws] for to, ws in out["waits"].items()}, {"human": [240, 120]})
        self.assertEqual(out["summary"], {"count": 2, "ended": 1, "cycle_median_s": 21 * 60, "cycle_max_s": 21 * 60,
                                          "reworks": 1, "wait_median_s": {"human": 180}})

        only = self.json("stats", "--where", "sha=s1")
        self.assertEqual(([t["id"] for t in only["tasks"]], only["summary"]["count"]), (["a"], 1))
        self.assertEqual(only["summary"]["wait_median_s"], {"human": 240})
        self.assertEqual(self.json("stats", "--where", "lead=y", "--where", "state=active")["summary"]["count"], 1)
        self.assertEqual(self.json("stats", "--where", "lead=y", "--where", "state=done")["tasks"], [])
        self.assertEqual(self.json("stats", "--where", "lead=x", "--where", "lead=y")["tasks"], [])
        text = self.run_l("stats").stdout
        self.assertIn("tasks 2, ended 1, cycle median 21m max 21m, reworks 1", text)
        self.assertIn("wait median: human 3m (2)", text)
        self.assertIn("key=value", self.run_l("stats", "--where", "oops", ok=False).stderr)

    def test_recall_reads_tagged_notes_only(self):
        self.run_l("new", "login", "Fix login")
        self.run_l("set", "login", "pr=https://x/pull/7")
        self.run_l("say", "login", "running the suite again")
        self.run_l("say", "login", "Decision: keep sessions in Postgres", who="ana")
        self.run_l("say", "login", "lesson: the cookie TTL hid the bug")
        self.run_l("say", "login", "status: waiting on CI")
        self.run_l("new", "cache", "Cache reads")
        self.run_l("say", "cache", "decision: no Redis on-prem")
        out = self.json("recall")
        self.assertEqual([(n["task"], n["tag"], n["text"]) for n in out["notes"]], [
            ("login", "decision", "keep sessions in Postgres"), ("login", "lesson", "the cookie TTL hid the bug"),
            ("cache", "decision", "no Redis on-prem")])
        self.assertEqual(out["tasks"]["login"], {"title": "Fix login", "state": "todo", "pr": "https://x/pull/7"})
        self.assertEqual([n["text"] for n in self.json("recall", "postgres")["notes"]], ["keep sessions in Postgres"])
        self.assertEqual([n["task"] for n in self.json("recall", "cache")["notes"]], ["cache"])  # task id matches
        self.assertEqual([n["tag"] for n in self.json("recall", "--tag", "status")["notes"]], ["status"])
        self.assertEqual(self.json("recall", "--tag", "lesson", "redis")["notes"], [])
        text = self.run_l("recall").stdout
        self.assertIn("login (todo) Fix login https://x/pull/7", text)
        self.assertIn("ana decision: keep sessions in Postgres", text)
        self.assertNotIn("running the suite", text)
        self.assertIn("nothing recalled", self.run_l("recall", "nope").stdout)

    def test_stats_empty(self):
        self.assertIn("tasks 0, ended 0, cycle median - max -", self.run_l("stats").stdout)
        self.assertEqual(self.json("stats")["summary"]["cycle_median_s"], None)

    def test_ask_key_dedupes_open_items(self):
        self.run_l("new", "x", "X")
        first = self.json("ask", "x", "alert", "--key", "hb:x:1")
        again = self.json("ask", "x", "alert", "--key", "hb:x:1")
        self.assertEqual((first["seq"], first["existing"], again["seq"], again["existing"]), (2, False, 2, True))
        self.assertEqual(self.run_l("ask", "x", "alert", "--key", "hb:x:1").stdout,
                         "#2 asked driver (already open, key hb:x:1)\n")
        self.run_l("new", "y", "Y")
        for argv in (("y", "alert"), ("x", "alert", "--to", "human"), ("-", "alert")):
            self.assertIn("key_conflict", self.run_l("ask", *argv, "--key", "hb:x:1", "--json", ok=False).stderr)
        self.assertIn("Unknown task", self.run_l("ask", "nope", "alert", "--key", "hb:x:1", ok=False).stderr)
        self.assertIn("(key hb:x:1)", self.run_l("show", "x").stdout)
        self.assertEqual([e["kind"] for e in self.log()], ["new", "ask", "new"])
        self.assertEqual(self.json("show", "#2")["key"], "hb:x:1")
        self.assertIn("    key hb:x:1", self.run_l("show", "2").stdout)
        self.run_l("answer", "2", "seen")
        self.assertEqual(self.json("ask", "x", "alert", "--key", "hb:x:1")["seq"], 5)
        self.assertEqual(self.json("ask", "-", "other", "--key", "hb:x:2")["seq"], 6)
        self.assertIn("Keys are", self.run_l("ask", "x", "a", "--key", "bad key", ok=False).stderr)
        self.assertIn("Keys are", self.run_l("ask", "x", "a", "--key", "k" * 129, ok=False).stderr)
        self.assertIn("Keys are", self.run_l("ask", "x", "a", "--key", "k1\n", ok=False).stderr)

    def test_decide_records_a_decision_and_answers_its_item(self):
        self.env = {k: v for k, v in self.env.items() if k not in ("COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID")}
        self.run_l("new", "x", "X")
        self.run_l("ask", "x", "Ship it?", "--to", "human")
        e = self.json("decide", "x", "reject", "--id", "l:ask:#2", "--kind", "ask", "--reason", "split it",
                      "--sha", "abc1234def", "--answer", "#2", "--as", "human")
        self.assertEqual({k: e[k] for k in ("seq", "v", "actor", "by", "kind", "task", "item", "item_kind", "verdict",
                                             "reason", "sha", "n")},
                         {"seq": 3, "v": 3, "actor": "human", "by": "human", "kind": "decision", "task": "x",
                          "item": "l:ask:#2",
                          "item_kind": "ask", "verdict": "reject", "reason": "split it", "sha": "abc1234def", "n": 2})
        self.assertEqual(self.log()[3]["kind"], "answer")
        item = self.json("show", "#2")
        self.assertEqual((item["status"], item["answer"], item["by"]), ("answered", "reject: split it", "human"))
        self.assertIn("decision reject l:ask:#2 @ abc1234: split it", self.run_l("show", "x").stdout)
        refusals = ((("x", "approve", "--answer", "2"), "item_closed"), (("x", "note"), "no_reason"),
                    (("x", "reject"), "no_reason"), (("nope", "approve"), "unknown_task"),
                    (("x", "maybe"), "invalid choice"))
        for argv, want in refusals:
            r = self.run_l("decide", *argv, "--id", "l:ask:#2", "--kind", "ask", "--json", ok=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(want, r.stderr)
        self.assertEqual(len(self.log()), 4)
        clean = self.env
        for key in ("LEDGER_AS", "COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID"):
            self.env = dict(clean, **{key: "1"})
            r = self.run_l("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--json", ok=False)
            self.assertIn("not_human", r.stderr)
            self.assertIn(key, r.stderr)
        self.env = clean
        self.assertEqual(len(self.log()), 4)
        e = self.json("decide", "-", "note", "--id", "l:alert:#9", "--kind", "alert", "--reason", "noise")
        self.assertEqual((e["task"], e["sha"], "n" in e), (None, "", False))
        self.assertEqual(self.json("show", "x")["state"], "todo")

    def test_ask_without_key_is_unchanged(self):
        self.run_l("new", "x", "X")
        a, b = self.json("ask", "x", "q"), self.json("ask", "x", "q")
        self.assertEqual((a["seq"], b["seq"]), (2, 3))
        self.assertFalse({"key", "existing"} & (a.keys() | self.log()[1].keys()))
        self.assertIsNone(self.json("show", "2")["key"])

    def test_ask_key_concurrent_processes(self):
        self.run_l("new", "x", "X")
        cmd = [*LEDGER, "ask", "x", "alert", "--key", "k1", "--json"]
        ps = [subprocess.Popen(cmd, cwd=self.repo, env=self.env, stdout=subprocess.PIPE, text=True) for _ in range(6)]
        outs = [json.loads(p.communicate(timeout=20)[0]) for p in ps]
        self.assertEqual({o["seq"] for o in outs}, {2})
        self.assertEqual(sorted(o["existing"] for o in outs), [False] + [True] * 5)
        self.assertEqual([e["kind"] for e in self.log()], ["new", "ask"])

    def test_the_object_keeps_the_fold_of_its_log(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        self.run_l("ask", "x", "q?", "--to", "ana")
        self.run_l("inbox", "--for", "ana")
        fold = model.fold(self.log())
        self.assertEqual(self.h.state("Ledger", self.repo.resolve().name)["view"],
                         json.loads(json.dumps({"head": fold.head, "tasks": fold.tasks})), "the head and tasks alone")

    def test_import_folds_a_log_copied_onto_the_orchestrator(self):
        name = self.repo.resolve().name
        self.write_log([{"at": "2026-11-09T00:00:00Z", "kind": "new", "task": "a", "title": "A", "lead": "x"}])
        self.assertNotIn("view", self.h.state("Ledger", name))
        self.assertEqual(self.run_l("import", name).stdout, f"imported {name}: head 1\n")
        self.assertEqual(self.h.state("Ledger", name)["view"]["tasks"]["a"]["title"], "A")
        self.path().write_text(self.path().read_text().replace('"seq": 1', '"seq": 3'))
        r = self.run_l("import", name, "--json", ok=False)
        self.assertEqual((r.returncode, json.loads(r.stderr)["error"]), (1, "corrupt_log"))
        self.assertEqual(self.h.state("Ledger", name)["view"]["head"], 1)
        self.assertIn("not a ledger name", self.run_l("import", "../up", ok=False).stderr)

    def test_a_replayed_commit_writes_nothing_twice(self):
        root = Path(tempfile.mkdtemp())
        build = Store(root)
        first = build.stage([], 0, {"v": 3, "actor": "driver", "kind": "new", "task": "x", "title": "X", "lead": None})
        build.stage([first], 0, {"v": 3, "actor": "driver", "kind": "say", "task": "x", "text": "hi"})
        Store(root).commit(build.staged[:1])  # the endpoint died after the first line landed
        for _ in range(2):
            self.assertEqual([e["seq"] for e in Store(root).commit(build.staged)], [1, 2])
        self.assertEqual(len((root / "events.jsonl").read_text().splitlines()), 2)

    def test_ledger_names_the_ledger_and_worktrees_share_the_repos(self):
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "start"], check=True)
        tree = Path(tempfile.mkdtemp()) / "tree"
        subprocess.run([*git, "worktree", "add", "-q", str(tree)], check=True)
        self.run_l("new", "x", "X")
        self.assertEqual([t["id"] for t in json.loads(self.run_l("board", "--json", cwd=tree).stdout)["tasks"]], ["x"])
        self.env["LEDGER"] = name = f"named-{self.repo.name}"
        self.run_l("new", "y", "Y", cwd=tree)
        self.assertEqual([e["task"] for e in self.log()], ["x"])
        self.assertTrue((self.state / name / "events.jsonl").exists())
        for bad in ("../up", ".hidden", "a b"):
            self.env["LEDGER"] = bad
            self.assertEqual(json.loads(self.run_l("board", "--json", ok=False).stderr)["error"], "bad_ledger")

    def test_an_unreachable_orchestrator_is_one_line(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        self.env.update(COS_RESTATE_INGRESS="http://127.0.0.1:9")
        r = self.run_l("say", "x", "hi", ok=False)
        self.assertEqual((r.returncode, r.stdout, len(r.stderr.splitlines())), (1, "", 1))
        self.assertTrue(r.stderr.startswith(f"ledger: Ledger {self.repo.resolve().name}: POST "), r.stderr)
        r = subprocess.run([*LEDGER, "_hook", "session-start"], input=json.dumps({"cwd": str(self.repo)}),
                           env=dict(self.env, LEDGER_AS="ana"), capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(len(self.log()), 1)

    def test_update_points_at_cos(self):
        self.env.update(HTTPS_PROXY="http://127.0.0.1:9", https_proxy="http://127.0.0.1:9")
        for argv in (("update",), ("update", "v0.6.0")):
            r = self.run_l(*argv, ok=False)
            self.assertEqual((r.returncode, r.stdout, r.stderr),
                             (2, "", "ledger update: ledger ships with cos; reinstall cos\n"), argv)


if __name__ == "__main__":
    unittest.main()
