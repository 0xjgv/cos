import hashlib
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import reaper

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))
import wakes  # noqa: E402

ME = "claude-code:me"
URL = "https://github.com/o/r/pull/{}"


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def iso(ago_s):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago_s))


def snap(n, branch, state="OPEN", flags=()):
    return {"state": state, "number": n, "title": f"PR {n}", "url": URL.format(n), "task_url": URL.format(n),
            "branch": branch, "head_repo": "o/r", "sha": f"{n}" * 40, "review": "REVIEW_REQUIRED",
            "mergeable": "MERGEABLE", "flags": list(flags), "threads": [{"id": "t"}] if "review-threads" in flags else [],
            "checks": {"rollup": "SUCCESS", "pass": 1, "failed": [], "pending": []}, "cycle": "1",
            "updated_at": "2026-11-25T10:00:00Z", "committed_at": "2026-11-25T09:00:00Z",
            "checked_at": iso(60)}


def seed(root, docs):
    """docs ({(kind, key): doc}) written to root's wakes.db as the loop writes them; an empty doc deletes its row."""
    with mock.patch.dict(os.environ, {"COS_STATE": str(root)}):
        os.environ.pop("LEDGER_DIR", None)  # wakes resolves the state root from LEDGER_DIR first; the runner sets it to junk
        with wakes.write() as tx:
            for (kind, key), doc in docs.items():
                tx.put(kind, key, doc)


def lasts(*snaps):
    """Each PR's last read in its PR doc, as the loop keeps it."""
    return {("PR", s["url"]): {"last": dict(s, read_at=s["checked_at"])} for s in snaps}


def subscriber(conv, status="active", via="push", **extra):
    return dict({"conv": conv, "address": f"me/{conv.split(':')[1]}@m", "worktree": "/w/x", "via": via, "status": status,
                 "since": "2026-11-25T08:00:00Z", "push": None, "offline": None}, **extra)


