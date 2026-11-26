import hashlib
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ME = "claude-code:me"
URL = "https://github.com/o/r/pull/{}"


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def snap(n, branch, state="OPEN", flags=()):
    return {"state": state, "number": n, "title": f"PR {n}", "url": URL.format(n), "task_url": URL.format(n),
            "branch": branch, "head_repo": "o/r", "sha": f"{n}" * 40, "review": "REVIEW_REQUIRED",
            "mergeable": "MERGEABLE", "flags": list(flags), "threads": [{"id": "t"}] if "review-threads" in flags else [],
            "checks": {"rollup": "SUCCESS", "pass": 1, "failed": [], "pending": []}, "cycle": "1",
            "updated_at": "2026-11-25T10:00:00Z", "committed_at": "2026-11-25T09:00:00Z",
            "checked_at": "2026-11-25T10:00:00Z"}


PUSH = {"sha": "c" * 40, "at": 1795600000}


def subscriber(conv, status="active", via="push", **extra):
    return dict({"conv": conv, "address": None, "address_at": None, "worktree": f"/w/{conv.split(':')[1]}", "via": via,
                 "status": status, "since": "2026-11-25T08:00:00Z", "push": PUSH}, **extra)


def pr_entry(n, branch, subscribers, owner=None, **extra):
    return dict({"repo": "o/r", "head_repo": "o/r", "branch": branch, "number": n, "state": "OPEN", "ended_at": None,
                 "owner": owner, "missed": None, "subscribers": subscribers, "decisions": []}, **extra)


def branch_entry(branch, subscribers):
    return {"repo": "o/r", "branch": branch, "expires": "2026-12-02T08:00:00Z", "subscribers": subscribers}


def write_store(state, prs=None, branches=None):
    """subscriptions.json: prs {n: entry}, branches [entry]."""
    path = state / ".sessions/subscriptions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"v": 1, "migrated": {}, "prs": {URL.format(n): e for n, e in (prs or {}).items()},
                                "branches": {f"o/r {e['branch']}": e for e in branches or []}}))


def write_events(state, *events):
    (state / ".sessions/subscriptions.jsonl").write_text("".join(json.dumps(dict(e, v=1)) + "\n" for e in events))


