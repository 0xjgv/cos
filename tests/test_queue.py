import contextlib
import errno
import fcntl
import hashlib
import http.client
import io
import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import reaper
import stubs
from cos.bin import prstate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))
import wakes  # noqa: E402
from wake_harness import Moving, Outside, pr_facts, seed  # noqa: E402

ME = "claude-code:me"


def iso(ago_s):
    return datetime.fromtimestamp(time.time() - ago_s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stub(folder, name, body):
    stubs.link(Path(folder) / name, "#!/bin/sh\n" + body + "\n")


def pr(n, ready, updated_s, committed_s):
    url = f"https://github.com/o/r/pull/{n}"
    return {"state": "OPEN", "number": n, "title": f"PR {n}", "url": url, "task_url": url, "sha": f"{n}" * 40,
            "base": "main", "review": "APPROVED" if ready else "REVIEW_REQUIRED", "ready": ready, "flags": [],
            "next": "human merges" if ready else "waiting on review",
            "checks": {"rollup": "SUCCESS", "pass": 1, "failed": [], "pending": []},
            "updated_at": iso(updated_s), "committed_at": iso(committed_s)}


BILLING = ("The job was not started because recent account payments have failed or your spending limit needs to be "
           "increased. Please check the 'Billing & plans' section in your settings")
THREAD = "01a25b6f-eba6-74b2-ae2a-bea22951bc26"  # a reviewer's thread id, as long as cos teammate ask prints one
# The label verified's evidence, on a task started before cos ran proofs, ends a ready item's ask with.
WORD = "; 1 criterion on the lead's word: c"


@contextlib.contextmanager
def at(root):
    """wakes, in this process, on root's wakes.db, the one the test's cos runs (COS_STATE) read."""
    with mock.patch.dict(os.environ, {"COS_STATE": str(root)}):
        yield


def watched(n, ready=True, subs=("active",), decisions=(), via="watch", last=None):
    """A cos watch PR's doc, keyed by its URL; last, its last read, by default at the ready head into main."""
    url, sha = f"https://github.com/o/r/pull/{n}", f"{n}" * 40
    doc = {"owner": "claude-code:w", "decisions": list(decisions),
           "last": last or {"number": n, "sha": sha, "base": "main"},
           "subscribers": [dict(wakes.DEFAULTS, conv=f"claude-code:w{i}", status=s, via=via) for i, s in enumerate(subs)]}
    if ready:
        doc["ready"] = {"sha": sha, "number": n, "title": f"PR {n}", "review": "APPROVED", "checks": "SUCCESS",
                        "at": iso(4.5 * 3600 + n), "diff": None}
    return {url: doc}


# cos decide, run by python3 as cos runs it, but with wakes.hurry noting in a file, as it is called, what a read the
# loop made then would find done: the items the ledger's decisions name, the lines sent, the refused records and the PR
# doc's verdicts.
NOTING = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
import review_queue, wakes
noted, log, sent, refused, *args = sys.argv[2:]
hurry = wakes.hurry
def lines(path):
    return open(path).read().splitlines() if os.path.exists(path) else []
def noting(doc, now):
    with open(noted, "a") as f:
        f.write(json.dumps({"items": [e.get("item") for e in map(json.loads, lines(log)) if e["kind"] == "decision"],
                            "sent": lines(sent), "refused": len(lines(refused)),
                            "verdicts": [d["verdict"] for d in doc.get("decisions") or []]}) + "\\n")
    hurry(doc, now)
wakes.hurry = noting
sys.exit(review_queue.main(["decide", *args]))
"""


class Machine(unittest.TestCase):
    """The ledgers, docs, stubs and helpers each class below reads the queue on; it has no test, so it is no unit."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        bin_, t = self.tmp / "bin", self.tmp
        bin_.mkdir()
        # ledger show fails while show-fails exists; ledger board fails once, taking board-fails; ledger inbox
        # fails while inbox-fails exists; ledger decide --json, the record after its --check, fails while decide-fails
        # exists, its arguments logged to refused.
        stub(bin_, "ledger", f't=${{0%/bin/*}}; '
                             f'[ "$1" = show ] && [ -e "$t/show-fails" ] && {{ echo "show refused" >&2; exit 1; }}; '
                             f'[ "$1" = board ] && rm "$t/board-fails" 2>/dev/null && {{ echo "board refused" >&2; exit 1; }}; '
                             f'[ "$1" = inbox ] && [ -e "$t/inbox-fails" ] && {{ echo "inbox refused" >&2; exit 1; }}; '
                             f'[ "$1" = decide ] && [ -e "$t/decide-fails" ] && for a; do [ "$a" = --json ] && '
                             f'{{ echo "$*" >>"$t/refused"; echo "decide refused" >&2; exit 1; }}; done; '
                             f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "rex-agents", 't=${0%/bin/*}; case $1 in status) cat "$t/workers.json" ;; '
                                 'resume) [ "$2" = --help ] && exec echo "--new-session --with"; echo "$*" >>"$t/resume-argv"; shift 2; echo "$3 $CLAUDE_CODE_SESSION_ID $5" >>"$t/resumed" ;; esac')  # past its placement flag
        # gh api graphql, cos decide's read right before a merge: the repo's merge method and, asked for PR n, its base
        # and head on GitHub (github-<n>.json, which sync writes as the loop's read of the PR shows them), else null.
        # A PR's state read (prstate.states, alias p0 for PR <o0>/<r0>#<n0>, named <o0>+<r0>+<n0> below) fails once while
        # read-fails-<name> exists, taking it; else, once a merge of that PR succeeded here (merged-<name>, owner and repo
        # lowercase as the read names them, which only a merge that exits 0 writes), it is the read right after the merge,
        # as the loop reads the PR:
        # read-<name>.json, else nothing; before, MERGED once pr-merged exists, else OPEN. A merge that succeeds runs
        # on-merge, when it exists: what lands while the merge runs.
        # The read right after a merge gh took (a query with no merge method) gets merge-state, else MERGED, at merge-head,
        # else the head read before, or the whole of merge-error on stderr. A merge read runs on-read first, when it
        # exists. Either names the repo (the one asked for, or github-name), a state and a head only when asked to.
        merged_read = '{"data":{"repository":{"pullRequest":%s}}}\\n'
        merge_read = '{"data":{"repository":{"nameWithOwner":"%s","viewerDefaultMergeMethod":"SQUASH","pullRequest":%s}}}\\n'
        state_read = '{"data":{"p0":{"pullRequest":{"state":"%s","headRefOid":"a1"}}}}\\n'
        stub(bin_, "gh", """asked() {  # a PR's JSON on stdin, less the fields query $1 does not ask for
    case $1 in *[{" "]state[}" "]*) cat ;; *) sed -E 's/"state": "[A-Z]*", //' ;; esac |
        case $1 in *headRefOid*) cat ;; *) sed -E 's/, "headRefOid": "[0-9a-f]*"//' ;; esac
}
"""
                         f't=${{0%/bin/*}}; echo "$*" >>$t/gh.log; case "$1 $2" in "auth token") exit 1 ;; '
                         f'"api graphql") n=; o=; r=; p=; for a; do case $a in n=*) n=${{a#n=}} ;; o0=*) o=${{a#o0=}} ;; '
                         f'r0=*) r=${{a#r0=}} ;; n0=*) p=${{a#n0=}} ;; o=*) mo=${{a#o=}} ;; r=*) mr=${{a#r=}} ;; esac; done; p=${{p:+$o+$r+$p}}; '
                         f'[ -n "$p" ] && rm $t/read-fails-$p 2>/dev/null && exit 1; '
                         f'[ -n "$p" ] && [ -e $t/merged-$p ] && exec cat $t/read-$p.json; '
                         f"if [ -n \"$p\" ]; then printf '{state_read}' \"$([ -e $t/pr-merged ] && echo MERGED || echo OPEN)\"; "
                         f"else case \"$*\" in *viewerDefaultMergeMethod*) ;; *) printf '{merged_read}' "
                         f"\"$([ -e $t/merge-error ] && cat $t/merge-error >&2 || {{ sed -E "
                         f"\"s/(.state.: .)[A-Z]*/\\1$(cat $t/merge-state 2>/dev/null || echo MERGED)/; "
                         f"s/(.headRefOid.: .)[0-9a-f]*/\\1$(cat $t/merge-head 2>/dev/null || sed -E 's/.*headRefOid.: .([0-9a-f]*).*/\\1/' $t/github-$n.json)/\" "
                         f"$t/github-$n.json | asked \"$*\"; }})\"; exit ;; esac; "
                         f"[ ! -e $t/on-read ] || . $t/on-read; "
                         f"case \"$*\" in *nameWithOwner*) name=$(cat $t/github-name 2>/dev/null || echo $mo/$mr) ;; *) name= ;; esac; "
                         f"printf '{merge_read}' \"$name\" \"$(if [ -e $t/github-$n.json ]; then asked \"$*\" <$t/github-$n.json; else echo null; fi)\"; fi ;; "
                         f'"pr merge") if [ -e $t/merge-fails ]; then echo "head commit does not match" >&2; exit 1; fi; '
                         f'u=${{3#https://github.com/}}; r=${{u#*/}}; '
                         f'touch "$t/merged-$(printf %s "${{u%%/*}}+${{r%%/*}}" | tr "[:upper:]" "[:lower:]")+${{u##*/}}"; '
                         f'[ ! -e "$t/on-merge" ] || . "$t/on-merge" ;; esac')
        stub(bin_, "rex", 't=${0%/bin/*}; [ "$4" = ls ] && exec echo \'{"sessions": []}\'; [ -e "$t/$7.status" ] && exec cat "$t/$7.status"; exit 1')
        stub(bin_, "reason-network", 't=${0%/bin/*}; case $1 in who) f="$t/who-${CLAUDE_CODE_SESSION_ID:-${CODEX_THREAD_ID:-$ANTIGRAVITY_CONVERSATION_ID}}"; '
                                     '[ -e "$f" ] && cat "$f" || echo \'{"person":"me","sessions":[]}\' ;; '
                                     'send) [ -e "$t/send-fails" ] && exit 1; shift; echo "$*" >>"$t/sent" ;; esac')
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID")}
        # The fixture's ps shows a human's terminal to the human check (human.py).
        self.env.update(PATH=f"{bin_}:{ROOT / 'tests/fixtures/bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"),
                        XDG_STATE_HOME=str(t / "xdg"), REASON_NETWORK=str(bin_ / "reason-network"))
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
        (t / "state/machine.json").write_text(json.dumps({"reason": "m"}))
        events = []

        def ev(kind, at=0, actor="driver", **f):
            events.append({"seq": len(events) + 1, "v": 3, "at": iso(at), "actor": actor, "kind": kind, **f})

        for task, pr_n in (("p", 0), ("q", 0), ("r", 1), ("g", 2), ("s", 3), ("h", 4)):
            ev("new", 9000, task=task, title=f"Task {task}", lead=task)
            fields = {"state": "active", "owner": ME}
            fields.update({"pr": f"https://github.com/o/r/pull/{pr_n}"} if pr_n else {})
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
               "h": pr(4, True, 3600, 3 * 3600)}  # h's head is newer than r's, so it is last of the ready PRs
        prs["g"]["diff"] = {"additions": 30, "deletions": 4, "files": 3,
                            "top": [{"path": "a.py", "additions": 20, "deletions": 1}]}
        prs["z"] = dict(pr(5, False, 3600, 3600), state="MERGED", checked_at=iso(60))
        self.prs, self.watching = prs, {}
        self.sync()
        (t / "state/cos-y").mkdir()
        (t / "state/cos-y/events.jsonl").write_text("")

    def sync(self):
        """wakes.db holds a doc per PR of self.prs, its last read, and the cos watch PRs' docs, each due its next poll as
        the loop leaves a PR it read; GitHub reads each one's base and head as that read does."""
        docs = {}
        for s in self.prs.values():
            docs[s["url"]] = {"last": dict(s, read_at=s.get("checked_at") or iso(30))}
            self.on_github(s["number"], s["base"], s["sha"])
        for url, doc in self.watching.items():
            if url in docs:  # A PR a ledger task holds has one last read, its task's.
                docs[url] = dict(doc, last=docs[url]["last"])
            else:
                docs[url] = doc
                self.on_github(doc["last"]["number"], doc["last"]["base"], doc["last"]["sha"])
        due = time.time() + prstate.POLL_S
        for name in ("wakes.db", "wakes.db-wal", "wakes.db-shm"):  # these docs alone
            (self.tmp / "state" / name).unlink(missing_ok=True)
        seed(self.tmp / "state", {("PR", url): dict(doc, due=due) for url, doc in docs.items()})

    def on_github(self, n, base, sha, state="OPEN"):
        """PR n's state, base and head as GitHub reads them right before a merge."""
        (self.tmp / f"github-{n}.json").write_text(json.dumps({"state": state, "baseRefName": base, "headRefOid": sha}))

    def watch(self, *docs):
        self.watching = {url: doc for group in docs for url, doc in group.items()}
        self.sync()

    def docs(self):
        """wakes.db's docs, as the test's cos runs read them."""
        with at(self.tmp / "state"):
            return wakes.read()

    def doc(self, n):
        """PR n's doc in wakes.db, {} for none."""
        return self.docs().get(("PR", f"https://github.com/o/r/pull/{n}"), {})

    def decided(self, n):
        """(head, verdict, reason, who was told) of each decision PR n's doc holds."""
        return [(d["sha"], d["verdict"], d["reason"], d["told"]) for d in self.doc(n).get("decisions") or []]

    def corrupt(self):
        """Bytes that are no SQLite in wakes.db's place, so each read of it fails; sync() writes it anew."""
        for name in ("wakes.db-wal", "wakes.db-shm"):
            (self.tmp / "state" / name).unlink(missing_ok=True)
        (self.tmp / "state/wakes.db").write_bytes(b"not a database\n" * 100)

    def cos(self, *args, input=None, env=None, timeout=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env or self.env,
                              input=input, timeout=timeout)

    def log(self):
        return [json.loads(line) for line in (self.ledger / "events.jsonl").read_text().splitlines()]

    def read(self, name):
        path = self.tmp / name
        return path.read_text() if path.exists() else ""

    def verified(self, wt, ev=None, **over):
        """r's PR 1 head verified as cos evidence judges it: r's worktree wt, its evidence file ev (absolute; by default
        under wt) at the head, citing a reviewer of another model family whose answer this machine's teammate log
        holds at the head (reviewed)."""
        ev = ev or wt / ".cos/evidence.json"
        ev.parent.mkdir(parents=True, exist_ok=True)
        ev.write_text(json.dumps({"pr": "https://github.com/o/r/pull/1", "sha": "1" * 40,
                                  "criteria": [{"criterion": "c", "command": "true", "exit_code": 0, "output_tail": "",
                                                "pass": True}],
                                  "review": [{"where": "x:1", "why": "y"}], "assumptions": [], "open_risks": [],
                                  "consults": [{"teammate": "reviewer", "thread": THREAD, "question": "q",
                                                "outcome": "o"}],
                                  **over}))
        self.reviewed()
        self.append(kind="set", task="r", fields={"worktree": str(wt), "evidence": str(ev), "model": "claude-opus-5-5"})
        return ev

    def reviewed(self, name="reviewer", **fields):
        """The teammate log holds name's one answer to r on th-r, by gpt-6.2-astra at r's PR head, with fields
        (rules, the rows an earlier cos logged, say)."""
        log = self.tmp / f"state/teammates/{name}/requests.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({"from": "r", "outcome": "answered", "session": THREAD, "model": "gpt-6.2-astra",
                                   "head": "1" * 40, **fields}) + "\n")

    def briefed(self, text, **fields):
        """Task r's brief, holding text, and its other fields."""
        (self.tmp / "brief r.md").write_text(text)
        self.append(kind="set", task="r", fields={"brief": str(self.tmp / "brief r.md"), **fields})

    def media(self):
        """Each ready item's media, as cos queue --json prints it."""
        r = self.cos("queue", "--json", timeout=60)  # a read that blocks fails here, not hangs the suite
        self.assertEqual(r.returncode, 0, r.stderr)
        return {i["id"]: i.get("media") for i in json.loads(r.stdout) if i["kind"] == "ready"}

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

    def read_after_merge(self, n):
        """(url, head) of PR n, which the read right after its merge finds MERGED at that head."""
        url = f"https://github.com/o/r/pull/{n}"
        node = {"state": "MERGED", "number": n, "title": f"PR {n}", "url": url, "headRefOid": f"{n}" * 40,
                "baseRefName": "main", "mergeable": "UNKNOWN", "reviewDecision": "APPROVED", "updatedAt": iso(0)}
        (self.tmp / f"read-o+r+{n}.json").write_text(json.dumps({"data": {"v": {"login": "o"},
                                                                      "p0": {"pullRequest": node}}}))
        return url, f"{n}" * 40

    def decide_noted(self, *args, code=0):
        """cos decide, noting at its wakes.hurry what a read the loop made then would find done (noted())."""
        r = subprocess.run(["python3", "-c", NOTING, str(ROOT / "cos/bin"), str(self.tmp / "noted"),
                            str(self.ledger / "events.jsonl"), str(self.tmp / "sent"), str(self.tmp / "refused"), *args],
                           capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def noted(self):
        return [json.loads(line) for line in self.read("noted").splitlines()]

    def g_record(self):
        """g's conversation, as the directory records it."""
        path = self.ledger / "events.jsonl"
        n = len(path.read_text().splitlines())
        with path.open("a") as f:
            f.write(json.dumps({"seq": n + 1, "v": 3, "at": iso(0), "actor": "directory", "kind": "set", "task": "g",
                                "fields": {"lead_conversation": "claude-code:conv-g"}}) + "\n")

    def merges(self):
        return [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]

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

    def live(self):
        """Every question of the decisions waiting now, in queue order, as `cos asker --wait` prints them one at a
        time."""
        code = (f"import json, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import review_queue; "
                f"print(json.dumps([q for i in review_queue.waiting({str(self.ledger)!r}, review_queue.wake_docs()) "
                "for q in review_queue.questions([i])]))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.asker_env())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def question(self, qid):
        return next(q for q in self.live() if q["question"].endswith(f"[cos {qid}]"))

    def ask(self, event, questions, tid, answers=None, env=None):
        """The asker's AskUserQuestion call tid as Claude Code hands it to a PreToolUse or PostToolUse hook."""
        given = {"questions": questions, **({"answers": answers} if answers else {})}
        done = {"tool_response": {"questions": questions, "answers": answers or {}}} if event == "PostToolUse" else {}
        return self.hook(event, env, tool_name="AskUserQuestion", tool_input=given, tool_use_id=tid, **done)

    def decisions(self):
        return [(e["item"], e["verdict"], e["reason"]) for e in self.log() if e["kind"] == "decision"]


class Queue(Machine):
    """What the queue lists, in what order, and what holds a row back."""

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
        self.assertEqual((ready["task"], ready["pr"], ready["sha"], ready["repo"]),
                         ("g", "https://github.com/o/r/pull/2", "2" * 40, "o/r"))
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
        # As the loop's read derives it from a wait that found the head with no checks 10 minutes ago: past its grace.
        s = dict(prstate.derive(prstate.github_facts(node),
                                prstate.prior(None, {"sha": "3" * 40, "no_checks_since": iso(600)}), time.time()),
                 task_url=url)
        self.prs["s"] = s
        self.sync()
        ready = {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] == "ready"}
        self.assertIn("cos-x:ready:s", ready)
        self.assertEqual(ready["cos-x:ready:s"]["status"], {"status": "ok", "detail": "checks BLOCKED · review APPROVED"})

    def test_a_pr_whose_lead_is_woken_for_no_more_bot_review_is_stalled_at_once(self):
        feedback = [{"who": "bot", "bot": True, "at": iso(900 - h), "head": f"h{h}"} for h in range(4)]
        line = "#3 PR 3 (review REVIEW_REQUIRED, checks SUCCESS)"
        for flags, more, asks in (
                (["review-threads"], {}, [f"4 bot review rounds, lead not woken: {line}"]),
                (["review-threads"], {"feedback": feedback[:3]}, []),
                (["review-threads", "conflict"], {}, [])):  # the lead is woken for its conflict
            with self.subTest(flags=flags, more=list(more)):
                facts = pr_facts(3, sha="3" * 40, flags=flags, title="PR 3", threads=[{"id": "T", "seen": "", "people": []}],
                                 updated_at=iso(60), **dict({"feedback": feedback}, **more))
                self.prs["s"] = dict(prstate.derive(facts, {}, time.time()), task_url=facts["url"])
                self.sync()
                items = [i for i in json.loads(self.cos("queue", "--json").stdout) if i["task"] == "s"]
                self.assertEqual([(i["kind"], i["ask"], i["sha"]) for i in items], [("stalled", a, "3" * 40) for a in asks])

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

    def test_a_ready_pr_whose_task_has_a_check_is_stalled_until_cos_evidence_verifies_its_head(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue

        def items():
            return {i["id"]: i for i in json.loads(self.cos("queue", "--json").stdout)
                    if i["task"] in ("r", "g") and i["kind"] in ("ready", "stalled")}

        def rows():
            return {k: i["ask"] for k, i in items().items()}

        def stalled(why):  # r's ask, one line cut to 200 characters as every ask is
            return prstate.one_line(f"not verified at 1111111: {why}: {line}")

        sha, line = "1" * 40, "#1 PR 1 (review APPROVED, checks SUCCESS)"
        self.append(kind="set", task="r", fields={"check": "make test"})
        # g has neither a check nor a brief, and no evidence file: ready as before. r has a check and no evidence.
        self.assertEqual(rows(), {"cos-x:stalled:r": stalled("needs fields pr, worktree and evidence"),
                                  "cos-x:ready:g": "merge #2 PR 2 (review APPROVED, checks SUCCESS)"})
        # Either field cos start stores from a brief holds a task with neither a check nor a brief too.
        kept = (self.ledger / "events.jsonl").read_bytes()
        for field in ("needs_review", "done_items"):
            self.append(kind="set", task="g", fields={field: "2"})
            self.assertIn("cos-x:stalled:g", rows(), field)
            (self.ledger / "events.jsonl").write_bytes(kept)
        ev = self.verified(self.tmp / "wt r")
        self.assertEqual(rows()["cos-x:stalled:r"], stalled("verify: no record; run cos verify"))
        verify = self.tmp / "state/verify"
        verify.mkdir()
        (verify / f"{sha}.running").touch()  # the marker a run makes before its record
        record = {"sha": sha, "command": "make test", "exit": 2, "verdict": "fail", "why": ["not run or failed: a.sh"]}
        passed = dict(record, exit=0, verdict="pass", why=[])
        for written, why in ((record, "not run or failed: a.sh"), (dict(record, why=[""]), "failed"),
                             (dict(passed, command="make ci"), "for another command")):
            (verify / f"{sha}.json").write_text(json.dumps(written))
            self.assertEqual(rows()["cos-x:stalled:r"], stalled(f"verify: {why}; run cos verify"))
        (verify / f"{sha}.json").write_text(json.dumps(passed))
        r = items()["cos-x:ready:r"]
        self.assertEqual(r["ask"], f"merge {line}{WORD}")
        # A title that fills the ask's 200 characters is cut, the label after it whole, in the listing too.
        self.prs["r"]["title"] = "t" * 250
        self.sync()
        cut = prstate.one_line(f"merge #1 {'t' * 250} (review APPROVED, checks SUCCESS)")
        self.assertEqual(items()["cos-x:ready:r"]["ask"], cut + WORD)
        listed, = (x for x in self.cos("queue").stdout.splitlines() if "cos-x:ready:r " in x)
        self.assertTrue(listed.endswith(cut + WORD), listed)
        # In a C locale with Python's UTF-8 mode off, a label the locale cannot encode is listed escaped.
        crit = {"criterion": "caf\u00e9", "command": "true", "exit_code": 0, "output_tail": "", "pass": True}
        self.verified(self.tmp / "wt r", ev, criteria=[crit])
        got = self.cos("queue", env=dict(self.env, LC_ALL="C", LANG="C", PYTHONUTF8="0", PYTHONIOENCODING=""))
        listed, = (x for x in got.stdout.splitlines() if "cos-x:ready:r " in x)
        self.assertTrue(listed.endswith(cut + "; 1 criterion on the lead's word: caf\\xe9"), (listed, got.stderr))
        # One its lead said fails stalls it, as main's queue did.
        self.verified(self.tmp / "wt r", ev, criteria=[dict(crit, criterion="c", **{"pass": False})])
        self.assertEqual(rows()["cos-x:stalled:r"],
                         prstate.one_line(f"not verified at 1111111: fails: c (exit 0): true: #1 {'t' * 250} "
                                          "(review APPROVED, checks SUCCESS)"))
        self.verified(self.tmp / "wt r", ev)
        self.prs["r"]["title"] = "PR 1"
        self.sync()
        # Its judge posts no commit status: gh is asked neither who is logged in nor to post.
        self.assertEqual([c for c in self.read("gh.log").splitlines() if "auth status" in c or "statuses" in c], [])
        question, = review_queue.questions([r])
        self.assertTrue(question["question"].startswith("Merge #1 PR 1? "), question["question"])
        # The verdict is the whole of cos evidence's, not the record's alone: evidence at another head stalls it.
        self.verified(self.tmp / "wt r", ev, sha="2" * 40)
        self.assertEqual(rows()["cos-x:stalled:r"], stalled(f"stale: evidence at {'2' * 40}, PR head {sha}"))
        self.verified(self.tmp / "wt r", ev)
        # A run at its head in progress: still stalled, saying so, though the record there passed.
        with (verify / f"{sha}.running").open("w") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(rows()["cos-x:stalled:r"], stalled("verify: running; run cos verify"))

    def test_a_ready_pr_is_judged_by_the_one_ledger_show_after_the_board(self):
        # r verified at its head with check make test and no reviewer, which its task, with no brief, does not need.
        self.verified(self.tmp / "wt r", consults=[])
        self.append(kind="set", task="r", fields={"check": "make test"})
        verify = self.tmp / "state/verify"
        verify.mkdir()
        (verify / f"{'1' * 40}.running").touch()  # the marker a run makes before its record
        (verify / f"{'1' * 40}.json").write_text(json.dumps({"sha": "1" * 40, "command": "make test", "exit": 0,
                                                            "verdict": "pass", "why": []}))
        bin_ = self.tmp / "bin"
        (bin_ / "ledger").rename(bin_ / "ledger-real")

        def rows(then):  # r's PR rows, its ledger show running then (sh) in place of the plain show
            stub(bin_, "ledger", f'[ "$1 $2" = "show r" ] || exec {bin_}/ledger-real "$@"\n{then}')
            return {i["id"]: i["ask"] for i in json.loads(self.cos("queue", "--json").stdout)
                    if i["task"] == "r" and i["kind"] in ("ready", "stalled")}

        changed = {"cos-x:stalled:r": "not verified at 1111111: its task changed while it was read: #1 PR 1 (review "
                                      "APPROVED, checks SUCCESS)"}
        # A field set after the board's read: the fields judged are not the ones listed.
        self.assertEqual(rows(f'{bin_}/ledger-real set r progress=half --as driver >/dev/null\n'
                              f'exec {bin_}/ledger-real "$@"'), changed)
        # The task moves to PR 9 after the board's read.
        self.assertEqual(rows(f'{bin_}/ledger-real "$@" | sed \'s#/pull/1"#/pull/9"#g\''), changed)
        # Read alike by the board and the show: ready.
        plain = f'exec {bin_}/ledger-real "$@"'
        self.assertEqual(rows(plain), {"cos-x:ready:r": f"merge #1 PR 1 (review APPROVED, checks SUCCESS){WORD}"})
        # One set moves the task to PR 9 and clears its gates after the board's read: no gate is left to judge it by.
        self.assertEqual(rows(f'{bin_}/ledger-real set r pr=https://github.com/o/r/pull/9 check= brief= --as driver '
                              f'>/dev/null\n{plain}'), changed)
        # Back on PR 1 with no gate, a field the merge offer does not read, set between the reads, leaves it ready.
        self.append(kind="set", task="r", actor="driver", fields={"pr": "https://github.com/o/r/pull/1"})
        self.assertEqual(rows(f'{bin_}/ledger-real set r progress=done --as driver >/dev/null\n{plain}'),
                         {"cos-x:ready:r": "merge #1 PR 1 (review APPROVED, checks SUCCESS)"})
        # So does a move from active to review between the reads: the task is still open.
        self.assertEqual(rows(f'{bin_}/ledger-real set r state=review --as driver >/dev/null\n{plain}'),
                         {"cos-x:ready:r": "merge #1 PR 1 (review APPROVED, checks SUCCESS)"})
        # The chief drops it between the reads, its fields alike: no merge offer.
        self.assertEqual(rows(f'{bin_}/ledger-real set r state=dropped --as driver >/dev/null\n{plain}'),
                         changed)

    def test_a_ready_pr_that_needs_a_review_is_stalled_until_a_reviewer_answers_at_its_head(self):
        def rows():
            return {i["id"]: i["ask"] for i in json.loads(self.cos("queue", "--json").stdout)
                    if i["task"] in ("r", "g") and i["kind"] in ("ready", "stalled")}

        line = "#1 PR 1 (review APPROVED, checks SUCCESS)"
        self.verified(self.tmp / "wt r")
        self.briefed("## Scope\nThis repo.\n", needs_review="it moves a merge gate")
        self.assertEqual(rows(), {"cos-x:ready:r": f"merge {line}{WORD}",
                                  "cos-x:ready:g": "merge #2 PR 2 (review APPROVED, checks SUCCESS)"})
        self.reviewed(head="2" * 40)
        self.assertTrue(rows()["cos-x:stalled:r"].startswith("not verified at 1111111: independent review: "), rows())
        (self.tmp / "state/teammates/reviewer/requests.jsonl").unlink()
        self.assertTrue(rows()["cos-x:stalled:r"].startswith("not verified at 1111111: independent review: none at 1111111: "),
                        rows())
        # Its first problem names it: with a check field and no record, the record's.
        self.append(kind="set", task="r", fields={"check": "make test"})
        self.assertEqual(rows()["cos-x:stalled:r"], prstate.one_line(
            f"not verified at 1111111: verify: no record; run cos verify: {line}"))

    def test_a_ready_pr_of_a_task_with_no_lead_is_stalled_as_cos_evidence_and_cos_verify_refuse_the_task(self):
        # The chief's own task, made as the chief makes one (ledger new with no --lead), with a check and a ready PR.
        env = dict(self.env, LEDGER_DIR=str(self.ledger))
        for args in (("new", "c", "Task c"), ("set", "c", "pr=https://github.com/o/r/pull/6", "check=make test",
                                              f"worktree={self.tmp / 'wt c'}", "evidence=.cos/evidence.json")):
            subprocess.run(["ledger", *args], env=env, check=True, capture_output=True)
        self.prs["c"] = pr(6, True, 3600, 3600)
        self.sync()

        def row():
            return {i["id"]: i["ask"] for i in json.loads(self.cos("queue", "--json").stdout) if i["task"] == "c"}

        line = "#6 PR 6 (review APPROVED, checks SUCCESS)"
        self.assertEqual(row(), {"cos-x:stalled:c": f"not verified at 6666666: not a lead's task: {line}"})
        r = self.cos("evidence", "c", env=env)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (1, "", "cos-evidence: c: not a lead's task\n"))
        r = self.cos("verify", "c", env=env)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", "cos verify: c: not a lead's task\n"))
        self.assertFalse((self.tmp / "state/verify").exists())
        # Given a lead, the same task is judged on its evidence.
        subprocess.run(["ledger", "set", "c", "lead=c"], env=env, check=True, capture_output=True)
        self.assertEqual(row(), {"cos-x:stalled:c": f"not verified at 6666666: no evidence file "
                                                    f"{self.tmp / 'wt c/.cos/evidence.json'}: {line}"})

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
        self.verified(wt, self.tmp / "evidence r.json")  # kept outside the worktree, which goes below
        self.append(kind="set", task="r", fields={"check": "make test"})
        verify = self.tmp / "state/verify"
        verify.mkdir()
        (verify / f"{sha}.running").touch()  # the marker a run makes before its record
        passed = {"sha": sha, "command": "make test", "exit": 0, "verdict": "pass", "why": [],
                  "units": {"removed": ["c.sh"]}, "skipped": 2, "base": base, "default_branch": "main"}
        (verify / f"{sha}.json").write_text(json.dumps(passed))

        def ready():
            return next(i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:r")

        r = ready()
        self.assertEqual(r["ask"], f"merge {line} (verified on main@{base[:7]}, 2 behind){WORD}")
        # The merge question leaves out how far behind, which moves as origin does.
        question, = review_queue.questions([r])
        self.assertTrue(question["question"].startswith("Merge #1 PR 1? "), question["question"])
        (verify / f"{sha}.json").write_text(json.dumps(dict(passed, units=None, skipped=None)))
        git("update-ref", "refs/remotes/origin/main", base)
        self.assertEqual(ready()["ask"], f"merge {line} (verified on main@{base[:7]}){WORD}")
        # A worktree git cannot read counts nothing behind.
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.append(kind="set", task="r", fields={"worktree": str(self.tmp / "gone")})
        self.assertEqual(ready()["ask"], f"merge {line} (verified on main@{base[:7]}){WORD}")
        # A record that names no default branch, from before cos verify merged a head onto its base, names none.
        (verify / f"{sha}.json").write_text(json.dumps({k: v for k, v in passed.items() if k != "default_branch"}))
        self.assertEqual(ready()["ask"], f"merge {line}{WORD}")

    def test_a_ready_prs_captures_at_its_head_are_its_media(self):
        wt, head = self.tmp / "wt", "1" * 40
        (wt / ".cos/captures").mkdir(parents=True)
        for name in ("row.png", "old.png", "short.png", "run.mp4"):
            (wt / ".cos/captures" / name).write_bytes(name.encode())
        (wt / "ev.json").write_text(json.dumps({"captures": [
            {"path": ".cos/captures/row.png", "kind": "still", "sha": head},
            {"path": ".cos/captures/old.png", "kind": "still", "sha": "9" * 40},
            {"path": ".cos/captures/short.png", "kind": "still", "sha": head[:6]},
            {"path": str(wt / ".cos/captures/run.mp4"), "kind": "clip", "sha": head[:7]}]}))
        self.append(kind="set", task="r", fields={"worktree": str(wt), "evidence": "ev.json"})
        caps = wt.resolve() / ".cos/captures"
        got = self.media()
        self.assertEqual(got["cos-x:ready:r"], [{"kind": "still", "path": str(caps / "row.png")},
                                                 {"kind": "clip", "path": str(caps / "run.mp4")}])
        self.assertEqual(got["cos-x:ready:g"], [])  # a task with no worktree
        # A new head: the captures of the old one are not its.
        self.prs["r"]["sha"] = "7" * 40
        self.sync()
        self.assertEqual(self.media()["cos-x:ready:r"], [])

    def test_a_capture_outside_its_worktrees_captures_or_past_its_kinds_limit_is_no_media(self):
        wt, head = self.tmp / "wt", "1" * 40
        caps = wt / ".cos/captures"
        caps.mkdir(parents=True)
        (wt / "secret.png").write_bytes(b"secret")
        (caps / "out.png").symlink_to(wt / "secret.png")
        for name in [f"s{n}.png" for n in range(5)] + ["a.mp4", "b.webm", "notes.txt"]:
            (caps / name).write_bytes(b"x")
        with open(caps / "big.png", "wb") as f:
            f.truncate(32 * 2**20 + 1)
        listed = [("secret.png", "still"), (".cos/captures/../../secret.png", "still"), (".cos/captures/out.png", "still"),
                  (".cos/captures/notes.txt", "still"), (".cos/captures/big.png", "still"),
                  (".cos/captures/a.mp4", "still"), (".cos/captures/s0.png", "clip"), (".cos/captures/s0.png", "movie"),
                  (".cos/captures/a.mp4", "clip")] + [(f".cos/captures/s{n}.png", "still") for n in range(5)] + \
            [(".cos/captures/b.webm", "clip")]
        evidence = wt / ".cos/evidence.json"
        evidence.write_text(json.dumps({"captures": [{"path": p, "kind": k, "sha": head} for p, k in listed]}))
        self.append(kind="set", task="r", fields={"worktree": str(wt)})
        shown = [("clip", "a.mp4")] + [("still", f"s{n}.png") for n in range(4)]
        self.assertEqual(self.media()["cos-x:ready:r"],
                         [{"kind": k, "path": str(caps.resolve() / name)} for k, name in shown])
        # A captures folder that is a symlink out of its worktree.
        other = self.tmp / "other"
        (other / ".cos").mkdir(parents=True)
        (other / ".cos/captures").symlink_to(caps)
        (other / ".cos/evidence.json").write_text(evidence.read_text())
        self.append(kind="set", task="r", fields={"worktree": str(other)})
        self.assertEqual(self.media()["cos-x:ready:r"], [])
        # An evidence file that is no JSON, or whose captures are no list.
        self.append(kind="set", task="r", fields={"worktree": str(wt)})
        for bad in ("{", json.dumps({"captures": 5})):
            evidence.write_text(bad)
            self.assertEqual(self.media()["cos-x:ready:r"], [], bad)
        # An entry of the wrong types or missing a field is left out, and its siblings kept.
        evidence.write_text(json.dumps({"captures": [
            {}, {"path": 5, "kind": "still", "sha": head}, ".cos/captures/s0.png",
            {"path": ".cos/captures/s1.png", "kind": "still"}, {"path": ".cos/captures/s2.png", "kind": "still", "sha": head}]}))
        self.assertEqual(self.media()["cos-x:ready:r"], [{"kind": "still", "path": str(caps.resolve() / "s2.png")}])

    def test_an_evidence_path_that_is_no_regular_file_of_at_most_1_mb_gives_no_media_and_never_blocks(self):
        wt, head = self.tmp / "wt", "1" * 40
        caps = wt / ".cos/captures"
        caps.mkdir(parents=True)
        (caps / "row.png").write_bytes(b"x")
        listed = json.dumps({"captures": [{"path": ".cos/captures/row.png", "kind": "still", "sha": head}]})
        (wt / "ev.json").write_text(listed)
        os.mkfifo(wt / "fifo.json")  # no writer: a blocking open of it waits forever
        (wt / "link.json").symlink_to(wt / "ev.json")
        (wt / "big.json").write_text(listed + " " * 2**20)
        self.append(kind="set", task="r", fields={"worktree": str(wt), "evidence": "ev.json"})
        self.assertEqual(self.media()["cos-x:ready:r"], [{"kind": "still", "path": str(caps.resolve() / "row.png")}])
        self.append(kind="set", task="r", fields={"worktree": str(wt), "evidence": "link.json"})  # as cos evidence reads it
        self.assertEqual(self.media()["cos-x:ready:r"], [{"kind": "still", "path": str(caps.resolve() / "row.png")}])
        for name in ("fifo.json", "big.json"):
            self.append(kind="set", task="r", fields={"worktree": str(wt), "evidence": name})
            self.assertEqual(self.media()["cos-x:ready:r"], [], name)

    def test_a_capture_whose_path_is_no_utf_8_is_no_media(self):
        # The page puts each path in a URL, and encodeURIComponent throws on the lone surrogate such a name reads as.
        wt, head, name = self.tmp / "wt", "1" * 40, os.fsdecode(b"\xff.png")
        caps = wt / ".cos/captures"
        caps.mkdir(parents=True)
        try:
            (caps / name).write_bytes(b"x")
        except OSError as exc:
            if exc.errno not in (errno.EILSEQ, errno.EINVAL):
                raise
            self.skipTest(f"this volume refuses a name that is no UTF-8 (APFS does): {exc}")
        (caps / "row.png").write_bytes(b"x")
        (wt / ".cos/evidence.json").write_text(json.dumps({"captures": [
            {"path": f".cos/captures/{name}", "kind": "still", "sha": head},
            {"path": ".cos/captures/row.png", "kind": "still", "sha": head}]}))
        self.append(kind="set", task="r", fields={"worktree": str(wt)})
        self.assertEqual(self.media()["cos-x:ready:r"], [{"kind": "still", "path": str(caps.resolve() / "row.png")}])

    def test_a_cos_watch_pr_an_open_task_holds_is_left_to_its_ledger_item(self):
        # h's PR 4 and g's PR 2 are listed once each, as the ledger's items.
        self.watch(watched(4), watched(2), watched(7))
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        ids = [i["id"] for i in json.loads(r.stdout) if i["kind"] == "ready"]
        self.assertEqual(ids, ["cos-x:ready:g", "watch:ready:o/r#7", "cos-x:ready:r", "cos-x:ready:h"])

    def test_a_watch_id_never_decides_a_pr_an_open_task_holds(self):
        # r's PR 1 reads ready and is watched, but its ledger item is stalled: its head is not verified.
        self.append(kind="set", task="r", fields={"check": "make test"})
        self.watch(watched(1), watched(7))
        self.assertIn("cos-x:stalled:r", [i["id"] for i in json.loads(self.cos("queue", "--json").stdout)])
        before = self.docs()
        self.assertIn("cos decide: watch:ready:o/r#1 is not in the queue",
                      self.decide("watch:ready:o/r#1", "approve", code=1))
        self.assertEqual((self.merges(), self.docs()), ([], before))
        # PR 7, which no task holds, still decides through its watch id.
        self.assertIn("merged https://github.com/o/r/pull/7", self.decide("watch:ready:o/r#7", "approve"))

    def test_a_watch_id_is_refused_while_a_ledger_cannot_be_read(self):
        # cos-y may hold PR 7, so its decision waits until cos-y reads again.
        self.watch(watched(7))
        (self.tmp / "state/cos-y/events.jsonl").write_text("not json\n")
        before = self.docs()
        out = self.decide("watch:ready:o/r#7", "approve", code=1)
        self.assertIn("cos decide: watch:ready:o/r#7: a ledger that may hold its PR could not be read; nothing recorded",
                      out)
        self.assertIn(f"{self.tmp / 'state/cos-y'}: ledger read failed", out)
        self.assertEqual((self.merges(), self.docs()), ([], before))

    def test_the_asker_of_a_ledger_named_watch_asks_while_another_ledger_cannot_be_read(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        (self.tmp / "state/watch").mkdir()
        ask = {"seq": 1, "v": 3, "at": iso(60), "actor": "driver", "kind": "ask", "task": None, "to": "human",
               "text": "Ship it?", "options": []}
        (self.tmp / "state/watch/events.jsonl").write_text(json.dumps(ask) + "\n")
        (self.tmp / "state/cos-y/events.jsonl").write_text("not json\n")
        with mock.patch.dict(os.environ, self.env, clear=True):
            objects = review_queue.wake_docs()
            self.assertIsNotNone(objects)  # with none, a ledger named watch reads no other ledger
            self.assertEqual([i["id"] for i in review_queue.waiting(str(self.tmp / "state/watch"), objects)],
                             ["watch:ask:#1"])
            self.assertIsNone(review_queue.waiting(str(self.tmp / "state/cos-y"), objects))

    def test_a_queue_of_one_ledger_lists_only_its_items(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        self.watch(watched(7))
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(review_queue.queue(only="cos-y")[0], [])
            self.assertEqual({i["ledger"] for i in review_queue.queue(only="cos-x")[0]}, {"cos-x"})
            self.assertEqual([i["id"] for i in review_queue.queue(only="watch")[0]], ["watch:ready:o/r#7"])

    def test_a_cos_watch_pr_is_ready_while_its_doc_reads_it_ready_and_undecided(self):
        self.watch(watched(7), watched(8, ready=False), watched(9, subs=("declined",)),
                   watched(10, decisions=[{"sha": "1" * 40, "verdict": "approve"}, {"sha": "10" * 40, "verdict": "note"}]),
                   watched(11, decisions=[{"sha": "11" * 40, "verdict": "reject"}]),
                   watched(12, subs=("declined", "offline")), watched(13, via="push"))
        before = self.docs()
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
        self.assertEqual([i.get("media") for i in ready], [[]] * 6)  # every ready item's, a cos watch PR's included
        self.assertIn(" watch:ready:o/r#7  4h  -  https://github.com/o/r/pull/7  merge #7 PR 7", self.cos("queue").stdout)
        self.assertEqual(self.docs(), before)  # cos queue writes nothing

    def test_an_unreadable_wakes_db_lists_the_prompts_and_asks_and_says_so(self):
        self.corrupt()
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 1)
        self.assertEqual([i["id"] for i in json.loads(r.stdout)],
                         ["cos-x:prompt:p", "cos-x:ask:#13", "cos-x:ask:#15"])
        self.assertEqual(r.stderr, "cos queue: wakes.db not read: ready, stalled and cos watch PRs are not listed: "
                                   f"{self.tmp / 'state/wakes.db'}: file is not a database\n")

    def test_a_ledger_named_watch_decides_in_its_ledger(self):
        (self.tmp / "state/watch").mkdir()
        ask = {"seq": 1, "v": 3, "at": iso(60), "actor": "driver", "kind": "ask", "task": None, "to": "human",
               "text": "Ship it?", "options": []}
        (self.tmp / "state/watch/events.jsonl").write_text(json.dumps(ask) + "\n")
        self.chief(self.tmp / "state/watch")
        before = self.docs()
        self.assertIn("answered inbox item #1: approve", self.decide("watch:ask:#1", "approve"))
        self.assertEqual(self.docs(), before)

    def test_decide_on_a_cos_watch_pr_is_recorded_in_its_pr_doc_once_per_head(self):
        url, sha = "https://github.com/o/r/pull/7", "7" * 40
        self.watch(watched(7))
        before = len(self.log())
        out = self.decide("watch:ready:o/r#7", "approve")
        self.assertEqual(out, f"recorded in {url}'s PR doc: approve watch:ready:o/r#7\n"
                              f"merged {url} at 7777777 (squash)\n")
        self.assertEqual(self.merges(), [f"pr merge {url} --squash --match-head-commit {sha}"])
        self.assertEqual(self.decided(7), [(sha, "approve", "", None)])
        self.assertEqual(len(self.log()), before)
        self.assertIn("is not in the queue", self.decide("watch:ready:o/r#7", "approve", code=1))
        # Undecided again: a note is recorded once per reason, and leaves the item in the queue.
        self.watch(watched(7))
        self.assertEqual(self.decide("watch:ready:o/r#7", "note", "--reason", "nice"),
                         f"recorded in {url}'s PR doc: note watch:ready:o/r#7\n")
        self.assertIn("cos decide: watch:ready:o/r#7 was decided at 7777777 already; nothing recorded",
                      self.decide("watch:ready:o/r#7", "note", "--reason", "nice", code=1))
        self.decide("watch:ready:o/r#7", "note", "--reason", "nicer")
        # A reject whose reason reaches no subscriber (none has an address): recorded, and the human tells it.
        self.assertIn(f"cos decide: no subscriber of {url} was reached; tell it yourself: split it",
                      self.decide("watch:ready:o/r#7", "reject", "--reason", "split it", code=1))
        self.assertEqual(self.decided(7), [(sha, "note", "nice", None), (sha, "note", "nicer", None),
                                           (sha, "reject", "split it", "")])
        self.assertEqual((self.sends(), self.merges()), ([], [f"pr merge {url} --squash --match-head-commit {sha}"]))
        (self.tmp / "merge-fails").write_text("")
        self.watch(watched(7))
        before = self.docs()
        self.assertIn("was not merged, nothing recorded", self.decide("watch:ready:o/r#7", "approve", code=1))
        self.assertEqual(self.docs(), before)

    def test_a_watch_reject_reaches_the_first_active_subscriber_reason_reaches_the_owner_first(self):
        # PR 7's owner, second in line, at the address Reason gives its conversation over the one it stored; PR 8's
        # owner, offline, is passed over for the next active subscriber, which Reason knows no address for, at the
        # address it stored.
        (self.tmp / "who-w1").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/w1@m", "since": 1}]}))
        sub = lambda conv, address, status="active": dict(wakes.DEFAULTS, conv=f"claude-code:{conv}", via="watch",
                                                          address=address, status=status)
        seven, eight = watched(7), watched(8)
        seven["https://github.com/o/r/pull/7"].update(
            owner="claude-code:w1", subscribers=[sub("w0", "me/w0@m"), sub("w1", "me/w1-stored@m")])
        eight["https://github.com/o/r/pull/8"].update(
            owner="claude-code:w3", subscribers=[sub("w2", "me/w2@m"), sub("w3", "me/w3@m", "offline")])
        self.watch(seven, eight)
        for n, told in ((7, "me/w1@m"), (8, "me/w2@m")):
            self.assertEqual(self.decide(f"watch:ready:o/r#{n}", "reject", "--reason", "split it"),
                             f"recorded in https://github.com/o/r/pull/{n}'s PR doc: reject watch:ready:o/r#{n}\n"
                             f"told {told}\n")
            self.assertEqual(self.decided(n), [(f"{n}" * 40, "reject", "split it", told)])
        self.assertEqual(self.read("sent"), "".join(
            f"{told} cos decide: the human rejected https://github.com/o/r/pull/{n} @ {f'{n}' * 7}: split it\n"
            "Treat it as changes requested: fix what it names, push once, end your turn.\n"
            for n, told in ((7, "me/w1@m"), (8, "me/w2@m"))))

    def test_a_cos_watch_pr_merges_only_into_the_base_its_doc_read_at_its_ready_head(self):
        pr, sha = "https://github.com/o/r/pull/7", "7" * 40
        for read, github, why in (
                # Retargeted on GitHub at the same head before the loop read it again.
                ({"number": 7, "sha": sha, "base": "main"}, "release",
                 "its base is release on GitHub, not main as shown"),
                # Its doc's last read is at another head than its ready one, so no base was read at the ready head.
                ({"number": 7, "sha": "9" * 40, "base": "main"}, "main", "cannot check its base: none was read")):
            with self.subTest(why=why):
                self.watch(watched(7, last=read))
                self.on_github(7, github, sha)
                before = self.docs()
                self.assertIn(f"cos decide: {pr} was not merged, nothing recorded: {why}",
                              self.decide("watch:ready:o/r#7", "approve", code=1))
                self.assertEqual((self.merges(), self.docs()), ([], before))
        self.watch(watched(7))
        self.assertIn(f"merged {pr} at 7777777 (squash)", self.decide("watch:ready:o/r#7", "approve"))
        self.assertEqual(self.merges(), [f"pr merge {pr} --squash --match-head-commit {sha}"])

    def test_only_a_pr_url_exactly_as_github_writes_one_reaches_gh_pr_merge(self):
        # A compare key names no PR: a watched doc keyed by one lists no item. merge refuses one, and a PR URL with
        # more to it than GitHub writes, before gh.
        compare = "https://github.com/o/r/compare/main...feat#cos-x/r"
        self.watch({compare: doc for doc in watched(7).values()})
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(compare, r.stdout)
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        for pr in (compare, "https://github.com/o/r/pull/7/files",
                   "https://github.com/o/r/pull/7#https://github.com/x/y/pull/3", "HTTPS://GITHUB.COM/o/r/PULL/7"):
            item = {"id": "watch:ready:o/r#7", "pr": pr, "sha": "7" * 40, "base": "main"}
            why = f"no PR URL as GitHub writes one and head to merge: {pr}"
            with self.subTest(pr), mock.patch.object(review_queue, "run") as run:
                self.assertEqual(review_queue.merge(item), (False, why))
                self.assertEqual(review_queue.act_watch(item, item["id"], "approve", ""),
                                 (1, f"cos decide: {pr} was not merged, nothing recorded: {why}"))
            run.assert_not_called()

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


class Decide(Machine):
    """cos decide, cos queue --next and the page: what each records, merges and sends, and what each refuses."""

    def test_a_ledger_whose_inbox_cannot_be_read_gives_no_ready_pr_to_approve(self):
        (self.tmp / "inbox-fails").touch()
        out = self.decide("cos-x:ready:r", "approve", code=1)
        self.assertIn("cos-x:ready:r is not in the queue", out)
        self.assertIn("ledger read failed", out)
        self.assertNotIn("pr merge", self.read("gh.log"))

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
        self.assertIn("merged https://github.com/o/r/pull/1 at 1111111 (squash)", out)
        merges = [c for c in self.read("gh.log").splitlines() if c.startswith("pr merge")]
        self.assertEqual(merges, [f"pr merge https://github.com/o/r/pull/1 --squash --match-head-commit {'1' * 40}"])
        self.assertEqual((self.decision()["verdict"], self.decision()["sha"]), ("approve", "1" * 40))
        # The lead learns of the merge from the poller's end notice: no send, and no item for a later run to send.
        self.assertNotIn("told", out)
        self.assertEqual(self.sends(), [])
        self.assertFalse([e for e in self.log() if str(e.get("key") or "").startswith("decision:")])
        ids =[i["id"] for i in json.loads(self.cos("queue", "--json").stdout)]
        self.assertNotIn("cos-x:ready:r", ids)
        self.assertNotIn("cos-x:alert:#16", ids)
        r = subprocess.run(["ledger", "decide", "r", "reject", "--id", "cos-x:ready:r", "--kind", "ready",
                            "--reason", "x", "--sha", "1" * 40, "--as", "human"], capture_output=True, text=True,
                           env=dict(self.env, LEDGER_DIR=str(self.ledger)))
        self.assertIn("was decided at this head already", r.stderr)

    def test_approve_a_ready_pr_with_a_reason_merges_it_and_tells_its_lead(self):
        out = self.decide("cos-x:ready:r", "approve", "--reason", "nice tests")
        self.assertIn("merged https://github.com/o/r/pull/1 at 1111111 (squash)", out)
        self.assertIn("told r: sent to its session", out)
        self.assertEqual(self.sends(), ["me/r@m cos decide: the human decided cos-x:ready:r (your PR "
                                        "https://github.com/o/r/pull/1 @ 1111111): approve, merged it (squash), "
                                        "reason: nice tests"])

    def test_a_merge_cos_queue_makes_is_due_a_read_at_once_once_its_decision_is_recorded_and_told(self):
        # The merged PR's doc due at once, so the loop's next pass reads it and sends its end notice, which may close
        # the lead: by the time of wakes.hurry the decision is recorded and the lead's line sent.
        url, _ = self.read_after_merge(2)
        before, key = self.docs(), ("PR", url)
        self.assertIn(f"merged {url} at 2222222 (squash)", self.decide_noted("cos-x:ready:g", "approve"))
        after = self.docs()
        self.assertEqual((after[key]["due"], after[key]["hurried"] - before[key].get("hurried", 0)), (0, 1))
        rest = lambda doc: {k: v for k, v in doc.items() if k not in ("due", "hurried")}
        self.assertEqual({**after, key: rest(after[key])}, {**before, key: rest(before[key])})  # nothing else moved
        self.assertEqual(self.noted(), [{"items": ["cos-x:ready:g"], "sent": [], "refused": 0, "verdicts": []}])
        # An approve with a reason: the lead has the reason first.
        self.read_after_merge(1)
        self.assertIn("told r: sent to its session",
                      self.decide_noted("cos-x:ready:r", "approve", "--reason", "nice tests"))
        self.assertEqual(self.doc(1)["due"], 0)
        self.assertEqual(self.noted()[1:], [{"items": ["cos-x:ready:g", "cos-x:ready:r"], "sent": [
            "me/r@m cos decide: the human decided cos-x:ready:r (your PR https://github.com/o/r/pull/1 @ 1111111): "
            "approve, merged it (squash), reason: nice tests"], "refused": 0, "verdicts": []}])
        # A cos watch PR: once its PR doc holds the decision.
        self.watch(watched(7))
        self.read_after_merge(7)
        self.assertIn("merged https://github.com/o/r/pull/7 at 7777777 (squash)",
                      self.decide_noted("watch:ready:o/r#7", "approve"))
        self.assertEqual(self.doc(7)["due"], 0)
        self.assertEqual(self.noted()[2]["verdicts"], ["approve"])
        # Another repo's PR 7 was not merged here: it reads open, not as o/r#7's merge.
        self.assertIn(" · open · ", self.cos("pr", "https://github.com/x/y/pull/7").stdout)
        # A merge of a mixed-case URL marks the PR under the lowercase name the read asks for.
        subprocess.run(["gh", "pr", "merge", "https://github.com/MiXeD/RePo/pull/9"], env=self.env, check=True)
        self.assertIn("merged-mixed+repo+9", os.listdir(self.tmp))

    def test_every_exit_after_a_merge_leaves_the_pr_due_a_read_once_its_decision_was_tried(self):
        # The ledger refuses the record after the merge: exit 1, the hurry after that refusal.
        url, _ = self.read_after_merge(2)
        (self.tmp / "decide-fails").touch()
        self.assertIn(f"cos decide: merged {url}, but ledger decide failed, nothing recorded: decide refused",
                      self.decide_noted("cos-x:ready:g", "approve", code=1))
        self.assertEqual(self.doc(2)["due"], 0)
        self.assertEqual(self.noted(), [{"items": [], "sent": [], "refused": 1, "verdicts": []}])
        # The same item again with a reason for g, which no session of its reaches: recorded, its line left waiting as
        # an inbox item, exit 1, and the hurry after the record. Read, its PR is merged by now and the line moot, so
        # the read that would say so fails.
        (self.tmp / "decide-fails").unlink()
        (self.tmp / "read-fails-o+r+2").touch()
        self.assertIn("cos decide: g was not reached (left as inbox item",
                      self.decide_noted("cos-x:ready:g", "approve", "--reason", "thanks", code=1))
        self.assertFalse((self.tmp / "read-fails-o+r+2").exists())
        self.assertEqual(self.noted()[1:], [{"items": ["cos-x:ready:g"], "sent": [], "refused": 1, "verdicts": []}])
        # A cos watch PR another decision at its head reached while it merged: exit 1, the hurry after wakes.decide.
        self.watch(watched(7))
        self.read_after_merge(7)
        (self.tmp / "on-merge").write_text(
            f'{sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT / "cos/bin")!r}); import wakes; '
            f"wakes.decide('https://github.com/o/r/pull/7', '{'7' * 40}', 'reject', 'split it')\"\n")
        self.assertIn("cos decide: merged https://github.com/o/r/pull/7, but watch:ready:o/r#7 was decided at 7777777 "
                      "already; nothing recorded", self.decide_noted("watch:ready:o/r#7", "approve", code=1))
        self.assertEqual(self.decided(7), [("7" * 40, "reject", "split it", "")])
        self.assertEqual(self.doc(7)["due"], 0)
        self.assertEqual(self.noted()[2:], [{"items": ["cos-x:ready:g"], "sent": [], "refused": 1,
                                             "verdicts": ["reject"]}])

    def test_a_merge_is_recorded_while_wakes_db_cannot_mark_its_pr_due(self):
        # Another writer holds wakes.db's write lock past the 5 s wakes waits for it: the merge waits for the loop's
        # next poll, recorded with exit 0.
        before = self.docs()
        db = sqlite3.connect(self.tmp / "state/wakes.db", isolation_level=None)
        self.addCleanup(db.close)
        db.execute("BEGIN IMMEDIATE")
        out = self.decide("cos-x:ready:r", "approve")
        db.execute("ROLLBACK")
        self.assertIn("merged https://github.com/o/r/pull/1 at 1111111 (squash)", out)
        self.assertEqual((self.decision()["item"], self.decision()["verdict"]), ("cos-x:ready:r", "approve"))
        self.assertEqual(self.docs(), before)

    def test_a_failed_merge_records_nothing_and_keeps_the_item(self):
        (self.tmp / "merge-fails").write_text("")
        url, _ = self.read_after_merge(1)
        before, docs = len(self.log()), self.docs()
        out = self.decide("cos-x:ready:r", "approve", code=1)
        self.assertIn("https://github.com/o/r/pull/1 was not merged, nothing recorded: head commit does not match", out)
        self.assertEqual(len(self.log()), before)
        self.assertIn("cos-x:ready:r", self.cos("queue").stdout)
        # The merge GitHub refused leaves the PR open there: no read is hurried, and a read of it now finds it open.
        self.assertEqual(self.docs(), docs)
        self.assertIn(" · open · ", self.cos("pr", url).stdout)

    def test_an_approve_counts_only_a_pr_open_before_and_merged_after(self):
        before = len(self.log())
        self.on_github(1, "main", "1" * 40, state="CLOSED")
        self.assertIn("/pull/1 was not merged, nothing recorded: it is closed on GitHub, not open",
                      self.decide("cos-x:ready:r", "approve", code=1))
        self.assertNotIn("pr merge", self.read("gh.log"))
        self.on_github(1, "main", "1" * 40)
        for state, why in (("OPEN", "it is queued on GitHub and not merged yet"), ("CLOSED", "it is closed on GitHub"),
                           ('"', "gh took the merge, but the PR's state could not be read: ")):
            with self.subTest(state):
                (self.tmp / "merge-state").write_text(state)
                self.assertIn(f"/pull/1 was sent to GitHub to merge, nothing recorded: {why}",
                              self.decide("cos-x:ready:r", "approve", code=1))
        self.assertEqual((len(self.log()), self.doc(1)["due"]), (before, 0))
        (self.tmp / "merge-state").unlink()
        (self.tmp / "merge-head").write_text("e" * 40)
        self.assertIn(f"nothing recorded: GitHub merged it at {'e' * 40}, which is not the head judged, {'1' * 40}",
                      self.decide("cos-x:ready:r", "approve", code=1))
        (self.tmp / "merge-error").write_text("x\n\x1b[2J\u061c")
        self.assertIn("could not be read: x\\x0a\\x1b[2J\\u061c\n", self.decide("cos-x:ready:r", "approve", code=1))
        self.assertEqual(len(self.log()), before)
        for name in ("merge-head", "merge-error"):
            (self.tmp / name).unlink()
        self.watch(watched(7))
        (self.tmp / "merge-state").write_text("OPEN")
        self.assertIn("it is queued on GitHub and not merged yet", self.decide("watch:ready:o/r#7", "approve", code=1))
        self.assertEqual(self.decided(7), [])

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
                                        "changes requested: fix what it names, record the correction "
                                        '(ledger say n "lesson: [<class>] <what was wrong> -> <what was right>"), '
                                        'push once, end your turn'])

    def test_an_answer_for_a_chief_with_no_address_is_never_closed_or_sent_until_it_has_one(self):
        # The task-less ask #13's asker is the chief, whose conversation has no Reason address; chief.json's previous,
        # the one before its /clear, runs elsewhere at an address of its own. Both are conversation ids as Claude Code
        # writes them.
        now, before = "c41ef000-2222-4333-8444-555555555555", "07be4000-2222-4333-8444-555555555555"
        self.chief(conv=now)
        rec = json.loads((self.ledger / "chief.json").read_text())
        (self.ledger / "chief.json").write_text(json.dumps(dict(rec, conv=now, previous=before)))
        (self.tmp / f"who-{now}").unlink()
        (self.tmp / f"who-{before}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/chief-old@m", "since": 1}]}))
        self.assertIn("cos decide: the chief was not reached (left as inbox item #",
                      self.decide("cos-x:ask:#13", "approve", code=1))
        [n] = [e["seq"] for e in self.log() if e["kind"] == "decision"]
        told = next(i for i in json.loads(subprocess.run(
            ["ledger", "inbox", "--all", "--json"], capture_output=True, text=True, check=True,
            env=dict(self.env, LEDGER_DIR=str(self.ledger))).stdout) if i.get("key") == f"decision:cos-x:ask:#13#{n}")
        # Each later run retries it: it stays open and nothing is sent, until the chief's conversation has an address.
        got = self.cos("queue", "--next", input="q")
        self.assertIn(f"cos queue: #{told['n']} for the chief is still undelivered", got.stderr)
        self.assertEqual((self.item(told["n"])["status"], self.sends()), ("open", []))
        (self.tmp / f"who-{now}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/chief-now@m", "since": 1}]}))
        for _ in range(2):
            self.cos("queue", "--next", input="q")
        self.assertEqual(self.sends(), ['me/chief-now@m cos decide: the human decided cos-x:ask:#13 (your question '
                                        '"Which port? 8080 is taken"): approve'])
        self.assertEqual([self.item(told["n"])[k] for k in ("status", "answer")],
                         ["answered", "delivered: sent to its session"])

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
                                        "@ 1111111): reject, reason: split the migration; treat it as "
                                        'changes requested: fix what it names, record the correction (ledger say r '
                                        '"lesson: [<class>] <what was wrong> -> <what was right>"), push once, end your turn'])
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
                      "reject, reason: wrong base; treat it as changes requested",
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
                                 (("cos-x:alert:#16", "approve"), 1, "not in the queue"),
                                 (("nope:ready:r", "approve"), 1, "not in the queue"),
                                 (("cos-x:ready:r", "reject"), 2, "needs --reason"),
                                 (("cos-x:ready:r", "note", "--reason", " "), 2, "needs --reason")):
            self.assertIn(want, self.decide(*args, code=code))
        self.assertEqual(len(self.log()), before)

    def test_a_ready_pr_whose_task_holds_after_from_an_earlier_cos_is_offered_and_merges_as_any_other(self):
        self.append(kind="set", task="h", fields={"after": "r", "beside": "g"})
        item = next(i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:h")
        self.assertEqual(item["ask"], "merge #4 PR 4 (review APPROVED, checks SUCCESS)")
        self.assertIn("cos-x:ready:h]", [q["question"].rsplit(" [cos ", 1)[1] for q in self.live()])
        self.decide("cos-x:ready:h", "approve")  # r's PR is open still
        self.assertEqual(self.merges(), [f"pr merge https://github.com/o/r/pull/4 --squash --match-head-commit {'4' * 40}"])

    def test_a_prs_decisions_are_keyed_by_its_url_as_github_matches_it(self):
        def rows():
            return [(i["id"], i["pr"]) for i in json.loads(self.cos("queue", "--json").stdout)
                    if i.get("task") == "r" and i["kind"] in ("ready", "stalled")]
        self.assertEqual(rows(), [("cos-x:ready:r", "https://github.com/o/r/pull/1")])
        # A reject of r's PR 1 at its head, its owner and repo in capitals, hides that PR at that head.
        self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                    item_kind="ready", verdict="reject", reason="no", sha="1" * 40, pr="https://github.com/O/R/pull/1")
        self.assertEqual(rows(), [])
        # PR 6, which r names next at that same head, is listed to decide.
        self.append(kind="set", task="r", fields={"pr": "https://github.com/o/r/pull/6"})
        self.prs["r6"] = dict(pr(6, True, 3600, 4 * 3600), sha="1" * 40)
        self.sync()
        self.assertEqual(rows(), [("cos-x:ready:r", "https://github.com/o/r/pull/6")])

    def test_an_old_standing_decision_and_its_notes_decide_no_head(self):
        # An events file may hold a decision with standing true, and standing-lapsed: or standing-waits: notes on it:
        # none decides r's head or changes its row, and the human decides r as any ready PR.
        seq = self.append(kind="decision", actor="human", by="human", via="terminal", task="r", item="cos-x:ready:r",
                          item_kind="ready", verdict="approve", reason="", sha="1" * 40, standing=True,
                          pr="https://github.com/o/r/pull/1", base="main")
        self.append(kind="say", actor="merge-verified", task="r", text=f"standing-waits:{seq}@1111111: CI")
        self.append(kind="say", actor="merge-verified", task="r", text=f"standing-lapsed:{seq}: its lead committed")
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        item = next(i for i in json.loads(r.stdout) if i["id"] == "cos-x:ready:r")
        self.assertEqual((item["ask"], item["rank"]), ("merge #1 PR 1 (review APPROVED, checks SUCCESS)", 5))
        self.assertIn("cos-x:ready:r", self.cos("queue").stdout)
        self.decide("cos-x:ready:r", "reject", "--reason", "not this")
        self.assertNotIn("cos-x:ready:r", self.cos("queue").stdout)

    def test_a_pr_whose_tasks_history_cannot_be_read_is_listed_as_stalled_saying_so(self):
        # s's PR, not ready and flagged, is not listed while its history reads. Unread, each PR is a stalled row that
        # says so, not hidden.
        self.prs["s"]["flags"] = ["review-threads"]
        self.sync()
        rows = {i["id"] for i in json.loads(self.cos("queue", "--json").stdout) if i["kind"] in ("ready", "stalled")}
        self.assertEqual(rows, {"cos-x:ready:g", "cos-x:ready:r", "cos-x:ready:h"})
        (self.tmp / "show-fails").touch()
        r = self.cos("queue", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        unread = {i["id"]: i["ask"] for i in json.loads(r.stdout) if i["kind"] in ("ready", "stalled")}
        self.assertEqual(unread, {
            f"cos-x:stalled:{t}": f"its history could not be read: #{n} PR {n} (review {review}, checks SUCCESS)"
            for t, n, review in (("r", 1, "APPROVED"), ("g", 2, "APPROVED"), ("s", 3, "REVIEW_REQUIRED"),
                                 ("h", 4, "APPROVED"))})
        self.assertIn("cos queue: cos-x r: its history could not be read; listed as stalled", r.stderr)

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
        status, reply = call("POST", "/decide", good, moved)  # the loop read a new head after the page loaded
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

    def test_serve_refuses_a_request_that_asks_to_merge_later(self):
        # A page loaded before this version sends standing: true for a merge once verified, which nothing does now.
        call, *_, good = self.serve()
        before = len(self.log())
        for standing in (True, "true", 1):
            body = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "1" * 40,
                               "standing": standing, "pr": "https://github.com/o/r/pull/1", "base": "main"})
            status, reply = call("POST", "/decide", good, body)
            self.assertEqual((status, json.loads(reply)["ok"]), (400, False), standing)
        self.assertEqual(len(self.log()), before)
        self.assertNotIn("pr merge", self.read("gh.log"))
        plain = json.dumps({"id": "cos-x:ready:r", "verdict": "approve", "reason": "", "sha": "1" * 40,
                            "standing": False})
        self.assertEqual(call("POST", "/decide", good, plain)[0], 200)

    def test_serve_sends_only_a_capture_its_last_items_reply_listed(self):
        wt = self.tmp / "wt"
        caps = wt / ".cos/captures"
        caps.mkdir(parents=True)
        png = bytes(range(256))
        (caps / "row.png").write_bytes(png)
        (caps / "other.png").write_bytes(b"other")
        (wt / "secret.png").write_bytes(b"secret")
        (wt / ".cos/evidence.json").write_text(json.dumps({"captures": [
            {"path": ".cos/captures/row.png", "kind": "still", "sha": "1" * 40}]}))
        self.append(kind="set", task="r", fields={"worktree": str(wt)})
        call, host, port, token, _ = self.serve()
        listed = str(caps.resolve() / "row.png")

        def get(p, t=token):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            c.request("GET", "/media?" + urlencode({"t": t, "p": p}), headers={"Host": host})
            r = c.getresponse()
            return r.status, r.getheader("Content-Type"), r.getheader("Content-Security-Policy"), r.read()

        self.assertEqual(get(listed)[0], 404)  # nothing is listed before the page reads /items
        status, items = call("GET", "/items", {"Host": host, "X-Cos-Token": token})
        self.assertEqual(next(i for i in json.loads(items)["items"] if i["id"] == "cos-x:ready:r")["media"],
                         [{"kind": "still", "path": listed}])
        self.assertEqual(get(listed, t="")[0], 403)
        self.assertEqual(get(listed, t=token + "x")[0], 403)
        status, ctype, csp, body = get(listed)
        self.assertEqual((status, ctype, body), (200, "image/png", png))
        self.assertIn("img-src 'self'; media-src 'self'", csp)
        for p in (str(caps.resolve() / "other.png"), str(caps.resolve() / "../../secret.png"), listed + "/", ""):
            self.assertEqual(get(p)[0], 404, p)
        # A listed path that no longer resolves to itself, or is no regular file (a FIFO it must not wait on).
        (caps / "row.png").unlink()
        (caps / "row.png").symlink_to(wt / "secret.png")
        self.assertEqual(get(listed)[0], 404)
        (caps / "row.png").unlink()
        os.mkfifo(caps / "row.png")
        self.assertEqual(get(listed)[0], 404)


