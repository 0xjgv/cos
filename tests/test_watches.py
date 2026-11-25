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


def claim_file(state, repo, branch, conv, **extra):
    name = hashlib.sha256(f"{repo}\n{branch}".encode()).hexdigest()[:16]
    path = state / ".sessions/claims" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"v": 1, "repo": repo, "branch": branch, "conv": conv, "worktree": f"/w/{branch}",
                                "sha": "c" * 40, "pushed": 1795600000, "at": "2026-11-25T08:00:00Z", "via": "push",
                                **extra}))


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


def subscriber(conv, status="active", via="push", **extra):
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
        ledger("solo", [("o-r-3", {"owner": "claude-code:gone", "kind": "solo", "pr": URL.format(3), "cwd": "/w/3"})],
               asks=[{"text": "no-worker:o-r-3: resume failed", "key": "alert:no-worker:o-r-3#1"}],
               prs={"o-r-3": dict(snap(3, "three", flags=["review-threads"]), task="o-r-3")})
        claim_file(state, "o/r", "c4", "claude-code:live")
        claim_file(state, "o/r", "c5", "claude-code:gone", declined=True)
        claim_file(state, "o/r", "c6", "claude-code:flaky")
        claim_file(state, "o/r", "three", "claude-code:live")
        (t / "who-down-flaky").touch()
        (state / ".sessions/pr-state.json").write_text(json.dumps({"schema": 1, "checked_at": "2026-11-25T10:00:00Z", "prs": {
            URL.format(n): snap(n, b) for n, b in ((4, "c4"), (5, "c5"), (6, "c6"))}}))
        (state / ".sessions/wakes.jsonl").write_text(json.dumps(
            {"v": 1, "kind": "wake", "id": "w4", "at": "2026-11-25T12:00:00Z", "task": "o/r#4", "lead": "-",
             "via": "claim", "to": "me/live@m", "pr": URL.format(4), "number": 4, "sha": "4" * 40,
             "flags": ["pr-comments"]}) + "\n")

    def cos(self, *args):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env)

    def data(self):
        r = self.cos("watches", "--json")
        return r, json.loads(r.stdout)

    def test_rows_from_tasks_claims_and_a_declined_claim(self):
        r, d = self.data()
        self.assertEqual(r.returncode, 1, "the flaky owner's failed Reason read is a problem")
        self.assertEqual(d["problems"], ["reason-network who failed for claude-code:flaky: its watchers show unknown"])
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(sorted(rows), [f"o/r#{n}" for n in range(1, 7)])
        self.assertEqual(rows["o/r#1"]["how"], "ledger task")
        self.assertEqual(rows["o/r#3"]["how"], "cos watch + claim")
        self.assertEqual(rows["o/r#4"]["how"], "claim")
        self.assertEqual(rows["o/r#5"]["how"], "declined")
        a = rows["o/r#1"]["watch"][0]
        self.assertEqual((a["status"], a["address"], a["conv"], a["worktree"], a["task"]),
                         ("live", "me/conv-a@m", "claude-code:conv-a", "/w/a", "a"))
        four = rows["o/r#4"]
        self.assertEqual((four["state"], four["checks"], four["branch"]), ("OPEN", "SUCCESS", "c4"))
        self.assertEqual((four["watch"][0]["status"], four["watch"][0]["address"]), ("live", "me/live@m"))
        self.assertEqual(four["push"], {"sha": "c" * 40, "at": "2026-11-25T09:46:40Z"})
        self.assertEqual((four["wake"]["text"], four["wake"]["outcome"]),
                         ("WAKE pr-comments @ 4444444 to me/live@m via claim", "open: no outcome yet"))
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
        self.assertEqual(three["flags"], ["cos watch owner gone"])
        self.assertEqual(three["alerts"], ["no-worker:o-r-3"])
        self.assertEqual([(w["how"], w["status"], w["woken"]) for w in three["watch"]],
                         [("cos watch", "gone", True), ("claim", "live", False)])
        self.assertEqual(rows["o/r#5"]["flags"], [], "a declined claim's gone owner is not woken")
        self.assertEqual(rows["o/r#6"]["flags"], ["claim owner unknown"])
        self.assertEqual(rows["o/r#6"]["watch"][0]["detail"], "reason-network who failed")
        self.assertEqual([x["label"] for x in d["rows"]][:3], ["o/r#2", "o/r#3", "o/r#6"])
        text = self.cos("watches").stdout.splitlines()
        self.assertTrue(text[0].startswith("o/r#2  LEDGER TASK OWNER GONE  ledger task cos-x/b gone"), text[0])

    def test_events_newest_first(self):
        _, d = self.data()
        got = [(e["at"], e["kind"], e["pr"]) for e in d["events"]]
        self.assertEqual(got, sorted(got, reverse=True))
        self.assertEqual([e["kind"] for e in d["events"]], ["wake", "outcome", "wake", "alert", "set", "new"])
        self.assertEqual([e["pr"] for e in d["events"][-3:]], [URL.format(3)] * 3)
        self.assertEqual(d["events"][-1]["text"], "opened by driver")

    def test_a_lead_pane_with_no_reason_session_is_flagged(self):
        (self.tmp / "who-conv-a").unlink()
        _, d = self.data()
        one = next(x for x in d["rows"] if x["label"] == "o/r#1")
        self.assertEqual((one["watch"][0]["status"], one["watch"][0]["detail"]), ("live", "pane live, no Reason session"))
        self.assertEqual(one["flags"], ["ledger task owner has no Reason session"])

    def test_a_claim_skips_an_older_pr_on_its_branch_and_a_session_row_needs_a_watch_mark(self):
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(7)] = dict(snap(7, "c8", state="MERGED"))
        snapshot["prs"][URL.format(9)] = snap(9, "nine")
        snapshot["prs"][URL.format(10)] = snap(10, "ten")
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        claim_file(self.state, "o/r", "c8", "claude-code:gone")
        (self.state / ".sessions/heartbeat-sent.json").write_text(json.dumps({f"watch:{URL.format(9)}": "1"}))
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertNotIn("o/r#7", rows)
        self.assertEqual((rows["o/r:c8"]["state"], rows["o/r:c8"]["flags"]), ("", []))
        self.assertEqual((rows["o/r#9"]["how"], rows["o/r#9"]["flags"], rows["o/r#9"]["state"]),
                         ("session", ["no claim or task"], "OPEN"))
        self.assertNotIn("o/r#10", rows, "a PR read but not watched is no row")

    def test_a_claim_pr_kept_through_a_failed_read_says_so(self):
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(4)]["read_failed"] = True
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        _, d = self.data()
        four = next(x for x in d["rows"] if x["label"] == "o/r#4")
        self.assertEqual((four["state"], four["read_failed"]), ("OPEN", True))
        self.assertIn("o/r#4  ok  claim live claude-code:live me/live@m  OPEN checks SUCCESS review REVIEW_REQUIRED flags - "
                      "threads 0 (last read failed; as read 2026-11-25T10:00:00Z)", self.cos("watches").stdout)

    def test_restate_subscribers_are_rows_that_replace_the_claim_entry(self):
        live, other, gone = "claude-code:live", "claude-code:other", "claude-code:gone"
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(11)] = snap(11, "eleven")
        snapshot["prs"][URL.format(8)] = snap(8, "eight", state="MERGED")
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        self.admin.rows = (
            state_rows("PR", URL.format(4), owner=live, subscribers=[subscriber(live), subscriber(other, "declined")],
                       pending={"key": "k1", "to": "me/live@m"})
            + state_rows("PR", URL.format(11), subscribers=[subscriber(other, via="watch")])
            + state_rows("PR", URL.format(5), subscribers=[subscriber(gone)])
            + state_rows("PR", URL.format(8), subscribers=[subscriber(live)])
            + state_rows("PR", URL.format(14), subscribers=5)
            + state_rows("Branch", "o/r c6", subscribers=[subscriber("claude-code:flaky")])
            + state_rows("Branch", "o/r new-branch", subscribers=[subscriber(other)])
            + state_rows("PR", URL.format(12), owner="claude-code:live")
            + [{"service_name": "PR", "service_key": URL.format(13), "key": "subscribers", "value_utf8": "not json"}])
        r, d = self.data()
        self.assertEqual(d["restate"], "ok")
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(sorted(rows), sorted([f"o/r#{n}" for n in (1, 2, 3, 4, 5, 6, 11)] + ["o/r:new-branch"]),
                         "a merged PR, a PR with no subscribers and a bad value are no row")
        four = rows["o/r#4"]
        self.assertEqual(four["how"], "restate:push")
        self.assertEqual([(w["conv"], w["status"], w["subscription"], w["owner"], w["woken"], w["address"])
                          for w in four["watch"]],
                         [(live, "live", "active", True, True, "me/live@m"), (other, "gone", "declined", False, False, None)])
        timeline = f"{self.admin_url}/ui/virtual-objects/PR/https%3A%2F%2Fgithub.com%2Fo%2Fr%2Fpull%2F4"
        self.assertEqual(four["durable"], [{"owner": live, "pending": {"key": "k1", "to": "me/live@m"}, "object": "PR",
                                            "key": URL.format(4), "timeline": timeline}])
        self.assertEqual(four["claim"]["conv"], live)
        text = self.cos("watches").stdout
        self.assertIn(f"restate:push (owner) active live {live} me/live@m", text)
        self.assertIn(f"PR timeline {timeline} pending k1 to me/live@m", text)
        self.assertEqual(rows["o/r#11"]["how"], "restate:watch")
        self.assertEqual((rows["o/r#11"]["state"], rows["o/r#11"]["title"]), ("OPEN", "PR 11"))
        self.assertEqual(rows["o/r#11"]["flags"], ["restate:watch owner gone"], "an active subscriber that is gone")
        self.assertEqual([w["how"] for w in rows["o/r#5"]["watch"]], ["declined", "restate:push"],
                         "a declined claim stays beside the Restate entry")
        six = rows["o/r#6"]
        self.assertEqual((six["how"], six["flags"]), ("restate:push", ["restate:push owner unknown"]),
                         "a Branch row lands on its claim's PR row")
        self.assertEqual(six["durable"][0]["timeline"], f"{self.admin_url}/ui/virtual-objects/Branch/o%2Fr%20c6")
        self.assertEqual(rows["o/r:new-branch"]["key"], "https://github.com/o/r/tree/new-branch")
        self.assertEqual(rows["o/r:new-branch"]["watch"][0]["conv"], other)
        self.assertEqual(rows["o/r#3"]["how"], "cos watch + claim", "no Restate entry: the claim stays")
        self.assertEqual({path for path, _ in self.admin.seen}, {"/query"})
        self.assertTrue(all(q["query"].startswith("SELECT ") for _, q in self.admin.seen))

    def test_a_branch_reused_after_a_merge_keeps_its_claim_row_and_the_newest_push(self):
        snapshot = json.loads((self.state / ".sessions/pr-state.json").read_text())
        snapshot["prs"][URL.format(7)] = dict(snap(7, "c6", state="MERGED"))
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        old, new = {"sha": "7" * 40, "at": 1795000000}, {"sha": "6" * 40, "at": 1795600000}
        self.admin.rows = state_rows("Branch", "o/r c6", subscribers=[
            subscriber("claude-code:other", push=old), subscriber("claude-code:live", push=new)])
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertNotIn("o/r#7", rows)
        self.assertEqual([(w["how"], w["conv"]) for w in rows["o/r#6"]["watch"]],
                         [("claim", "claude-code:flaky"), ("restate:push", "claude-code:other"),
                          ("restate:push", "claude-code:live")])
        self.assertEqual(rows["o/r#6"]["state"], "OPEN")
        self.admin.rows = state_rows("Branch", "o/r c9", subscribers=[
            subscriber("claude-code:other", push=old), subscriber("claude-code:live", push=new)])
        snapshot["prs"][URL.format(7)]["branch"] = "c9"
        snapshot["prs"][URL.format(8)] = dict(snap(8, "c9"), sha="6" * 40)
        (self.state / ".sessions/pr-state.json").write_text(json.dumps(snapshot))
        _, d = self.data()
        self.assertIn("o/r#8", {x["label"]: x for x in d["rows"]}, "the newest push picks the open PR, not the merged one")

    def test_an_unreachable_restate_leaves_its_rows_out_and_says_why(self):
        self.admin.rows = state_rows("PR", URL.format(11), subscribers=[subscriber("claude-code:other")])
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
        self.assertEqual(rows["o/r#3"]["watch"][0]["status"], "gone", "a solo session is read from Reason")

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