class Admin(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.seen.append((self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))))
        data = json.dumps({"rows": self.server.rows}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def state_rows(kind, key, **values):
    return [{"service_name": kind, "service_key": key, "key": k, "value_utf8": json.dumps(v)} for k, v in values.items()]


def restate_sub(conv, status="active", via="push", **extra):
    return dict({"conv": conv, "address": f"me/{conv.split(':')[1]}@m", "worktree": "/w/x", "via": via, "status": status,
                 "since": "2026-11-25T08:00:00Z", "push": None, "offline": None}, **extra)


class Watches(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp())
        self.admin = ThreadingHTTPServer(("127.0.0.1", 0), Admin)
        self.admin.rows, self.admin.seen = [], []
        threading.Thread(target=self.admin.serve_forever, daemon=True).start()
        self.addCleanup(self.admin.server_close)
        self.addCleanup(self.admin.shutdown)
        self.admin_url = f"http://127.0.0.1:{self.admin.server_port}"
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "rex-agents", f'[ -e {t}/rex-down ] && exit 1; case $1 in status) cat {t}/workers.json ;; esac')
        stub(bin_, "rex", "exit 1")
        stub(bin_, "gh", f'echo "$*" >>{t}/gh.log; exit 1')
        stub(bin_, "reason-network", f'case $1 in who) [ -e {t}/who-down-$CLAUDE_CODE_SESSION_ID ] && exit 1; '
                                     f'f={t}/who-$CLAUDE_CODE_SESSION_ID; '
                                     f'[ -e "$f" ] && cat "$f" || echo \'{{"person":"me","sessions":[]}}\' ;; '
                                     f'*) echo "$*" >>{t}/wrote ;; esac')
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        REASON_NETWORK=str(bin_ / "reason-network"), COS_RESTATE_ADMIN=self.admin_url)
        h = hashlib.sha256(ME.encode()).hexdigest()[:16]
        (t / "workers.json").write_text(json.dumps({"workers": [{"name": "a", "owner": h, "session": "s", "block": "b"}]}))
        (t / "xdg/rex-agents/workers" / h).mkdir(parents=True)
        (t / "xdg/rex-agents/workers" / h / "a.json").write_text(json.dumps({"kind": "claude", "id": "conv-a"}))
        for conv in ("conv-a", "live"):
            (t / f"who-{conv}").write_text(json.dumps({"person": "me", "sessions": [
                {"is_me": True, "status": "online", "address": f"me/{conv}@m", "since": 1}]}))

        state = self.state = t / "state"

        def ledger(name, tasks, asks=(), prs=None, wakes=()):
            d = state / name
            d.mkdir(parents=True)
            events = []

            def ev(kind, actor="driver", **f):
                events.append({"seq": len(events) + 1, "v": 3, "at": f"2026-11-25T0{len(events) % 9}:00:00Z",
                               "actor": actor, "kind": kind, **f})
            for task, fields in tasks:
                ev("new", task=task, title=f"Task {task}", lead=task)
                ev("set", task=task, fields=dict(fields, state="active"))
            for a in asks:
                ev("ask", actor="heartbeat", task=None, to="driver", options=[], **a)
            (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
            (d / "pr-state.json").write_text(json.dumps({"schema": 1, "cycle": "1", "prs": prs or {}}))
            (d / "wakes.jsonl").write_text("".join(json.dumps(w) + "\n" for w in wakes) + '{"torn": ')

        ledger("cos-x", [("a", {"owner": ME, "pr": URL.format(1), "worktree": "/w/a"}),
                         ("b", {"owner": ME, "pr": URL.format(2)})],
               prs={"a": dict(snap(1, "a"), task="a"), "b": dict(snap(2, "b", flags=["review-threads"]), task="b")},
               wakes=[{"v": 1, "kind": "wake", "id": "w1", "at": "2026-11-25T11:00:00Z", "task": "a", "lead": "a",
                       "via": "lead", "pr": URL.format(1), "number": 1, "sha": "1" * 40, "flags": ["ci-failed"]},
                      {"v": 1, "kind": "outcome", "wake": "w1", "at": "2026-11-25T11:30:00Z", "state": "OPEN",
                       "sha": "9" * 40, "pushed": True, "cleared": ["ci-failed"], "still": [], "after_s": 1800}])
        ledger("cos-y", [("o-r-3", {"owner": "claude-code:gone", "pr": URL.format(3), "worktree": "/w/3"})],
               asks=[{"text": "no-worker:o-r-3: resume failed", "key": "alert:no-worker:o-r-3#1"}],
               prs={"o-r-3": dict(snap(3, "three", flags=["review-threads"]), task="o-r-3")})
        live = subscriber("claude-code:live", address="me/live@m")
        write_store(state, prs={
            4: pr_entry(4, "c4", [live, subscriber("claude-code:gone", status="offline", address="me/gone@m",
                                                   offline={"at": "2026-11-25T09:00:00Z", "why": "send failed"})],
                        owner="claude-code:live", decisions=[{"id": "d1", "verdict": "note"}]),
            5: pr_entry(5, "c5", [subscriber("claude-code:gone", status="declined")]),
            6: pr_entry(6, "c6", [subscriber("claude-code:flaky")], owner="claude-code:flaky")},
            branches=[branch_entry("three", [subscriber("claude-code:live")])])
        write_events(state,
                     {"at": "2026-11-25T08:30:00Z", "kind": "subscribe", "url": URL.format(4), "conv": "claude-code:live",
                      "via": "push"},
                     {"at": "2026-11-25T09:00:00Z", "kind": "offline", "url": URL.format(4), "conv": "claude-code:gone",
                      "why": "send failed"},
                     {"at": "2026-11-25T08:40:00Z", "kind": "subscribe", "url": "https://github.com/o/r/tree/three",
                      "conv": "claude-code:live", "via": "push"})
        (t / "who-down-flaky").touch()
        (state / ".sessions/pr-state.json").write_text(json.dumps({"schema": 1, "checked_at": "2026-11-25T10:00:00Z", "prs": {
            URL.format(n): snap(n, b) for n, b in ((4, "c4"), (5, "c5"), (6, "c6"))}}))
        (state / ".sessions/wakes.jsonl").write_text(json.dumps(
            {"v": 1, "kind": "wake", "id": "w4", "at": "2026-11-25T12:00:00Z", "task": "o/r#4", "lead": "-",
             "via": "sub", "to": "me/live@m", "pr": URL.format(4), "number": 4, "sha": "4" * 40,
             "flags": ["pr-comments"]}) + "\n")

    def cos(self, *args):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env)

    def data(self):
        r = self.cos("watches", "--json")
        return r, json.loads(r.stdout)

    def test_rows_from_tasks_and_subscribers(self):
        r, d = self.data()
        self.assertEqual(r.returncode, 1, "the flaky owner's failed Reason read is a problem")
        self.assertEqual(d["problems"], ["reason-network who failed for claude-code:flaky: its watchers show unknown"])
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(sorted(rows), [f"o/r#{n}" for n in range(1, 7)])
        self.assertEqual(rows["o/r#1"]["how"], "ledger task")
        self.assertEqual(rows["o/r#3"]["how"], "ledger task + sub:push")
        self.assertEqual(rows["o/r#4"]["how"], "sub:push")
        self.assertEqual([w["status"] for w in rows["o/r#5"]["watch"]], ["declined"])
        a = rows["o/r#1"]["watch"][0]
        self.assertEqual((a["status"], a["address"], a["conv"], a["worktree"], a["task"]),
                         ("live", "me/conv-a@m", "claude-code:conv-a", "/w/a", "a"))
        four = rows["o/r#4"]
        self.assertEqual((four["state"], four["checks"], four["branch"]), ("OPEN", "SUCCESS", "c4"))
        owner, offline = four["watch"]
        self.assertEqual((owner["status"], owner["live"], owner["owner"], owner["address"], owner["live_address"]),
                         ("active", "live", True, "me/live@m", "me/live@m"))
        self.assertEqual((owner["conv"], owner["worktree"], owner["woken"]), ("claude-code:live", "/w/live", True))
        self.assertEqual((offline["status"], offline["live"], offline["owner"], offline["woken"]),
                         ("offline", "gone", False, False))
        self.assertEqual(offline["offline"], {"at": "2026-11-25T09:00:00Z", "why": "send failed"})
        self.assertEqual((four["owner"], four["decisions"], four["missed"]), ("claude-code:live", 1, None))
        self.assertEqual(four["push"], {"sha": "c" * 40, "at": "2026-11-25T09:46:40Z"})
        self.assertEqual(owner["push"], four["push"])
        self.assertEqual((four["wake"]["text"], four["wake"]["outcome"]),
                         ("WAKE pr-comments @ 4444444 to me/live@m via sub", "open: no outcome yet"))
        self.assertEqual(rows["o/r#1"]["wake"]["outcome"], "outcome: OPEN, pushed, cleared ci-failed after 30m")
        self.assertEqual(rows["o/r#2"]["threads"], 1)
        self.assertFalse(Path(self.tmp / "gh.log").exists())
        self.assertFalse(Path(self.tmp / "wrote").exists())

    def test_live_gone_and_unknown_owners_flag_the_row(self):
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(rows["o/r#1"]["flags"], [])
        self.assertEqual(rows["o/r#2"]["flags"], ["ledger task owner gone"])
        three = rows["o/r#3"]
        self.assertEqual(three["flags"], ["ledger task owner gone"])
        self.assertEqual(three["alerts"], ["no-worker:o-r-3"])
        self.assertEqual([(w["how"], w.get("live") or w["status"], w["woken"]) for w in three["watch"]],
                         [("ledger task", "gone", True), ("sub:push", "live", False)])
        self.assertEqual(rows["o/r#4"]["flags"], [], "a gone subscriber that is not the owner is not woken")
        self.assertEqual(rows["o/r#5"]["flags"], [], "a declined subscriber's gone session is not woken")
        self.assertEqual(rows["o/r#6"]["flags"], ["sub:push owner unknown"])
        self.assertEqual(rows["o/r#6"]["watch"][0]["detail"], "reason-network who failed")
        self.assertEqual([x["label"] for x in d["rows"]][:3], ["o/r#2", "o/r#3", "o/r#6"])
        text = self.cos("watches").stdout.splitlines()
        self.assertTrue(text[0].startswith("o/r#2  LEDGER TASK OWNER GONE  ledger task cos-x/b gone"), text[0])

    def test_events_newest_first(self):
        _, d = self.data()
        got = [(e["at"], e["kind"], e["pr"]) for e in d["events"]]
        self.assertEqual(got, sorted(got, reverse=True))
        self.assertEqual([e["kind"] for e in d["events"]],
                         ["wake", "outcome", "wake", "offline", "subscribe", "subscribe", "alert"])
        offline, tree, pr = d["events"][3:6]
        self.assertEqual((offline["pr"], offline["text"]), (URL.format(4), "claude-code:gone offline: send failed"))
        self.assertEqual((tree["pr"], pr["pr"]), (URL.format(3), URL.format(4)), "a branch entry's feed line follows its row")
        self.assertEqual(pr["text"], "claude-code:live subscribed via push")

    def test_a_lead_pane_with_no_reason_session_is_flagged(self):
        (self.tmp / "who-conv-a").unlink()
        _, d = self.data()
        one = next(x for x in d["rows"] if x["label"] == "o/r#1")
        self.assertEqual((one["watch"][0]["status"], one["watch"][0]["detail"]), ("live", "pane live, no Reason session"))
        self.assertEqual(one["flags"], ["ledger task owner has no Reason session"])

    def test_a_branch_entry_skips_an_older_pr_on_its_branch_and_a_session_row_needs_a_watch_mark(self):
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(7)] = dict(snap(7, "c8", state="MERGED"))
        snapshot["prs"][URL.format(9)] = snap(9, "nine")
        snapshot["prs"][URL.format(10)] = snap(10, "ten")
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        store = json.loads((self.state / ".sessions/subscriptions.json").read_text())
        store["branches"]["o/r c8"] = branch_entry("c8", [subscriber("claude-code:gone")])
        (self.state / ".sessions/subscriptions.json").write_text(json.dumps(store))
        (self.state / ".sessions/heartbeat-sent.json").write_text(json.dumps({f"watch:{URL.format(9)}": "1"}))
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertNotIn("o/r#7", rows)
        self.assertEqual((rows["o/r:c8"]["state"], rows["o/r:c8"]["flags"]), ("", []))
        self.assertEqual((rows["o/r#9"]["how"], rows["o/r#9"]["flags"], rows["o/r#9"]["state"]),
                         ("session", ["no subscriber or task"], "OPEN"))
        self.assertNotIn("o/r#10", rows, "a PR read but not watched is no row")

    def test_a_subscribed_pr_kept_through_a_failed_read_says_so(self):
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(4)]["read_failed"] = True
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        _, d = self.data()
        four = next(x for x in d["rows"] if x["label"] == "o/r#4")
        self.assertEqual((four["state"], four["read_failed"]), ("OPEN", True))
        self.assertIn("o/r#4  ok  sub:push owner active/live claude-code:live me/live@m  sub:push (not woken) offline/gone "
                      "claude-code:gone me/gone@m  decisions 1  OPEN checks SUCCESS review REVIEW_REQUIRED flags - "
                      "threads 0 (last read failed; as read 2026-11-25T10:00:00Z)", self.cos("watches").stdout)

    def test_restate_subscribers_are_rows_beside_the_store_subscribers(self):
        live, other, gone = "claude-code:live", "claude-code:other", "claude-code:gone"
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(11)] = snap(11, "eleven")
        snapshot["prs"][URL.format(8)] = snap(8, "eight", state="MERGED")
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        self.admin.rows = (
            state_rows("PR", URL.format(4), owner=live, subscribers=[restate_sub(live), restate_sub(other, "declined")],
                       pending={"key": "k1", "to": "me/live@m"})
            + state_rows("PR", URL.format(11), subscribers=[restate_sub(other, via="watch")])
            + state_rows("PR", URL.format(5), subscribers=[restate_sub(gone)])
            + state_rows("PR", URL.format(8), subscribers=[restate_sub(live)])
            + state_rows("PR", URL.format(14), subscribers=5)
            + state_rows("Branch", "o/r c6", subscribers=[restate_sub("claude-code:flaky")])
            + state_rows("Branch", "o/r new-branch", subscribers=[restate_sub(other)])
            + state_rows("PR", URL.format(12), owner="claude-code:live")
            + [{"service_name": "PR", "service_key": URL.format(13), "key": "subscribers", "value_utf8": "not json"}])
        r, d = self.data()
        self.assertEqual(d["restate"], "ok")
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(sorted(rows), sorted([f"o/r#{n}" for n in (1, 2, 3, 4, 5, 6, 11)] + ["o/r:new-branch"]),
                         "a merged PR, a PR with no subscribers and a bad value are no row")
        four = rows["o/r#4"]
        self.assertEqual(four["how"], "sub:push + restate:push")
        self.assertEqual([(w["conv"], w["status"], w["live"], w["owner"], w["woken"], w["live_address"])
                          for w in four["watch"] if w["how"].startswith("restate")],
                         [(live, "active", "live", True, True, "me/live@m"), (other, "declined", "gone", False, False, None)])
        timeline = f"{self.admin_url}/ui/virtual-objects/PR/https%3A%2F%2Fgithub.com%2Fo%2Fr%2Fpull%2F4"
        self.assertEqual(four["durable"], [{"owner": live, "pending": {"key": "k1", "to": "me/live@m"}, "object": "PR",
                                            "key": URL.format(4), "timeline": timeline}])
        text = self.cos("watches").stdout
        self.assertIn(f"restate:push owner active/live {live} me/live@m", text)
        self.assertIn(f"PR timeline {timeline} pending k1 to me/live@m", text)
        self.assertEqual(rows["o/r#11"]["how"], "restate:watch")
        self.assertEqual((rows["o/r#11"]["state"], rows["o/r#11"]["title"]), ("OPEN", "PR 11"))
        self.assertEqual(rows["o/r#11"]["flags"], ["restate:watch owner gone"], "an active subscriber that is gone")
        self.assertEqual([w["how"] for w in rows["o/r#5"]["watch"]], ["sub:push", "restate:push"],
                         "a declined subscriber stays beside the Restate entry")
        six = rows["o/r#6"]
        self.assertEqual((six["how"], six["flags"]), ("sub:push + restate:push",
                                                      ["sub:push owner unknown", "restate:push owner unknown"]),
                         "a Branch row lands on its PR's row")
        self.assertEqual(six["durable"][0]["timeline"], f"{self.admin_url}/ui/virtual-objects/Branch/o%2Fr%20c6")
        self.assertEqual(rows["o/r:new-branch"]["key"], "https://github.com/o/r/tree/new-branch")
        self.assertEqual(rows["o/r:new-branch"]["watch"][0]["conv"], other)
        self.assertEqual(rows["o/r#3"]["how"], "ledger task + sub:push", "no Restate entry: the row is unchanged")
        self.assertEqual({path for path, _ in self.admin.seen}, {"/query"})
        self.assertTrue(all(q["query"].startswith("SELECT ") for _, q in self.admin.seen))

    def test_a_branch_reused_after_a_merge_keeps_its_subscriber_row_and_the_newest_push(self):
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(7)] = dict(snap(7, "c6", state="MERGED"))
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        old, new = {"sha": "7" * 40, "at": 1795000000}, {"sha": "6" * 40, "at": 1795600000}
        self.admin.rows = state_rows("Branch", "o/r c6", subscribers=[
            restate_sub("claude-code:other", push=old), restate_sub("claude-code:live", push=new)])
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertNotIn("o/r#7", rows)
        self.assertEqual([(w["how"], w["conv"]) for w in rows["o/r#6"]["watch"]],
                         [("sub:push", "claude-code:flaky"), ("restate:push", "claude-code:other"),
                          ("restate:push", "claude-code:live")])
        self.assertEqual(rows["o/r#6"]["state"], "OPEN")
        self.admin.rows = state_rows("Branch", "o/r c9", subscribers=[
            restate_sub("claude-code:other", push=old), restate_sub("claude-code:live", push=new)])
        snapshot["prs"][URL.format(7)]["branch"] = "c9"
        snapshot["prs"][URL.format(8)] = dict(snap(8, "c9"), sha="6" * 40)
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        _, d = self.data()
        self.assertIn("o/r#8", {x["label"]: x for x in d["rows"]}, "the newest push picks the open PR, not the merged one")

    def test_an_unreachable_restate_leaves_its_rows_out_and_says_why(self):
        self.admin.rows = state_rows("PR", URL.format(11), subscribers=[restate_sub("claude-code:other")])
        self.admin.shutdown()
        self.admin.server_close()
        r, d = self.data()
        self.assertEqual(r.returncode, 1)
        self.assertTrue(d["restate"].startswith("unreachable: POST "), d["restate"])
        self.assertIn(f"restate {d['restate']}: its subscribers are not shown", d["problems"])
        self.assertEqual(len(d["rows"]), 6)
        self.assertIn("cos watches: restate unreachable", r.stderr)

    def test_a_failed_inbox_read_keeps_the_rows(self):
        stub(self.tmp / "bin", "ledger", f'case $1 in inbox) exit 1 ;; esac; exec {sys.executable} -c "import sys; '
                                         f'sys.path.insert(0, {str(ROOT)!r}); from cos.ledger.cli import main; '
                                         f'sys.exit(main())" "$@"')
        r, d = self.data()
        self.assertEqual(r.returncode, 1)
        self.assertIn("ledger inbox read failed", r.stderr)
        self.assertEqual(len(d["rows"]), 6)
        self.assertNotIn("alert", [e["kind"] for e in d["events"]])

    def test_a_failed_rex_read_shows_unknown(self):
        (self.tmp / "rex-down").touch()
        r, d = self.data()
        self.assertEqual(r.returncode, 1)
        self.assertIn("rex-agents status --all failed", r.stderr)
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(rows["o/r#1"]["watch"][0]["status"], "unknown")
        self.assertEqual(rows["o/r#1"]["flags"], ["ledger task owner unknown"])

    def test_only_the_owner_is_woken_and_a_missed_wake_flags_the_row(self):
        store = json.loads((self.state / ".sessions/subscriptions.json").read_text())
        pr = store["prs"][URL.format(4)]
        pr["owner"] = None
        pr["missed"] = {"key": "k", "packet": "p"}
        (self.state / ".sessions/subscriptions.json").write_text(json.dumps(store))
        _, d = self.data()
        four = next(x for x in d["rows"] if x["label"] == "o/r#4")
        self.assertEqual([w["woken"] for w in four["watch"]], [False, False], "with no owner, nobody is woken")
        self.assertEqual(four["flags"], ["missed wake"])
        self.assertEqual(four["missed"], {"key": "k", "packet": "p"})

    def test_the_newest_observation_of_a_subscribed_pr_wins_over_an_older_ledger_one(self):
        file = self.state / "cos-x/pr-state.json"
        snapshot = json.loads(file.read_text())
        snapshot["prs"]["old"] = dict(snap(4, "c4", state="CLOSED"), sha="a" * 40, checked_at="2026-11-24T10:00:00Z")
        file.write_text(json.dumps(snapshot))
        _, d = self.data()
        four = next(x for x in d["rows"] if x["label"] == "o/r#4")
        self.assertEqual((four["state"], four["sha"], four["checked_at"]),
                         ("OPEN", "4" * 40, "2026-11-25T10:00:00Z"), "a reopened PR is not shown as the old CLOSED one")

    def test_watches_and_directory_list_the_same_subscribers(self):
        _, d = self.data()
        row = next(x for x in d["rows"] if x["label"] == "o/r#4")
        code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; "
                f"sys.exit(cli.main(['directory', {URL.format(4)!r}, '--json']))")
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             env=dict(self.env, LEDGER_DIR=str(self.state / "cos-x")))
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        entry, = json.loads(got.stdout)["subscriptions"]
        self.assertEqual(entry["pr"], URL.format(4))
        convs = [f"{s['conversation']['harness']}:{s['conversation']['id']}" for s in entry["subscribers"]]
        self.assertEqual(convs, [w["conv"] for w in row["watch"]])
        for w, s in zip(row["watch"], entry["subscribers"]):
            self.assertEqual((w["status"], w["owner"], w["offline"]), (s["status"], s["owner"], s["offline"]))
            self.assertEqual(w["how"], f"sub:{s['via']}")
            self.assertEqual({"live": "live", "gone": "offline"}[w["live"]], s["contact"]["status"])
        self.assertEqual([s["status"] for s in entry["subscribers"]], ["active", "offline"])
        self.assertEqual(entry["subscribers"][0]["contact"]["address"], "me/live@m")
        self.assertEqual(entry["owner"], {"harness": "claude-code", "id": "live"})
        human = subprocess.run([sys.executable, "-c", code.replace(", '--json'", "")], capture_output=True, text=True,
                               env=dict(self.env, LEDGER_DIR=str(self.state / "cos-x"))).stdout
        self.assertIn("subscriber claude-code:live · via push · active · owner · live · me/live@m", human)
        self.assertIn("subscriber claude-code:gone · via push · offline · offline 2026-11-25T09:00:00Z: send failed", human)

    def test_a_corrupt_store_is_a_problem_and_stays_as_it_was(self):
        file = self.state / ".sessions/subscriptions.json"
        file.write_text('{"v": 1, "prs": ')
        r, d = self.data()
        self.assertEqual(r.returncode, 1)
        problem, = [p for p in d["problems"] if p.startswith("subscriptions:")]
        self.assertIn(str(file), problem)
        self.assertIn(problem, r.stderr)
        self.assertEqual(file.read_text(), '{"v": 1, "prs": ')
        self.assertEqual(sorted(x["label"] for x in d["rows"]), ["o/r#1", "o/r#2", "o/r#3"], "task rows still show")

    def test_serve_refuses_without_token_or_local_host_and_writes_nothing(self):
        server = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
                                   "from cos import cli; sys.exit(cli.main(['watches', '--serve']))"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
        self.addCleanup(server.stderr.close)
        self.addCleanup(server.stdout.close)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        url = server.stdout.readline().split()[3]
        port, token = int(url.split(":")[2].split("/")[0]), url.split("?t=")[1]
        host = f"127.0.0.1:{port}"

        def call(method, path, headers):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            c.request(method, path, headers=headers)
            r = c.getresponse()
            return r.status, r.read()
        self.assertEqual(call("GET", "/", {"Host": host})[0], 403)
        self.assertEqual(call("GET", f"/?t={token}x", {"Host": host})[0], 403)
        self.assertEqual(call("GET", f"/?t={token}", {"Host": f"evil.example:{port}"})[0], 403)
        self.assertEqual(call("GET", "/data", {"Host": host})[0], 403)
        status, page = call("GET", f"/?t={token}", {"Host": host})
        self.assertEqual(status, 200)
        self.assertIn(b"cos watches", page)
        self.assertIn(b"setInterval(load, 330.0 * 1000)", page)
        status, body = call("GET", "/data", {"Host": f"localhost:{port}", "X-Cos-Token": token})
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["rows"]), 6)
        self.assertEqual(call("POST", "/data", {"Host": host, "X-Cos-Token": token})[0], 405)


if __name__ == "__main__":
    unittest.main()
