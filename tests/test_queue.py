import hashlib
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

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
            "review": "APPROVED" if ready else "REVIEW_REQUIRED", "ready": ready, "flags": [],
            "next": "human merges" if ready else "waiting on review",
            "checks": {"rollup": "SUCCESS", "pass": 1, "failed": [], "pending": []},
            "updated_at": iso(updated_s), "committed_at": iso(committed_s)}


class Queue(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        bin_, t = self.tmp / "bin", self.tmp
        bin_.mkdir()
        stub(bin_, "ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "rex-agents", f'case $1 in status) cat {t}/workers.json ;; '
                                 f'resume) echo "$3 $CLAUDE_CODE_SESSION_ID $5" >>{t}/resumed ;; esac')
        merge_method = '{"data":{"repository":{"viewerDefaultMergeMethod":"SQUASH"}}}'
        stub(bin_, "gh", f'echo "$*" >>{t}/gh.log; case "$1 $2" in "auth token") exit 1 ;; '
                         f"\"api graphql\") echo '{merge_method}' ;; "
                         f'"pr merge") if [ -e {t}/merge-fails ]; then echo "head commit does not match" >&2; exit 1; fi ;; esac')
        stub(bin_, "rex", f'[ -e {t}/$7.status ] && exec cat {t}/$7.status; exit 1')
        stub(bin_, "reason-network", f'case $1 in who) f={t}/who-$CLAUDE_CODE_SESSION_ID; '
                                     f'[ -e "$f" ] && cat "$f" || echo \'{{"person":"me","sessions":[]}}\' ;; '
                                     f'send) shift; echo "$*" >>{t}/sent ;; esac')
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        REASON_NETWORK=str(bin_ / "reason-network"))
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
        (self.ledger / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        prs = {"r": pr(1, True, 3600, 4 * 3600), "g": pr(2, True, 3600, 5 * 3600), "s": pr(3, False, 3 * 3600, 3 * 3600),
               "h": pr(4, True, 3600, 6 * 3600)}
        prs["g"]["diff"] = {"additions": 30, "deletions": 4, "files": 3,
                            "top": [{"path": "a.py", "additions": 20, "deletions": 1}]}
        prs["z"] = dict(pr(5, False, 3600, 3600), state="MERGED", checked_at=iso(60))
        for task, s in prs.items():
            s.update(task=task, cycle="1")
        (self.ledger / "pr-state.json").write_text(json.dumps({"schema": 1, "cycle": "1", "prs": prs}))
        self.evidence(r=True, g=True, h=True)
        (t / "state/cos-y").mkdir()
        (t / "state/cos-y/events.jsonl").write_text("")

    def evidence(self, **ok):
        n = {"r": 1, "g": 2, "s": 3, "h": 4}
        (self.ledger / "heartbeat-sent.json").write_text(json.dumps({
            f"https://github.com/o/r/pull/{n[t]}:evidence": json.dumps({
                "pr": f"https://github.com/o/r/pull/{n[t]}", "key": "k", "ok": v is not False,
                "sha": v if isinstance(v, str) else f"{n[t]}" * 40,
                "lines": [] if v is not False else ["criterion 1 fails"],
                **({"review": ["a.py:3: the cursor math"], "unproven": ["prod data"]} if t == "g" else {})})
            for t, v in ok.items()}))

    def cos(self, *args):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env)

    def log(self):
        return [json.loads(line) for line in (self.ledger / "events.jsonl").read_text().splitlines()]

    def read(self, name):
        path = self.tmp / name
        return path.read_text() if path.exists() else ""

    def test_queue_ranks_every_item_by_kind_then_age(self):
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        items = json.loads(r.stdout)
        self.assertEqual([i["id"] for i in items], [
            "cos-x:prompt:p", "cos-x:ask:#13", "cos-x:alert:#14", "cos-x:ask:#15", "cos-x:ready:g", "cos-x:ready:r",
            "cos-x:stalled:s"])
        self.assertEqual([i["rank"] for i in items], list(range(1, 8)))
        p, ready = items[0], items[4]
        self.assertEqual((p["ask"], p["session"], p["block"], p["age"]), ("prompt: Allow edit of x.py?", "s1", "b-p", "10m"))
        self.assertEqual((ready["task"], ready["pr"], ready["sha"]), ("g", "https://github.com/o/r/pull/2", "2" * 40))
        self.assertEqual((items[2]["task"], items[2]["n"]), ("q", 14))
        text = self.cos("queue").stdout.splitlines()
        self.assertEqual(text[0], " 1. cos-x:prompt:p  10m  p  -  prompt: Allow edit of x.py?")
        self.assertEqual(text[3], " 4. cos-x:ask:#15  1h  r  https://github.com/o/r/pull/1  Squash or merge?")
        self.assertEqual(text[4], " 5. cos-x:ready:g  5h  g  https://github.com/o/r/pull/2  merge #2 PR 2"
                                  " (review APPROVED, checks SUCCESS)  (+30 -4 in 3 files)")
        self.assertEqual(text[5:7], ["      review a.py:3: the cursor math", "      unproven prod data"])
        self.assertEqual(text[7][:21], " 6. cos-x:ready:r  4h")
        self.assertEqual((ready["review"], ready["unproven"]), (["a.py:3: the cursor math"], ["prod data"]))
        self.assertEqual((items[5]["review"], items[5]["unproven"]), ([], []))
        self.assertEqual(ready["diff"]["top"], [{"path": "a.py", "additions": 20, "deletions": 1}])
        self.assertIsNone(items[0]["diff"])
        ask13, ask15 = items[1], items[3]
        self.assertEqual((ask13["ask"], ask13["text"], ask13["options"]),
                         ("Which port? 8080 is taken", "Which port?\n8080 is taken", []))
        self.assertEqual((ask15["text"], ask15["options"]), ("Squash or merge?", ["squash: one commit", "merge"]))
        self.assertEqual(self.read("sent") + self.read("resumed"), "")

    def test_a_ready_pr_waits_for_cos_evidence_at_its_head(self):
        ids = lambda: [i["id"] for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] == "ready"]
        self.evidence(r=True, g=False)
        self.assertEqual(ids(), ["cos-x:ready:r"])
        self.evidence(r=True)
        self.assertEqual(ids(), ["cos-x:ready:r"])
        self.evidence(r=True, g=True)
        prs = json.loads((self.ledger / "pr-state.json").read_text())
        prs["prs"]["g"]["sha"] = "9" * 40
        (self.ledger / "pr-state.json").write_text(json.dumps(prs))
        self.assertEqual(ids(), ["cos-x:ready:r"])

    def test_queue_lists_no_prompt_when_rex_fails_and_says_so(self):
        (self.tmp / "workers.json").write_text("not json")
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("cos-x:prompt:p", r.stdout)
        self.assertIn("cos-x:ready:r", r.stdout)
        self.assertIn("rex-agents status --all failed", r.stderr)

    def decide(self, *args, code=0):
        r = self.cos("decide", *args)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def decision(self):
        e = self.log()[-1] if self.log()[-1]["kind"] == "decision" else self.log()[-2]
        return {k: e.get(k) for k in ("actor", "by", "task", "item", "item_kind", "verdict", "reason", "sha", "n")}

    def test_decide_on_an_ask_answers_it(self):
        out = self.decide("cos-x:ask:#15", "reject", "--reason", "merge, keep history")
        self.assertIn("answered inbox item #15: reject: merge, keep history", out)
        self.assertEqual(self.decision(), {"actor": "human", "by": "human", "task": "r", "item": "cos-x:ask:#15", "item_kind": "ask",
                                           "verdict": "reject", "reason": "merge, keep history", "sha": "", "n": 15})
        self.assertEqual(self.log()[-1], {**self.log()[-1], "kind": "answer", "item": 15, "text": "reject: merge, keep history"})
        self.decide("cos-x:ask:#13", "approve")
        self.assertEqual((self.log()[-1]["item"], self.log()[-1]["text"]), (13, "approve"))
        before = len(self.log())
        self.assertIn("is not in the queue", self.decide("cos-x:ask:#15", "approve", code=1))
        self.assertEqual(len(self.log()), before)

    def test_decide_on_an_alert_answers_it(self):
        self.decide("cos-x:alert:#14", "approve", "--reason", "seen it")
        self.assertEqual((self.decision()["task"], self.decision()["n"]), ("q", 14))
        self.assertEqual((self.log()[-1]["kind"], self.log()[-1]["item"]), ("answer", 14))

    def test_approve_a_ready_pr_merges_it_at_the_head_shown(self):
        out = self.decide("cos-x:ready:r", "approve")
        self.assertIn(f"merged https://github.com/o/r/pull/1 at 1111111 (squash)", out)
        merges = [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge https://github.com/o/r/pull/1 --squash --match-head-commit {'1' * 40}"])
        self.assertEqual(self.decision()["sha"], "1" * 40)
        self.assertEqual(self.log()[-1]["kind"], "decision")
        self.assertEqual(self.read("sent") + self.read("resumed"), "")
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

    def test_approve_a_stalled_pr_only_prints_it(self):
        out = self.decide("cos-x:stalled:s", "approve")
        self.assertIn("merge it on GitHub: https://github.com/o/r/pull/3", out)
        self.assertNotIn("pr merge", self.read("gh.log"))

    def test_a_reason_may_start_with_a_dash(self):
        self.decide("cos-x:ask:#13", "reject", "--reason", "--force is wrong here")
        self.assertEqual(self.decision()["reason"], "--force is wrong here")

    def test_reject_reaches_a_live_lead(self):
        out = self.decide("cos-x:ready:r", "reject", "--reason", "split the migration")
        self.assertIn("told r: sent to its session", out)
        self.assertEqual(self.decision()["reason"], "split the migration")
        sent = self.read("sent")
        self.assertTrue(sent.startswith("me/r@m cos decide: the human rejected your PR https://github.com/o/r/pull/1 "
                                        "@ 1111111: split the migration"), sent)
        self.assertEqual(self.read("resumed"), "")
        self.assertNotIn("cos-x:ready:r", self.cos("queue").stdout)
        self.assertIn("is not in the queue", self.decide("cos-x:ready:r", "approve", code=1))
        prs = json.loads((self.ledger / "pr-state.json").read_text())
        prs["prs"]["r"]["sha"] = "9" * 40
        (self.ledger / "pr-state.json").write_text(json.dumps(prs))
        self.evidence(r="9" * 40, g=True, h=True)
        self.assertIn("cos-x:ready:r", self.cos("queue").stdout)

    def test_reject_reaches_a_gone_lead_in_its_resume_text(self):
        out = self.decide("cos-x:ready:g", "reject", "--reason", "wrong base")
        self.assertIn("told g: reopened with it", out)
        self.assertIn("g me cos decide: the human rejected your PR https://github.com/o/r/pull/2 @ 2222222: wrong base",
                      self.read("resumed"))
        self.assertEqual(self.read("sent"), "")

    def test_reject_an_unreachable_lead_leaves_an_item_and_fails(self):
        out = self.decide("cos-x:stalled:s", "reject", "--reason", "ping the reviewer", code=1)
        self.assertIn("recorded #18", out)
        self.assertIn("s was not reached (left as inbox item #19, which it reads only when told); "
                      "tell it yourself: ping the reviewer", out)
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
        self.assertEqual([e["kind"] for e in self.log()[-3:]], ["decision"] * 3)
        self.assertEqual(self.read("sent") + self.read("resumed"), "")

    def test_unknown_ids_and_missing_reasons_write_nothing(self):
        before = len(self.log())
        for args, code, want in ((("cos-x:ask:#17", "approve"), 1, "not in the queue"),
                                 (("cos-x:ready:h", "approve"), 1, "not in the queue"),
                                 (("cos-x:alert:#16", "approve"), 1, "not in the queue"),
                                 (("nope:ready:r", "approve"), 1, "not in the queue"),
                                 (("cos-x:ready:r", "reject"), 2, "needs --reason"),
                                 (("cos-x:ready:r", "note", "--reason", " "), 2, "needs --reason")):
            self.assertIn(want, self.decide(*args, code=code))
        self.assertEqual(len(self.log()), before)

    def test_decide_refuses_inside_an_agent(self):
        before, clean = len(self.log()), self.env
        for key, who in (("LEDGER_AS", "a lead"), ("COS_CHIEF_TOKEN", "a chief"), ("CLAUDECODE", "a Claude Code session"),
                         ("CODEX_THREAD_ID", "a Codex session")):
            self.env = dict(clean, **{key: "x"})
            out = self.decide("cos-x:ask:#13", "approve", code=3)
            self.assertIn(f"only the human decides, and {key} is set ({who}); nothing recorded", out)
            self.assertEqual(self.cos("queue", "--json").returncode, 0)
        self.env = clean
        self.assertEqual(len(self.log()), before)
        self.assertEqual(self.read("sent") + self.read("resumed"), "")

    SUBS_PR = "https://github.com/o/r/pull/9"

    def subscribe(self, ready=True, owner="claude-code:a", live=("me/a@m", "me/b@m"), stalled=False):
        sys.path.insert(0, str(ROOT))
        from cos.bin import subs
        root = self.tmp / "state"

        def fill(st):
            for conv, address in (("claude-code:a", "me/a@m"), ("claude-code:b", "me/b@m")):
                subs.add_pr(st, self.SUBS_PR, subs.subscriber(conv, address, "/w", "watch"))
            if owner:
                subs.set_owner(st, self.SUBS_PR, owner)
        subs.update(fill, root=root)
        entry = pr(9, ready, 3 * 3600 if stalled else 3600, 4 * 3600)
        (root / ".sessions/pr-state.json").write_text(json.dumps({"schema": 1, "prs": {self.SUBS_PR: entry}}))
        (self.tmp / "who-").write_text(json.dumps({"person": "me", "sessions": [
            {"address": a, "status": "online"} for a in live]}))
        return subs, root

    def decisions(self, subs, root):
        return subs.decisions(subs.read(root), self.SUBS_PR)

    def test_a_subscribed_pr_is_a_ready_item_and_a_ledger_task_hides_it(self):
        self.subscribe()
        item, = [i for i in json.loads(self.cos("queue", "--json").stdout) if i["ledger"] == "subs"]
        self.assertEqual((item["id"], item["kind"], item["pr"], item["sha"], item["lead"], item["task"]),
                         ("subs:ready:o/r#9", "ready", self.SUBS_PR, "9" * 40, "me/a@m", None))
        self.assertIn("merge #9 PR 9", item["ask"])
        self.assertNotIn('"dir"', self.cos("queue", "--json").stdout)
        self.assertIn("subs:ready:o/r#9", self.cos("queue").stdout)
        done = subprocess.run(["ledger", "set", "p", f"pr={self.SUBS_PR}"], capture_output=True, text=True,
                              env=dict(self.env, LEDGER_DIR=str(self.ledger), LEDGER_AS="p"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("subs:ready:o/r#9", self.cos("queue").stdout)

    def test_an_unreadable_ledger_lists_no_subscribed_pr(self):
        self.subscribe()
        (self.tmp / "state/cos-z").mkdir()
        (self.tmp / "state/cos-z/events.jsonl").write_text("invalid\n")
        got = self.cos("queue")
        self.assertNotIn("subs:ready", got.stdout)
        self.assertIn("cos-z: ledger read failed", got.stderr)
        self.assertIn("is not in the queue", self.decide("subs:ready:o/r#9", "approve", code=1))
        self.assertNotIn("pr merge", self.read("gh.log"))

    def test_a_stalled_subscribed_pr_is_listed_and_approve_only_prints_it(self):
        subs, root = self.subscribe(ready=False, stalled=True)
        self.assertIn("subs:stalled:o/r#9", self.cos("queue").stdout)
        out = self.decide("subs:stalled:o/r#9", "approve")
        self.assertIn(f"merge it on GitHub: {self.SUBS_PR}", out)
        self.assertNotIn("pr merge", self.read("gh.log"))
        self.assertEqual([d["verdict"] for d in self.decisions(subs, root)], ["approve"])

    def test_approve_a_subscribed_pr_merges_it_and_records_one_decision(self):
        subs, root = self.subscribe()
        out = self.decide("subs:ready:o/r#9", "approve")
        self.assertIn(f"merged {self.SUBS_PR} at 9999999 (squash)", out)
        merges = [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge {self.SUBS_PR} --squash --match-head-commit {'9' * 40}"])
        d, = self.decisions(subs, root)
        self.assertEqual({k: d[k] for k in ("id", "verdict", "reason", "sha", "kind", "by")},
                         {"id": "subs:ready:o/r#9", "verdict": "approve", "reason": "", "sha": "9" * 40,
                          "kind": "ready", "by": "human"})
        self.assertNotIn("subs:ready:o/r#9", self.cos("queue").stdout)
        self.assertIn("is not in the queue", self.decide("subs:ready:o/r#9", "approve", code=1))
        self.assertEqual(len(self.decisions(subs, root)), 1)
        self.assertEqual(self.read("sent") + self.read("resumed"), "")

    def test_a_failed_merge_records_no_subscribed_decision(self):
        subs, root = self.subscribe()
        (self.tmp / "merge-fails").write_text("")
        self.assertIn("was not merged, nothing recorded", self.decide("subs:ready:o/r#9", "approve", code=1))
        self.assertEqual(self.decisions(subs, root), [])
        self.assertIn("subs:ready:o/r#9", self.cos("queue").stdout)

    def test_a_duplicate_decision_is_refused_under_the_lock(self):
        subs, root = self.subscribe(ready=False, stalled=True)
        sys.path.insert(0, str(ROOT / "cos" / "bin"))
        import review_queue
        with mock.patch.dict(os.environ, self.env):
            item, = [i for i in review_queue.queue()[0] if i["ledger"] == "subs"]
            self.assertEqual(review_queue.act_subs(item, item["id"], "approve", "")[0], 0)
            code, text = review_queue.act_subs(item, item["id"], "approve", "")  # a racing decider
        self.assertEqual(code, 1)
        self.assertIn("was decided at this head already; nothing recorded", text)
        self.assertEqual(len(self.decisions(subs, root)), 1)

    def test_a_new_head_lists_the_pr_again(self):
        subs, root = self.subscribe()
        self.decide("subs:ready:o/r#9", "approve")
        entry = pr(9, True, 3600, 4 * 3600)
        entry["sha"] = "8" * 40
        (root / ".sessions/pr-state.json").write_text(json.dumps({"schema": 1, "prs": {self.SUBS_PR: entry}}))
        self.assertIn("subs:ready:o/r#9", self.cos("queue").stdout)

    def test_reject_reaches_the_owner(self):
        subs, root = self.subscribe(owner="claude-code:b")
        out = self.decide("subs:ready:o/r#9", "reject", "--reason", "split it")
        self.assertIn("told me/b@m", out)
        self.assertEqual(self.read("sent").splitlines()[0],
                         f"me/b@m cos decide: the human rejected your PR {self.SUBS_PR} @ 9999999: split it")
        self.assertEqual(self.read("sent").count("the human rejected"), 1)
        d, = self.decisions(subs, root)
        self.assertEqual((d["verdict"], d["reason"]), ("reject", "split it"))

    def test_reject_fails_over_to_the_next_live_subscriber(self):
        self.subscribe(live=("me/b@m",))
        out = self.decide("subs:ready:o/r#9", "reject", "--reason", "wrong base")
        self.assertIn("told me/b@m", out)
        self.assertTrue(self.read("sent").startswith("me/b@m cos decide: the human rejected"), self.read("sent"))

    def test_reject_with_nobody_live_records_and_fails(self):
        subs, root = self.subscribe(live=())
        out = self.decide("subs:ready:o/r#9", "reject", "--reason", "ping them", code=1)
        self.assertIn(f"no live subscriber of {self.SUBS_PR} received it; tell it yourself: ping them", out)
        self.assertEqual(self.read("sent"), "")
        self.assertEqual([d["verdict"] for d in self.decisions(subs, root)], ["reject"])

    def test_a_declined_subscriber_gets_no_reject(self):
        subs, root = self.subscribe()
        subs.update(lambda st: subs.decline(st, self.SUBS_PR, "claude-code:a"), root=root)
        self.assertIn("told me/b@m", self.decide("subs:ready:o/r#9", "reject", "--reason", "no"))
        self.assertNotIn("me/a@m", self.read("sent"))

    def serve(self):
        server = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
                                   "from cos import cli; sys.exit(cli.main(['queue', '--serve']))"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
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

    def test_serve_refuses_writes_inside_an_agent(self):
        self.env = dict(self.env, CLAUDECODE="1")
        call, *_, good = self.serve()
        before = len(self.log())
        status, reply = call("POST", "/decide", good, json.dumps({"id": "cos-x:ask:#13", "verdict": "approve", "sha": ""}))
        self.assertEqual(status, 403)
        self.assertIn("only the human decides, and CLAUDECODE is set", json.loads(reply)["message"])
        self.assertEqual(len(self.log()), before)

    def test_serve_refuses_writes_without_token_or_local_origin(self):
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
        self.assertEqual(sorted(board), ["cos-x:h", "cos-x:z"])  # every other task is in the queue
        h, z = board["cos-x:h"], board["cos-x:z"]
        self.assertEqual((h["column"], h["next"], h["worker"], h["status"]["status"]),
                         ("waiting", "human merges after r", "gone", "ok"))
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
        self.assertEqual(self.log()[-1], {**self.log()[-1], "kind": "answer", "item": 15, "text": "approve: squash"})
        status, reply = call("POST", "/decide", good, body)
        self.assertEqual(status, 409)
        self.assertIn("not in the queue", json.loads(reply)["message"])

    def test_serve_merges_only_the_head_the_page_showed(self):
        call, *_, good = self.serve()
        before = len(self.log())
        moved = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "9" * 40})
        status, reply = call("POST", "/decide", good, moved)  # the heartbeat saw a new head after the page loaded
        self.assertEqual(status, 409)
        self.assertIn("head is 1111111 now, not 9999999 as shown; nothing recorded", json.loads(reply)["message"])
        self.assertEqual(len(self.log()), before)
        self.assertNotIn("pr merge", self.read("gh.log"))
        unshown = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": ""})
        self.assertEqual(call("POST", "/decide", good, unshown)[0], 400)
        shown = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "1" * 40})
        self.assertEqual(call("POST", "/decide", good, shown)[0], 200)
        merges = [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge https://github.com/o/r/pull/1 --squash --match-head-commit {'1' * 40}"])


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
