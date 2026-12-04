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
from cos.ledger import model  # noqa: E402
LEDGER = [sys.executable, "-c",
          f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos.ledger.cli import main; sys.exit(main())"]
MARKERS = ("LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "COS_ROLE")


class Ledger(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_AS", "LEDGER_DIR")}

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

    def allow(self, repos=None):
        """The merge list beside the ledger (here the repo's own, <repo>/.git/ledger): machine.json's merge_repos."""
        (self.repo / ".git/machine.json").write_text(json.dumps({"reason": "m", **({"merge_repos": repos}
                                                                                    if repos else {})}))

    def human(self, **env):
        """self.env as a human's terminal: no agent marker, and the fixture's ps (tests/fixtures/bin), its table
        shaped by env (FAKE_PS_TTY, FAKE_PS_AGENT), which may set markers again."""
        self.env = {k: v for k, v in self.env.items() if k not in MARKERS}
        self.env.update(PATH=f"{ROOT / 'tests/fixtures/bin'}:{os.environ['PATH']}", **env)

    def log(self):
        return [json.loads(line) for line in (self.repo / ".git/ledger/events.jsonl").read_text().splitlines()]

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
        self.run_l("set", "x", "pr=https://github.com/o/r/pull/12", "lead=")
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

    def test_an_old_remind_event_still_loads(self):
        self.run_l("new", "x", "X")
        with open(self.repo / ".git/ledger/events.jsonl", "a") as fh:
            fh.write(json.dumps({"v": 3, "seq": 2, "at": "2026-11-09T00:00:00Z", "actor": "ana", "kind": "remind",
                                 "task": "x", "due": "2026-11-09T01:00:00Z", "text": "check the deploy"}) + "\n")
        self.assertNotIn("reminders", self.json("board")["tasks"][0])
        self.assertIn("ana: remind check the deploy", self.run_l("show", "x").stdout)
        self.run_l("set", "x", "state=dropped")

    def test_the_remind_verb_and_wait_flags_are_gone(self):
        self.run_l("new", "x", "X")
        for argv, why in ((("remind", "x", "--in", "5m", "t"), "invalid choice: 'remind'"),
                          (("ask", "x", "go?", "--wait"), "unrecognized arguments"),
                          (("inbox", "--wait"), "unrecognized arguments"),
                          (("inbox", "--after", "1"), "unrecognized arguments"),
                          (("ask", "x", "go?", "--timeout", "1"), "unrecognized arguments")):
            r = self.run_l(*argv, ok=False)
            self.assertEqual(r.returncode, 2, argv)
            self.assertIn(why, r.stderr)
        self.assertEqual([e["kind"] for e in self.log()], ["new"])

    def test_head(self):
        self.assertEqual(self.run_l("inbox").stdout, "inbox empty for driver\nhead: 0\n")
        self.run_l("new", "x", "X")
        self.run_l("say", "x", "hi")
        self.assertTrue(self.run_l("inbox").stdout.endswith("head: 2\n"))
        self.assertEqual(self.json("board")["head"], self.log()[-1]["seq"])
        self.assertIsInstance(self.json("inbox"), list)

    def test_ledger_dir(self):
        store = Path(tempfile.mkdtemp()) / "store"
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
        log = self.repo / ".git/ledger/events.jsonl"
        with open(log, "ab") as fh:
            fh.write(b'{"seq": 2, "half')
        self.run_l("new", "y", "Y")
        self.assertEqual([e["seq"] for e in self.log()], [1, 2])
        log.write_text(log.read_text().replace('"seq": 2', '"seq": 5'))
        self.assertIn("sequence gap", self.run_l("board", ok=False).stderr)

    def test_an_event_that_is_not_v3_is_refused(self):
        self.run_l("new", "x", "X")
        log = self.repo / ".git/ledger/events.jsonl"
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
        (self.repo / ".git/ledger").mkdir()
        (self.repo / ".git/ledger/events.jsonl").write_text(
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
        self.run_l("set", "login", "pr=https://github.com/o/r/pull/7")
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
        self.assertEqual(out["tasks"]["login"],
                         {"title": "Fix login", "state": "todo", "pr": "https://github.com/o/r/pull/7"})
        self.assertEqual([n["text"] for n in self.json("recall", "postgres")["notes"]], ["keep sessions in Postgres"])
        self.assertEqual([n["task"] for n in self.json("recall", "cache")["notes"]], ["cache"])  # task id matches
        self.assertEqual([n["tag"] for n in self.json("recall", "--tag", "status")["notes"]], ["status"])
        self.assertEqual(self.json("recall", "--tag", "lesson", "redis")["notes"], [])
        text = self.run_l("recall").stdout
        self.assertIn("login (todo) Fix login https://github.com/o/r/pull/7", text)
        self.assertIn("ana decision: keep sessions in Postgres", text)
        self.assertNotIn("running the suite", text)
        self.assertIn("nothing recalled", self.run_l("recall", "nope").stdout)

    def test_stats_leaves_requests_out(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        r = json.loads(self.run_l("request", "--json", "--", "Fix login").stdout)["task"]
        self.run_l("set", "x", f"request={r}", "state=active")
        self.run_l("set", "x", "state=done")
        self.run_l("set", r, "state=done")
        out = self.json("stats")
        self.assertEqual(([t["id"] for t in out["tasks"]], out["summary"]["count"], out["summary"]["ended"]),
                         (["x"], 1, 1))
        self.assertIn("tasks 1, ended 1", self.run_l("stats").stdout)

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
        self.human()
        self.run_l("new", "x", "X")
        self.run_l("ask", "x", "Ship it?", "--to", "human")
        e = self.json("decide", "x", "reject", "--id", "l:ask:#2", "--kind", "ask", "--reason", "split it",
                      "--sha", "abc1234def", "--answer", "#2", "--as", "human")
        self.assertEqual({k: e[k] for k in ("seq", "v", "actor", "by", "kind", "task", "item", "item_kind", "verdict",
                                             "reason", "sha", "n")},
                         {"seq": 3, "v": 3, "actor": "human", "by": "human", "kind": "decision", "task": "x",
                          "item": "l:ask:#2",
                          "item_kind": "ask", "verdict": "reject", "reason": "split it", "sha": "abc1234def", "n": 2})
        self.assertEqual(e["via"], "terminal")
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
        for key in MARKERS:
            self.env = dict(clean, **{key: "1"})
            r = self.run_l("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--json", ok=False)
            self.assertIn("not_human", r.stderr)
            self.assertIn(key, r.stderr)
        self.env = clean
        self.assertEqual(len(self.log()), 4)
        e = self.json("decide", "-", "note", "--id", "l:alert:#9", "--kind", "alert", "--reason", "noise")
        self.assertEqual((e["task"], e["sha"], "n" in e), (None, "", False))
        self.assertEqual(self.json("show", "x")["state"], "todo")

    def test_decide_tell_files_the_askers_item_in_the_same_write(self):
        self.human()
        self.run_l("new", "x", "X")
        self.run_l("ask", "x", "Ship it?", "--to", "human")
        e = self.json("decide", "x", "approve", "--id", "l:ask:#2", "--kind", "ask", "--answer", "2",
                      "--tell", "x", "--text", "cos decide: approve", "--as", "human")
        self.assertEqual((e["seq"], e["tell"]), (3, 5))
        item = self.json("show", "#5")
        self.assertEqual((item["task"], item["to"], item["text"], item["key"], item["status"]),
                         ("x", "x", "cos decide: approve", "decision:l:ask:#2#3", "open"))
        self.assertEqual([x["kind"] for x in self.log()], ["new", "ask", "decision", "answer", "ask"])
        for argv in (("--tell", "x"), ("--text", "t"), ("--tell", "Bad Name", "--text", "t")):
            r = self.run_l("decide", "x", "note", "--reason", "r", "--id", "l:ready:x", "--kind", "ready", *argv,
                           "--json", ok=False)
            self.assertIn("bad_tell", r.stderr)
        self.assertEqual(len(self.log()), 5)

    def test_decide_is_the_humans_alone_whatever_its_environment_says(self):
        self.human()
        self.run_l("new", "x", "X")
        argv = ("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--json")
        clean = self.env
        # An agent that unsets its markers (env -u) or empties them (CLAUDECODE=), or a process with no terminal (a
        # double fork to launchd, at).
        for env, want in (({"FAKE_PS_AGENT": "claude"}, "claude (pid 4194305) runs it"),
                          ({"FAKE_PS_AGENT": "codex", "CLAUDECODE": ""}, "codex (pid 4194305) runs it"),
                          ({"FAKE_PS_AGENT": "agy", "CODEX_THREAD_ID": ""}, "agy (pid 4194305) runs it"),
                          ({"FAKE_PS_TTY": "??"}, "it has no terminal")):
            self.env = dict(clean, **env)
            r = self.run_l(*argv, ok=False)
            self.assertEqual(r.returncode, 1, env)
            self.assertEqual(json.loads(r.stderr)["error"], "not_human", env)
            self.assertIn(want, r.stderr)
        self.assertEqual([e["kind"] for e in self.log()], ["new"])
        # The Claude desktop app is no agent CLI.
        self.env = dict(clean, FAKE_PS_AGENT="Claude")
        e = self.json(*argv[:-1], "--as", "human")
        self.assertEqual((e["by"], e["via"]), ("human", "terminal"))

    def test_decide_standing_is_the_humans_approve_of_a_ready_item_at_its_head(self):
        self.human()
        self.run_l("new", "x", "X")
        self.allow("o/r")
        url = "https://github.com/o/r/pull/1"
        argv = ("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--sha", "a" * 40, "--pr", url,
                "--base", "main", "--standing")
        clean = self.env
        for env in ({"LEDGER_AS": "x"}, {"FAKE_PS_TTY": "??"}, {"FAKE_PS_AGENT": "claude"}):
            self.env = dict(clean, **env)
            r = self.run_l(*argv, "--json", ok=False)
            self.assertEqual(json.loads(r.stderr)["error"], "not_human", env)
        self.env = clean
        ready = ("--id", "l:ready:x", "--kind", "ready")
        # A head that moves with the branch (HEAD, a short sha), no PR or no base approves nothing, and --pr and
        # --base go with it alone.
        pr = ("--pr", url, "--base", "main")
        for bad in (("reject", "--reason", "no", *ready, "--sha", "a" * 40, *pr, "--standing"),
                    ("approve", "--id", "l:ask:#2", "--kind", "ask", "--sha", "a" * 40, *pr, "--standing"),
                    ("approve", *ready, *pr, "--standing"),
                    ("approve", *ready, "--sha", "HEAD", *pr, "--standing"),
                    ("approve", *ready, "--sha", "a" * 7, *pr, "--standing"),
                    ("approve", *ready, "--sha", "A" * 40, *pr, "--standing"),
                    ("approve", *ready, "--sha", "a" * 40, "--base", "main", "--standing"),
                    ("approve", *ready, "--sha", "a" * 40, "--pr", url, "--standing"),
                    ("approve", *ready, "--sha", "a" * 40, *pr, "--base", "", "--standing"),
                    ("approve", "--id", "l:ask:#2", "--kind", "ask", "--sha", "a" * 40, "--pr", url),
                    ("approve", *ready, "--sha", "a" * 40, "--base", "main")):
            r = self.run_l("decide", "x", *bad, "--json", ok=False)
            self.assertEqual(json.loads(r.stderr)["error"], "bad_standing", bad)
        self.assertEqual([e["kind"] for e in self.log()], ["new"])
        e = self.json(*argv, "--as", "human")
        self.assertEqual((e["standing"], e["pr"], e["base"], e["verdict"], e["item_kind"], e["sha"], e["by"]),
                         (True, url, "main", "approve", "ready", "a" * 40, "human"))
        self.assertIn("decision approve standing l:ready:x @ aaaaaaa", self.run_l("show", "x").stdout)
        # Once it lapses its head is the human's to decide again: a standing approval holds no head.
        e = self.json("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--sha", "a" * 40)
        self.assertNotIn("standing", e)
        r = self.run_l(*argv, "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "decided")
        # A head decided before a standing approval's lapse (cos merge-verified's standing-lapsed:<seq> note) is the
        # human's to decide again, once: not before the lapse, whatever approval came since.
        reject = ("decide", "x", "reject", "--reason", "again", "--id", "l:ready:x", "--kind", "ready", "--sha")
        self.json(*reject, "b" * 40)
        seq = self.json(*argv[:7], "--sha", "c" * 40, "--pr", url, "--base", "main", "--standing")["seq"]
        r = self.run_l(*reject, "b" * 40, "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "decided")
        self.run_l("say", "x", f"standing-lapsed:{seq}: its lead committed 9999999")
        self.json(*reject, "b" * 40)
        r = self.run_l(*reject, "b" * 40, "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "decided")

    def test_decide_keys_a_prs_decisions_by_task_and_pr_whether_its_row_was_ready_or_stalled(self):
        self.human()
        self.run_l("new", "x", "X")
        self.allow("o/r")
        url = "https://github.com/o/r/pull/1"
        stalled = ("decide", "x", "reject", "--reason", "no", "--id", "l:stalled:x", "--kind", "stalled", "--pr", url)
        ready = ("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--pr", url)
        # A stalled row's reject decides the PR at that head for its ready row too.
        e = self.json(*stalled, "--sha", "a" * 40)
        self.assertEqual((e["item"], e["pr"]), ("l:stalled:x", url))
        r = self.run_l(*ready, "--sha", "a" * 40, "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "decided")
        # Approved standing at another head, then lapsed: the stalled row the PR returns as is the human's to decide.
        seq = self.json(*ready, "--sha", "b" * 40, "--base", "main", "--standing")["seq"]
        self.run_l("say", "x", f"standing-lapsed:{seq}: its lead committed 9999999")
        self.json(*stalled, "--sha", "a" * 40)
        # Another PR's decisions are its own; its owner and repo in capitals name the same PR, as GitHub matches them.
        other = "https://github.com/o/r/pull/2"
        self.json("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--pr", other, "--sha", "a" * 40)
        r = self.run_l("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--pr",
                       "https://github.com/O/R/pull/2", "--sha", "a" * 40, "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "decided")
        # A lapse of another PR's approval reopens none of this one's heads.
        seq = self.json("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--pr",
                        "https://github.com/o/r/pull/3", "--sha", "c" * 40, "--base", "main", "--standing")["seq"]
        self.run_l("say", "x", f"standing-lapsed:{seq}: its lead committed 9999999")
        r = self.run_l("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--pr", other, "--sha",
                       "a" * 40, "--json", ok=False)
        self.assertEqual(json.loads(r.stderr)["error"], "decided")

    def test_a_pr_url_is_exactly_githubs_or_refused(self):
        self.human()
        self.run_l("new", "x", "X")
        self.allow("o/r, x/r")
        for url in ("https://github.com/o/r/pull/1?x=1", "https://github.com/o/r/pull/1#https://github.com/x/r/pull/2",
                    "https://github.com/x/r/pull/2/../../../o/r/pull/1", "https://github.com/o/r/pull/1/",
                    "http://github.com/o/r/pull/1", "https://github.com/o/r/pull/01"):
            with self.subTest(url=url):
                r = self.run_l("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--sha", "a" * 40,
                               "--pr", url, "--base", "main", "--standing", "--json", ok=False)
                self.assertEqual(json.loads(r.stderr)["error"], "bad_pr")
                r = self.run_l("set", "x", f"pr={url}", "--json", ok=False)
                self.assertEqual(json.loads(r.stderr)["error"], "bad_pr")
        self.assertEqual([e["kind"] for e in self.log()], ["new"])
        self.json("set", "x", "pr=https://github.com/o/r/pull/1")
        self.json("set", "x", "pr=")

    def test_decide_standing_refuses_a_repo_off_the_merge_list_and_every_corgea_one(self):
        self.human()
        self.run_l("new", "x", "X")

        def standing(url):
            return self.run_l("decide", "x", "approve", "--id", "l:ready:x", "--kind", "ready", "--sha", "a" * 40,
                              "--pr", url, "--base", "main", "--standing", "--json", ok=False)
        for listed, url in ((None, "https://github.com/o/r/pull/1"), ("o/other", "https://github.com/o/r/pull/1"),
                            ("Corgea/r", "https://github.com/Corgea/r/pull/1"),
                            ("o/r, CORGEA/R", "https://github.com/corgea/r/pull/1"),
                            ("cOrGeA/r", "https://github.com/CoRgEa/r/pull/1"),
                            ("Corgea/fusion", "https://github.com/Corgea/fusion/pull/1"),
                            ("juangaitanv/corgea", "https://github.com/juangaitanv/corgea/pull/1"),
                            ("o/r, JuanGaitanV/Corgea", "https://github.com/juangaitanv/CORGEA/pull/1")):
            with self.subTest(listed=listed, url=url):
                self.allow(listed)
                r = standing(url)
                self.assertEqual((r.returncode, json.loads(r.stderr)["error"]), (1, "not_listed"))
        self.assertEqual([e["kind"] for e in self.log()], ["new"])
        self.allow("x/y,O/R")
        self.assertEqual(standing("https://github.com/o/r/pull/1").returncode, 0)
        self.assertEqual([e["kind"] for e in self.log()], ["new", "decision"])

    def test_decide_dialog_records_only_an_item_its_cleared_call_asked_from_under_the_chief(self):
        # The chief's dialog hook: under claude, with no terminal and the chief's markers set.
        self.human(FAKE_PS_AGENT="claude", FAKE_PS_TTY="??", CLAUDECODE="1", COS_ROLE="chief", LEDGER_AS="driver")
        self.run_l("new", "x", "X")
        ledger = self.repo / ".git/ledger"
        (ledger / "asks").mkdir()
        (ledger / "asks/chief-s.json").write_text(json.dumps(
            {"turn": None, "cleared": ["toolu_1"], "asked": [], "ids": {"toolu_1": ["l:ready:x"]}}))
        (ledger / "asks/torn.json").write_text("{")
        argv = ("decide", "x", "approve", "--kind", "ready", "--as", "human", "--json")
        good, chief = ("--id", "l:ready:x", "--dialog", "toolu_1"), self.env

        def refused(*extra, env=chief):
            self.env = env
            r = self.run_l(*argv, *extra, ok=False)
            self.env = chief
            self.assertEqual(json.loads(r.stderr)["error"], "not_human", extra)
            self.assertNotIn("dialog", r.stderr)  # the refusal names no way around it

        refused(*good)  # no chief.json: no chief to run under
        (ledger / "chief.json").write_text(json.dumps({"procs": [{"pid": 4194305}]}))  # the fixture ps's claude
        refused("--id", "l:ready:x", "--dialog", "toolu_2")
        refused("--id", "l:ready:x", "--dialog=")
        refused("--id", "l:ready:x")
        refused("--id", "l:ready:y", "--dialog", "toolu_1")  # an item the cleared call did not ask
        refused(*good, env=dict(chief, FAKE_PS_AGENT_PID="4194306"))  # a lead's claude, with a tid read from asks/
        self.assertEqual([e["kind"] for e in self.log()], ["new"])
        e = self.json(*argv[:-1], *good)
        self.assertEqual((e["actor"], e["by"], e["via"]), ("human", "human", "dialog"))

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

    def request(self, text, *flags):
        return json.loads(self.run_l("request", "--json", *flags, "--", text).stdout)

    def requests(self):
        return {r["id"]: r for r in self.json("board", "--all")["requests"]}

    def test_request_files_a_task_holding_its_text(self):
        self.run_l("new", "x", "X")
        text = "Fix the login page\nIt 500s after the cookie expires."
        e = self.request(text)
        self.assertEqual((e["seq"], e["kind"], e["task"], e["title"], e["lead"]),
                         (2, "new", "req-2", "Fix the login page", None))
        t = self.json("show", "req-2")
        self.assertEqual((t["title"], t["state"], t["lead"], t["fields"]),
                         ("Fix the login page", "todo", None, {"kind": "request", "from": "human", "text": text}))
        promise = self.request("-" + "x" * 99, "--promise")
        self.assertEqual((promise["task"], promise["title"], promise["fields"]["from"]),
                         ("req-3", "-" + "x" * 79, "chief"))
        self.assertEqual(self.run_l("request", "--", "\n  Ship it  \nnow").stdout, "req-4 filed: Ship it\n")
        for empty in ("", "  \n "):
            r = self.run_l("request", "--json", "--", empty, ok=False)
            self.assertEqual((r.returncode, json.loads(r.stderr)["error"]), (1, "empty_text"))
        r = self.run_l("new", "req-9", "Mine", "--json", ok=False)
        self.assertEqual((r.returncode, json.loads(r.stderr)["error"]), (1, "bad_id"))
        self.assertEqual([e["kind"] for e in self.log()], ["new"] * 4)

    def test_request_reads_its_text_from_stdin_on_a_dash(self):
        # A pasted log past any argv limit (Linux's 128 KiB per argument, macOS's 1 MiB in all) arrives on stdin.
        text = "Fix the import\n" + "log line\n" * 300_000
        done = subprocess.run([*LEDGER, "request", "--json", "--", "-"], input=text, cwd=self.repo, env=self.env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:300])
        filed = self.json("show", "req-1")["fields"]["text"]
        self.assertEqual((json.loads(done.stdout)["title"], len(filed), filed == text),
                         ("Fix the import", len(text), True))
        done = subprocess.run([*LEDGER, "request", "--json", "--", "-"], input=" \n", cwd=self.repo, env=self.env,
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, json.loads(done.stderr)["error"]), (1, "empty_text"))

    def test_request_key_files_one_request(self):
        first = self.request("Fix it", "--key", "claude-code:s-1:p-1")
        again = self.request("Fix it again", "--key", "claude-code:s-1:p-1")
        self.assertEqual((first["task"], first["existing"], again["task"], again["existing"]),
                         ("req-1", False, "req-1", True))
        self.assertEqual(self.json("show", "req-1")["fields"]["key"], "claude-code:s-1:p-1")
        self.assertEqual(self.run_l("request", "--key", "claude-code:s-1:p-1", "--", "Fix it").stdout,
                         "req-1 exists (key claude-code:s-1:p-1): Fix it\n")
        self.run_l("set", "req-1", "state=dropped")
        self.assertEqual(self.request("Fix it", "--key", "claude-code:s-1:p-1")["task"], "req-1")
        self.assertEqual(self.request("Next", "--key", "claude-code:s-1:p-2")["task"], "req-3")
        self.assertIn("bad_key", self.run_l("request", "--key", "bad key", "--json", "--", "x", ok=False).stderr)
        self.assertEqual([e["kind"] for e in self.log()], ["new", "set", "new"])
        cmd = [*LEDGER, "request", "--key", "k1", "--json", "--", "Same prompt"]
        ps = [subprocess.Popen(cmd, cwd=self.repo, env=self.env, stdout=subprocess.PIPE, text=True) for _ in range(6)]
        outs = [json.loads(p.communicate(timeout=20)[0]) for p in ps]
        self.assertEqual(({o["task"] for o in outs}, sorted(o["existing"] for o in outs)),
                         ({"req-4"}, [False] + [True] * 5))
        self.assertEqual(len(self.log()), 4)

    def test_a_child_links_to_a_request_only(self):
        self.run_l("new", "x", "X")
        self.request("Do A")
        self.request("Do B")
        for task, pair, want in (("x", "request=nope", "Unknown request: nope"),
                                 ("x", "request=x", "x is no request"),
                                 ("req-2", "request=req-2", "req-2 cannot be its own request"),
                                 ("req-3", "request=req-2", "req-3 is a request"),
                                 ("x", "kind=request", "kind=request"),
                                 ("req-2", "kind=solo", "kind=request"),
                                 ("req-2", "kind=", "kind=request"),
                                 ("req-2", "state=review", "req-2 is todo; it can move to: active, done, dropped.")):
            r = self.run_l("set", task, pair, "--json", ok=False)
            self.assertEqual(r.returncode, 1, pair)
            self.assertIn(want, json.loads(r.stderr)["message"])
        self.assertEqual(len(self.log()), 3)
        self.run_l("set", "x", "request=req-2")
        self.assertEqual(self.json("show", "x")["fields"], {"request": "req-2"})
        self.run_l("set", "req-2", "state=done")
        self.assertEqual(self.json("show", "req-2")["state"], "done")
        # A closed request takes no child (it would stay closed, the child unseen), and no task waits for a request:
        # cos board reads a wait from the tasks it lists.
        self.run_l("new", "y", "Y")
        self.run_l("set", "req-3", "state=dropped")
        for pair, want in (("request=req-2", "req-2 is done; reopen it with `ledger set req-2 state=active` first."),
                           ("request=req-3", "req-3 is dropped; reopen it with `ledger set req-3 state=active` first."),
                           ("wait_for=req-3", "req-3 is a request")):
            r = self.run_l("set", "y", pair, "--json", ok=False)
            self.assertEqual((r.returncode, json.loads(r.stderr)["message"][:len(want)]), (1, want), pair)
        self.run_l("set", "req-3", "state=active")
        self.run_l("set", "y", "request=req-3")
        self.assertEqual(self.requests()["req-3"]["children"], ["y"])

    def test_request_status_derives_from_its_children(self):
        def view(rid):
            r = self.requests()[rid]
            return r["status"], r["owner"], r["children"]
        a = self.request("Ship the login fix")["task"]
        self.assertEqual(view(a), ("pending", ["chief"], []))
        self.run_l("ask", a, "Which db?", "--to", "human")
        self.assertEqual(view(a), ("waiting", ["human"], ["#2"]))
        self.run_l("new", "build", "Build it", "--lead", "ana")
        self.run_l("set", "build", f"request={a}", "state=active")
        self.assertEqual(view(a), ("waiting", ["human"], ["build", "#2"]))
        self.run_l("answer", "2", "postgres", who="human")
        self.assertEqual(view(a), ("working", ["ana"], ["build", "#2"]))
        self.run_l("new", "docs", "Docs")
        self.run_l("set", "docs", f"request={a}")
        self.assertEqual(view(a)[:2], ("working", ["ana", "docs"]))
        self.run_l("set", "docs", "state=dropped")
        self.assertEqual(view(a)[:2], ("working", ["ana"]))
        self.run_l("set", "build", "state=done")
        self.assertEqual(view(a), ("done", [], ["build", "docs", "#2"]))
        self.assertEqual(self.json("show", a)["state"], "todo", "auto-done is derived, never written")
        self.assertNotIn(a, [r["id"] for r in self.json("board")["requests"]])
        self.run_l("set", a, "state=active", who="human")
        self.assertEqual(view(a)[:2], ("pending", ["chief"]))
        self.run_l("set", a, "state=done")
        self.assertEqual(view(a)[:2], ("done", []))

        b = self.request("Answered in an ask")["task"]
        self.run_l("ask", b, "Merge now?", "--to", "human")
        n = self.log()[-1]["seq"]
        self.run_l("answer", str(n), "yes", who="human")
        self.assertEqual(view(b)[:2], ("pending", ["chief"]), "an answer hands the request back to the chief")

        c = self.request("Dropped work")["task"]
        self.run_l("new", "try", "Try it", "--lead", "bo")
        self.run_l("set", "try", f"request={c}", "state=dropped")
        self.assertEqual(view(c), ("pending", ["chief"], ["try"]))
        self.run_l("new", "again", "Again", "--lead", "bo")
        self.run_l("set", "again", f"request={c}")
        self.assertEqual(view(c)[:2], ("working", ["bo"]))
        self.run_l("ask", c, "Still want it?", "--to", "human")
        self.run_l("set", c, "state=dropped")
        self.assertEqual(view(c)[:2], ("dropped", []))
        self.assertEqual(self.json("inbox", "--all"), [])
        self.assertEqual(self.json("show", "again")["state"], "todo")

    def test_board_lists_requests_apart_from_tasks(self):
        self.run_l("new", "x", "X", "--lead", "ana")
        self.request("Fix login")
        self.request("Write the docs", "--promise")
        self.request("Done already")
        self.run_l("set", "x", "request=req-2")
        self.run_l("ask", "req-3", "Which format?", "--to", "human")
        self.run_l("set", "req-4", "state=dropped")
        board = self.json("board")
        self.assertEqual([t["id"] for t in board["tasks"]], ["x"])
        self.assertEqual([{k: r[k] for k in ("id", "title", "from", "status", "owner", "children")}
                          for r in board["requests"]],
                         [{"id": "req-2", "title": "Fix login", "from": "human", "status": "working", "owner": ["ana"],
                           "children": ["x"]},
                          {"id": "req-3", "title": "Write the docs", "from": "chief", "status": "waiting",
                           "owner": ["human"], "children": ["#6"]}])
        self.assertEqual(set(board["requests"][0]), {"id", "title", "from", "status", "owner", "children", "created",
                                                     "updated"})
        self.assertEqual(board["inbox"], {"human": 1})
        everything = self.json("board", "--all")
        self.assertEqual(([t["id"] for t in everything["tasks"]], [r["id"] for r in everything["requests"]]),
                         (["x"], ["req-2", "req-3", "req-4"]))
        text = self.run_l("board").stdout
        self.assertIn("requests:\n  ana:\n    req-2      working  Fix login\n"
                      "  human:\n    req-3      waiting  Write the docs\n", text)
        self.assertNotIn("req-", text.split("requests:")[0])
        # cos revive takes an active task with no PR for a lead to resume: a reopened request is none.
        self.run_l("set", "req-4", "state=active", who="human")
        self.assertEqual(([t["id"] for t in self.json("board")["tasks"]], self.requests()["req-4"]["status"]),
                         (["x"], "pending"))

    def test_update_points_at_cos(self):
        self.env.update(HTTPS_PROXY="http://127.0.0.1:9", https_proxy="http://127.0.0.1:9")
        for argv in (("update",), ("update", "v0.6.0")):
            r = self.run_l(*argv, ok=False)
            self.assertEqual((r.returncode, r.stdout, r.stderr),
                             (2, "", "ledger update: ledger ships with cos; reinstall cos\n"), argv)


if __name__ == "__main__":
    unittest.main()