class ChiefMerge(Machine):
    """cos merge, whose chief is this test's process (Machine.chief), shown above the command by the fixture's ps."""

    URL = "https://github.com/o/r/pull/1"

    def setUp(self):
        super().setUp()
        self.chief()
        self.config = self.tmp / "config/cos"
        self.config.mkdir(parents=True)
        self.env.update(COS_ROLE="chief", LEDGER_DIR=str(self.ledger), LEDGER_AS="driver", FAKE_PS_AGENT="claude",
                        FAKE_PS_AGENT_PID=str(os.getpid()), XDG_CONFIG_HOME=str(self.tmp / "config"))

    def merges(self, url=URL, **env):
        return self.cos("merge", url, env={**self.env, **env})

    def refused(self, *why, url=URL, code=1, **env):
        before = (self.ledger / "events.jsonl").read_bytes()
        got = self.merges(url, **env)
        self.assertEqual((got.returncode, got.stdout), (code, ""), got.stderr)
        for part in (f"cos merge: {url} was not merged, nothing recorded: ", *why):
            self.assertIn(part, got.stderr)
        self.assertNotIn("pr merge", self.read("gh.log"))
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), before)

    def move(self, url):
        """r's PR is url, at its ready head, in its task, wakes.db and on GitHub."""
        self.prs["r"].update(url=url, task_url=url)
        self.append(kind="set", task="r", fields={"pr": url})
        self.sync()

    def test_a_ready_pr_merges_at_its_head_and_is_recorded_as_the_chiefs(self):
        got = self.merges()
        self.assertEqual((got.returncode, got.stdout),
                         (0, f"merged {self.URL} at {'1' * 40} (squash); recorded on r\n"), got.stderr)
        self.assertIn(f"pr merge {self.URL} --squash --match-head-commit {'1' * 40}\n", self.read("gh.log"))
        last = self.log()[-1]
        self.assertEqual({k: last.get(k) for k in ("kind", "actor", "task", "text")},
                         {"kind": "say", "actor": "driver", "task": "r",
                          "text": f"chief merged: {self.URL} @ {'1' * 40} (squash)"})
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])
        self.assertLessEqual(self.doc(1)["due"], time.time())

    def test_a_merge_whose_record_failed_says_the_merge_stands(self):
        (self.tmp / "on-merge").write_text(f"chmod 444 {self.ledger}/events.jsonl")
        got = self.merges()
        (self.ledger / "events.jsonl").chmod(0o644)
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertTrue(got.stderr.startswith(f"cos merge: merged {self.URL} at {'1' * 40} (squash). The merge stands; "
                                              "only its record on r failed: "), got.stderr)
        self.assertIn(f'Record it: ledger say r "chief merged: {self.URL} @ {"1" * 40} (squash)"', got.stderr)
        self.assertNotIn("not merged", got.stderr)

    def test_a_corgea_pr_is_the_humans_in_either_case_and_by_the_name_github_gives(self):
        for owner in ("Corgea", "corgea"):
            with self.subTest(owner):
                url = f"https://github.com/{owner}/x/pull/1"
                self.move(url)
                self.refused("the human merges corgea/x's PRs: cos queue", url=url)
                self.assertEqual(self.read("gh.log"), "")
        self.move(self.URL)
        (self.tmp / "github-name").write_text("Corgea/x")  # o/r moved there, and GitHub redirects its old URL
        self.refused("GitHub has it in Corgea/x, whose PRs the human merges: cos queue")

    def test_the_humans_file_names_the_kept_repos_and_a_bad_one_refuses_every_merge(self):
        path = self.config / "merges.json"
        path.write_text('{"version": 1, "human": ["Acme/*", "O/R"]}')
        self.refused("the human merges o/r's PRs: cos queue")
        for bad in ("{", "[]", '{"version": 2, "human": []}', '{"version": true, "human": []}', '{"version": 1}',
                    '{"version": 1, "human": "Corgea/*"}', '{"version": 1, "human": ["Corgea"]}'):
            with self.subTest(bad):
                path.write_text(bad)
                self.refused(str(path), "so no chief merges")
        path.unlink()
        path.mkdir()
        self.refused(f"cannot read the repos kept for the human in {path}")
        path.rmdir()
        path.write_text('{"version": 1, "human": ["Acme/*"]}')
        self.assertEqual(self.merges().returncode, 0)

    def test_a_pr_not_ready_is_refused_with_its_cause(self):
        ready = dict(self.prs["r"])
        for why, change in (("checks FAILURE", {"checks": dict(ready["checks"], rollup="FAILURE")}),
                            ("checks PENDING", {"checks": dict(ready["checks"], rollup="PENDING")}),
                            ("threads", {"flags": ["threads"]})):
            with self.subTest(why):
                self.prs["r"] = dict(ready, ready=False, **change)
                self.sync()
                self.refused("cos queue does not list it as ready: ", why)
        self.prs["r"] = ready
        self.sync()
        self.append(kind="set", task="r", fields={"held": "1" * 40})
        self.refused("it is held at 1111111: its task r was sent back")
        self.append(kind="set", task="r", fields={"held": "", "check": "make test"})
        self.refused("it is not ready: not verified at 1111111: ")

    def test_a_pr_the_human_sent_back_at_this_head_is_refused(self):
        human = {k: v for k, v in self.env.items() if k not in ("COS_ROLE", "LEDGER_DIR", "LEDGER_AS", "FAKE_PS_AGENT")}
        self.cos("decide", "cos-x:ready:r", "reject", "--reason", "no", env=human)
        self.assertEqual(self.decision()["verdict"], "reject")
        self.refused("cos queue does not list it as ready")

    def test_a_head_or_base_that_moved_is_refused(self):
        self.on_github(1, "main", "f" * 40)
        self.refused(f"its head is {'f' * 40} on GitHub, not {'1' * 40} as shown")
        self.on_github(1, "dev", "1" * 40)
        self.refused("its base is dev on GitHub, not main as shown")

    def test_only_the_ledgers_live_chief_merges(self):
        why = "only a ledger's chief runs cos merge, and "
        self.refused(why, code=3, COS_ROLE="lead")
        self.refused(why, code=3, COS_ROLE="")
        self.refused(why, code=3, LEDGER_DIR="")
        self.refused(why, code=3, LEDGER_DIR=str(self.tmp / "state/cos-y"))  # another ledger, with no chief
        self.refused(why, code=3, FAKE_PS_AGENT_PID="4194305")  # an agent that is not the recorded chief
        rec = json.loads((self.ledger / "chief.json").read_text())
        rec["procs"][0]["start"] = "Mon Jan  1 00:00:00 2001"  # the pid is another process's now
        (self.ledger / "chief.json").write_text(json.dumps(rec))
        self.refused(why, code=3)
        (self.ledger / "chief.json").unlink()
        self.refused(why, code=3)

    def test_a_watch_pr_or_another_ledgers_is_the_humans(self):
        self.watch(watched(7))
        self.refused("it is a cos watch PR, on no task", "the human merges it in cos queue (watch:ready:o/r#7)",
                     url="https://github.com/o/r/pull/7")
        other = self.tmp / "state/cos-y"
        self.chief(other)
        self.refused("it is a task's in cos-x", "the human merges it in cos queue (cos-x:ready:r)", LEDGER_DIR=str(other))

    def test_a_wakes_db_or_ledger_it_cannot_read_refuses(self):
        self.corrupt()
        self.refused("wakes.db not read: ")
        self.sync()
        (self.tmp / "board-fails").touch()
        self.refused("ledger read failed")

    def test_a_url_not_as_github_writes_a_prs_is_refused(self):
        for url in ("https://github.com/o/r/issues/1", f"{self.URL}/files", f"{self.URL}#https://github.com/o/r/pull/2"):
            with self.subTest(url):
                self.refused("it is no PR URL as GitHub writes one", url=url, code=2)

    def test_a_task_that_changes_while_github_is_read_stops_the_merge(self):
        reject = {"kind": "decision", "actor": "human", "by": "human", "task": "r", "item": "cos-x:ready:r",
                  "item_kind": "ready", "verdict": "reject", "reason": "no", "sha": "1" * 40, "pr": self.URL}
        changes = [(reject, "the human decided it at 1111111"),
                   ({"kind": "set", "fields": {"held": "1" * 40}}, "it is held at 1111111: its task r was sent back"),
                   ({"kind": "set", "fields": {"pr": "https://github.com/o/r/pull/9"}}, "changed while it was read"),
                   ({"kind": "set", "fields": {"needs_review": "risky"}}, "changed while it was read"),
                   ({"kind": "set", "fields": {"state": "dropped"}}, "changed while it was read")]
        log = self.ledger / "events.jsonl"
        clean = log.read_bytes()
        for change, why in changes:
            with self.subTest(why, change=change):
                event = {"seq": len(clean.splitlines()) + 1, "v": 3, "at": iso(0), "actor": "driver", "task": "r", **change}
                (self.tmp / "late").write_text(json.dumps(event) + "\n")
                (self.tmp / "on-read").write_text(f"cat {self.tmp}/late >>{log}")
                got = self.merges()
                self.assertEqual(got.returncode, 1, got.stdout)
                self.assertIn(f"cos merge: {self.URL} was not merged, nothing recorded: ", got.stderr)
                self.assertIn(why, got.stderr)
                self.assertNotIn("pr merge", self.read("gh.log"))
                log.write_bytes(clean)
        (self.tmp / "on-read").write_text(f"touch {self.tmp}/show-fails")
        self.refused("its task r could not be read")

    def test_any_field_or_the_lead_of_a_gated_task_that_changes_stops_the_merge(self):
        item = {"task": "r", "dir": str(self.ledger), "sha": "1" * 40, "pr": self.URL}
        review_queue = self.module()
        for gate in ({}, {"check": "make test"}):
            fields = {"pr": self.URL, "evidence": "e.json", **gate}
            board = {"id": "r", "lead": "r", "fields": fields}
            for change in ({"fields": {**fields, "requires": "pg"}}, {"fields": {**fields, "evidence": ""}}, {"lead": "x"}, {}):
                with self.subTest(gate=gate, change=change), mock.patch.object(
                        review_queue, "show_task", return_value={**board, "state": "active", "history": [], **change}):
                    self.assertEqual(review_queue.changed({**item, "t": board}),
                                     "its task r changed while it was read" if gate and change else None)

    def module(self):
        import review_queue
        return review_queue

    def test_only_shells_may_stand_between_the_chiefs_harness_and_the_command(self):
        # Each chain from the command's parent up; 90 is the process chief.json records, and 80 its child, which a
        # registry of its own shows on the recorded conversation.
        review_queue, me = self.module(), os.getpid()
        config = self.tmp / "claude"
        (config / "sessions/80.json").write_text(json.dumps({"pid": 80, "sessionId": "conv-w"}))
        rec = {"conv": "conv-w", "procs": [{"pid": 90, "config": str(config)}]}
        shell, claude, wrapper = (70, "zsh"), (90, "claude"), (90, "node")
        for chain, named in (((shell, claude), None), (((70, "-zsh"), (71, "bash"), claude), None), ((claude,), None),
                             ((shell, (80, "claude"), wrapper), "claude (pid 80)"),
                             ((shell, (80, "node"), claude), "node (pid 80)"),
                             ((shell, (60, "claude"), (71, "zsh"), claude), "claude (pid 60)"),
                             ((shell, (60, "claude"), claude), "claude (pid 60)"),
                             ((shell, (60, "node"), (71, "bash"), claude), "node (pid 60)"),
                             ((shell, (60, "agent-x"), (71, "zsh"), (80, "claude"), wrapper), "agent-x (pid 60)"),
                             ((shell, (60, "node"), wrapper), "node (pid 60)"),
                             (((61, "timeout"), shell, claude), "timeout (pid 61)"),
                             (((61, "python3"), shell, claude), "python3 (pid 61)"),
                             ((shell,), "it does not run under the chief")):
            pids = [me, *(p for p, _ in chain)]
            rows = {p: (up, "??", name) for p, up, name in zip(pids, [*pids[1:], 1], ["python3", *(n for _, n in chain)])}
            with self.subTest(chain=chain), mock.patch.dict(os.environ, COS_ROLE="chief", LEDGER_DIR=str(self.ledger)), \
                    mock.patch.object(review_queue.human, "table", return_value=rows), \
                    mock.patch.object(review_queue.restart, "chief_record", return_value=rec), \
                    mock.patch.object(review_queue.restart, "running", return_value=rec["procs"]):
                got = review_queue.not_chief()
                self.assertTrue(got is None if named is None else got and got.startswith(named), got)

    def test_a_real_chain_through_a_shell_merges_and_through_another_program_does_not(self):
        # The system's ps, not the fixture's: this process, the recorded chief, over real shells and a program named node.
        fixture = str(ROOT / "tests/fixtures/bin")
        env = {**self.env, "PATH": ":".join(p for p in self.env["PATH"].split(":") if p != fixture)}
        (self.tmp / "node").symlink_to(shutil.which("bash"))
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main(['merge', {self.URL!r}]))"
        run = f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}; exit $?"

        def through(*argv):
            return subprocess.run([*argv, "-c", run], capture_output=True, text=True, env=env)
        got = through(str(self.tmp / "node"))
        self.assertEqual(got.returncode, 3, got.stdout + got.stderr)
        self.assertRegex(got.stderr, r"and node \(pid \d+\) stands between it and the chief ")
        self.assertNotIn("pr merge", self.read("gh.log"))
        got = through("bash")
        self.assertEqual(got.returncode, 0, got.stderr)

    def test_a_pr_github_only_queued_is_not_recorded_as_merged(self):
        (self.tmp / "merge-state").write_text("OPEN")
        before = self.log()
        got = self.merges()
        self.assertEqual((got.returncode, got.stdout, got.stderr), (1, "", (
            f"cos merge: {self.URL} was sent to GitHub to merge, nothing recorded: it is queued on GitHub and not "
            "merged yet\n")))
        self.assertEqual(self.log(), before)

    def test_githubs_text_is_printed_escaped(self):
        self.on_github(1, "x\u061c\x1b[2J", "1" * 40)
        self.refused("its base is x\\u061c\\x1b[2J on GitHub, not main as shown\n")

    def test_a_link_to_nothing_in_place_of_the_humans_file_refuses(self):
        path = self.config / "merges.json"
        path.symlink_to(self.tmp / "away.json")
        self.refused(f"{path} links to nothing")
        path.unlink()
        self.config.rmdir()
        self.config.symlink_to(self.tmp / "away")
        self.refused(f"{self.config} links to nothing")