class Watches(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp())
        self.lasts, self.docs, self.unreadable = {}, {}, False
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
            "LEDGER_DIR", "LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        REASON_NETWORK=str(bin_ / "reason-network"))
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
            self.lasts.update(lasts(*(prs or {}).values()))
            (d / "wakes.jsonl").write_text("".join(json.dumps(w) + "\n" for w in wakes) + '{"torn": ')

        ledger("cos-x", [("a", {"owner": ME, "pr": URL.format(1), "worktree": "/w/a"}),
                         ("b", {"owner": ME, "pr": URL.format(2)})],
               asks=[{"text": "no-worker:b: resume failed", "key": "alert:no-worker:b#1"}],
               prs={"a": dict(snap(1, "a"), task="a"), "b": dict(snap(2, "b", flags=["review-threads"]), task="b")},
               wakes=[{"v": 1, "kind": "wake", "id": "w1", "at": "2026-11-25T11:00:00Z", "task": "a", "lead": "a",
                       "via": "lead", "pr": URL.format(1), "number": 1, "sha": "1" * 40, "flags": ["ci-failed"]},
                      {"v": 1, "kind": "outcome", "wake": "w1", "at": "2026-11-25T11:30:00Z", "state": "OPEN",
                       "sha": "9" * 40, "pushed": True, "cleared": ["ci-failed"], "still": [], "after_s": 1800}])
        (t / "who-down-flaky").touch()
        # Left on disk by the heartbeat's old session offers; nothing reads them.
        (state / ".sessions").mkdir()
        (state / ".sessions/pr-state.json").write_text(json.dumps({"schema": 1, "checked_at": "2026-11-25T10:00:00Z", "prs": {
            URL.format(n): snap(n, b) for n, b in ((4, "c4"), (5, "c5"), (6, "c6"))}}))
        self.docs = {("PR", URL.format(4)): {"owner": "claude-code:live", "subscribers": [subscriber("claude-code:live")]},
                     ("PR", URL.format(5)): {"subscribers": [subscriber("claude-code:gone", "declined")]},
                     ("Branch", "o/r c6"): {"subscribers": [subscriber("claude-code:flaky")]}}
        (state / ".sessions/wakes.jsonl").write_text(json.dumps(
            {"v": 1, "kind": "wake", "id": "w4", "at": "2026-11-25T12:00:00Z", "task": "o/r#4", "lead": "-",
             "via": "claim", "to": "me/live@m", "pr": URL.format(4), "number": 4, "sha": "4" * 40,
             "flags": ["pr-comments"]}) + "\n")

    def seed(self):
        """A fresh wakes.db: the PR reads and the docs, one doc per key; bytes that are not SQLite while unreadable."""
        db = self.state / "wakes.db"
        db.unlink(missing_ok=True)
        if self.unreadable:
            db.write_text("not a database\n" * 100)
        else:
            seed(self.state, {k: {**self.lasts.get(k, {}), **self.docs.get(k, {})} for k in {**self.lasts, **self.docs}})

    def cos(self, *args):
        self.seed()
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env)

    def data(self):
        r = self.cos("watches", "--json")
        return r, json.loads(r.stdout)

    def test_rows_from_tasks_and_restate_subscribers(self):
        r, d = self.data()
        self.assertEqual(r.returncode, 1, "the flaky owner's failed Reason read is a problem")
        self.assertEqual(d["problems"], ["reason-network who failed for claude-code:flaky: its watchers show unknown"])
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(sorted(rows), ["o/r#1", "o/r#2", "o/r#4", "o/r#5", "o/r:c6"])
        self.assertEqual(rows["o/r#1"]["how"], "ledger task")
        self.assertEqual([rows[n]["how"] for n in ("o/r#4", "o/r#5", "o/r:c6")], ["restate:push"] * 3)
        a = rows["o/r#1"]["watch"][0]
        self.assertEqual((a["status"], a["address"], a["conv"], a["worktree"], a["task"]),
                         ("live", "me/conv-a@m", "claude-code:conv-a", "/w/a", "a"))
        four = rows["o/r#4"]
        self.assertEqual((four["watch"][0]["status"], four["watch"][0]["address"]), ("live", "me/live@m"))
        self.assertEqual((four["state"], four["branch"], four["wake"]), ("", "", None),
                         "the .sessions snapshot and wake log left on disk are not read")
        self.assertEqual(rows["o/r#1"]["wake"]["outcome"], "outcome: OPEN, pushed, cleared ci-failed after 30m")
        self.assertEqual(rows["o/r#2"]["threads"], 1)
        self.assertFalse(Path(self.tmp / "gh.log").exists())
        self.assertFalse(Path(self.tmp / "wrote").exists())

    def test_live_gone_and_unknown_owners_flag_the_row(self):
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(rows["o/r#1"]["flags"], [])
        self.assertEqual(rows["o/r#2"]["flags"], ["ledger task owner gone"])
        self.assertEqual(rows["o/r#2"]["alerts"], ["no-worker:b"])
        self.assertEqual(rows["o/r#5"]["flags"], [], "a declined subscriber's gone session is not woken")
        self.assertEqual(rows["o/r:c6"]["flags"], [], "a pushed branch with no PR wakes no one")
        self.assertEqual(rows["o/r:c6"]["watch"][0]["detail"], "reason-network who failed")
        self.assertEqual(rows["o/r#4"]["flags"], ["never read"])
        self.assertEqual([x["label"] for x in d["rows"]][:2], ["o/r#2", "o/r#4"])
        text = self.cos("watches").stdout.splitlines()
        self.assertTrue(text[0].startswith("o/r#2  LEDGER TASK OWNER GONE  ledger task cos-x/b gone"), text[0])

    def test_a_task_with_no_lead_is_the_chiefs_and_never_flags_its_row_gone(self):
        # The chief's own task (ledger new with no --lead): its ledger task row wakes no lead, so none is gone, and
        # names no conversation, not even a former lead's that rex-agents still records under its id.
        h = hashlib.sha256(ME.encode()).hexdigest()[:16]
        (self.tmp / "xdg/rex-agents/workers" / h / "n.json").write_text(json.dumps({"kind": "claude", "id": "conv-n"}))
        log = self.state / "cos-x/events.jsonl"
        seq = len(log.read_text().splitlines())
        with log.open("a") as f:
            for e in ({"kind": "new", "task": "n", "title": "Task n", "lead": None},
                      {"kind": "set", "task": "n", "fields": {"owner": ME, "state": "active", "pr": URL.format(3)}}):
                seq += 1
                f.write(json.dumps(dict(e, seq=seq, v=3, at="2026-11-25T09:00:00Z", actor="driver")) + "\n")
        _, d = self.data()
        n = next(x for x in d["rows"] if x["label"] == "o/r#3")
        self.assertEqual([(w["how"], w["status"], w["woken"], w["conv"]) for w in n["watch"]],
                         [("ledger task", "chief", False, "")])
        self.assertEqual(n["flags"], ["never read"])

    def test_events_newest_first(self):
        _, d = self.data()
        got = [(e["at"], e["kind"], e["pr"]) for e in d["events"]]
        self.assertEqual(got, sorted(got, reverse=True))
        self.assertEqual([e["kind"] for e in d["events"]], ["outcome", "wake", "alert"])
        self.assertNotIn("w4", {e.get("id") for e in d["events"]}, "the .sessions wake log is not read")
        self.assertEqual((d["events"][-1]["pr"], d["events"][-1]["alert"]), (URL.format(2), "no-worker:b"))

    def test_a_pr_read_two_polls_ago_or_never_is_flagged_and_a_branch_row_never_is(self):
        self.lasts = lasts(dict(snap(1, "a"), checked_at=iso(3 * 330)), dict(snap(2, "b"), checked_at=iso(600)))
        self.docs = {("PR", URL.format(11)): {"subscribers": [subscriber("claude-code:live", via="watch")]},
                     ("PR", URL.format(5)): {"subscribers": [subscriber("claude-code:gone", "declined")]},
                     ("Branch", "o/r old"): {"subscribers": [subscriber("claude-code:gone")]}}
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(rows["o/r#1"]["flags"], ["not read 16m"], "3 polls (COS_POLL_S, 330 s) since its last read")
        self.assertEqual(rows["o/r#2"]["flags"], ["ledger task owner gone"], "read 10m ago: under two polls")
        self.assertEqual(rows["o/r#11"]["flags"], ["never read"])
        self.assertEqual(rows["o/r#5"]["flags"], [], "a PR no session gets the wakes of is not watched")
        self.assertEqual((rows["o/r:old"]["watch"][0]["status"], rows["o/r:old"]["flags"]), ("gone", []),
                         "a pushed branch with no PR wakes no one")
        self.assertIn("o/r#11  NEVER READ  restate:watch", self.cos("watches").stdout)

    def test_an_open_pr_any_subscriber_follows_is_held_to_two_polls_and_a_merged_read_never_is(self):
        # Task b's PR as an earlier build kept it merged: a lifecycle-only read, with no sha.
        self.docs = {("PR", URL.format(2)): {"last": {"url": URL.format(2), "state": "MERGED", "read_at": iso(60),
                                                      "full": False}},
                     ("PR", URL.format(12)): {"last": dict(snap(12, "feat"), read_at=iso(3 * 330))},
                     ("Branch", "o/r feat"): {"subscribers": [subscriber("claude-code:gone", "offline")]}}
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(rows["o/r#2"]["flags"], [], "read merged: not unread, and no session to follow it")
        self.assertEqual((rows["o/r#12"]["watch"][0]["woken"], rows["o/r#12"]["flags"]), (False, ["not read 16m"]),
                         "its branch's offline subscriber is not woken, but follows it")

    def test_a_lead_pane_with_no_reason_session_is_flagged(self):
        (self.tmp / "who-conv-a").unlink()
        _, d = self.data()
        one = next(x for x in d["rows"] if x["label"] == "o/r#1")
        self.assertEqual((one["watch"][0]["status"], one["watch"][0]["detail"]), ("live", "pane live, no Reason session"))
        self.assertEqual(one["flags"], ["ledger task owner has no Reason session"])

    def test_restate_subscribers_are_rows(self):
        live, other, gone = "claude-code:live", "claude-code:other", "claude-code:gone"
        self.docs = {
            ("PR", URL.format(4)): {"owner": live, "subscribers": [subscriber(live), subscriber(other, "declined")],
                                    "pending": {"key": "k1", "to": live},
                                    "sessions": {live: {"wake": {"key": "k1", "at": 5}}}},
            ("PR", URL.format(11)): {"subscribers": [subscriber(other, via="watch")]},
            ("PR", URL.format(5)): {"subscribers": [subscriber(gone)]},
            ("PR", URL.format(8)): {"subscribers": [subscriber(live)], "ended": {"at": "2026-11-25T12:00:00Z"}},
            ("Branch", "o/r b"): {"subscribers": [subscriber("claude-code:flaky")]},
            ("Branch", "o/r new-branch"): {"subscribers": [subscriber(other)]},
            ("PR", URL.format(12)): {"owner": "claude-code:live"},
            ("Loop", "pass"): {"at": "2026-11-25T12:00:00Z"}}
        r, d = self.data()
        self.assertEqual(d["restate"], "ok")
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(sorted(rows), sorted([f"o/r#{n}" for n in (1, 2, 5, 4, 11)] + ["o/r:new-branch"]),
                         "an ended PR, a PR with no subscribers and the loop's own row are no row")
        four = rows["o/r#4"]
        self.assertEqual(four["how"], "restate:push")
        self.assertEqual([(w["conv"], w["status"], w["subscription"], w["owner"], w["woken"], w["address"])
                          for w in four["watch"]],
                         [(live, "live", "active", True, True, "me/live@m"), (other, "gone", "declined", False, False, None)])
        self.assertEqual(four["watch"][0]["owner_wake"], {"key": "k1", "at": 5},
                         "the last wake the PR doc keeps for that session")
        self.assertNotIn("owner_wake", four["watch"][1], "a session the PR doc keeps nothing for")
        self.assertEqual(rows["o/r#5"]["watch"][0].get("owner_wake"), None)
        self.assertEqual(four["durable"], [{"owner": live, "pending": {"key": "k1", "to": live}, "object": "PR",
                                            "key": URL.format(4)}])
        text = self.cos("watches").stdout
        self.assertIn(f"restate:push (owner) active live {live} me/live@m", text)
        self.assertIn(f"PR pending k1 to {live}", text)
        self.assertNotIn("timeline", text)
        self.assertEqual(rows["o/r#11"]["how"], "restate:watch")
        self.assertEqual(rows["o/r#11"]["flags"], ["restate:watch owner gone", "never read"],
                         "an active subscriber that is gone")
        self.assertEqual([w["how"] for w in rows["o/r#5"]["watch"]], ["restate:push"])
        two = rows["o/r#2"]
        self.assertEqual((two["how"], two["flags"][-1]), ("ledger task + restate:push", "restate:push owner unknown"),
                         "a lead's pushed Branch lands on its task's PR row")
        self.assertEqual((two["durable"][0]["object"], two["durable"][0]["key"]), ("Branch", "o/r b"))
        self.assertEqual(rows["o/r:new-branch"]["key"], "https://github.com/o/r/tree/new-branch")
        self.assertEqual(rows["o/r:new-branch"]["watch"][0]["conv"], other)

    def test_each_pr_state_is_its_pr_objects_last_read(self):
        self.lasts = lasts(dict(snap(1, "a", flags=["ci-failed"]), checked_at="2026-11-25T10:30:00Z"))
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual((rows["o/r#1"]["flags_pr"], rows["o/r#1"]["checked_at"]), (["ci-failed"], "2026-11-25T10:30:00Z"))
        self.assertEqual(rows["o/r#2"]["state"], "", "a PR the loop has not read has no state")

    def test_a_branch_reused_after_a_merge_keeps_the_newest_push(self):
        base = dict(self.lasts)
        seven = snap(7, "c6", state="MERGED")
        self.lasts = {**base, **lasts(snap(6, "c6"), seven)}
        old, new = {"sha": "7" * 40, "at": 1795000000}, {"sha": "6" * 40, "at": 1795600000}
        self.docs = {("Branch", "o/r c6"): {"subscribers": [
            subscriber("claude-code:other", push=old), subscriber("claude-code:live", push=new)]}}
        _, d = self.data()
        rows = {x["label"]: x for x in d["rows"]}
        self.assertNotIn("o/r#7", rows)
        self.assertEqual([(w["how"], w["conv"]) for w in rows["o/r#6"]["watch"]],
                         [("restate:push", "claude-code:other"), ("restate:push", "claude-code:live")])
        self.assertEqual(rows["o/r#6"]["state"], "OPEN")
        self.docs = {("Branch", "o/r c9"): {"subscribers": [
            subscriber("claude-code:other", push=old), subscriber("claude-code:live", push=new)]}}
        self.lasts = {**base, **lasts(snap(6, "c6"), dict(seven, branch="c9"), dict(snap(8, "c9"), sha="6" * 40))}
        _, d = self.data()
        self.assertIn("o/r#8", {x["label"]: x for x in d["rows"]}, "the newest push picks the open PR, not the merged one")

    def test_an_unreadable_wakes_db_leaves_its_rows_out_and_says_why(self):
        self.docs = {("PR", URL.format(11)): {"subscribers": [subscriber("claude-code:other")]}}
        self.unreadable = True
        r, d = self.data()
        self.assertEqual(r.returncode, 1)
        cause = f"{self.state / 'wakes.db'}: file is not a database"
        self.assertEqual(d["restate"], f"unread: {cause}")
        self.assertIn(f"{cause}: its subscribers and PR states are not shown", d["problems"])
        self.assertEqual([(x["label"], x["state"]) for x in d["rows"]], [("o/r#2", ""), ("o/r#1", "")])
        self.assertIn(f"cos watches: {cause}: its subscribers and PR states are not shown", r.stderr)

    def test_a_failed_inbox_read_keeps_the_rows(self):
        stub(self.tmp / "bin", "ledger", f'case $1 in inbox) exit 1 ;; esac; exec {sys.executable} -c "import sys; '
                                         f'sys.path.insert(0, {str(ROOT)!r}); from cos.ledger.cli import main; '
                                         f'sys.exit(main())" "$@"')
        r, d = self.data()
        self.assertEqual(r.returncode, 1)
        self.assertIn("ledger inbox read failed", r.stderr)
        self.assertEqual(len(d["rows"]), 5)
        self.assertNotIn("alert", [e["kind"] for e in d["events"]])

    def test_a_failed_rex_read_shows_unknown(self):
        (self.tmp / "rex-down").touch()
        r, d = self.data()
        self.assertEqual(r.returncode, 1)
        self.assertIn("rex-agents status --all failed", r.stderr)
        rows = {x["label"]: x for x in d["rows"]}
        self.assertEqual(rows["o/r#1"]["watch"][0]["status"], "unknown")
        self.assertEqual(rows["o/r#1"]["flags"], ["ledger task owner unknown"])
        self.assertEqual(rows["o/r#4"]["watch"][0]["status"], "live", "a subscriber's session is read from Reason")

    def test_serve_refuses_without_token_or_local_host_and_writes_nothing(self):
        self.seed()
        group = reaper.start()
        self.addCleanup(reaper.stop, group)
        server = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
                                   "from cos import cli; sys.exit(cli.main(['watches', '--serve']))"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env,
                                  stdin=subprocess.DEVNULL, process_group=group.pid)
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
        self.assertEqual(len(json.loads(body)["rows"]), 5)
        self.assertEqual(call("POST", "/data", {"Host": host, "X-Cos-Token": token})[0], 405)


if __name__ == "__main__":
    unittest.main()
