import fcntl
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import reaper
from cos.bin import prstate

ROOT = Path(__file__).resolve().parents[1]
ME = "claude-code:me"


def iso(ago_s):
    return datetime.fromtimestamp(time.time() - ago_s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def pr(n, ready, updated_s, committed_s):
    url = f"https://github.com/o/r/pull/{n}"
    return {"state": "OPEN", "number": n, "title": f"PR {n}", "url": url, "task_url": url, "sha": f"{n}" * 40,
            "base": "main", "review": "APPROVED" if ready else "REVIEW_REQUIRED", "ready": ready, "flags": [],
            "next": "human merges" if ready else "waiting on review",
            "checks": {"rollup": "SUCCESS", "pass": 1, "failed": [], "pending": []},
            "updated_at": iso(updated_s), "committed_at": iso(committed_s)}


BILLING = ("The job was not started because recent account payments have failed or your spending limit needs to be "
           "increased. Please check the 'Billing & plans' section in your settings")


class Restate(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.seen.append((self.path, self.headers.get("idempotency-key"), body))
        reply = {"rows": self.server.rows} if self.path == "/query" else self.server.answer
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def state_rows(kind, key, **values):
    return [{"service_name": kind, "service_key": key, "key": k, "value_utf8": json.dumps(v)} for k, v in values.items()]


def watched(n, ready=True, subs=("active",), decisions=(), via="watch", last=None):
    """A cos watch PR's object rows; last, its last read, by default at the ready head into main."""
    url, sha = f"https://github.com/o/r/pull/{n}", f"{n}" * 40
    state = {"owner": "claude-code:w", "decisions": list(decisions),
             "last": last or {"number": n, "sha": sha, "base": "main"},
             "subscribers": [{"conv": f"claude-code:w{i}", "status": s, "via": via} for i, s in enumerate(subs)]}
    if ready:
        state["ready"] = {"sha": sha, "number": n, "title": f"PR {n}", "review": "APPROVED", "checks": "SUCCESS",
                          "at": iso(4.5 * 3600 + n), "diff": None}
    return [{"service_name": "PR", "service_key": url, "key": k, "value_utf8": json.dumps(v)} for k, v in state.items()]


class Queue(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.restate = ThreadingHTTPServer(("127.0.0.1", 0), Restate)
        self.restate.rows, self.restate.seen, self.restate.answer = [], [], {"recorded": True, "told": None}
        threading.Thread(target=self.restate.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.restate.server_close)
        self.addCleanup(self.restate.shutdown)
        restate = f"http://127.0.0.1:{self.restate.server_port}"
        bin_, t = self.tmp / "bin", self.tmp
        bin_.mkdir()
        # ledger show fails while show-fails exists; ledger board fails once, taking board-fails.
        stub(bin_, "ledger", f'[ "$1" = show ] && [ -e {t}/show-fails ] && {{ echo "show refused" >&2; exit 1; }}; '
                             f'[ "$1" = board ] && rm {t}/board-fails 2>/dev/null && {{ echo "board refused" >&2; exit 1; }}; '
                             f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "rex-agents", f'case $1 in status) cat {t}/workers.json ;; '
                                 f'resume) [ "$2" = --help ] && exec echo "--new-session --with"; echo "$*" >>{t}/resume-argv; shift 2; echo "$3 $CLAUDE_CODE_SESSION_ID $5" >>{t}/resumed ;; esac')  # past its placement flag
        # gh api graphql, cos decide's read right before a merge: the repo's merge method and, asked for PR n, its base
        # and head on GitHub (github-<n>.json, which sync writes as Restate reads the PR), else null.
        merge_read = '{"data":{"repository":{"viewerDefaultMergeMethod":"SQUASH","pullRequest":%s}}}\\n'
        stub(bin_, "gh", f'echo "$*" >>{t}/gh.log; case "$1 $2" in "auth token") exit 1 ;; '
                         f'"api graphql") n=; for a; do case $a in n=*) n=${{a#n=}} ;; esac; done; '
                         f"printf '{merge_read}' \"$(cat {t}/github-$n.json 2>/dev/null || echo null)\" ;; "
                         f'"pr view") [ -e {t}/pr-merged ] && echo MERGED || echo OPEN ;; '
                         f'"pr merge") if [ -e {t}/merge-fails ]; then echo "head commit does not match" >&2; exit 1; fi ;; esac')
        stub(bin_, "rex", f'[ "$4" = ls ] && exec echo \'{{"sessions": []}}\'; [ -e {t}/$7.status ] && exec cat {t}/$7.status; exit 1')
        stub(bin_, "reason-network", f'case $1 in who) f={t}/who-${{CLAUDE_CODE_SESSION_ID:-${{CODEX_THREAD_ID:-$ANTIGRAVITY_CONVERSATION_ID}}}}; '
                                     f'[ -e "$f" ] && cat "$f" || echo \'{{"person":"me","sessions":[]}}\' ;; '
                                     f'send) [ -e {t}/send-fails ] && exit 1; shift; echo "$*" >>{t}/sent ;; esac')
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID")}
        # The fixture's ps shows a human's terminal to the human check (human.py).
        self.env.update(PATH=f"{bin_}:{ROOT / 'tests/fixtures/bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"),
                        XDG_STATE_HOME=str(t / "xdg"), REASON_NETWORK=str(bin_ / "reason-network"),
                        COS_RESTATE_ADMIN=restate, COS_RESTATE_INGRESS=restate)
        h = hashlib.sha256(ME.encode()).hexdigest()[:16]
        (t / "workers.json").write_text(json.dumps({"workers": [
            {"name": n, "owner": h, "session": "s1", "block": f"b-{n}"} for n in ("p", "q", "r", "s")]}))
        (t / "b-p.status").write_text(json.dumps({"records": [
            {"state": "blocked", "msg": "Allow edit of x.py?", "updated_at": iso(600)}]}))
        for n in ("r", "s"):
            (t / f"b-{n}.status").write_text(json.dumps({"records": [{"state": "working", "updated_at": iso(10)}]}))
        (t / "xdg/rex-agents/workers" / h).mkdir(parents=True)
        (t / "xdg/rex-agents/workers" / h / "r.json").write_text(json.dumps({"kind": "claude", "id": "conv-r"}))
        (t / "who-conv-r").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/r@m", "since": 1}]}))

        self.ledger = t / "state/cos-x"
        self.ledger.mkdir(parents=True)
        # The merge list beside the ledgers (cos machine --write --merge-repos): o/r PRs may merge when verified.
        (t / "state/machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/r"}))
        events = []

        def ev(kind, at=0, actor="driver", **f):
            events.append({"seq": len(events) + 1, "v": 3, "at": iso(at), "actor": actor, "kind": kind, **f})

        for task, pr_n, after in (("p", 0, ""), ("q", 0, ""), ("r", 1, ""), ("g", 2, ""), ("s", 3, ""),
                                  ("h", 4, "r")):
            ev("new", 9000, task=task, title=f"Task {task}", lead=task)
            fields = {"state": "active", "owner": ME}
            fields.update({"pr": f"https://github.com/o/r/pull/{pr_n}"} if pr_n else {})
            fields.update({"after": after} if after else {})
            ev("set", 9000, task=task, fields=fields)
        ev("ask", 3 * 3600, task=None, to="human", text="Which port?\n8080 is \x1b[31mtaken\x1b[0m", options=[])
        ev("ask", 2 * 3600, actor="heartbeat", task=None, to="driver", text="waiting:q: its pane waits on a prompt",
           options=[], key="alert:waiting:q#1")
        ev("ask", 3600, task="r", to="human", text="Squash or merge?",
           options=["squash: one commit", "merge"])
        ev("ask", 3600, actor="heartbeat", task=None, to="driver", text="pr-ready:r: telling the human failed",
           options=[], key="alert:pr-ready:r#1")
        ev("ask", 3600, task="r", to="driver", text="QUESTION: for the chief", options=[])
        # z's PR merged an hour ago and its task is done.
        ev("new", 9000, task="z", title="Task z", lead="z")
        ev("set", 3600, task="z", fields={"state": "done", "owner": ME, "pr": "https://github.com/o/r/pull/5"})
        (self.ledger / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        prs = {"r": pr(1, True, 3600, 4 * 3600), "g": pr(2, True, 3600, 5 * 3600), "s": pr(3, False, 3 * 3600, 3 * 3600),
               "h": pr(4, True, 3600, 3 * 3600)}  # h, after r: its head newer than r's, so last of the ready PRs
        prs["g"]["diff"] = {"additions": 30, "deletions": 4, "files": 3,
                            "top": [{"path": "a.py", "additions": 20, "deletions": 1}]}
        prs["z"] = dict(pr(5, False, 3600, 3600), state="MERGED", checked_at=iso(60))
        self.prs, self.watching = prs, []
        self.sync()
        (t / "state/cos-y").mkdir()
        (t / "state/cos-y/events.jsonl").write_text("")

    def sync(self):
        """Restate reads self.prs and the cos watch PRs, and GitHub reads each one's base and head as Restate does."""
        rows = []
        for s in self.prs.values():
            rows += state_rows("PR", s["url"], last=dict(s, read_at=s.get("checked_at") or iso(30)))
            self.on_github(s["number"], s["base"], s["sha"])
        claimed = {s["url"] for s in self.prs.values()}
        for r in self.watching:
            if r["key"] == "last" and r["service_key"] not in claimed:
                last = json.loads(r["value_utf8"])
                self.on_github(last["number"], last["base"], last["sha"])
        # A PR a ledger task holds has one last read, its task's.
        self.restate.rows = rows + [r for r in self.watching if r["key"] != "last" or r["service_key"] not in claimed]

    def on_github(self, n, base, sha):
        """PR n's base and head as GitHub reads them right before a merge."""
        (self.tmp / f"github-{n}.json").write_text(json.dumps({"baseRefName": base, "headRefOid": sha}))

    def watch(self, *rows):
        self.watching = [r for group in rows for r in group]
        self.sync()

    def cos(self, *args, input=None, env=None, timeout=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env or self.env,
                              input=input, timeout=timeout)

    def log(self):
        return [json.loads(line) for line in (self.ledger / "events.jsonl").read_text().splitlines()]

    def read(self, name):
        path = self.tmp / name
        return path.read_text() if path.exists() else ""

    def test_queue_ranks_every_item_by_kind_then_age(self):
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        items = json.loads(r.stdout)
        # A heartbeat alert an earlier build asked the driver (#14, #16) is not listed.
        self.assertEqual([i["id"] for i in items], [
            "cos-x:prompt:p", "cos-x:ask:#13", "cos-x:ask:#15", "cos-x:ready:g", "cos-x:ready:r", "cos-x:ready:h",
            "cos-x:stalled:s"])
        self.assertEqual([i["rank"] for i in items], list(range(1, 8)))
        p, ready = items[0], items[3]
        self.assertEqual((p["ask"], p["session"], p["block"], p["age"]), ("prompt: Allow edit of x.py?", "s1", "b-p", "10m"))
        self.assertEqual((ready["task"], ready["pr"], ready["sha"]), ("g", "https://github.com/o/r/pull/2", "2" * 40))
        text = self.cos("queue").stdout.splitlines()
        self.assertEqual(text[0], " 1. cos-x:prompt:p  10m  p  -  prompt: Allow edit of x.py?")
        self.assertEqual(text[2], " 3. cos-x:ask:#15  1h  r  https://github.com/o/r/pull/1  Squash or merge?")
        self.assertEqual(text[3], " 4. cos-x:ready:g  5h  g  https://github.com/o/r/pull/2  merge #2 PR 2"
                                  " (review APPROVED, checks SUCCESS)  (+30 -4 in 3 files)")
        self.assertEqual(text[4][:21], " 5. cos-x:ready:r  4h")
        self.assertEqual(ready["diff"]["top"], [{"path": "a.py", "additions": 20, "deletions": 1}])
        self.assertIsNone(items[0]["diff"])
        ask13, ask15 = items[1], items[2]
        self.assertEqual((ask13["ask"], ask13["text"], ask13["options"]),
                         ("Which port? 8080 is taken", "Which port?\n8080 is taken", []))
        self.assertEqual((ask15["text"], ask15["options"]), ("Squash or merge?", ["squash: one commit", "merge"]))
        self.assertEqual(self.read("sent") + self.read("resumed"), "")

    def test_a_pr_whose_only_red_check_github_never_started_is_listed_ready(self):
        """GitHub's billing block: the check reads FAILURE, its one annotation says the job never started."""
        url = "https://github.com/o/r/pull/3"
        scan = {"name": "scan", "status": "COMPLETED", "conclusion": "FAILURE",
                "annotations": {"nodes": [{"message": BILLING}]}}
        node = {"state": "OPEN", "number": 3, "title": "PR 3", "url": url, "headRefOid": "3" * 40,
                "baseRefName": "main", "mergeable": "MERGEABLE", "reviewDecision": "APPROVED", "updatedAt": iso(3600),
                "commits": {"nodes": [{"commit": {"committedDate": iso(3 * 3600), "statusCheckRollup": {
                    "state": "FAILURE", "contexts": {"nodes": [scan]}}}}]}}
        s = dict(prstate.derive(node), task_url=url)
        prstate.no_checks(s, {"sha": "3" * 40, "no_checks_since": iso(600)}, time.time())  # as PR.observe's grace
        self.prs["s"] = s
        self.sync()
        ready = {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] == "ready"}
        self.assertIn("cos-x:ready:s", ready)
        self.assertEqual(ready["cos-x:ready:s"]["status"], {"status": "ok", "detail": "checks BLOCKED · review APPROVED"})

    def test_a_ready_pr_is_held_while_its_task_holds_its_head(self):
        # The chief sent r's PR back at its head: held until the lead pushes again.
        self.append(kind="set", task="r", fields={"held": "1" * 40})
        ready = {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] == "ready"}
        self.assertEqual((ready["cos-x:ready:r"]["held"], ready["cos-x:ready:g"]["held"]), (True, False))
        # A short sha holds it as cos evidence matches one: 7 characters or more of the head.
        for sha, held in (("1" * 7, True), ("1" * 6, False), ("", False)):
            self.append(kind="set", task="r", fields={"held": sha})
            ready = {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] == "ready"}
            self.assertEqual(ready["cos-x:ready:r"]["held"], held, sha)
        self.append(kind="set", task="r", fields={"held": "1" * 40})
        self.prs["r"]["sha"] = "9" * 40
        self.sync()
        ready = {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] == "ready"}
        self.assertFalse(ready["cos-x:ready:r"]["held"])

    def test_a_ready_pr_whose_review_the_chief_waived_says_so_in_the_queue_and_the_merge_question(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        self.append(kind="set", task="r", fields={"review_waived": "doc-only: a README line"})
        ready = {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] == "ready"}
        r, g = ready["cos-x:ready:r"], ready["cos-x:ready:g"]
        self.assertEqual(r["ask"], "merge #1 [review waived: doc-only: a README line] PR 1 (review APPROVED, checks SUCCESS)")
        self.assertNotIn("waived", g["ask"])
        question, = review_queue.questions([r])
        self.assertTrue(question["question"].startswith("Merge #1 [review waived: doc-only: a README line] PR 1? "),
                        question["question"])

    def test_a_ready_pr_whose_task_has_a_check_is_stalled_until_cos_verify_passes_at_its_head(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue

        def items():
            return {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout)
                    if i["task"] in ("r", "g") and i["kind"] in ("ready", "stalled")}

        def rows():
            return {k: i["ask"] for k, i in items().items()}

        sha, line = "1" * 40, "#1 PR 1 (review APPROVED, checks SUCCESS)"
        self.append(kind="set", task="r", fields={"check": "make test"})
        # g has no check: ready as before.
        self.assertEqual(rows(), {"cos-x:stalled:r": f"not verified at 1111111: no record: {line}",
                                  "cos-x:ready:g": "merge #2 PR 2 (review APPROVED, checks SUCCESS)"})
        verify = self.tmp / "state/verify"
        verify.mkdir()
        (verify / f"{sha}.running").touch()  # the marker a run makes before its record
        record = {"sha": sha, "command": "make test", "exit": 2, "verdict": "fail", "why": ["not run or failed: a.sh"],
                  "units": {"removed": []}}
        passed = dict(record, exit=0, verdict="pass", why=[])
        (verify / f"{sha}.json").write_text(json.dumps(record))
        self.assertEqual(rows()["cos-x:stalled:r"], f"not verified at 1111111: not run or failed: a.sh: {line}")
        (verify / f"{sha}.json").write_text(json.dumps(dict(record, why=[""])))
        self.assertEqual(rows()["cos-x:stalled:r"], f"not verified at 1111111: failed: {line}")
        (verify / f"{sha}.json").write_text(json.dumps(dict(passed, command="make ci")))
        self.assertEqual(rows()["cos-x:stalled:r"], f"not verified at 1111111: for another command: {line}")
        (verify / f"{sha}.json").write_text(json.dumps(passed))
        self.assertEqual(rows()["cos-x:ready:r"], f"merge {line}")
        (verify / f"{sha}.json").write_text(json.dumps(dict(passed, units={"removed": ["test_b.B2", "c.sh"]},
                                                            skipped=2)))
        notes = "(removed in diff: test_b.B2, c.sh; 2 tests skipped)"
        r = items()["cos-x:ready:r"]
        self.assertEqual(r["ask"], f"merge {line} {notes}")
        # The merge question the human answers shows them too.
        question, = review_queue.questions([r])
        self.assertTrue(question["question"].startswith(f"Merge #1 PR 1 {notes}? "), question["question"])
        # A run at its head in progress: still stalled, saying so, though the record there passed.
        with (verify / f"{sha}.running").open("w") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(rows()["cos-x:stalled:r"], f"not verified at 1111111: running: {line}")

    def test_a_ready_prs_notes_are_of_the_read_of_its_record_that_passed_it(self):
        # In this process: the record at r's head, which passed with a unit removed and 2 tests skipped, is replaced
        # by a failed one with neither right after its first read.
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        import verify
        self.append(kind="set", task="r", fields={"check": "make test"})
        (self.tmp / "state/verify").mkdir(parents=True)
        (self.tmp / "state/verify" / f"{'1' * 40}.running").touch()  # the marker a run makes before its record
        passed = {"sha": "1" * 40, "command": "make test", "exit": 0, "verdict": "pass", "why": [],
                  "units": {"removed": ["test_b.B2"]}, "skipped": 2}
        reads = [passed]

        def read(sha):
            return reads.pop(0) if reads else dict(passed, exit=2, verdict="fail", why=["the check exited 2"],
                                                   units=None, skipped=None)

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(verify, "read", read):
            items = review_queue.queue()[0]
        self.assertEqual(next(i["ask"] for i in items if i["id"] == "cos-x:ready:r"), "merge #1 PR 1 (review "
                         "APPROVED, checks SUCCESS) (removed in diff: test_b.B2; 2 tests skipped)")

    def test_a_ready_prs_row_names_the_base_it_was_verified_on_and_how_far_its_origin_moved_since(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        # r's worktree: a repo whose origin/main is 2 commits past the base cos verify merged r's head onto.
        wt = self.tmp / "wt"
        wt.mkdir()

        def git(*args):
            return subprocess.run(["git", "-C", str(wt), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                                   "commit.gpgsign=false", *args], check=True, capture_output=True,
                                  text=True).stdout.strip()

        git("init", "-q")
        for n in range(3):
            git("commit", "-q", "--allow-empty", "-m", str(n))
        base = git("rev-parse", "HEAD~2")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        sha, line = "1" * 40, "#1 PR 1 (review APPROVED, checks SUCCESS)"
        self.append(kind="set", task="r", fields={"check": "make test", "worktree": str(wt)})
        verify = self.tmp / "state/verify"
        verify.mkdir()
        (verify / f"{sha}.running").touch()  # the marker a run makes before its record
        passed = {"sha": sha, "command": "make test", "exit": 0, "verdict": "pass", "why": [],
                  "units": {"removed": ["c.sh"]}, "skipped": 2, "base": base, "default_branch": "main"}
        (verify / f"{sha}.json").write_text(json.dumps(passed))

        def ready():
            return next(i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:r")

        r = ready()
        self.assertEqual(r["ask"], f"merge {line} (removed in diff: c.sh; 2 tests skipped; "
                                   f"verified on main@{base[:7]}, 2 behind)")
        # The merge question keeps the notes that weaken a test, not how far behind, which moves as origin does.
        question, = review_queue.questions([r])
        self.assertTrue(question["question"].startswith("Merge #1 PR 1 (removed in diff: c.sh; 2 tests skipped)? "),
                        question["question"])
        (verify / f"{sha}.json").write_text(json.dumps(dict(passed, units=None, skipped=None)))
        git("update-ref", "refs/remotes/origin/main", base)
        self.assertEqual(ready()["ask"], f"merge {line} (verified on main@{base[:7]})")
        # A worktree git cannot read counts nothing behind.
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.append(kind="set", task="r", fields={"worktree": str(self.tmp / "gone")})
        self.assertEqual(ready()["ask"], f"merge {line} (verified on main@{base[:7]})")
        # A record that names no default branch, from before cos verify merged a head onto its base, names none.
        (verify / f"{sha}.json").write_text(json.dumps({k: v for k, v in passed.items() if k != "default_branch"}))
        self.assertEqual(ready()["ask"], f"merge {line} (removed in diff: c.sh; 2 tests skipped)")

    def test_a_cos_watch_pr_an_open_task_holds_is_left_to_its_ledger_item(self):
        # h's PR 4 (after r) and g's PR 2 are listed once each, as the ledger's items.
        self.watch(watched(4), watched(2), watched(7))
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        ids = [i["id"] for i in json.loads(r.stdout) if i["kind"] == "ready"]
        self.assertEqual(ids, ["cos-x:ready:g", "watch:ready:o/r#7", "cos-x:ready:r", "cos-x:ready:h"])

    def test_a_cos_watch_pr_is_ready_while_restate_reads_it_ready_and_undecided(self):
        self.watch(watched(7), watched(8, ready=False), watched(9, subs=("declined",)),
                   watched(10, decisions=[{"sha": "1" * 40, "verdict": "approve"}, {"sha": "10" * 40, "verdict": "note"}]),
                   watched(11, decisions=[{"sha": "11" * 40, "verdict": "reject"}]),
                   watched(12, subs=("declined", "offline")), watched(13, via="push"))
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        ready = [i for i in json.loads(r.stdout) if i["kind"] == "ready"]
        self.assertEqual([i["id"] for i in ready], ["cos-x:ready:g", "watch:ready:o/r#12", "watch:ready:o/r#10",
                                                    "watch:ready:o/r#7", "cos-x:ready:r", "cos-x:ready:h"])
        w = ready[3]
        self.assertEqual((w["ledger"], w["task"], w["lead"], w["pr"], w["sha"], w["ask"], w["status"]),
                         ("watch", None, "claude-code:w", "https://github.com/o/r/pull/7", "7" * 40,
                          "merge #7 PR 7 (review APPROVED, checks SUCCESS)",
                          {"status": "ok", "detail": "checks SUCCESS · review APPROVED"}))
        self.assertIn(" watch:ready:o/r#7  4h  -  https://github.com/o/r/pull/7  merge #7 PR 7", self.cos("queue").stdout)
        self.assertEqual({path for path, _, _ in self.restate.seen}, {"/query"})

    def test_an_unreachable_restate_lists_the_prompts_and_asks_and_says_so(self):
        self.env["COS_RESTATE_ADMIN"] = "http://127.0.0.1:9"
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 1)
        self.assertEqual([i["id"] for i in json.loads(r.stdout)],
                         ["cos-x:prompt:p", "cos-x:ask:#13", "cos-x:ask:#15"])
        self.assertIn("cos queue: restate unreachable: ready, stalled and cos watch PRs are not listed", r.stderr)

    def test_a_ledger_named_watch_decides_in_its_ledger(self):
        (self.tmp / "state/watch").mkdir()
        ask = {"seq": 1, "v": 3, "at": iso(60), "actor": "driver", "kind": "ask", "task": None, "to": "human",
               "text": "Ship it?", "options": []}
        (self.tmp / "state/watch/events.jsonl").write_text(json.dumps(ask) + "\n")
        self.chief(self.tmp / "state/watch")
        self.assertIn("answered inbox item #1: approve", self.decide("watch:ask:#1", "approve"))
        self.assertEqual([path for path, _, _ in self.restate.seen], ["/query"])

    def test_decide_on_a_cos_watch_pr_goes_to_its_pr_object_once_per_head(self):
        self.watch(watched(7))
        before = len(self.log())
        out = self.decide("watch:ready:o/r#7", "approve")
        self.assertEqual(out, "recorded in https://github.com/o/r/pull/7's PR object: approve watch:ready:o/r#7\n"
                              "merged https://github.com/o/r/pull/7 at 7777777 (squash)\n")
        merges = [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge https://github.com/o/r/pull/7 --squash --match-head-commit {'7' * 40}"])
        calls = [(path, key, body) for path, key, body in self.restate.seen if path != "/query"]
        self.assertEqual(calls, [("/restate/call/PR/https%3A%2F%2Fgithub.com%2Fo%2Fr%2Fpull%2F7/decide",
                                  f"decide:https://github.com/o/r/pull/7:{'7' * 40}:approve",
                                  {"sha": "7" * 40, "verdict": "approve", "reason": ""})])
        self.assertEqual(len(self.log()), before)
        self.restate.seen.clear()
        self.decide("watch:ready:o/r#7", "note", "--reason", "nice")
        self.assertEqual([key for path, key, _ in self.restate.seen if path != "/query"],
                         [f"decide:https://github.com/o/r/pull/7:{'7' * 40}:note:"
                          + hashlib.sha256(b"nice").hexdigest()[:16]])
        self.restate.answer = {"recorded": True, "told": "me/w@m"}
        self.assertIn("told me/w@m", self.decide("watch:ready:o/r#7", "reject", "--reason", "split it"))
        self.restate.answer = {"recorded": True, "told": None}
        self.assertIn("cos decide: no subscriber of https://github.com/o/r/pull/7 was reached; tell it yourself: split it",
                      self.decide("watch:ready:o/r#7", "reject", "--reason", "split it", code=1))
        self.restate.answer = {"recorded": False, "decided": {"sha": "7" * 40, "verdict": "reject"}}
        self.assertIn("watch:ready:o/r#7 was decided at 7777777 already; nothing recorded",
                      self.decide("watch:ready:o/r#7", "reject", "--reason", "again", code=1))
        self.watch(watched(7, decisions=[{"sha": "7" * 40, "verdict": "approve"}]))
        self.assertIn("is not in the queue", self.decide("watch:ready:o/r#7", "approve", code=1))
        (self.tmp / "merge-fails").write_text("")
        self.watch(watched(7))
        self.restate.seen.clear()
        self.assertIn("was not merged, nothing recorded", self.decide("watch:ready:o/r#7", "approve", code=1))
        self.assertEqual([path for path, _, _ in self.restate.seen], ["/query"])

    def test_a_cos_watch_pr_merges_only_into_the_base_restate_read_at_its_ready_head(self):
        pr, sha = "https://github.com/o/r/pull/7", "7" * 40
        for read, github, why in (
                # Retargeted on GitHub at the same head before Restate read it again.
                ({"number": 7, "sha": sha, "base": "main"}, "release",
                 "its base is release on GitHub, not main as shown"),
                # Restate's last read is at another head than its ready one, so no base was read at the ready head.
                ({"number": 7, "sha": "9" * 40, "base": "main"}, "main", "cannot check its base: none was read")):
            with self.subTest(why=why):
                self.watch(watched(7, last=read))
                self.on_github(7, github, sha)
                self.restate.seen.clear()
                self.assertIn(f"cos decide: {pr} was not merged, nothing recorded: {why}",
                              self.decide("watch:ready:o/r#7", "approve", code=1))
                self.assertEqual((self.merges(), [path for path, _, _ in self.restate.seen]), ([], ["/query"]))
        self.watch(watched(7))
        self.assertIn(f"merged {pr} at 7777777 (squash)", self.decide("watch:ready:o/r#7", "approve"))
        self.assertEqual(self.merges(), [f"pr merge {pr} --squash --match-head-commit {sha}"])

    def test_queue_lists_no_prompt_when_rex_fails_and_says_so(self):
        (self.tmp / "workers.json").write_text("not json")
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("cos-x:prompt:p", r.stdout)
        self.assertIn("cos-x:ready:r", r.stdout)
        self.assertIn("rex-agents status --all failed", r.stderr)

    def test_a_task_with_no_lead_lists_no_prompt_of_a_pane_named_after_it(self):
        # p's pane waits on a prompt; once the chief owns task p (lead cleared), that pane is no lead of p's.
        self.append(kind="set", task="p", fields={"lead": ""})
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("cos-x:prompt:p", r.stdout)

    def decide(self, *args, code=0):
        r = self.cos("decide", *args)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def decision(self):
        e = next(e for e in reversed(self.log()) if e["kind"] == "decision")
        return {k: e.get(k) for k in ("actor", "by", "task", "item", "item_kind", "verdict", "reason", "sha", "n")}

    def append(self, **e):
        path = self.ledger / "events.jsonl"
        n = len(path.read_text().splitlines()) + 1
        with path.open("a") as f:
            f.write(json.dumps({"seq": n, "v": 3, "at": iso(0), "actor": "driver", **e}) + "\n")
        return n

    def chief(self, ledger=None, conv="conv-chief", address="me/chief@m"):
        """A live chief on the ledger: this test's own process, whose Claude Code registry names conv (chief.json's
        conv predates a /clear), at address on Reason."""
        pid, config = os.getpid(), self.tmp / "claude"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (config / "sessions").mkdir(parents=True, exist_ok=True)
        (config / "sessions" / f"{pid}.json").write_text(json.dumps({"pid": pid, "sessionId": conv}))
        (Path(ledger or self.ledger) / "chief.json").write_text(json.dumps(
            {"procs": [{"pid": pid, "start": start, "config": str(config)}], "conv": "conv-before-clear"}))
        (self.tmp / f"who-{conv}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def sends(self):
        return [line for line in self.read("sent").splitlines() if line]

    def item(self, n):
        return json.loads(subprocess.run(["ledger", "show", f"#{n}", "--json"], capture_output=True, text=True,
                                         env=dict(self.env, LEDGER_DIR=str(self.ledger))).stdout)

    def test_decide_on_an_ask_answers_it_and_tells_its_lead(self):
        out = self.decide("cos-x:ask:#15", "reject", "--reason", "merge, keep history")
        self.assertIn("answered inbox item #15: reject: merge, keep history", out)
        self.assertIn("told r: sent to its session", out)
        self.assertEqual(self.decision(), {"actor": "human", "by": "human", "task": "r", "item": "cos-x:ask:#15", "item_kind": "ask",
                                           "verdict": "reject", "reason": "merge, keep history", "sha": "", "n": 15})
        self.assertEqual(self.item(15)["answer"], "reject: merge, keep history")
        self.assertEqual(self.sends(), ['me/r@m cos decide: the human decided cos-x:ask:#15 (your question "Squash or merge?"): '
                                        'reject, reason: merge, keep history'])
        # The delivery's own item, filed in the decide write, is closed once the lead has it.
        told = self.item(22)
        self.assertEqual((told["to"], told["key"], told["status"], told["answer"]),
                         ("r", "decision:cos-x:ask:#15#20", "answered", "delivered: sent to its session"))
        self.chief()
        out = self.decide("cos-x:ask:#13", "approve")
        self.assertIn("told the chief: sent to its session", out)
        self.assertEqual(self.item(13)["answer"], "approve")
        self.assertEqual(self.sends()[1], 'me/chief@m cos decide: the human decided cos-x:ask:#13 '
                                          '(your question "Which port? 8080 is taken"): approve')
        before = len(self.log())
        self.assertIn("is not in the queue", self.decide("cos-x:ask:#15", "approve", code=1))
        self.assertEqual(len(self.log()), before)

    def test_approve_a_ready_pr_merges_it_at_the_head_shown(self):
        out = self.decide("cos-x:ready:r", "approve")
        self.assertIn(f"merged https://github.com/o/r/pull/1 at 1111111 (squash)", out)
        merges = [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge https://github.com/o/r/pull/1 --squash --match-head-commit {'1' * 40}"])
        self.assertEqual(self.decision()["sha"], "1" * 40)
        self.assertIn("told r: sent to its session", out)
        self.assertEqual(self.sends(), ["me/r@m cos decide: the human decided cos-x:ready:r (your PR "
                                        "https://github.com/o/r/pull/1 @ 1111111): approve, merged it (squash)"])
        ids = [i["id"] for i in json.loads(self.cos("queue", "--json").stdout)]
        self.assertNotIn("cos-x:ready:r", ids)
        self.assertNotIn("cos-x:alert:#16", ids)
        r = subprocess.run(["ledger", "decide", "r", "reject", "--id", "cos-x:ready:r", "--kind", "ready",
                            "--reason", "x", "--sha", "1" * 40, "--as", "human"], capture_output=True, text=True,
                           env=dict(self.env, LEDGER_DIR=str(self.ledger)))
        self.assertIn("was decided at this head already", r.stderr)

    def test_a_failed_merge_records_nothing_and_keeps_the_item(self):
        (self.tmp / "merge-fails").write_text("")
        before = len(self.log())
        out = self.decide("cos-x:ready:r", "approve", code=1)
        self.assertIn("https://github.com/o/r/pull/1 was not merged, nothing recorded: head commit does not match", out)
        self.assertEqual(len(self.log()), before)
        self.assertIn("cos-x:ready:r", self.cos("queue").stdout)

    def test_approve_a_stalled_pr_prints_it_and_tells_its_lead(self):
        # s has a pane but no known conversation: its answer waits as an inbox item, and you are told to tell it.
        out = self.decide("cos-x:stalled:s", "approve", "--reason", "ship it", code=1)
        self.assertIn("merge it on GitHub: https://github.com/o/r/pull/3", out)
        self.assertIn("s was not reached (left as inbox item #21, which it reads only when told); tell it yourself: "
                      "approve, reason: ship it", out)
        self.assertNotIn("pr merge", self.read("gh.log"))
        item = self.item(21)
        self.assertEqual((item["to"], item["status"], item["text"]),
                         ("s", "open", "cos decide: the human decided cos-x:stalled:s (your PR https://github.com/o/r/pull/3"
                                       " @ 3333333): approve, the human merges it on GitHub, reason: ship it"))

    def test_an_option_answer_reaches_a_gone_lead_in_its_resume_text(self):
        self.g_record()
        n = self.append(kind="ask", task="g", to="human", text="Which base?", options=["main: the default", "dev"])
        out = self.decide(f"cos-x:ask:#{n}", "approve", "--reason", "main: keep it simple")
        self.assertIn("told g: reopened with it", out)
        self.assertIn(f'g me cos decide: the human decided cos-x:ask:#{n} (your question "Which base?"): '
                      'approve, option "main: the default", reason: keep it simple', self.read("resumed"))
        self.assertEqual(self.sends(), [])

    def test_an_answer_for_a_dash_ask_reaches_a_codex_or_agy_chief(self):
        # Their chief.json names the conversation (the chief's SessionStart hook wrote it): no Claude Code registry.
        pid = os.getpid()
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        for n, harness in ((13, "codex"), (None, "agy")):
            with self.subTest(harness):
                (self.ledger / "chief.json").write_text(json.dumps(
                    {"procs": [{"pid": pid, "start": start, "config": None}], "conv": f"conv-{harness}",
                     "harness": harness, "config": None}))
                (self.tmp / f"who-conv-{harness}").write_text(json.dumps({"person": "me", "sessions": [
                    {"is_me": True, "status": "online", "address": f"me/{harness}-chief@m", "since": 1}]}))
                if harness == "agy":
                    n = self.append(kind="ask", task=None, to="human", text="Which host?", options=[])
                out = self.decide(f"cos-x:ask:#{n}", "approve")
                self.assertIn("told the chief: sent to its session", out)
                self.assertTrue(self.sends()[-1].startswith(f"me/{harness}-chief@m cos decide: the human decided"),
                                self.sends())

    def test_an_answer_for_a_dash_ask_with_no_live_chief_waits_for_the_driver(self):
        out = self.decide("cos-x:ask:#13", "reject", "--reason", "use 9090", code=1)
        self.assertIn("the chief was not reached (left as inbox item #22", out)
        item = self.item(22)
        self.assertEqual((item["task"], item["to"], item["status"]), (None, "driver", "open"))
        self.assertEqual(self.sends(), [])

    def test_an_ask_on_a_request_names_the_request_and_its_answer_reaches_the_chief(self):
        req = "req-20"
        self.append(kind="new", task=req, title="Pick a db", lead=None,
                    fields={"kind": "request", "from": "human", "text": "Pick a db"})
        n = self.append(kind="ask", task=req, to="human", text="Which db?", options=[])
        got = self.cos("queue")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertRegex(got.stdout, rf"cos-x:ask:#{n} +\S+ +{req} +- +Which db\?")
        # No live chief: the answer waits in the request's told item, and a later run delivers it to the chief.
        out = self.decide(f"cos-x:ask:#{n}", "reject", "--reason", "postgres", code=1)
        self.assertIn("the chief was not reached (left as inbox item #24", out)
        self.assertEqual(self.decision(), {"actor": "human", "by": "human", "task": req, "item": f"cos-x:ask:#{n}",
                                           "item_kind": "ask", "verdict": "reject", "reason": "postgres", "sha": "",
                                           "n": n})
        self.assertEqual({k: self.item(24)[k] for k in ("task", "to", "status")},
                         {"task": req, "to": "driver", "status": "open"})
        self.chief()
        self.assertIn("delivered #24 to the chief: sent to its session",
                      self.decide("cos-x:ready:g", "note", "--reason", "later"))
        self.assertEqual(self.sends(), ['me/chief@m cos decide: the human decided cos-x:ask:#21 '
                                        '(your question "Which db?"): reject, reason: postgres'])

    def test_a_decision_on_a_task_with_no_lead_reaches_the_chief(self):
        # The chief's own task (ledger new with no --lead): no lead named after it hears the answer, the chief does.
        self.append(kind="new", task="n", title="Task n", lead=None)
        self.append(kind="set", task="n", fields={"state": "review", "owner": ME})
        n = self.append(kind="ask", task="n", to="human", text="Ship it?", options=[])
        self.chief()
        out = self.decide(f"cos-x:ask:#{n}", "reject", "--reason", "split it")
        self.assertIn("told the chief: sent to its session", out)
        self.assertEqual(self.sends(), [f'me/chief@m cos decide: the human decided cos-x:ask:#{n} '
                                        '(your question "Ship it?"): reject, reason: split it'])

    def test_an_answer_on_a_task_with_no_lead_waits_for_the_chief_then_reaches_it(self):
        self.append(kind="new", task="n", title="Task n", lead=None)
        self.append(kind="set", task="n", fields={"state": "review", "owner": ME})
        n = self.append(kind="ask", task="n", to="human", text="Ship it?", options=[])
        out = self.decide(f"cos-x:ask:#{n}", "reject", "--reason", "split it", code=1)
        self.assertIn("the chief was not reached (left as inbox item #", out)
        self.chief()
        self.assertRegex(self.decide("cos-x:ready:g", "note", "--reason", "later"),
                         r"delivered #\d+ to the chief: sent to its session")
        self.assertEqual(self.sends(), [f'me/chief@m cos decide: the human decided cos-x:ask:#{n} '
                                        '(your question "Ship it?"): reject, reason: split it'])

    def test_an_answer_for_the_chief_still_reaches_the_chief_once_its_task_has_a_lead(self):
        self.append(kind="new", task="n", title="Task n", lead=None)
        self.append(kind="set", task="n", fields={"state": "review", "owner": ME})
        n = self.append(kind="ask", task="n", to="human", text="Ship it?", options=[])
        self.decide(f"cos-x:ask:#{n}", "reject", "--reason", "split it", code=1)
        # The task gets a lead, r's live session, before the retry: the answer was the chief's, and stays so.
        self.append(kind="set", task="n", fields={"lead": "r"})
        self.chief()
        self.assertRegex(self.decide("cos-x:ready:g", "note", "--reason", "later"),
                         r"delivered #\d+ to the chief: sent to its session")
        self.assertEqual(self.sends(), [f'me/chief@m cos decide: the human decided cos-x:ask:#{n} '
                                        '(your question "Ship it?"): reject, reason: split it'])

    def test_a_reject_on_a_task_with_no_lead_tells_the_chief_to_say_the_lesson_on_the_task(self):
        # The chief's ledger name is driver, so $LEDGER_AS in its session names no task: the text names the task.
        self.append(kind="new", task="n", title="Task n", lead=None)
        self.append(kind="set", task="n", fields={"state": "review", "owner": ME, "pr": "https://github.com/o/r/pull/8"})
        self.prs["n"] = pr(8, True, 3600, 3600)
        self.sync()
        self.chief()
        out = self.decide("cos-x:ready:n", "reject", "--reason", "split it")
        self.assertIn("told the chief: sent to its session", out)
        self.assertEqual(self.sends(), ["me/chief@m cos decide: the human decided cos-x:ready:n (your PR "
                                        "https://github.com/o/r/pull/8 @ 8888888): reject, reason: split it; treat it as "
                                        "a review that requested changes: fix what it names, record the correction "
                                        '(ledger say n "lesson: ..."), push once, then end your turn'])

    def test_a_crash_between_record_and_delivery_delivers_once_on_the_next_run(self):
        # An earlier build's heartbeat item for a reject the human told by hand is not ours to send.
        old = self.append(kind="ask", actor="heartbeat", task="s", to="s", text="old reject", options=[],
                          key="decision:cos-x:ready:s#3")
        # What cos decide's record step writes, with the process killed before it sends.
        r = subprocess.run(["ledger", "decide", "r", "approve", "--id", "cos-x:ask:#15", "--kind", "ask", "--answer", "15",
                            "--as", "human", "--tell", "r", "--text", "cos decide: the human decided cos-x:ask:#15: approve"],
                           capture_output=True, text=True, env=dict(self.env, LEDGER_DIR=str(self.ledger)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.sends(), [])
        out = self.decide("cos-x:ready:g", "note", "--reason", "later")
        self.assertIn("delivered #23 to r: sent to its session", out)
        self.decide("cos-x:ready:g", "note", "--reason", "again")
        got = self.cos("queue", "--next", input="q")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(self.sends(), ["me/r@m cos decide: the human decided cos-x:ask:#15: approve"])
        self.assertEqual((self.item(23)["status"], self.item(old)["status"]), ("answered", "open"))

    def test_a_reason_may_start_with_a_dash(self):
        self.decide("cos-x:ask:#15", "reject", "--reason", "--force is wrong here")
        self.assertEqual(self.decision()["reason"], "--force is wrong here")

    def test_reject_reaches_a_live_lead(self):
        out = self.decide("cos-x:ready:r", "reject", "--reason", "split the migration")
        self.assertIn("told r: sent to its session", out)
        self.assertEqual(self.decision()["reason"], "split the migration")
        self.assertEqual(self.sends(), ["me/r@m cos decide: the human decided cos-x:ready:r (your PR https://github.com/o/r/pull/1 "
                                        "@ 1111111): reject, reason: split the migration; treat it as a review that requested "
                                        'changes: fix what it names, record the correction (ledger say r '
                                        '"lesson: ..."), push once, then end your turn'])
        self.assertEqual(self.read("resumed"), "")
        self.assertNotIn("cos-x:ready:r", self.cos("queue").stdout)
        self.assertIn("is not in the queue", self.decide("cos-x:ready:r", "approve", code=1))
        self.prs["r"]["sha"] = "9" * 40
        self.sync()
        self.assertIn("cos-x:ready:r", self.cos("queue").stdout)

    def test_reject_reaches_a_gone_lead_in_its_resume_text(self):
        self.g_record()
        out = self.decide("cos-x:ready:g", "reject", "--reason", "wrong base")
        self.assertIn("told g: reopened with it", out)
        self.assertIn("g me cos decide: the human decided cos-x:ready:g (your PR https://github.com/o/r/pull/2 @ 2222222): "
                      "reject, reason: wrong base; treat it as a review",
                      self.read("resumed"))
        self.assertEqual(self.read("sent"), "")
        # Placed in the playground: a bare resume of a lead launched --with an ended lead would refuse.
        self.assertTrue(self.read("resume-argv").startswith("resume --new-session cos-x-leads --name g "),
                        self.read("resume-argv"))

    def test_reject_never_reopens_a_gone_lead_whose_pr_merged_meanwhile(self):
        self.g_record()  # a known conversation, so only the PR holds it back
        (self.tmp / "pr-merged").touch()
        out = self.decide("cos-x:ready:g", "reject", "--reason", "wrong base")
        self.assertIn("did not tell g: its PR https://github.com/o/r/pull/2 is merged", out)
        self.assertEqual(self.read("resumed"), "")
        self.assertEqual(self.log()[-1]["text"], "not delivered: its PR https://github.com/o/r/pull/2 is merged")

    def g_record(self):
        """g's conversation, as the directory records it."""
        path = self.ledger / "events.jsonl"
        n = len(path.read_text().splitlines())
        with path.open("a") as f:
            f.write(json.dumps({"seq": n + 1, "v": 3, "at": iso(0), "actor": "directory", "kind": "set", "task": "g",
                                "fields": {"lead_conversation": "claude-code:conv-g"}}) + "\n")

    def test_reject_never_reopens_a_gone_lead_that_exited_cleanly(self):
        self.g_record()
        mark = self.tmp / "state/.sessions/ended/claude-code:conv-g"
        mark.parent.mkdir(parents=True)
        mark.write_text("prompt_input_exit")
        out = self.decide("cos-x:ready:g", "reject", "--reason", "wrong base", code=1)
        self.assertIn("g was not reached", out)
        self.assertEqual(self.read("resumed"), "")

    def test_reject_sends_to_a_gone_panes_session_running_elsewhere(self):
        self.g_record()
        (self.tmp / "who-conv-g").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/g@far", "since": 1}]}))
        out = self.decide("cos-x:ready:g", "reject", "--reason", "wrong base")
        self.assertIn("told g: sent to its session", out)
        self.assertEqual(self.read("resumed"), "")
        self.assertTrue(self.read("sent").startswith("me/g@far cos decide"), self.read("sent"))

    def test_reject_never_reopens_a_gone_panes_session_whose_send_elsewhere_failed(self):
        self.g_record()
        (self.tmp / "who-conv-g").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/g@far", "since": 1}]}))
        (self.tmp / "send-fails").touch()
        out = self.decide("cos-x:ready:g", "reject", "--reason", "wrong base", code=1)
        self.assertIn("g was not reached", out)
        self.assertEqual(self.read("resumed"), "")

    def test_reject_with_a_malformed_lead_conversation_leaves_the_lead_an_item(self):
        path = self.ledger / "events.jsonl"
        n = len(path.read_text().splitlines())
        with path.open("a") as f:
            f.write(json.dumps({"seq": n + 1, "v": 3, "at": iso(0), "actor": "directory", "kind": "set", "task": "g",
                                "fields": {"lead_conversation": "not a conversation"}}) + "\n")
        out = self.decide("cos-x:ready:g", "reject", "--reason", "wrong base", code=1)
        self.assertIn("g was not reached (left as inbox item", out)
        self.assertEqual(self.read("resumed"), "")
        item = self.log()[-1]
        self.assertEqual((item["kind"], item["to"]), ("ask", "g"))

    def test_reject_an_unreachable_lead_leaves_an_item_and_fails(self):
        out = self.decide("cos-x:stalled:s", "reject", "--reason", "ping the reviewer", code=1)
        self.assertIn("recorded #20", out)
        self.assertIn("s was not reached (left as inbox item #21, which it reads only when told); "
                      "tell it yourself: reject, reason: ping the reviewer", out)
        item = self.log()[-1]
        self.assertEqual((item["kind"], item["to"], item["task"]), ("ask", "s", "s"))
        self.assertIn("ping the reviewer", item["text"])

    def test_prompt_and_note_only_record(self):
        out = self.decide("cos-x:prompt:p", "approve")
        self.assertIn("answer it in its pane: rex block focus -s s1 -b b-p", out)
        self.assertEqual(self.log()[-1]["kind"], "decision")
        self.decide("cos-x:prompt:p", "reject", "--reason", "a later prompt of p's")
        self.decide("cos-x:ready:r", "note", "--reason", "nice tests")
        self.assertIn("cos-x:ready:r", self.cos("queue").stdout)
        self.decide("cos-x:ask:#13", "note", "--reason", "ask me sooner")
        self.assertEqual([e["kind"] for e in self.log()[-4:]], ["decision"] * 4)
        self.assertEqual(self.read("sent") + self.read("resumed"), "")

    def test_unknown_ids_and_missing_reasons_write_nothing(self):
        before = len(self.log())
        for args, code, want in ((("cos-x:ask:#17", "approve"), 1, "not in the queue"),
                                 (("cos-x:ready:h", "approve"), 1, "merges only when verified"),
                                 (("cos-x:ask:#15@1111111", "--standing"), 2,
                                  "--standing approves a ledger's ready PR"),
                                 (("cos-x:alert:#16", "approve"), 1, "not in the queue"),
                                 (("nope:ready:r", "approve"), 1, "not in the queue"),
                                 (("cos-x:ready:r", "reject"), 2, "needs --reason"),
                                 (("cos-x:ready:r", "note", "--reason", " "), 2, "needs --reason")):
            self.assertIn(want, self.decide(*args, code=code))
        self.assertEqual(len(self.log()), before)

    def test_a_pr_after_another_takes_only_a_standing_approval_and_merges_nothing_now(self):
        item = next(i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:h")
        self.assertEqual((item["after"], item["ask"]), ("r", "merge #4 PR 4 (review APPROVED, checks SUCCESS) after r"))
        got = self.cos("queue", "--next", input="sssssa")  # p, #13, #15, g and r skipped, then h
        self.assertIn(f"after r: #4 merges only when verified: cos decide --standing cos-x:ready:h@{'4' * 40}; nothing "
                      "recorded", got.stdout)
        self.assertNotIn("[y/N]", got.stdout)
        # Each id names the whole head the human saw; h's lead is not reached.
        out = self.decide("--standing", f"cos-x:ready:h@{'4' * 40}", f"cos-x:ready:r@{'1' * 40}", code=1)
        self.assertIn("cos merge-verified merges https://github.com/o/r/pull/4 once verified, at 4444444 or a later "
                      "head", out)
        self.assertIn("h was not reached", out)
        self.assertIn("told r: sent to its session", out)
        self.assertEqual([(e["item"], e["sha"], e.get("standing"), e.get("pr"), e.get("base")) for e in self.log()
                          if e["kind"] == "decision"],
                         [("cos-x:ready:h", "4" * 40, True, "https://github.com/o/r/pull/4", "main"),
                          ("cos-x:ready:r", "1" * 40, True, "https://github.com/o/r/pull/1", "main")])
        self.assertEqual(self.merges(), [])
        self.assertEqual(self.sends(), [
            "me/r@m cos decide: the human decided cos-x:ready:r (your PR https://github.com/o/r/pull/1 @ 1111111): "
            "approve, to merge when verified: cos merges it at this head or one that only merges its base, once its "
            "checks, cos evidence and the cos verify record of its check pass there; a commit of your own ends the "
            "approval"])
        merging = {i["id"] for i in json.loads(self.cos("queue", "--json").stdout) if i.get("merging")}
        self.assertEqual(merging, {"cos-x:ready:h", "cos-x:ready:r"})
        # Lapsed, h is back; once r's PR reads merged, it is after nothing.
        seq = next(e["seq"] for e in self.log() if e["kind"] == "decision")
        self.append(kind="say", task="h", text=f"standing-lapsed:{seq}: its lead committed 9999999")
        self.prs["r"]["state"] = "MERGED"
        self.sync()
        h = [i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:h"]
        self.assertEqual([i["after"] for i in h], [None])

    def test_a_pr_after_another_off_the_merge_list_is_told_to_wait_not_to_take_a_standing_approval(self):
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/other"}))
        self.assertIn("cos decide: cos-x:ready:h waits for r's PR to merge (after=), so it merges once r's PR has: "
                      "approve it then; nothing recorded", self.decide("cos-x:ready:h", "approve", code=1))
        got = self.cos("queue", "--next", input="sssssa")  # p, #13, #15, g and r skipped, then h
        self.assertIn("after r: #4 merges once r's PR has: approve it then; nothing recorded", got.stdout)
        self.assertNotIn("--standing", got.stdout)
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])

    def merging(self):
        """{id: (rank, what it waits on)} of each item cos merge-verified merges, as cos queue --json lists it."""
        return {i["id"]: (i["rank"], i["merging"]) for i in json.loads(self.cos("queue", "--json").stdout)
                if i.get("merging")}

    def test_a_live_standing_approval_lists_its_pr_last_as_merging_when_verified_until_it_lapses(self):
        for sha in ("0" * 40, "1" * 40):  # an older head, as before its lead merged its base, or the head shown
            with self.subTest(sha=sha):
                seq = self.append(kind="decision", actor="human", by="human", via="terminal", task="r",
                                  item="cos-x:ready:r", item_kind="ready", verdict="approve", reason="", sha=sha,
                                  standing=True)
                self.assertEqual(self.merging(), {"cos-x:ready:r": (7, "not judged at 1111111 yet")})
                self.append(kind="say", task="r", text=f"standing-lapsed:{seq}: its lead committed 9999999")
                self.assertEqual(self.merging(), {})
                self.assertIn("cos-x:ready:r", self.cos("queue").stdout)
        # What cos merge-verified last noted it waits on at this head; a note of another head is no word on this one.
        seq = self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                          item_kind="ready", verdict="approve", reason="", sha="0" * 40, standing=True)
        self.append(kind="say", task="r", text=f"standing-waits:{seq}@1111111: GitHub reads it CONFLICTING")
        line, = [x for x in self.cos("queue").stdout.splitlines() if "cos-x:ready:r" in x]
        self.assertEqual(line, " 7. cos-x:ready:r  4h  r  https://github.com/o/r/pull/1  merging when verified: "
                               "waits on GitHub reads it CONFLICTING")
        self.append(kind="say", task="r", text=f"standing-waits:{seq}@0000000: no evidence at 0000000 yet")
        self.assertEqual(self.merging(), {"cos-x:ready:r": (7, "not judged at 1111111 yet")})
        # It takes no approve, nor a second standing one, from cos decide or --next, and the asker never asks it.
        before = len(self.log())
        refused = ("cos decide: cos-x:ready:r is merging when verified (not judged at 1111111 yet), so it takes no "
                   "approve; a reject sends it back; nothing recorded")
        self.assertIn(refused, self.decide("cos-x:ready:r", "approve", code=1))
        self.assertIn(refused, self.decide("--standing", "cos-x:ready:r@1111111", code=1))
        got = self.cos("queue", "--next", input="ssssssaq")  # p, #13, #15, g, h and s skipped, then r
        self.assertIn("7 of 7  cos-x:ready:r", got.stdout)
        self.assertIn("merging when verified: #1 takes no approve; r sends it back; nothing recorded", got.stdout)
        self.assertNotIn("[y/N]", got.stdout)
        self.assertEqual((len(self.log()), self.merges()), (before, []))
        self.assertEqual([q["question"].rsplit(" [cos ", 1)[1] for q in self.live()],
                         ["cos-x:ask:#13]", "cos-x:ask:#15]", "cos-x:ready:g]", "cos-x:ready:h]"])
        # The human's reject sends it back, and ends the approval: at its next head it is a ready PR to decide.
        self.decide("cos-x:ready:r", "reject", "--reason", "not this")
        self.assertNotIn("cos-x:ready:r", self.cos("queue").stdout)
        self.prs["r"]["sha"] = "9" * 40
        self.sync()
        self.assertEqual(self.merging(), {})
        self.assertIn("cos-x:ready:r", self.cos("queue").stdout)
        # Only a decision of the human's makes one: no `ledger set` field does.
        self.append(kind="set", task="g", fields={"standing": "true"})
        self.assertIn("cos-x:ready:g", self.cos("queue").stdout)

    def test_a_lapsed_approval_keeps_its_pr_in_the_queue_with_why_until_the_human_decides_it(self):
        seq = self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                          item_kind="ready", verdict="approve", reason="", sha="0" * 40, standing=True)
        self.append(kind="say", task="r", text=f"standing-lapsed:{seq}: its lead committed 1111111")

        def rows(qid):
            """qid's row in cos queue and the line under it."""
            lines = self.cos("queue").stdout.splitlines()
            n = next(n for n, line in enumerate(lines) if f" {qid} " in line)
            return lines[n].split("  ", 4)[-1], lines[n + 1]
        why = "    approval lapsed: its lead committed 1111111"
        self.assertEqual(rows("cos-x:ready:r"), ("merge #1 PR 1 (review APPROVED, checks SUCCESS)", why))
        # A review thread opened as well: not ready, and flagged, it stays, with why.
        self.prs["r"].update(ready=False, review="REVIEW_REQUIRED", flags=["review-threads"])
        self.sync()
        self.assertEqual(rows("cos-x:stalled:r"), ("not ready: #1 PR 1 (review REVIEW_REQUIRED, checks SUCCESS)", why))
        item = next(i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:stalled:r")
        self.assertEqual(item["lapsed"], "its lead committed 1111111")
        # The human decides it: it leaves the queue, and at its next head, ready again, it is a ready PR with no why.
        self.decide("cos-x:stalled:r", "reject", "--reason", "answer the thread")
        self.assertNotIn("cos-x:stalled:r", self.cos("queue").stdout)
        self.prs["r"].update(sha="9" * 40, ready=True, review="APPROVED", flags=[])
        self.sync()
        self.assertEqual(rows("cos-x:ready:r")[0], "merge #1 PR 1 (review APPROVED, checks SUCCESS)")
        self.assertNotIn("approval lapsed", self.cos("queue").stdout)

    def test_a_pr_after_another_off_the_merge_list_is_left_out_of_the_askers_questions_but_stays_in_cos_queue(self):
        # Off the merge list, h, after r, offers no merge at all: a question of Hold alone, which the dialog refuses.
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/other"}))
        for task, n in (("g", 2), ("r", 1)):
            self.append(kind="set", task=task, fields={"held": str(n) * 40})
        self.assertEqual([q["question"].rsplit(" [cos ", 1)[1] for q in self.live()],
                         ["cos-x:ask:#13]", "cos-x:ask:#15]"])
        self.assertIn("cos-x:ready:h", self.cos("queue").stdout)

    def test_a_pr_whose_tasks_history_cannot_be_read_is_listed_as_stalled_saying_so(self):
        # r's live standing approval is in its history; s's PR, not ready and flagged, is listed only while a lapse in
        # its history says why. Unread, each PR is a stalled row that says so, not merging when verified, nor hidden.
        self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                    item_kind="ready", verdict="approve", reason="", sha="1" * 40, standing=True)
        self.prs["s"]["flags"] = ["review-threads"]
        self.sync()
        rows = {i["id"]: i.get("merging") for i in json.loads(self.cos("queue", "--json").stdout)
                if i["kind"] in ("ready", "stalled")}
        self.assertEqual(rows, {"cos-x:ready:g": None, "cos-x:ready:r": "not judged at 1111111 yet",
                                "cos-x:ready:h": None})
        (self.tmp / "show-fails").touch()
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        unread = {i["id"]: (i["ask"], i.get("merging")) for i in json.loads(r.stdout)
                  if i["kind"] in ("ready", "stalled")}
        self.assertEqual(unread, {
            f"cos-x:stalled:{t}": (f"its history could not be read: #{n} PR {n} (review {review}, checks SUCCESS)",
                                   None)
            for t, n, review in (("r", 1, "APPROVED"), ("g", 2, "APPROVED"), ("s", 3, "REVIEW_REQUIRED"),
                                 ("h", 4, "APPROVED"))})
        self.assertIn("cos queue: cos-x r: its history could not be read; listed as stalled", r.stderr)

    def test_a_decision_before_the_lapse_leaves_the_lapsed_pr_in_the_queue(self):
        # The human rejected r's PR at its head, then approved it standing at an earlier one; that approval lapsed.
        self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                    item_kind="ready", verdict="reject", reason="not yet", sha="1" * 40)
        seq = self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                          item_kind="ready", verdict="approve", reason="", sha="0" * 40, standing=True)
        self.append(kind="say", task="r", text=f"standing-lapsed:{seq}: its lead committed 1111111")
        item = next((i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:r"), {})
        self.assertEqual(item.get("lapsed"), "its lead committed 1111111")
        # A decision after the lapse takes it out, as at any head.
        self.decide("cos-x:ready:r", "reject", "--reason", "fix the thread")
        self.assertNotIn("cos-x:ready:r", self.cos("queue").stdout)

    def test_decide_standing_refuses_inside_an_agent(self):
        before = len(self.log())
        self.env = dict(self.env, CLAUDECODE="1")
        out = self.decide("--standing", "cos-x:ready:g@2222222", code=3)
        self.assertIn("only the human decides, and CLAUDECODE is set", out)
        self.assertEqual(len(self.log()), before)

    def test_decide_standing_approves_only_the_whole_head_the_human_names(self):
        before = len(self.log())
        whole = "cos decide: --standing names the whole head you saw, 40 hex digits: cos-x:ready:g@<sha>"
        for args, code, want in ((("cos-x:ready:g",), 2, "--standing names the head you saw"),
                                 (("cos-x:ready:g", "cos-x:ready:r@1111111", "--sha", "2222222"), 2,
                                  "--standing names the head you saw"),
                                 (("cos-x:ready:g@2222222",), 2, whole),
                                 (("--sha", "2" * 39, "cos-x:ready:g"), 2, whole),
                                 (("cos-x:ready:g@" + "Z" * 40,), 2, whole),
                                 (("cos-x:ready:g@" + "1" * 40,), 1, "head is 2222222 now, not 1111111 as shown")):
            with self.subTest(args=args):
                self.assertIn(want, self.decide("--standing", *args, code=code))
        self.assertEqual(len(self.log()), before)
        self.decide("--standing", "--sha", "2" * 40, "cos-x:ready:g", code=1)  # g's lead is not reached
        e = next(e for e in reversed(self.log()) if e["kind"] == "decision")
        self.assertEqual((e["item"], e["sha"], e["standing"], e["pr"], e["base"]),
                         ("cos-x:ready:g", "2" * 40, True, "https://github.com/o/r/pull/2", "main"))

    def merges(self):
        return [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]

    def test_decide_refuses_inside_an_agent(self):
        # tests/test_human.py runs every marker and parent through the check; one each proves decide and --next run it.
        before, clean = len(self.log()), self.env
        self.env = dict(clean, CLAUDECODE="x")
        out = self.decide("cos-x:ask:#13", "approve", code=3)
        self.assertIn("only the human decides, and CLAUDECODE is set (a Claude Code session); nothing recorded", out)
        self.assertEqual(self.cos("queue", "--json").returncode, 0)
        self.env = clean
        self.assertEqual(len(self.log()), before)
        self.assertEqual(self.read("sent") + self.read("resumed"), "")

    def test_decide_refuses_an_agent_that_unsets_or_empties_its_markers(self):
        before, clean = len(self.log()), self.env
        self.env = dict(clean, FAKE_PS_AGENT="codex", CLAUDECODE="")
        self.assertIn("only the human decides, and codex (pid 4194305) runs it; nothing recorded",
                      self.decide("cos-x:ask:#13", "approve", code=3))
        self.env = dict(clean, FAKE_PS_AGENT="claude")
        got = self.cos("queue", "--next", input="a")
        self.assertEqual(got.returncode, 3, got.stderr)
        self.assertIn("only the human decides, and claude (pid 4194305) runs it", got.stderr)
        self.assertEqual(len(self.log()), before)
        self.assertEqual(self.read("sent") + self.read("resumed"), "")
        self.env = clean
        self.decide("cos-x:ask:#13", "approve", code=1)  # recorded; no live chief to tell
        self.assertEqual(next(e for e in reversed(self.log()) if e["kind"] == "decision")["via"], "terminal")

    def test_next_shows_one_item_applies_a_keystroke_and_advances(self):
        self.chief()
        # p: skipped. #13: Enter has no pick to take, then a approves. #15: Enter takes the recommended option.
        # g: r asks its reason, which goes to g's inbox (no known conversation), and the loop goes on. Then q.
        got = self.cos("queue", "--next", input="/stale\ns\na\nrwrong base\nq")  # a reason typed on p stays with p
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        out = got.stdout
        self.assertIn("1 of 7  cos-x:prompt:p", out)
        self.assertIn("2 of 7  cos-x:ask:#13  ask  3h  task -  PR -\nWhich port?\n8080 is taken\n", out)
        self.assertIn("  1. squash: one commit  (recommended: Enter)\n  2. merge\n", out)
        self.assertIn("told the chief: sent to its session", out)
        self.assertIn("told r: sent to its session", out)
        self.assertIn("reason: ", out)
        self.assertIn("Enter takes the recommended option; this item has none", out)
        self.assertIn("g was not reached (left as inbox item", out)
        self.assertIn("2 of 4  cos-x:ready:r", out)
        decisions = [(e["item"], e["verdict"], e["reason"]) for e in self.log() if e["kind"] == "decision"]
        self.assertEqual(decisions, [("cos-x:ask:#13", "approve", ""), ("cos-x:ask:#15", "approve", "squash"),
                                     ("cos-x:ready:g", "reject", "wrong base")])
        self.assertNotIn("pr merge", self.read("gh.log"))
        # Rerun: it starts at the first open item again, from the ledger alone.
        again = self.cos("queue", "--next", input="q")
        self.assertIn("1 of 4  cos-x:prompt:p", again.stdout)

    def test_next_merges_a_ready_pr_only_after_a_confirm(self):
        got = self.cos("queue", "--next", input="sssany")
        self.assertIn("merge https://github.com/o/r/pull/2? [y/N] ", got.stdout)
        self.assertEqual([c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")], [])
        got = self.cos("queue", "--next", input="sssay")
        self.assertIn("merged https://github.com/o/r/pull/2 at 2222222 (squash)", got.stdout)

    def test_next_refuses_to_merge_a_held_ready_pr(self):
        self.append(kind="set", task="g", fields={"held": "2" * 40})
        got = self.cos("queue", "--next", input="sssaq")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        header, = [line for line in got.stdout.splitlines() if line.startswith("4 of 7  cos-x:ready:g")]
        self.assertTrue(header.endswith("  held"), header)
        self.assertIn("held: #2 waits for its lead's next push; nothing recorded", got.stdout)
        self.assertNotIn("[y/N]", got.stdout)
        self.assertNotIn("pr merge", self.read("gh.log"))
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])

    def test_next_refuses_inside_an_agent(self):
        self.env = dict(self.env, CLAUDECODE="1")
        got = self.cos("queue", "--next", input="a")
        self.assertEqual(got.returncode, 3)
        self.assertIn("only the human decides, and CLAUDECODE is set", got.stderr)
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])

    def serve(self):
        group = reaper.start()
        self.addCleanup(reaper.stop, group)
        server = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
                                   "from cos import cli; sys.exit(cli.main(['queue', '--serve']))"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env,
                                  stdin=subprocess.DEVNULL, process_group=group.pid)
        self.addCleanup(server.stderr.close)
        self.addCleanup(server.stdout.close)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        line = server.stdout.readline()
        self.assertIn("serving http://127.0.0.1:", line)
        url = line.split()[3]
        port, token = int(url.split(":")[2].split("/")[0]), url.split("?t=")[1]
        host = f"127.0.0.1:{port}"

        def call(method, path, headers, body=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            c.request(method, path, body=body, headers=headers)
            r = c.getresponse()
            return r.status, r.read()
        good = {"Host": host, "Origin": f"http://{host}", "Content-Type": "application/json", "X-Cos-Token": token}
        return call, host, port, token, good

    def test_a_task_with_no_lead_is_the_chiefs_on_the_board_never_a_gone_worker(self):
        # The chief's own task (ledger new with no --lead): no pane of its own, so its card's worker is the chief.
        self.append(kind="new", task="n", title="Task n", lead=None)
        self.append(kind="set", task="n", fields={"state": "active", "owner": ME})
        call, host, _, token, _ = self.serve()
        status, items = call("GET", "/items", {"Host": host, "X-Cos-Token": token})
        self.assertEqual(status, 200)
        n = next(c for c in json.loads(items)["board"] if c["id"] == "cos-x:n")
        self.assertEqual((n["worker"], n["next"]), ("chief", "no PR yet"))

    def test_serve_refuses_writes_inside_an_agent(self):
        self.env = dict(self.env, CLAUDECODE="1")
        call, *_, good = self.serve()
        before = len(self.log())
        status, reply = call("POST", "/decide", good, json.dumps({"id": "cos-x:ask:#13", "verdict": "approve", "sha": ""}))
        self.assertEqual(status, 403)
        self.assertIn("only the human decides, and CLAUDECODE is set", json.loads(reply)["message"])
        self.assertEqual(len(self.log()), before)

    def test_serve_refuses_writes_without_token_or_local_origin(self):
        self.chief()
        call, host, port, token, good = self.serve()

        self.assertEqual(call("GET", "/", {"Host": host})[0], 403)
        self.assertEqual(call("GET", f"/?t={token}x", {"Host": host})[0], 403)
        self.assertEqual(call("GET", f"/?t={token}", {"Host": f"evil.example:{port}"})[0], 403)
        status, page = call("GET", f"/?t={token}", {"Host": host})
        self.assertEqual(status, 200)
        self.assertIn(b"prefers-color-scheme: dark", page)
        status, items = call("GET", "/items", {"Host": host, "X-Cos-Token": token})
        self.assertEqual([i["id"] for i in json.loads(items)["items"]][:2], ["cos-x:prompt:p", "cos-x:ask:#13"])
        board = {c["id"]: c for c in json.loads(items)["board"]}
        self.assertEqual(sorted(board), ["cos-x:q", "cos-x:z"])  # every other task is in the queue
        z = board["cos-x:z"]
        self.assertEqual((z["column"], z["next"], z["status"]["status"], z["pr"]),
                         ("done", "merged", "merged", "https://github.com/o/r/pull/5"))
        body = json.dumps({"id": "cos-x:ask:#13", "verdict": "approve", "reason": "", "sha": ""})
        before = len(self.log())
        for bad in ({"X-Cos-Token": ""}, {"X-Cos-Token": token + "x"}, {"Origin": "https://evil.example"},
                    {"Origin": "null"}, {"Host": f"evil.example:{port}"}, {"Content-Type": "text/plain"}):
            self.assertEqual(call("POST", "/decide", {**good, **bad}, body)[0], 403, bad)
        headers = dict(good)
        del headers["Origin"]
        self.assertEqual(call("POST", "/decide", headers, body)[0], 403)
        self.assertEqual(len(self.log()), before)
        status, reply = call("POST", "/decide", good, body)
        self.assertEqual((status, json.loads(reply)["ok"]), (200, True))
        self.assertEqual(self.decision()["item"], "cos-x:ask:#13")
        option = json.dumps({"id": "cos-x:ask:#15", "verdict": "approve", "reason": "squash", "sha": ""})  # what an option button sends
        self.assertEqual(call("POST", "/decide", good, option)[0], 200)
        self.assertEqual(self.item(15)["answer"], "approve: squash")
        self.assertEqual([line.split(" ", 1)[0] for line in self.sends()], ["me/chief@m", "me/r@m"])
        self.assertIn('approve, option "squash: one commit"', self.sends()[1])
        status, reply = call("POST", "/decide", good, body)
        self.assertEqual(status, 409)
        self.assertIn("not in the queue", json.loads(reply)["message"])

    def test_serve_merges_only_the_head_the_page_showed(self):
        call, *_, good = self.serve()
        before = len(self.log())
        moved = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "9" * 40})
        status, reply = call("POST", "/decide", good, moved)  # Restate read a new head after the page loaded
        self.assertEqual(status, 409)
        self.assertIn("head is 1111111 now, not 9999999 as shown; nothing recorded", json.loads(reply)["message"])
        self.assertEqual(len(self.log()), before)
        self.assertNotIn("pr merge", self.read("gh.log"))
        unshown = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": ""})
        self.assertEqual(call("POST", "/decide", good, unshown)[0], 400)
        # The chief's question shows 7 characters of the head; fewer name no head.
        short = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "1" * 6})
        self.assertEqual(call("POST", "/decide", good, short)[0], 409)
        self.assertEqual(len(self.log()), before)
        shown = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "1" * 40})
        self.assertEqual(call("POST", "/decide", good, shown)[0], 200)
        merges = [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge https://github.com/o/r/pull/1 --squash --match-head-commit {'1' * 40}"])

    def test_serve_records_merge_when_verified_at_the_head_shown(self):
        call, *_, good = self.serve()
        body = lambda **f: json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "1" * 40, **f})
        shown = {"pr": "https://github.com/o/r/pull/1", "base": "main"}
        before = len(self.log())
        self.assertEqual(call("POST", "/decide", good, body(standing=1, **shown))[0], 400)
        # The PR, base and whole head the page showed: each must be the item's now.
        for over, status in (({"pr": None}, 400), ({"base": None}, 400), ({"base": "release"}, 409),
                             ({"pr": "https://github.com/o/r/pull/9"}, 409), ({"sha": "1" * 7}, 409)):
            with self.subTest(over=over):
                self.assertEqual(call("POST", "/decide", good, body(standing=True, **dict(shown, **over)))[0], status)
        self.assertEqual(len(self.log()), before)
        self.assertEqual(call("POST", "/decide", good, body(standing=True, **shown))[0], 200)
        e = next(e for e in reversed(self.log()) if e["kind"] == "decision")
        self.assertEqual((e["item"], e["sha"], e["standing"], e["pr"], e["base"]),
                         ("cos-x:ready:r", "1" * 40, True, "https://github.com/o/r/pull/1", "main"))
        self.assertEqual(self.merges(), [])

    def test_serve_offers_merge_when_verified_only_for_a_ready_pr_on_the_merge_list(self):
        call, host, _, token, _ = self.serve()
        verified = lambda: {i["id"]: i["when_verified"] for i in json.loads(
            call("GET", "/items", {"Host": host, "X-Cos-Token": token})[1])["items"]}
        self.assertEqual({k for k, v in verified().items() if v}, {"cos-x:ready:g", "cos-x:ready:r", "cos-x:ready:h"})
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/other"}))
        self.assertEqual({k for k, v in verified().items() if v}, set())
        # The page shows the button only for the item its when_verified names.
        page = call("GET", f"/?t={token}", {"Host": host})[1].decode()
        self.assertIn('button[data-v=standing]").hidden = !(it && it.when_verified', page)

    def asker_env(self):
        """The environment the asker's hooks run in, under claude with no terminal, this test's process standing for
        that claude; its asker.json, unless the test wrote one, records that process (as `cos asker` records it)."""
        record = self.ledger / "asker.json"
        if not record.exists():
            record.write_text(json.dumps({"procs": [{"pid": os.getpid(), "start": ""}], "conv": "asker-s"}))
        return dict(self.env, LEDGER_DIR=str(self.ledger), LEDGER_AS="driver", COS_ROLE="asker", CLAUDECODE="1",
                    FAKE_PS_AGENT="claude", FAKE_PS_AGENT_PID=str(os.getpid()), FAKE_PS_TTY="??")

    def hook(self, event, env=None, **payload):
        """cos claim-hook on one payload of a Claude Code conversation, in env (else the asker's environment): the
        JSON it printed, else None."""
        body = json.dumps({"hook_event_name": event, "session_id": "asker-s", "cwd": str(self.tmp), **payload})
        r = self.cos("claim-hook", "--harness", "claude-code", input=body, env=env or self.asker_env())
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout) if r.stdout else None

    def waited(self):
        """The one question `cos asker --wait` prints in the asker's conversation: the first decision it has not
        asked."""
        r = self.cos("asker", "--wait", env=dict(self.asker_env(), CLAUDE_CODE_SESSION_ID="asker-s"), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        q, = json.loads(r.stdout)
        return q

    def live(self, env=None):
        """Every question of the decisions waiting now, in queue order, as `cos asker --wait` prints them one at a
        time."""
        code = (f"import json, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import review_queue; "
                f"print(json.dumps([q for i in review_queue.waiting({str(self.ledger)!r}, review_queue.restate()) "
                "for q in review_queue.questions([i])]))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env or self.asker_env())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def question(self, qid):
        return next(q for q in self.live() if q["question"].endswith(f"[cos {qid}]"))

    def merges(self):
        return [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]

    def ask(self, event, questions, tid, answers=None, env=None):
        """The asker's AskUserQuestion call tid as Claude Code hands it to a PreToolUse or PostToolUse hook."""
        given = {"questions": questions, **({"answers": answers} if answers else {})}
        done = {"tool_response": {"questions": questions, "answers": answers or {}}} if event == "PostToolUse" else {}
        return self.hook(event, env, tool_name="AskUserQuestion", tool_input=given, tool_use_id=tid, **done)

    def decisions(self):
        return [(e["item"], e["verdict"], e["reason"]) for e in self.log() if e["kind"] == "decision"]

    def test_the_askers_loop_records_the_humans_answers_and_tells_each_asker(self):
        self.chief()
        seen, notes = [], []
        # One decision at a time, each once: the asks, then the ready PRs, as cos queue ranks them (no prompt, since
        # Rex is not read, and no stalled PR). The human's own text, an option's label, no answer, and Hold.
        for n, answer in enumerate(("use 9090", "squash (Recommended)", None, "Hold")):
            q = self.waited()
            seen.append(q["question"].rsplit(" [cos ", 1)[1])
            self.assertIsNone(self.ask("PreToolUse", [q], f"t{n}"))
            said = self.ask("PostToolUse", [q], f"t{n}", {q["question"]: answer} if answer else None)
            notes.append(said["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(seen, ["cos-x:ask:#13]", "cos-x:ask:#15]", "cos-x:ready:g]", "cos-x:ready:r]"])
        # The task-less ask's asker is the chief, another session than this one: it is told over Reason.
        for note, want in zip(notes, (("answered inbox item #13: approve: use 9090", "told the chief: sent to its session"),
                                      ("answered inbox item #15: approve: squash", "told r: sent to its session"),
                                      ("cos-x:ready:g: not answered; nothing recorded",),
                                      ("cos-x:ready:r: held; nothing recorded",))):
            for line in want:
                self.assertIn(line, note)
        self.assertEqual(self.decisions(), [("cos-x:ask:#13", "approve", "use 9090"), ("cos-x:ask:#15", "approve", "squash")])
        self.assertEqual([(e["actor"], e["by"], e["via"]) for e in self.log() if e["kind"] == "decision"],
                         [("human", "human", "dialog")] * 2)
        self.assertEqual(self.sends(), [
            'me/chief@m cos decide: the human decided cos-x:ask:#13 (your question "Which port? 8080 is taken"): '
            'approve, reason: use 9090',
            'me/r@m cos decide: the human decided cos-x:ask:#15 (your question "Squash or merge?"): '
            'approve, option "squash: one commit"'])

    def test_a_dialog_closed_with_no_answer_is_not_asked_again_in_that_conversation(self):
        # Dismissed, a dialog may end with no PostToolUse: a question PreToolUse let through to the human counts as
        # asked, so the loop moves on to the next, and the item waits in cos queue.
        first = self.waited()
        self.assertIsNone(self.ask("PreToolUse", [first], "t0"))
        second = self.waited()
        self.assertNotEqual(second["question"], first["question"])
        # One dialog at a time: the next one the asker opens ends the dismissed one's clearance, so nothing records
        # an answer to it later.
        self.assertIsNone(self.ask("PreToolUse", [second], "t1"))
        self.assertIsNone(self.ask("PostToolUse", [first], "t0", {first["question"]: "use 9090"}))
        self.assertEqual(self.decisions(), [])

    def test_a_question_with_answers_or_not_exactly_as_cos_gave_it_is_denied_and_records_nothing(self):
        qs = self.live()
        # A question cos did not give (another ledger's, a relabelled or swapped option, a multiSelect, one decided
        # meanwhile) never reaches the human.
        foreign = dict(qs[0], question="Which port? [cos cos-y:ask:#1]")
        relabelled = dict(qs[1], options=[dict(o, label=o["label"].replace(" (Recommended)", ""))
                                          for o in qs[1]["options"]])
        swapped = dict(qs[1], options=[dict(qs[1]["options"][0], description=qs[1]["options"][1]["description"]),
                                       dict(qs[1]["options"][1], description=qs[1]["options"][0]["description"])])
        for edited in (qs + [foreign], [qs[0], relabelled], [qs[0], swapped], [dict(qs[0], multiSelect=True)]):
            said = self.ask("PreToolUse", edited, "t0")["hookSpecificOutput"]
            self.assertEqual((said["hookEventName"], said["permissionDecision"]), ("PreToolUse", "deny"))
            self.assertIn("exactly as cos asker --wait gave it", said["permissionDecisionReason"])
        said = self.ask("PreToolUse", qs, "t1", {qs[1]["question"]: "squash (Recommended)"})["hookSpecificOutput"]
        self.assertEqual(said["permissionDecision"], "deny")
        self.assertIn("ask it again without answers", said["permissionDecisionReason"])
        # A denied call's PostToolUse, and one whose PreToolUse never ran, record nothing.
        for tid in ("t0", "t1", "t3"):
            self.assertIsNone(self.ask("PostToolUse", qs, tid, {qs[0]["question"]: "Approve"}))
        self.assertEqual(self.decisions(), [])
        self.decide("cos-x:ask:#15", "approve")
        said = self.ask("PreToolUse", qs[:2], "t2")["hookSpecificOutput"]
        self.assertIn("exactly as cos asker --wait gave it", said["permissionDecisionReason"])
        # A cleared call records once.
        self.assertIsNone(self.ask("PreToolUse", qs[:1], "t4"))
        self.assertIsNotNone(self.ask("PostToolUse", qs[:1], "t4", {qs[0]["question"]: "use 9090"}))
        self.assertIsNone(self.ask("PostToolUse", qs[:1], "t4", {qs[0]["question"]: "use 7070"}))
        self.assertEqual(self.decisions(), [("cos-x:ask:#15", "approve", ""), ("cos-x:ask:#13", "approve", "use 9090")])

    def test_a_dialog_answered_after_its_item_was_decided_elsewhere_records_nothing(self):
        q = self.question("cos-x:ask:#15")
        self.assertIsNone(self.ask("PreToolUse", [q], "t1"))
        self.decide("cos-x:ask:#15", "reject", "--reason", "merge, keep history")
        said = self.ask("PostToolUse", [q], "t1", {q["question"]: "squash (Recommended)"})["hookSpecificOutput"]
        self.assertIn("cos-x:ask:#15 is not in the queue", said["additionalContext"])
        self.assertEqual(self.decisions(), [("cos-x:ask:#15", "reject", "merge, keep history")])

    def test_a_cos_question_outside_the_asker_is_denied_and_records_nothing(self):
        qs = self.live()
        self.chief()
        chief = dict(self.asker_env(), COS_ROLE="chief")
        lead = dict(self.env, LEDGER_DIR=str(self.ledger), LEDGER_AS="r", CLAUDECODE="1")  # a session, no COS_ROLE
        for env in (chief, lead):
            said = self.ask("PreToolUse", qs[:1], "t1", env=env)["hookSpecificOutput"]
            self.assertEqual(said["permissionDecision"], "deny")
            self.assertIn("(cos asker) puts cos's decisions to the human", said["permissionDecisionReason"])
            self.assertIsNone(self.ask("PostToolUse", qs[:1], "t1", {qs[0]["question"]: "Approve"}, env=env))
        # Their own questions, untagged, are not cos's.
        own = [{"question": "Lunch?", "header": "Lunch", "multiSelect": False,
                "options": [{"label": "Yes", "description": ""}, {"label": "No", "description": ""}]}]
        for env in (chief, lead):
            self.assertIsNone(self.ask("PreToolUse", own, "t-own", env=env))
        # The chief's prompt is filed as a request, and no decision is handed to it to ask.
        said = self.hook("UserPromptSubmit", chief, prompt="what needs me?", prompt_id="p1")
        self.assertEqual(said["hookSpecificOutput"]["additionalContext"],
                         "cos: filed req-20; ledger set <task> request=req-20 links the work it starts.")
        self.assertEqual((self.decisions(), self.sends()), ([], []))

    def test_the_merge_question_lists_the_rules_the_heads_brief_check_marks_unasked(self):
        # The brief check's file at the PR head (<worktree>/.cos/brief-check/<head>.md) marks each rule no line of the
        # brief or ticket asks for UNASKED: the question names them before the PR it shows, each id once, the first 3
        # each on one line and cut to 80 characters, a cut one ending in an ellipsis.
        def brief_check(task, head, *rules, names=None):
            wt = self.tmp / f"wt {task}"
            (wt / ".cos/brief-check").mkdir(parents=True, exist_ok=True)
            # The lead's terms, beside its brief as cos start writes them, ask for the brief check's file.
            (self.tmp / f"brief {task}.terms.md").write_text("Then write <worktree>/.cos/brief-check/<SHA>.md.")
            (wt / f".cos/brief-check/{head}.md").write_text("\n".join(
                [f"# sha: {names or head}", "## Rules", *rules, "## Writers", "- R9: bin/x:9 now sets done | UNASKED",
                 "## Deleting paths", "(none)", ""]))
            self.append(kind="set", task=task, fields={"worktree": str(wt), "brief": str(self.tmp / f"brief {task}.md")})
            return wt / f".cos/brief-check/{head}.md"

        def tagged(questions):
            return {q["question"].rsplit(" [cos ", 1)[1]: q["question"] for q in questions}

        brief_check("r", "1" * 40, '- R1: a retry waits 2s | asked by: "retry a 503"',
                    "- R2: a 404 drops the row | UNASKED \r", "- R2: a 404 drops the row | UNASKED")
        g = brief_check("g", "2" * 40, "- R1: one | UNASKED", f"- R2: a retry waits {'x' * 80} | UNASKED",
                        "- R3: three \t spaced | UNASKED", "- R4: four | UNASKED", "- R5: five | UNASKED")
        qs = tagged(self.live())
        self.assertEqual(qs["cos-x:ready:r]"], "Merge #1 PR 1? Adds 1 rule the ticket did not ask for: a 404 drops the "
                                               "row. Its brief check is incomplete, so there may be more. "
                                               f"https://github.com/o/r/pull/1 into main at {'1' * 40}. Type "
                                               "something to send it back to its lead with your words as the reason. "
                                               "[cos cos-x:ready:r]")
        self.assertEqual(qs["cos-x:ready:g]"], "Merge #2 PR 2? Adds 5 rules the ticket did not ask for: one; a retry "
                                               f"waits {'x' * 65}…; three spaced (+2 more in the PR body). "
                                               f"https://github.com/o/r/pull/2 into main at {'2' * 40}. Type "
                                               "something to send it back to its lead with your words as the reason. "
                                               "[cos cos-x:ready:g]")
        # The lead's terms ask for brief checks, but none names this head: one names an earlier head, or none was
        # written yet, not even its folder.
        brief_check("r", "1" * 40, "- R2: a 404 drops the row | UNASKED", names="3" * 40)
        shutil.rmtree(g.parent)
        qs = tagged(self.live())
        for task, n in (("r", 1), ("g", 2)):
            self.assertEqual(qs[f"cos-x:ready:{task}]"], f"Merge #{n} PR {n}? No brief check names this head's rules. "
                                                         f"https://github.com/o/r/pull/{n} into main at {str(n) * 40}. "
                                                         "Type something to send it back to its lead with your words "
                                                         f"as the reason. [cos cos-x:ready:{task}]")

    def test_an_untagged_question_in_the_asker_is_denied_and_handed_again(self):
        # Its tag dropped, the human's answer would record nothing, so the human never sees it.
        q = self.waited()
        untagged = [dict(q, question=q["question"].rsplit(" [cos ", 1)[0])]
        self.assertEqual(self.ask("PreToolUse", untagged, "t1"), {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": "the asker asks only the questions cos asker --wait prints, exactly as printed"}})
        self.assertIsNone(self.ask("PostToolUse", untagged, "t1", {untagged[0]["question"]: "use 9090"}))
        self.assertEqual((self.decisions(), self.waited()), ([], q))

    def test_the_askers_bash_never_runs_a_decide(self):
        # Its tool shells run under the asker, where ledger decide --dialog looks for the asker's hooks.
        for command in ("ledger decide cos-x:ask:#15 approve --dialog t1", "cos decide cos-x:ask:#15 approve",
                        "cd /tmp && cos ledger decide cos-x:ask:#15 approve --dialog t1"):
            said = self.hook("PreToolUse", tool_name="Bash", tool_input={"command": command})["hookSpecificOutput"]
            self.assertEqual(said["permissionDecision"], "deny", command)
            self.assertIn("the asker never records a decision", said["permissionDecisionReason"])
        self.assertIsNone(self.hook("PreToolUse", tool_name="Bash", tool_input={"command": "cos asker --wait"}))
        # Elsewhere the human check refuses it: this hook leaves it be.
        chief = dict(self.asker_env(), COS_ROLE="chief")
        self.assertIsNone(self.hook("PreToolUse", chief, tool_name="Bash",
                                    tool_input={"command": "ledger decide cos-x:ask:#15 approve"}))

    def test_the_askers_merge_question_merges_at_the_head_shown_holds_or_sends_back(self):
        g, r = self.question("cos-x:ready:g"), self.question("cos-x:ready:r")
        self.assertIsNone(self.ask("PreToolUse", [g, r], "t1"))
        self.prs["r"]["sha"] = "9" * 40  # r's lead pushed while the human read the question
        self.sync()
        said = self.ask("PostToolUse", [g, r], "t1", {g["question"]: "Merge #2 @2222222",
                                                      r["question"]: "Merge #1 @1111111"})["hookSpecificOutput"]
        self.assertIn("merged https://github.com/o/r/pull/2 at 2222222 (squash)", said["additionalContext"])
        self.assertIn("cos decide: cos-x:ready:r: the head is 9999999 now, not 1111111 as shown; nothing recorded",
                      said["additionalContext"])
        merged = [f"pr merge https://github.com/o/r/pull/2 --squash --match-head-commit {'2' * 40}"]
        self.assertEqual(self.merges(), merged)
        self.assertEqual(self.decisions(), [("cos-x:ready:g", "approve", "")])
        # Asked again at its new head: Hold records nothing, and the human's own text sends it back.
        r = self.question("cos-x:ready:r")
        self.assertEqual([o["label"] for o in r["options"]],
                         ["Merge #1 @9999999", "Merge when verified @9999999", "Hold"])
        self.assertIsNone(self.ask("PreToolUse", [r], "t2"))
        said = self.ask("PostToolUse", [r], "t2", {r["question"]: "Hold"})
        self.assertIn("cos-x:ready:r: held; nothing recorded", said["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.ask("PreToolUse", [r], "t3"))
        self.ask("PostToolUse", [r], "t3", {r["question"]: "split the migration first"})
        self.assertEqual(self.decisions(), [("cos-x:ready:g", "approve", ""),
                                            ("cos-x:ready:r", "reject", "split the migration first")])
        self.assertIn("reject, reason: split the migration first; treat it as a review", self.sends()[-1])
        self.assertEqual(self.merges(), merged)

    def test_the_askers_merge_when_verified_records_nothing_once_the_base_it_showed_changed(self):
        g = self.question("cos-x:ready:g")
        self.assertIn(f" https://github.com/o/r/pull/2 into main at {'2' * 40}. ", g["question"])
        self.assertIsNone(self.ask("PreToolUse", [g], "t1"))
        self.prs["g"]["base"] = "release"  # retargeted while the human read the question
        self.sync()
        said = self.ask("PostToolUse", [g], "t1", {g["question"]: "Merge when verified @2222222"})
        self.assertIn("cos decide: cos-x:ready:g: its base is release now, not main as shown; nothing recorded",
                      said["hookSpecificOutput"]["additionalContext"])
        self.assertEqual((self.decisions(), self.merges()), ([], []))

    def test_the_askers_merge_records_nothing_once_github_reads_another_base_or_head(self):
        # Retargeted, or pushed, on GitHub before Restate read it: GitHub, read right before the merge, refuses it.
        g = self.question("cos-x:ready:g")
        for tid, base, sha, why in (
                ("t1", "release", "2" * 40, "its base is release on GitHub, not main as shown"),
                ("t2", "main", "9" * 40, f"its head is {'9' * 40} on GitHub, not {'2' * 40} as shown")):
            with self.subTest(why=why):
                self.on_github(2, base, sha)
                self.assertIsNone(self.ask("PreToolUse", [g], tid))
                said = self.ask("PostToolUse", [g], tid, {g["question"]: "Merge #2 @2222222"})
                self.assertIn(f"cos decide: https://github.com/o/r/pull/2 was not merged, nothing recorded: {why}",
                              said["hookSpecificOutput"]["additionalContext"])
                self.assertEqual((self.merges(), self.decisions()), ([], []))

    def test_the_askers_merge_when_verified_records_a_standing_approval_at_the_head_shown(self):
        g = self.question("cos-x:ready:g")
        self.assertEqual([o["label"] for o in g["options"]],
                         ["Merge #2 @2222222", "Merge when verified @2222222", "Hold"])
        self.assertIsNone(self.ask("PreToolUse", [g], "t1"))
        said = self.ask("PostToolUse", [g], "t1", {g["question"]: "Merge when verified @2222222"})
        self.assertIn("cos merge-verified merges https://github.com/o/r/pull/2 once verified",
                      said["hookSpecificOutput"]["additionalContext"])
        e = next(e for e in self.log() if e["kind"] == "decision")
        self.assertEqual((e["item"], e["verdict"], e["sha"], e["standing"], e["pr"], e["base"], e["via"]),
                         ("cos-x:ready:g", "approve", "2" * 40, True, "https://github.com/o/r/pull/2", "main",
                          "dialog"))
        self.assertEqual(self.merges(), [])

    def test_a_pr_off_the_merge_list_is_offered_no_merge_when_verified_and_the_ledger_refuses_one(self):
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/other, corgea/r"}))
        g = self.question("cos-x:ready:g")
        self.assertEqual([o["label"] for o in g["options"]], ["Merge #2 @2222222", "Hold"])
        before = len(self.log())
        out = self.decide("--standing", f"cos-x:ready:g@{'2' * 40}", code=1)
        self.assertIn("o/r is not on this machine's merge list", out)
        self.assertEqual((len(self.log()), self.merges()), (before, []))
        # A standing approval recorded while o/r was listed makes nothing merging once it is not.
        self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                    item_kind="ready", verdict="approve", reason="", sha="1" * 40, standing=True)
        self.assertEqual(self.merging(), {})

    def test_a_merge_the_ledger_refuses_is_refused_before_it_merges(self):
        g = self.question("cos-x:ready:g")
        # Every other decision asked already: only g can be handed again.
        for n, q in enumerate(q for q in self.live() if q != g):
            self.assertIsNone(self.ask("PreToolUse", [q], f"t0-{n}"))
        self.assertIsNone(self.ask("PreToolUse", [g], "t1"))
        # Its state names no ids for the call, so ledger decide --dialog refuses the record.
        state = next((self.ledger / "asks").glob("*.json"))
        state.write_text(json.dumps(dict(json.loads(state.read_text()), ids={})))
        said = self.ask("PostToolUse", [g], "t1", {g["question"]: "Merge #2 @2222222"})
        self.assertIn("cos decide: https://github.com/o/r/pull/2 was not merged, nothing recorded: ledger: Only the human "
                      "decides", said["hookSpecificOutput"]["additionalContext"])
        self.assertEqual((self.merges(), self.decisions()), ([], []))
        # Its answer recorded nothing: it is asked again, as it still waits.
        self.assertEqual(self.waited(), g)

    def test_two_runs_of_the_answer_hook_at_once_on_one_call_record_it_once(self):
        # cos's hook installed twice: two PostToolUse runs on one call at once. Both wait on the call's state lock,
        # held here until each has reached it; one records the answer, the other says and records nothing, and the
        # call ends neither cleared nor answering.
        q = self.question("cos-x:ask:#13")
        self.assertIsNone(self.ask("PreToolUse", [q], "t1"))
        answers = {q["question"]: "use 9090"}
        body = self.tmp / "post.json"
        body.write_text(json.dumps({"hook_event_name": "PostToolUse", "session_id": "asker-s", "cwd": str(self.tmp),
                                    "tool_name": "AskUserQuestion", "tool_use_id": "t1",
                                    "tool_input": {"questions": [q], "answers": answers},
                                    "tool_response": {"questions": [q], "answers": answers}}))
        # Each run notes every lock it takes, before it waits on it.
        waits = self.tmp / "waits"
        code = (f"import fcntl, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import claim\n"
                "take = fcntl.flock\n"
                "def flock(f, op):\n"
                f"    open({str(waits)!r}, 'a').write('wait\\n')\n"
                "    take(f, op)\n"
                "fcntl.flock = flock\n"
                "claim.main('claude-code')")
        state = self.ledger / "asks/asker-s.json"
        with open(state.with_name("asker-s.json.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            runs = []
            for _ in range(2):
                with body.open() as given:
                    run = subprocess.Popen([sys.executable, "-c", code], stdin=given, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, text=True, env=self.asker_env())
                self.addCleanup(lambda run=run: run.poll() is None and run.kill())
                runs.append(run)
            deadline = time.monotonic() + 60
            while (not waits.exists() or len(waits.read_text().splitlines()) < 2) and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual([run.poll() for run in runs], [None, None])
        said = sorted(run.communicate(timeout=60) for run in runs)
        self.assertEqual([err for _, err in said], ["", ""])
        self.assertEqual(said[0][0], "")
        self.assertIn("answered inbox item #13: approve: use 9090",
                      json.loads(said[1][0])["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.decisions(), [("cos-x:ask:#13", "approve", "use 9090")])
        got = json.loads(state.read_text())
        self.assertEqual((got["cleared"], got["answering"]), ([], []))

    def test_an_asker_whose_conversation_changed_records_under_its_new_one(self):
        # /clear in the asker's pane: the same process, a new conversation. Its next cleared question moves
        # asker.json to that conversation, so the answer records.
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": os.getpid(), "start": ""}],
                                                            "conv": "asker-old"}))
        q = self.question("cos-x:ask:#13")
        self.assertIsNone(self.ask("PreToolUse", [q], "t1"))
        self.ask("PostToolUse", [q], "t1", {q["question"]: "use 9090"})
        self.assertEqual(self.decisions(), [("cos-x:ask:#13", "approve", "use 9090")])
        self.assertEqual(json.loads((self.ledger / "asker.json").read_text())["conv"], "asker-s")

    def test_a_question_outside_the_recorded_asker_is_denied_and_moves_no_record(self):
        # Its answer could not record: another asker's record, a claude nested in the asker (its own session, not the
        # asker's), or a process table ps cannot read. The record keeps its conversation.
        q, nested, broken = self.question("cos-x:ask:#13"), self.tmp / "nested", self.tmp / "broken"
        for folder, table in ((nested, 'echo "$PPID 4194307 ?? /usr/bin/python3"\n'
                                       'echo "4194307 $FAKE_PS_AGENT_PID ?? /usr/local/bin/claude"\n'
                                       'echo "$FAKE_PS_AGENT_PID 1 ?? /usr/local/bin/claude"'), (broken, "exit 1")):
            folder.mkdir()
            stub(folder, "ps", f'[ "$*" = "-A -o pid=,ppid=,tty=,comm=" ] || exec /bin/ps "$@"\n{table}')
        mine = {"procs": [{"pid": os.getpid(), "start": ""}], "conv": "asker-old"}
        for n, (rec, ps) in enumerate(((dict(mine, procs=[{"pid": 4194306, "start": ""}]), None), (mine, nested),
                                       (mine, broken))):
            (self.ledger / "asker.json").write_text(json.dumps(rec))
            env = self.asker_env() if ps is None else dict(self.asker_env(), PATH=f"{ps}:{self.env['PATH']}")
            said = self.ask("PreToolUse", [q], f"t{n}", env=env)["hookSpecificOutput"]
            self.assertEqual(said["permissionDecision"], "deny", ps)
            self.assertIn("not the ledger's recorded asker", said["permissionDecisionReason"])
            self.assertEqual(json.loads((self.ledger / "asker.json").read_text()), rec)
            self.assertIsNone(self.ask("PostToolUse", [q], f"t{n}", {q["question"]: "use 9090"}, env=env))
        self.assertEqual(self.decisions(), [])

    def test_a_hook_waits_for_a_new_askers_record_and_leaves_it(self):
        # cos asker writes asker.json under asker.json.lock: a hook that reads it meanwhile waits for the new asker's
        # record, so it never writes the old asker back over it.
        q = self.question("cos-x:ask:#13")
        body = json.dumps({"hook_event_name": "PreToolUse", "session_id": "asker-s", "cwd": str(self.tmp),
                           "tool_name": "AskUserQuestion", "tool_input": {"questions": [q]}, "tool_use_id": "t1"})
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main(['claim-hook']))"
        env, new = self.asker_env(), {"procs": [{"pid": 4194306, "start": "x"}], "conv": "asker-new"}
        with open(self.ledger / "asker.json.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            hook = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, env=env)
            self.addCleanup(lambda: hook.poll() is None and hook.kill())
            with self.assertRaises(subprocess.TimeoutExpired):
                hook.communicate(body, timeout=2)
            (self.ledger / "asker.json").write_text(json.dumps(new))
        out, err = hook.communicate(timeout=60)
        self.assertEqual((hook.returncode, err), (0, ""))
        said = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(said["permissionDecision"], "deny")
        self.assertEqual(json.loads((self.ledger / "asker.json").read_text()), new)

    def test_a_question_the_hook_cannot_check_is_denied_and_records_nothing(self):
        # asker.json.lock read-only, so the check that the hook runs in the recorded asker raises: let through, the
        # dialog's answer could not record.
        q, env, lock = self.question("cos-x:ask:#13"), self.asker_env(), self.ledger / "asker.json.lock"
        lock.touch()
        lock.chmod(0o444)
        self.addCleanup(lock.chmod, 0o644)
        said = self.ask("PreToolUse", [q], "t1", env=env)
        self.assertIsNotNone(said, "let through")
        said = said["hookSpecificOutput"]
        self.assertEqual(said["permissionDecision"], "deny")
        why = said["permissionDecisionReason"]
        self.assertTrue(why.startswith("cos: cannot check this question (PermissionError: ")
                        and why.endswith("); nothing recorded"), why)
        self.assertIsNone(self.ask("PostToolUse", [q], "t1", {q["question"]: "use 9090"}, env=env))
        self.assertEqual(self.decisions(), [])

    def test_the_next_question_ends_what_a_killed_answer_hook_left_answering(self):
        # A PostToolUse killed mid-record leaves its call answering. The model runs no tool during one, so at the next
        # PreToolUse none runs: that call alone is cleared, and none answering.
        first, second = self.question("cos-x:ask:#13"), self.question("cos-x:ask:#15")
        self.assertIsNone(self.ask("PreToolUse", [first], "t1"))
        state = self.ledger / "asks/asker-s.json"
        state.write_text(json.dumps(dict(json.loads(state.read_text()), answering=["t1"])))  # killed mid-record
        self.assertIsNone(self.ask("PreToolUse", [second], "t2"))
        got = json.loads(state.read_text())
        self.assertEqual((got["cleared"], got["answering"]), (["t2"], []))

    def test_a_ledger_whose_name_has_a_space_records_the_humans_answer(self):
        # LEDGER_DIR may name any folder, and the tag's id starts with the ledger's name.
        self.ledger = self.ledger.rename(self.ledger.with_name("team x"))
        q = self.waited()
        self.assertTrue(q["question"].endswith(" [cos team x:ask:#13]"), q["question"])
        self.assertIsNone(self.ask("PreToolUse", [q], "t1"))
        self.ask("PostToolUse", [q], "t1", {q["question"]: "use 9090"})
        self.assertEqual([(e["item"], e["verdict"], e["via"]) for e in self.log() if e["kind"] == "decision"],
                         [("team x:ask:#13", "approve", "dialog")])

    def test_a_question_whose_text_holds_an_open_cos_tag_records_the_humans_answer(self):
        # The id is the last [cos <id>]'s, whatever the text before it holds, and a bracket in the ledger's name too.
        self.ledger = self.ledger.rename(self.ledger.with_name("a[b"))
        n = self.append(kind="ask", task=None, to="human", text="Keep the [cos prefix in tags?", options=[])
        q = self.question(f"a[b:ask:#{n}")
        self.assertIsNone(self.ask("PreToolUse", [q], "t1"))
        self.ask("PostToolUse", [q], "t1", {q["question"]: "yes"})
        self.assertEqual([(e["item"], e["verdict"], e["reason"], e["via"]) for e in self.log() if e["kind"] == "decision"],
                         [(f"a[b:ask:#{n}", "approve", "yes", "dialog")])

    def test_a_decision_that_left_the_queue_and_came_back_is_handed_again_by_the_wait_running(self):
        # Every decision asked, r held by the human. The chief holds r, so it leaves the queue, then releases it at
        # the same head: the wait that ran all along hands it again.
        r = self.question("cos-x:ready:r")
        for n, q in enumerate(q for q in self.live() if q != r):
            self.assertIsNone(self.ask("PreToolUse", [q], f"t0-{n}"))
        self.assertIsNone(self.ask("PreToolUse", [r], "t1"))
        self.ask("PostToolUse", [r], "t1", {r["question"]: "Hold"})
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker; asker.TICK_S = 0.05; "
                "sys.exit(asker.main(['--wait']))")
        waiting = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, env=dict(self.asker_env(), CLAUDE_CODE_SESSION_ID="asker-s"))
        self.addCleanup(lambda: waiting.poll() is None and waiting.kill())
        self.append(kind="set", task="r", fields={"held": "1" * 40})
        # Released once the wait has read r gone: it no longer counts r as asked.
        state, deadline = self.ledger / "asks/asker-s.json", time.monotonic() + 10
        while r in json.loads(state.read_text())["asked"] and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertIsNone(waiting.poll())
        self.append(kind="set", task="r", fields={"held": ""})
        out, err = waiting.communicate(timeout=20)
        self.assertEqual((waiting.returncode, err), (0, ""))
        self.assertEqual(json.loads(out), [r])

    def test_past_100_asked_each_waiting_question_is_handed_before_any_again(self):
        # asked keeps each question that still waits, however many, and drops one that no longer does; a pass with
        # Restate down, which reads no ready PR, drops none.
        for n in range(100):
            self.append(kind="ask", task=None, to="human", text=f"Question {n}?", options=[])
        live = self.live()
        ask15, last = self.question("cos-x:ask:#15"), live[101]
        self.assertEqual((len(live), last["question"]), (105, "Question 99? [cos cos-x:ask:#119]"))
        gone = dict(ask15, question="Decided meanwhile? [cos cos-x:ask:#1]")
        state = self.ledger / "asks/asker-s.json"
        state.parent.mkdir()
        state.write_text(json.dumps({"cleared": [], "answering": [], "ids": {},
                                     "asked": [gone] + [q for q in live if q not in (ask15, last)]}))
        self.assertIsNone(self.ask("PreToolUse", [ask15], "t1"))
        self.assertNotIn(gone, json.loads(state.read_text())["asked"])
        self.assertEqual(self.waited(), last)
        down = dict(self.asker_env(), COS_RESTATE_ADMIN="http://127.0.0.1:9")
        self.assertIsNone(self.ask("PreToolUse", [last], "t2", env=down))
        code = (f"import json, os, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker, review_queue; "
                "print(json.dumps(asker.unasked(os.environ['LEDGER_DIR'], 'claude-code:asker-s', review_queue.restate())))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.asker_env())
        self.assertEqual((r.returncode, r.stdout), (0, "[]\n"), r.stderr)

    def test_an_answer_whose_record_raises_is_said_and_asked_again(self):
        q = self.waited()
        qid = q["question"].rsplit(" [cos ", 1)[1].rstrip("]")
        self.assertIsNone(self.ask("PreToolUse", [q], "t1"))
        # The state folder unlistable while the hook records: reading the queue raises PermissionError.
        state = self.ledger.parent
        state.chmod(0o300)
        try:
            said = self.ask("PostToolUse", [q], "t1", {q["question"]: "use 9090"})["hookSpecificOutput"]
        finally:
            state.chmod(0o755)
        note = said["additionalContext"]
        self.assertTrue(note.startswith(f"cos: {qid}: PermissionError: ")
                        and note.endswith("; asked again while it still waits"), note)
        self.assertEqual(self.decisions(), [])
        self.assertEqual(self.waited(), q)

    def test_a_merge_the_chief_held_while_the_human_read_it_is_refused(self):
        r = self.question("cos-x:ready:r")
        self.assertIsNone(self.ask("PreToolUse", [r], "t1"))
        self.append(kind="set", task="r", fields={"held": "1" * 40})
        said = self.ask("PostToolUse", [r], "t1", {r["question"]: "Merge #1 @1111111"})["hookSpecificOutput"]
        self.assertIn("cos-x:ready:r: its chief sent it back (held); nothing recorded", said["additionalContext"])
        self.assertEqual((self.merges(), self.decisions()), ([], []))

    def test_a_dialog_on_a_pr_its_task_left_at_the_same_head_records_nothing(self):
        # Off the merge list too, a ready PR's question shows its PR, base and whole head. r and g move to new PRs
        # at the same heads while the human reads the dialog: neither its merge nor its send-back reaches them.
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/other"}))
        g, r = self.question("cos-x:ready:g"), self.question("cos-x:ready:r")
        self.assertIsNone(self.ask("PreToolUse", [g, r], "t1"))
        for task, n, sha in (("g", 7, "2"), ("r", 6, "1")):
            self.append(kind="set", task=task, fields={"pr": f"https://github.com/o/r/pull/{n}"})
            self.prs[f"{task}{n}"] = dict(pr(n, True, 3600, 4 * 3600), sha=sha * 40)
        self.sync()
        said = self.ask("PostToolUse", [g, r], "t1", {g["question"]: "split it", r["question"]: "Merge #1 @1111111"})
        self.assertEqual((self.merges(), self.decisions()), ([], []))
        for task, now, was in (("g", 7, 2), ("r", 6, 1)):
            self.assertIn(f"cos decide: cos-x:ready:{task}: its PR is https://github.com/o/r/pull/{now} now, not "
                          f"https://github.com/o/r/pull/{was} as shown; nothing recorded",
                          said["hookSpecificOutput"]["additionalContext"])
        # Asked again on its new PR, the same head merges it.
        r = self.question("cos-x:ready:r")
        self.assertIsNone(self.ask("PreToolUse", [r], "t2"))
        self.ask("PostToolUse", [r], "t2", {r["question"]: "Merge #6 @1111111"})
        self.assertEqual(self.merges(), [f"pr merge https://github.com/o/r/pull/6 --squash --match-head-commit {'1' * 40}"])

    def test_a_dialogs_send_back_of_a_pr_approved_elsewhere_to_merge_when_verified_records_nothing(self):
        # Approved to merge when verified in a terminal while its dialog stayed open, g is no question the asker
        # asks: the dialog's own text no longer sends it back, which would end that approval.
        g = self.question("cos-x:ready:g")
        self.assertIsNone(self.ask("PreToolUse", [g], "t1"))
        self.append(kind="decision", actor="human", by="human", via="terminal", task="g", item="cos-x:ready:g",
                    item_kind="ready", verdict="approve", reason="", sha="2" * 40, standing=True)
        self.assertEqual(list(self.merging()), ["cos-x:ready:g"])
        said = self.ask("PostToolUse", [g], "t1", {g["question"]: "Please split the change"})
        self.assertEqual(self.decisions(), [("cos-x:ready:g", "approve", "")])
        self.assertIn("cos: cos-x:ready:g is no question the asker asks now (merging when verified: not judged at "
                      "2222222 yet); nothing recorded", said["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(list(self.merging()), ["cos-x:ready:g"])

    def test_a_failed_ledger_read_keeps_what_the_asker_asked(self):
        # One `ledger board` read fails while Restate is up: the wait keeps every question asked, so once the ledger
        # reads again it hands the next decision, not the first again.
        first = self.waited()
        self.assertIsNone(self.ask("PreToolUse", [first], "t1"))
        (self.tmp / "board-fails").touch()
        code = (f"import json, os, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker, review_queue; "
                "print(json.dumps(asker.unasked(os.environ['LEDGER_DIR'], 'claude-code:asker-s', review_queue.restate())))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.asker_env())
        self.assertEqual((r.returncode, r.stdout), (0, "[]\n"), r.stderr)
        self.assertFalse((self.tmp / "board-fails").exists(), "the read failed")
        self.assertNotEqual(self.waited(), first)

    def test_with_restate_down_the_asker_is_handed_the_asks_alone(self):
        env = dict(self.asker_env(), COS_RESTATE_ADMIN="http://127.0.0.1:9")
        self.assertEqual([q["question"].rsplit(" [cos ", 1)[1] for q in self.live(env)],
                         ["cos-x:ask:#13]", "cos-x:ask:#15]"])


class Questions(unittest.TestCase):
    def test_each_item_is_one_question_its_id_tagged_its_options_the_choices(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue

        def ask(n, *options):
            return {"id": f"cos-x:ask:#{n}", "kind": "ask", "ask": "Which? Pick.", "text": "Which?\nPick.",
                    "options": list(options)}
        ready = {"id": "cos-x:ready:r", "kind": "ready", "pr": "https://github.com/o/r/pull/1", "sha": "1" * 40,
                 "title": "Add x", "task": "r", "base": "main"}
        got = review_queue.questions([ask(1), ask(2, "deploy: run it now"),
                                      ask(3, "a: one", "b", "c: three", "d: four", "e: five", "f"), ready, ask(5)])
        # A PR after another's offers no merge now: only a standing approval, which merges it once that one has.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/r"}))
        after, = review_queue.questions([dict(ready, after="g", repo="o/r", dir=str(tmp / "cos-x"))])
        # Its text shows what a Merge when verified approves, whole: the PR, its base and its head.
        self.assertEqual(after["question"], "Merge #1 Add x? It waits for g's PR to merge first. "
                                            f"https://github.com/o/r/pull/1 into main at {'1' * 40}. Type something "
                                            "to send it back to its lead with your words as the reason. "
                                            "[cos cos-x:ready:r]")
        self.assertEqual([o["label"] for o in after["options"]], ["Merge when verified @1111111", "Hold"])
        self.assertEqual(review_queue.MERGE.fullmatch("Merge when verified @1111111")[1], "1111111")
        # Merge when verified only for a ledger's PR whose repo the list beside the ledger names.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "machine.json").write_text(json.dumps({"reason": "m", "merge_repos": "o/r"}))
        for item, labels in ((dict(ready, repo="o/r"), ["Merge #1 @1111111", "Merge when verified @1111111", "Hold"]),
                             (dict(ready, repo="o/x"), ["Merge #1 @1111111", "Hold"])):
            q, = review_queue.questions([dict(item, dir=str(tmp / "cos-x"))])
            self.assertEqual([o["label"] for o in q["options"]], labels)
        self.assertEqual([q["question"] for q in got], [
            "Which?\nPick. [cos cos-x:ask:#1]", "Which?\nPick. [cos cos-x:ask:#2]",
            "Which?\nPick.\nOther options: e: five; f [cos cos-x:ask:#3]",
            f"Merge #1 Add x? https://github.com/o/r/pull/1 into main at {'1' * 40}. Type something to send it back to "
            "its lead with your words as the reason. [cos cos-x:ready:r]"])
        self.assertEqual([[o["label"] for o in q["options"]] for q in got],
                         [["Approve", "Reject"], ["deploy (Recommended)", "Reject"],
                          ["a (Recommended)", "b", "c", "d"],
                          ["Merge #1 @1111111", "Hold"]])  # no ledger beside it, so on no merge list
        self.assertEqual(got[1]["options"][0]["description"], "run it now")
        self.assertEqual([o["description"] for o in got[2]["options"]], ["one", "", "three", "four"])
        self.assertEqual([(q["header"], q["multiSelect"]) for q in got], [("Decision", False)] * 3 + [("Merge", False)])
        # A repeated option id shows its whole option, so labels stay unique.
        dup, = review_queue.questions([ask(6, "a: one", "a: two")])
        self.assertEqual([o["label"] for o in dup["options"]], ["a (Recommended)", "a: two"])
        # Picking it decides it, not the first option with its id: its reason is the whole option.
        item = ask(6, "a: one", "a: two")
        for label, want in (("a: two", 'option "a: two"'), ("a (Recommended)", 'option "a: one"')):
            _, _, verdict, reason = next(c for c in review_queue.choices(item) if c[0] == label)
            self.assertIn(want, review_queue.answer(item, verdict, reason, None)[1])

    def test_a_ready_pr_whose_heads_brief_check_marks_no_rule_unasked_adds_nothing_to_its_question(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        ready = {"id": "cos-x:ready:r", "kind": "ready", "pr": "https://github.com/o/r/pull/1", "sha": "1" * 40,
                 "title": "Add x", "task": "r", "base": "main"}
        want = (f"Merge #1 Add x? https://github.com/o/r/pull/1 into main at {'1' * 40}. Type something to send it back "
                "to its lead with your words as the reason. [cos cos-x:ready:r]")

        def question(fields):
            q, = review_queue.questions([dict(ready, t={"id": "r", "fields": fields})])
            return q["question"]

        # A lead whose terms predate the brief check's file: neither its evidence nor a brief check is read.
        (tmp / ".cos").mkdir()
        (tmp / ".cos/evidence.json").write_text(json.dumps({"rules": [{"id": "R2", "rule": "a 404 drops the row",
                                                                       "decision": "assumption"}]}))
        (tmp / ".cos/brief-check").mkdir()
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(f"# sha: {'1' * 40}\n## Rules\n- R2: x | UNASKED\n")
        (tmp / "brief.terms.md").write_text("terms that predate the rules list")
        for fields in ({}, {"worktree": str(tmp), "evidence": ".cos/evidence.json"},
                       {"worktree": str(tmp), "brief": str(tmp / "brief.md")}):
            self.assertEqual(question(fields), want, fields)
        (tmp / "brief.terms.md").write_text("Then write <worktree>/.cos/brief-check/<SHA>.md.")
        for rules in ("(none)", '- R1: a retry waits 2s | asked by: "retry a 503"',
                      "(none)\n## Writers\n- R2: a 404 drops the row | UNASKED"):
            (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
                f"# sha: {'1' * 40}\n## Rules\n{rules}\n## Writers\n(none)\n## Deleting paths\n(none)\n")
            self.assertEqual(question({"worktree": str(tmp), "brief": str(tmp / "brief.md")}), want, rules)
        # A gated lead whose brief check at the head cos evidence would refuse, or whose task names no worktree: the
        # question says no brief check names the head's rules, never that it adds none. The marker is read as bytes,
        # so terms that are not UTF-8 in this locale still gate.
        warned = want.replace("? https", "? No brief check names this head's rules. https")
        (tmp / "brief.terms.md").write_bytes("Écrire <worktree>/.cos/brief-check/<SHA>.md.".encode("latin-1"))
        for rules in ("", "- R2: a 404 drops the row | unasked", '- R1: a retry waits 2s | asked by: ""', "- R2:    | UNASKED"):
            (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
                f"# sha: {'1' * 40}\n## Rules\n{rules}\n## Writers\n(none)\n## Deleting paths\n(none)\n")
            self.assertEqual(question({"worktree": str(tmp), "brief": str(tmp / "brief.md")}), warned, rules)
        self.assertEqual(question({"brief": str(tmp / "brief.md")}), warned)
        # An empty worktree is none, never the chief's own directory, which may hold another task's file for the head.
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(tmp)
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Rules\n(none)\n## Writers\n(none)\n## Deleting paths\n(none)\n")
        self.assertEqual(question({"worktree": "", "brief": str(tmp / "brief.md")}), warned)
        os.chdir(cwd)
        # A rule that ends in another PR, base and head: the dialog still reads the PR the question shows last.
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Rules\n- R2: see https://x/2 into x at {'2' * 40} | UNASKED\n"
            "## Writers\n(none)\n## Deleting paths\n(none)\n")
        shown = [m.groups() for m in review_queue.SHOWN.finditer(question({"worktree": str(tmp), "brief": str(tmp / "brief.md")}))]
        self.assertEqual(shown[-1], ("https://github.com/o/r/pull/1", "main", "1" * 40))
        # A stored worktree or brief that is no string warns for its own item and leaves the others' questions be.
        for fields in ({"worktree": 7, "brief": str(tmp / "brief.md")}, {"worktree": str(tmp), "brief": 7},
                       {"worktree": str(tmp), "brief": 0}):
            qs = review_queue.questions([dict(ready, t={"id": "r", "fields": fields}),
                                         dict(ready, id="cos-x:ready:s", task="s", t={"id": "s", "fields": {}})])
            self.assertEqual([q["question"] for q in qs], [warned, want.replace("ready:r", "ready:s")], fields)
        # Headers missing after a valid row, or (none) beside a rule: incomplete too.
        brief = {"worktree": str(tmp), "brief": str(tmp / "brief.md")}
        for text in (f'# sha: {"1" * 40}\n## Rules\n- R1: a retry waits 2s | asked by: "retry a 503"\n',
                     f'# sha: {"1" * 40}\n## Rules\n(none)\n- R1: a retry waits 2s | asked by: "retry a 503"\n'
                     "## Writers\n## Deleting paths\n"):
            (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(text)
            self.assertEqual(question(brief), warned, text)
        # A line of another shape beside a valid UNASKED rule: the rule is named, and the count marked incomplete.
        for rules in ("- R2: a 404 drops the row | UNASKED\n- R3 bad", "- R3 bad\n- R2: a 404 drops the row | UNASKED"):
            (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
                f"# sha: {'1' * 40}\n## Rules\n{rules}\n## Writers\n(none)\n## Deleting paths\n(none)\n")
            self.assertEqual(question(brief), want.replace("? https", "? Adds 1 rule the ticket did not ask for: a 404 "
                                                           "drops the row. Its brief check is incomplete, so there may "
                                                           "be more. https"), rules)
        # A byte that is no UTF-8 anywhere, under Writers too, fails cos evidence's whole file: the rules that parse are
        # named, the count incomplete.
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_bytes(
            f"# sha: {'1' * 40}\n## Rules\n- R2: a 404 drops the row | UNASKED\n## Writers\n- caf\xe9.py:1 now x\n"
            "## Deleting paths\n(none)\n".encode("latin-1"))
        self.assertEqual(question(brief), want.replace("? https", "? Adds 1 rule the ticket did not ask for: a 404 drops "
                                                       "the row. Its brief check is incomplete, so there may be more. "
                                                       "https"))
        # Headings are read with trailing blanks and a CR stripped, as every line is: a header so written counts, and a
        # `## Rules ` beside another `## Rules` is a second Rules heading.
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Rules\n(none)\n## Writers \n(none)\n## Deleting paths\r\n(none)\n")
        self.assertEqual(question(brief), want)
        # A no-break space is no rule text, and a NUL after the Writers that ends Rules makes it another heading.
        # So is a citation of a NUL alone or rule text of a zero-width space.
        for rules in ("- R2: \xa0 | UNASKED", "(none)\n## Writers\0\n- R2: a 404 drops the row | UNASKED",
                      '- R2: a 404 drops the row | asked by: "\0"', "- R2: \u200b | UNASKED",
                      '- R2: a 404 drops the row | asked by: "\x1b[0m"', "- R2: \x1b[0m | UNASKED"):
            (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
                f"# sha: {'1' * 40}\n## Rules\n{rules}\n## Writers\n(none)\n## Deleting paths\n(none)\n", encoding="utf-8")
            self.assertEqual(question(brief), warned, rules)
        # A no-break space is no blank: `## Rules\xa0` after Rules is a heading other than Writers, so incomplete.
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Rules\n(none)\n## Rules\xa0\n- R2: a 404 drops the row | UNASKED\n## Writers\n"
            "(none)\n## Deleting paths\n(none)\n", encoding="utf-8")
        self.assertEqual(question(brief), warned)
        for first in ("## Rules ", "## Rules\r"):
            (tmp / f".cos/brief-check/{'1' * 40}.md").write_bytes(
                f"# sha: {'1' * 40}\n{first}\n(none)\n## Rules\n- R2: a 404 drops the row | UNASKED\n## Writers\n"
                "(none)\n## Deleting paths\n(none)\n".encode())
            self.assertEqual(question(brief), warned, first)
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_bytes(
            f"# sha: {'1' * 40}\n## Rules\n- R2: a 404 drops the row | UNASKED\n- R1: a retry | asked by: \"caf\xe9\"\n"
            "## Writers\n(none)\n## Deleting paths\n(none)\n".encode("latin-1"))
        self.assertEqual(question(brief), want.replace("? https", "? Adds 1 rule the ticket did not ask for: a 404 drops "
                                                       "the row. Its brief check is incomplete, so there may be more. "
                                                       "https"))
        # A second `## Rules` line, fenced or not, could hide a rule: incomplete. One id on two lines is too.
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Rules\n(none)\n## Rules\n- R2: a 404 drops the row | UNASKED\n## Writers\n"
            "(none)\n## Deleting paths\n(none)\n")
        self.assertEqual(question(brief), warned)
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Rules\n- R2: a 404 drops the row | UNASKED\n- R2: a 404 drops it | UNASKED\n"
            "## Writers\n(none)\n## Deleting paths\n(none)\n")
        self.assertEqual(question(brief), want.replace("? https", "? Adds 1 rule the ticket did not ask for: a 404 drops "
                                                       "the row. Its brief check is incomplete, so there may be more. "
                                                       "https"))
        # Rules after another heading, behind a fenced example holding a Rules of its own: incomplete.
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Writers\n```\n## Rules\n(none)\n## Writers\n```\n## Deleting paths\n(none)\n"
            "## Rules\n- R2: a 404 drops the row | UNASKED\n")
        self.assertEqual(question(brief), warned)
        # A literal U+FFFD is UTF-8, and a rule like any other.
        (tmp / f".cos/brief-check/{'1' * 40}.md").write_text(
            f"# sha: {'1' * 40}\n## Rules\n- R2: bad input becomes \ufffd | UNASKED\n## Writers\n(none)\n"
            "## Deleting paths\n(none)\n", encoding="utf-8")
        self.assertEqual(question(brief), want.replace("? https", "? Adds 1 rule the ticket did not ask for: bad input "
                                                       "becomes \ufffd. https"))
        # A brief path no file can have: no rules read, and the question still asked.
        self.assertEqual(question({"worktree": str(tmp), "brief": "bad\0.md"}), want)

    def test_next_records_the_option_picked_when_two_options_share_an_id(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        item = {"id": "cos-x:ask:#6", "kind": "ask", "sha": "", "ask": "Which?", "options": ["a: first", "a: second"]}
        for key, want in (("1", 'option "a: first"'), ("2", 'option "a: second"')):
            with mock.patch.object(review_queue, "decide", return_value=(0, "")) as decide:
                self.assertEqual(review_queue.press(item, key, {"passed": set(), "typed": ""})[0], "next")
            verdict, reason = decide.call_args.args[1:3]
            self.assertIn(want, review_queue.answer(item, verdict, reason, None)[1])
        for key, want in (("1", ("a: first", "use 8081")), ("2", ("a: second", "use 8081"))):
            with mock.patch.object(review_queue, "decide", return_value=(0, "")) as decide:
                review_queue.press(item, key, {"passed": set(), "typed": "use 8081"})
            self.assertEqual(review_queue.picked(item, *decide.call_args.args[1:3]), want)
        item = dict(item, options=["a", "a: second"])
        for key, typed, want in (("1", "", ("a", "")), ("2", "", ("a: second", "")), ("1", "x", ("a", "x")),
                                 ("2", "x", ("a: second", "x"))):
            with mock.patch.object(review_queue, "decide", return_value=(0, "")) as decide:
                review_queue.press(item, key, {"passed": set(), "typed": typed})
            self.assertEqual(review_queue.picked(item, *decide.call_args.args[1:3]), want)


class Keystroke(unittest.TestCase):
    def test_a_pasted_key_and_reason_reach_the_reason_prompt_on_a_terminal(self):
        import pty
        out = Path(tempfile.mkdtemp()) / "got"
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import review_queue as q; "
                f"k = q.keystroke(); r = q.ask_line('reason: '); open({str(out)!r}, 'w').write(repr((k, r)))")
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        # stdin and stdout both a terminal, so input() reads the descriptor, not sys.stdin's buffer.
        p = subprocess.Popen([sys.executable, "-c", code], stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        time.sleep(1)
        os.write(master, b"rabc\n")
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
            self.fail("the reason prompt waited: the paste's rest stayed in sys.stdin's buffer")
        self.assertEqual(out.read_text(), "('r', 'abc')")


class Status(unittest.TestCase):
    def test_a_pr_is_ok_pending_or_has_issues(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        st = lambda **f: review_queue.pr_status({**pr(1, False, 0, 0), **f})["status"]
        self.assertEqual(st(ready=True), "ok")
        self.assertEqual(st(), "pending")
        self.assertEqual(st(checks={"rollup": "PENDING"}), "pending")
        self.assertEqual(st(flags=["review-threads"]), "issues")
        self.assertEqual(st(checks={"rollup": "FAILURE"}), "issues")
        self.assertEqual(st(state="MERGED", flags=["conflict"]), "merged")
        self.assertIsNone(review_queue.pr_status({}))
        self.assertEqual(review_queue.pr_status({**pr(1, False, 0, 0), "flags": ["conflict"]})["detail"],
                         "checks SUCCESS · review REVIEW_REQUIRED · conflict")


class Covering(unittest.TestCase):
    def test_a_standing_approval_covers_a_pr_only_in_a_repo_the_list_beside_its_ledger_names_never_corgeas(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        d = {"seq": 4, "kind": "decision", "verdict": "approve", "item": "cos-x:ready:a", "sha": "1" * 40,
             "standing": True}
        for repo, listed, covered in (("O/R", None, False), ("O/R", "o/rr", False), ("O/R", "o/r/x", False),
                                      ("O/R", "o/r", True), ("O/R", " x/y, O/R ", True),
                                      ("Corgea/R", "corgea/r", False), ("corgea/R", "o/r,CORGEA/R", False),
                                      ("CoRgEa/R", "Corgea/R", False), ("Corgea/fusion", "corgea/fusion", False),
                                      ("juangaitanv/corgea", "juangaitanv/corgea", False),
                                      ("JuanGaitanV/CORGEA", "o/r, juangaitanv/Corgea", False)):
            with self.subTest(repo=repo, listed=listed):
                (tmp / "machine.json").write_text(json.dumps({"reason": "m", **({"merge_repos": listed}
                                                                                 if listed else {})}))
                t = {"id": "a", "fields": {"pr": f"https://github.com/{repo}/pull/1"}}
                self.assertEqual(review_queue.covering(tmp / "cos-x", t, [d]), d if covered else None)


class Diff(unittest.TestCase):
    def test_diff_totals_the_pr_and_ranks_files_by_lines_changed(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import prstate
        files = [{"path": f"f{i}", "additions": i, "deletions": 1} for i in range(8)]
        got = prstate.diff({"additions": 120, "deletions": 9, "changedFiles": 140, "files": {"nodes": files}})
        self.assertEqual((got["additions"], got["deletions"], got["files"]), (120, 9, 140))
        self.assertEqual([f["path"] for f in got["top"]], ["f7", "f6", "f5", "f4", "f3"])
        self.assertEqual(prstate.diff({}), {"additions": 0, "deletions": 0, "files": 0, "top": []})


if __name__ == "__main__":
    unittest.main()