class Asker(Machine):
    """The asker's pane: the question its wait hands over, and what its hook records of the answer."""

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
        self.assertEqual((self.decisions(), self.sends()), ([], []))

    def test_the_merge_question_names_the_evidences_labels_and_no_rule_an_earlier_cos_logged(self):
        sha = "1" * 40
        self.verified(self.tmp / "wt r")
        self.briefed("## Scope\nThis repo.\n")
        self.reviewed(rules=[{"id": "R1", "rule": "a 404 drops the row", "kind": "deletes data"}])
        # The lead started before cos ran proofs, so its one criterion is its word.
        r = next(i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:r")
        self.assertEqual(r["labels"], ["1 criterion on the lead's word: c"])
        self.assertEqual(self.question("cos-x:ready:r")["question"],
                         "Merge #1 PR 1? 1 criterion on the lead's word: c. https://github.com/o/r/pull/1 into main at "
                         f"{sha}. Type something to send it back to its lead with your words as the reason. "
                         "[cos cos-x:ready:r]")
        # Its ask ends with the label too, which the listing, --next and --serve show.
        line, = (x for x in self.cos("queue").stdout.splitlines() if "cos-x:ready:r " in x)
        self.assertTrue(line.endswith("(review APPROVED, checks SUCCESS); 1 criterion on the lead's word: c"), line)

    def test_a_ready_pr_with_a_brief_and_a_check_needs_a_red_green_proof_or_the_briefs_reason_shown_to_the_human(self):
        # r, started with evidence_shape=2: cos verify ran its one criterion at the head, and no proof went red.
        sha, brief, verify = "1" * 40, self.tmp / "brief r.md", self.tmp / "state/verify"
        self.verified(self.tmp / "wt r", criteria=[{"criterion": "c", "command": "true"}])
        self.append(kind="set", task="r", fields={"brief": str(brief), "check": "make test", "evidence_shape": "2"})
        verify.mkdir()
        (verify / f"{sha}.running").touch()
        (verify / f"{sha}.json").write_text(json.dumps({"sha": sha, "command": "make test", "exit": 0, "verdict": "pass",
                                                       "why": [], "proofs": [{"criterion": "c", "command": "true",
                                                                              "tests": [], "exit": 0, "tail": "",
                                                                              "wall_s": 0}]}))
        brief.write_text("## Done criteria\n- c proof: true\n")
        rows = {i["id"]: i["ask"] for i in json.loads(self.cos("queue", "--json").stdout) if i["task"] == "r"}
        self.assertTrue(rows["cos-x:stalled:r"].startswith(
            "not verified at 1111111: red-green: no proof went red on the base and green at the head; "), rows)
        brief.write_text("## Done criteria\n- c proof: true\nred-green: none, a docs-only change\n")
        r = next(i for i in json.loads(self.cos("queue", "--json").stdout) if i["id"] == "cos-x:ready:r")
        self.assertEqual(r["labels"], ["red-green: none, a docs-only change"])
        self.assertEqual(self.question("cos-x:ready:r")["question"],
                         "Merge #1 PR 1? red-green: none, a docs-only change. https://github.com/o/r/pull/1 into main at "
                         f"{sha}. Type something to send it back to its lead with your words as the reason. "
                         "[cos cos-x:ready:r]")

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
        self.assertEqual([o["label"] for o in r["options"]], ["Merge #1 @9999999", "Hold"])
        self.assertIsNone(self.ask("PreToolUse", [r], "t2"))
        said = self.ask("PostToolUse", [r], "t2", {r["question"]: "Hold"})
        self.assertIn("cos-x:ready:r: held; nothing recorded", said["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.ask("PreToolUse", [r], "t3"))
        self.ask("PostToolUse", [r], "t3", {r["question"]: "split the migration first"})
        self.assertEqual(self.decisions(), [("cos-x:ready:g", "approve", ""),
                                            ("cos-x:ready:r", "reject", "split the migration first")])
        self.assertIn("reject, reason: split the migration first; treat it as changes requested", self.sends()[-1])
        self.assertEqual(self.merges(), merged)

    def test_the_askers_merge_records_nothing_once_the_base_it_showed_changed(self):
        g = self.question("cos-x:ready:g")
        self.assertIn(f" https://github.com/o/r/pull/2 into main at {'2' * 40}. ", g["question"])
        self.assertIsNone(self.ask("PreToolUse", [g], "t1"))
        self.prs["g"]["base"] = "release"  # retargeted while the human read the question
        self.sync()
        said = self.ask("PostToolUse", [g], "t1", {g["question"]: "Merge #2 @2222222"})
        self.assertIn("cos decide: cos-x:ready:g: its base is release now, not main as shown; nothing recorded",
                      said["hookSpecificOutput"]["additionalContext"])
        self.assertEqual((self.decisions(), self.merges()), ([], []))

    def test_the_askers_merge_records_nothing_once_github_reads_another_base_or_head(self):
        # Retargeted, or pushed, on GitHub before the loop read it: GitHub, read right before the merge, refuses it.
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
            self.assertIn("told the chief (inbox #", said["permissionDecisionReason"], ps)
            self.assertEqual(json.loads((self.ledger / "asker.json").read_text()), rec)
            self.assertIsNone(self.ask("PostToolUse", [q], f"t{n}", {q["question"]: "use 9090"}, env=env))
        self.assertEqual(self.decisions(), [])

    def test_a_refused_askers_conversation_tells_the_chief_once(self):
        # A copy of the asker that Claude Code moved to the background is not the process asker.json records, so
        # every question it asks is refused and the human gets none: the chief gets one inbox item for its
        # conversation, rung when new.
        def told():
            got = subprocess.run(["ledger", "inbox", "--all", "--json"], capture_output=True, text=True,
                                 env=dict(self.env, LEDGER_DIR=str(self.ledger)))
            return [i for i in json.loads(got.stdout) if (i["key"] or "").startswith("asker-unowned:")]
        self.chief()
        q = self.question("cos-x:ask:#13")
        self.assertIsNone(self.ask("PreToolUse", [q], "t0"))
        self.assertEqual((told(), self.sends()), ([], []))
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 4194306, "start": ""}],
                                                            "conv": "asker-bg"}))
        for tid in ("t1", "t2"):
            said = self.ask("PreToolUse", [q], tid)["hookSpecificOutput"]
            item, = told()
            self.assertEqual(said["permissionDecision"], "deny")
            self.assertEqual(said["permissionDecisionReason"], "this session is not the ledger's recorded asker "
                             f"(<ledger>/asker.json); nothing recorded; told the chief (inbox #{item['n']})")
        self.assertEqual((item["key"], item["from"], item["to"]), ("asker-unowned:claude-code:asker-s", "asker",
                                                                  "driver"))
        for words in ("conversation asker-s,", "not the process <ledger>/asker.json records", "pid 4194306",
                      "conversation asker-bg", "cos asker"):
            self.assertIn(words, item["text"])
        ring, = self.sends()
        self.assertIn(f"(inbox #{item['n']}). Once the asker asks again, close it with `ledger answer {item['n']} ",
                      ring)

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
        # wakes.db unread, which reads no ready PR, drops none.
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
        self.corrupt()
        self.assertIsNone(self.ask("PreToolUse", [last], "t2"))
        self.sync()
        code = (f"import json, os, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker, review_queue; "
                "print(json.dumps(asker.unasked(os.environ['LEDGER_DIR'], 'claude-code:asker-s', review_queue.wake_docs())))")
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

    def test_a_merge_whose_question_named_other_labels_than_the_heads_evidence_is_refused(self):
        wt = self.tmp / "wt r"
        self.briefed("## Scope\nThis repo.\n")
        self.append(kind="set", task="g", fields={"held": "2" * 40})  # r and h alone wait for the asker
        dismissed = iter(range(100))

        def claims(*names):
            self.verified(wt, criteria=[{"criterion": n, "command": "true", "exit_code": 0, "output_tail": "",
                                         "pass": True} for n in names])

        def offered():  # the asker's next question past the asks before r, each dismissed so it is not handed again
            while not (q := self.waited())["question"].endswith("[cos cos-x:ready:r]"):
                self.assertIsNone(self.ask("PreToolUse", [q], f"skip{next(dismissed)}"))
            return q

        # A label's criterion added, dropped, and narrowed to a prefix of itself.
        for before, after in ((("a",), ("a", "b")), (("a", "b"), ("a",)), (("rows. Only expired",), ("rows",))):
            claims(*before)
            r = offered()
            self.assertIsNone(self.ask("PreToolUse", [r], "t1"))
            claims(*after)
            said = self.ask("PostToolUse", [r], "t1", {r["question"]: "Merge #1 @1111111"})["hookSpecificOutput"]
            self.assertIn("cos-x:ready:r: its question changed since it was asked; nothing recorded", said["additionalContext"], after)
            self.assertEqual((self.merges(), self.decisions()), ([], []), after)
            again = offered()
            self.assertEqual(again["question"], self.question("cos-x:ready:r")["question"], after)
            self.assertNotEqual(again["question"], r["question"], after)
        # The human's own words send it back, though the labels changed under them.
        claims("a")
        r = offered()
        self.assertIsNone(self.ask("PreToolUse", [r], "t3"))
        claims("a", "b")
        self.ask("PostToolUse", [r], "t3", {r["question"]: "split the 404 change out"})
        self.assertEqual(self.decisions(), [("cos-x:ready:r", "reject", "split the 404 change out")])
        self.assertEqual(self.merges(), [])

    def test_a_dialog_on_a_pr_its_task_left_at_the_same_head_records_nothing(self):
        # A ready PR's question shows its PR, base and whole head. r and g move to new PRs at the same heads while
        # the human reads the dialog: neither its merge nor its send-back reaches them.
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

    def test_a_retired_merge_when_verified_option_picked_in_a_dialog_cleared_before_the_upgrade_records_nothing(self):
        # An earlier cos offered r a third option, Merge when verified; picked in a dialog cleared then, it is no send-
        # back reason: nothing is recorded and the question is asked again. A typed reason still sends it back.
        r = self.question("cos-x:ready:r")
        self.assertIsNone(self.ask("PreToolUse", [r], "t1"))
        old = dict(r, options=r["options"][:1] + [{"label": "Merge when verified @1111111", "description": "later"}]
                   + r["options"][1:])
        said = self.ask("PostToolUse", [old], "t1", {old["question"]: "Merge when verified @1111111"})
        self.assertEqual((self.merges(), self.decisions()), ([], []))
        self.assertIn("cos: cos-x:ready:r is no question the asker asks now", said["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.sends(), [])
        r = self.question("cos-x:ready:r")
        self.assertIsNone(self.ask("PreToolUse", [r], "t2"))
        self.ask("PostToolUse", [r], "t2", {r["question"]: "Please split the change"})
        self.assertEqual(self.decisions(), [("cos-x:ready:r", "reject", "Please split the change")])

    def test_a_failed_ledger_read_keeps_what_the_asker_asked(self):
        # One `ledger board` read fails while wakes.db reads: the wait keeps every question asked, so once the ledger
        # reads again it hands the next decision, not the first again.
        first = self.waited()
        self.assertIsNone(self.ask("PreToolUse", [first], "t1"))
        (self.tmp / "board-fails").touch()
        code = (f"import json, os, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker, review_queue; "
                "print(json.dumps(asker.unasked(os.environ['LEDGER_DIR'], 'claude-code:asker-s', review_queue.wake_docs())))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.asker_env())
        self.assertEqual((r.returncode, r.stdout), (0, "[]\n"), r.stderr)
        self.assertFalse((self.tmp / "board-fails").exists(), "the read failed")
        self.assertNotEqual(self.waited(), first)

    def test_with_wakes_db_unread_the_asker_is_handed_the_asks_alone(self):
        self.corrupt()
        self.assertEqual([q["question"].rsplit(" [cos ", 1)[1] for q in self.live()],
                         ["cos-x:ask:#13]", "cos-x:ask:#15]"])


class BaseMoved(unittest.TestCase):
    """Queue's ledgers, with r's PR a head of a real repo whose main moves past the tip cos verify recorded."""
    setUp, sync, on_github, cos, append, verified, reviewed, log, read, decide = (
        Queue.setUp, Queue.sync, Queue.on_github, Queue.cos, Queue.append, Queue.verified, Queue.reviewed, Queue.log,
        Queue.read, Queue.decide)

    def test_a_ready_pr_leaves_the_queue_while_its_base_moved_over_its_files_since_cos_verify(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        repo, url = Moving(self.tmp), "https://github.com/o/r/pull/1"
        sha = repo.head({"a.py": "mine", "b.py": "mine"})
        ev = self.verified(self.tmp / "wt", sha=sha)
        self.reviewed(head=sha)
        self.append(kind="set", task="r", fields={"check": "make test", "evidence": str(ev)})
        self.prs["r"]["sha"] = sha
        repo.verified(sha)

        def row(tip=None):
            """r's items, after a pass that read main at tip (none for None)."""
            if tip:
                with at(self.tmp / "state"), wakes.editing("PR", url) as doc:
                    doc["due"] = 0
                facts = pr_facts(1, sha=sha, flags=(), review="APPROVED", title="PR 1", base_sha=tip)
                with at(self.tmp / "state"):
                    wakes.tick(fx=Outside(), github=lambda keys: ({k: facts if k == url else None for k in keys}, {}))
            return [i for i in json.loads(self.cos("queue", "--json").stdout)
                    if i["task"] == "r" and i["kind"] in ("ready", "stalled")]

        self.sync()
        line = f"merge #1 PR 1 (review APPROVED, checks SUCCESS) (verified on main@{repo.base[:7]}){WORD}"
        self.assertEqual([i["ask"] for i in row(repo.base)], [line])
        self.assertEqual([i["ask"] for i in row(repo.land({"c.py": "theirs"}))], [line], "no file of the PR")
        tip = repo.land({"a.py": "theirs"})
        self.assertEqual(row(tip), [])
        repo.verified(sha, base=tip)
        self.assertEqual([i["ask"] for i in row(tip)], [line.replace(repo.base[:7], tip[:7])])
        # A pass whose fetch of the tip failed leaves it ready, the row and the merge question saying why.
        repo.origin.rename(self.tmp / "away")
        item, = row("d" * 40)
        self.assertEqual(item["kind"], "ready")
        why = item["ask"].partition("; base check could not run: ")[2]
        self.assertTrue(why.startswith("git fetch -q failed: fatal: "), item["ask"])
        question, = review_queue.questions([item])
        self.assertIn("base check could not run: git fetch -q failed: fatal: ", question["question"])
        # A state an older cos stored, with no result of that tip: the queue looks in the clone and fetches nothing.
        (self.tmp / "away").rename(repo.origin)
        self.prs["r"]["base_sha"] = new = repo.land({"b.py": "theirs"})
        self.sync()
        item, = row()
        self.assertIn("; base check could not run: git cat-file -e failed: fatal: ", item["ask"])
        repo.git(repo.clone, "fetch", "-q", "origin", new)
        self.assertEqual(row(), [], "the next pass flags it")
        self.prs["r"].update(updated_at=iso(9 * 3600), moved={
            "sha": sha, "base": tip, "branch": "main", "tip": new, "paths": [], "change": "", "why": "git fetch failed"})
        self.sync()
        self.assertEqual(row(), [], "the pass's fetch failed and the clone holds the tip since; quiet for 9 hours")
        self.verified(self.tmp / "wt", sha=sha, review=[])
        self.reviewed(head=sha)
        self.assertEqual(row(), [], "its evidence has a problem of its own too")

    def second(self, files):
        """(repo, r's head, main's new tip): r's PR and g's read ready and verified on one tip; g's merged since by cos
        decide and changed files, which GitHub has and no pass read."""
        repo = Moving(self.tmp)
        for task in ("r", "g"):
            self.prs[task].update(sha=repo.head({"a.py": f"{task}'s"}, branch=task), base_sha=repo.base)
            repo.verified(self.prs[task]["sha"])
        self.sync()
        self.decide("cos-x:ready:g", "approve")
        self.assertEqual(self.merges(), [self.prs["g"]["url"]])
        sha, tip = self.prs["r"]["sha"], repo.land(files)
        (self.tmp / "github-1.json").write_text(json.dumps(
            {"state": "OPEN", "baseRefName": "main", "headRefOid": sha, "baseRef": {"target": {"oid": tip}}}))
        return repo, sha, tip

    def merges(self):
        return [line.split()[2] for line in self.read("gh.log").splitlines() if line.startswith("pr merge")]

    def test_a_merge_decided_before_the_pass_reads_the_base_another_pr_just_moved_is_refused(self):
        # As #236 and #218 merged, 105 s apart, where the pass reads a PR up to 330 s later.
        repo, sha, tip = self.second({"a.py": "g's"})
        url, before = self.prs["r"]["url"], self.log()
        self.assertIn("cos-x:ready:r", [i["id"] for i in json.loads(self.cos("queue", "--json").stdout)])
        out = self.decide("cos-x:ready:r", "approve", code=1)
        self.assertIn(f"base moved: main @ {tip[:7]} changed 1 file this PR changes since cos verify ran on "
                      f"{repo.base[:7]}: a.py; run cos verify; if it fails, merge origin/main, fix, push", out)
        self.assertEqual((self.merges(), self.log()), ([self.prs["g"]["url"]], before))
        fx, facts = Outside(), pr_facts(1, sha=sha, flags=(), review="APPROVED", base_sha=tip)
        fx.live["claude-code:c1"] = "lead@m"
        with at(self.tmp / "state"), mock.patch.object(wakes.prstate, "SETTLE_MAX_S", 0):
            wakes.subscribe(url, {"conv": "claude-code:c1", "via": "push", "address": "lead@m"})
            with wakes.editing("PR", url) as doc:
                doc["due"] = 0
            wakes.tick(fx=fx, github=lambda keys: ({k: facts if k == url else None for k in keys}, {}))
        self.assertEqual([line.partition(" · ")[0] for line in fx.log], ["send lead@m WAKE base-moved"])

    def test_each_merge_one_process_decides_fetches_the_base_anew(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        repo, sha, _ = self.second({"a.py": "g's"})
        pr = json.loads((self.tmp / "github-1.json").read_text())
        github = json.dumps({"data": {"repository": {"viewerDefaultMergeMethod": "SQUASH", "pullRequest": pr}}})

        def run(*args, **kw):
            return (True, github, "") if "graphql" in args else (False, "", "GitHub is down")
        item = {"pr": self.prs["r"]["url"], "sha": sha, "base": "main"}
        with at(self.tmp / "state"), mock.patch.object(review_queue, "run", run):
            repo.origin.rename(self.tmp / "away")
            self.assertEqual(review_queue.merge(item), (False, "GitHub is down"), "the fetch failed, so the merge went on")
            (self.tmp / "away").rename(repo.origin)
            self.assertIn("base moved: main @ ", review_queue.merge(item)[1])

    def test_a_base_check_that_raises_is_named_on_stderr_and_the_merge_goes_on(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        pr = {"state": "OPEN", "baseRefName": "main", "headRefOid": "1" * 40, "baseRef": {"target": {"oid": "2" * 40}}}
        github = json.dumps({"data": {"repository": {"viewerDefaultMergeMethod": "SQUASH", "pullRequest": pr}}})
        item = {"pr": self.prs["r"]["url"], "sha": "1" * 40, "base": "main"}
        after = json.dumps({"data": {"repository": {"pullRequest": {"state": "MERGED", "headRefOid": "1" * 40}}}})
        with at(self.tmp / "state"), mock.patch.object(
                review_queue, "run", side_effect=[(True, github, ""), (True, "", ""), (True, after, "")]) as run, \
                mock.patch.object(review_queue.verify, "moved", side_effect=RuntimeError("odd\nrecord")), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(review_queue.merge(item), (True, "squash"))
        self.assertEqual(run.call_args_list[1].args[2:5], ("pr", "merge", item["pr"]))
        self.assertEqual(err.getvalue(), "cos: base check could not run: RuntimeError('odd\\nrecord')\n")

    def test_a_merge_goes_on_when_the_base_moved_elsewhere_or_the_check_cannot_run(self):
        for files, gone in (({"c.py": "g's"}, False), ({"a.py": "g's"}, True)):
            with self.subTest(gone=gone):
                self.setUp()
                repo, _, _ = self.second(files)
                if gone:
                    repo.origin.rename(self.tmp / "away")
                self.decide("cos-x:ready:r", "approve")
                self.assertEqual(self.merges(), [self.prs["g"]["url"], self.prs["r"]["url"]])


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
        self.assertEqual(review_queue.MERGE.fullmatch("Merge #1 @1111111")[1], "1111111")
        self.assertEqual([q["question"] for q in got], [
            "Which?\nPick. [cos cos-x:ask:#1]", "Which?\nPick. [cos cos-x:ask:#2]",
            "Which?\nPick.\nOther options: e: five; f [cos cos-x:ask:#3]",
            f"Merge #1 Add x? https://github.com/o/r/pull/1 into main at {'1' * 40}. Type something to send it back to "
            "its lead with your words as the reason. [cos cos-x:ready:r]"])
        self.assertEqual([[o["label"] for o in q["options"]] for q in got],
                         [["Approve", "Reject"], ["deploy (Recommended)", "Reject"],
                          ["a (Recommended)", "b", "c", "d"],
                          ["Merge #1 @1111111", "Hold"]])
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

    def test_the_merge_question_shows_its_own_pr_last_whatever_a_label_holds(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import review_queue
        ready = {"id": "cos-x:ready:r", "kind": "ready", "pr": "https://github.com/o/r/pull/1", "sha": "1" * 40,
                 "title": "Add x", "task": "r", "base": "main"}
        q, = review_queue.questions([dict(ready, labels=[f"see https://x/2 into x at {'2' * 40}"])])
        shown = [m.groups() for m in review_queue.SHOWN.finditer(q["question"])]
        self.assertEqual(shown, [("https://x/2", "x", "2" * 40), ("https://github.com/o/r/pull/1", "main", "1" * 40)])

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
