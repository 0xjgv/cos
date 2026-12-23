"""Tests of cos/bin/wakes.py: a scratch state root per test, a clock the test sets, and Outside, a fake of what a pass
reaches (deliver, pop-ups, re-requests, Reason sends), which logs each send as the old reason-network stub did; and
seed, which the tests of wakes.db's readers (board, cli, directory, queue, watches) write their docs with."""
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import effects  # noqa: E402
import keys  # noqa: E402
import prstate  # noqa: E402
import verify  # noqa: E402
import wakes  # noqa: E402

REAL_EFFECTS = wakes.Effects  # Wakes swaps wakes.Effects for a refusal; a test of the real outside builds this
URL = "https://github.com/o/r/pull/{}"
UNIT, E2E = {"name": "unit", "url": ""}, {"name": "e2e", "url": ""}
THREAD = {"id": "T1", "seen": "", "path": "a.py", "line": 3, "author": "rev", "people": ["rev"], "body": "rename this",
          "url": "u1"}
COMMENT = {"kind": "comment", "id": "C1", "author": "rev", "body": "and add a test", "url": "u2", "bot": False}


def seed(root, docs):
    """docs ({(kind, key): doc}) written to root's wakes.db as the loop and the hooks write them; an empty doc deletes
    its row."""
    with mock.patch.dict(os.environ, {"COS_STATE": str(root)}):
        with wakes.write() as tx:
            for (kind, key), doc in docs.items():
                tx.put(kind, key, doc)


def conv(n, k):
    return f"claude-code:c{n}-{k}"


class Moving:
    """A repo whose main moves past the tip a PR was verified on: origin, a clone of it that fetches nothing by itself,
    and the verify records under root's state. Its commits are made from the index alone, so a path may be any bytes."""

    def __init__(self, root):
        self.state, self.origin, self.clone = root / "state", root / "origin.git", root / "clone.git"
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
                    "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                    "GIT_AUTHOR_DATE": "1700000000 +0000", "GIT_COMMITTER_DATE": "1700000000 +0000",
                    "GIT_INDEX_FILE": str(root / "index")}
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], env=self.env, check=True)
        self.base = self.commit(self.origin, "main", None, {"a.py": "1", "b.py": "1", "c.py": "1"})
        subprocess.run(["git", "clone", "-q", "--bare", str(self.origin), str(self.clone)], env=self.env, check=True)

    def git(self, repo, *args, data=None):
        return subprocess.run(["git", "-C", str(repo), *args], env=self.env, check=True, capture_output=True,
                              input=data).stdout.decode().strip()

    def commit(self, repo, branch, parent, files):
        """A commit on parent, branch's new tip in repo, that writes files: {path, str or bytes: text, None to delete}.
        Its message is branch and its date fixed, so one change made on two branches is two commits at any speed."""
        self.git(repo, "read-tree", *([parent] if parent else ["--empty"]))
        lines = b"".join((b"0 " + b"0" * 40 if text is None else b"100644 " + self.git(
            repo, "hash-object", "-w", "--stdin", data=text.encode()).encode()) + b"\t" + os.fsencode(p) + b"\0"
            for p, text in files.items())
        self.git(repo, "update-index", "-z", "--index-info", data=lines)
        sha = self.git(repo, "commit-tree", self.git(repo, "write-tree"), *(["-p", parent] if parent else []), "-m", branch)
        self.git(repo, "update-ref", f"refs/heads/{branch}", sha)
        return sha

    def head(self, files, parent=None, branch="feat"):
        """The PR's head: a commit in the clone, on parent (base by default)."""
        return self.commit(self.clone, branch, parent or self.base, files)

    def land(self, files):
        """main's new tip, which origin has and the clone lacks."""
        return self.commit(self.origin, "main", self.git(self.origin, "rev-parse", "main"), files)

    def verified(self, sha, base=None, fork=None, **more):
        """cos verify's passing record of sha on base, beside its marker, as cos verify writes it."""
        base = base or self.base
        r = {"sha": sha, "clone": str(self.clone), "base": base, "default_branch": "main", "merge_base": fork or self.base,
             "merged": sha, "command": "make test", "exit": 0, "verdict": "pass", "why": [], "proofs": [], **more}
        (self.state / "verify").mkdir(parents=True, exist_ok=True)
        (self.state / "verify" / f"{sha}.running").touch()
        (self.state / "verify" / f"{sha}.json").write_text(json.dumps(r))
        return r


def sub(n, k, **more):
    return {"conv": conv(n, k), "address": f"a{n}/s{k}", "worktree": f"/w/{n}/{k}", "via": "watch",
            "pane": f"block:{n}-{k}", "cwd": f"/w/{n}/{k}", **more}


def pr_facts(n, sha="aaaaaaa1", flags=("ci-failed",), state="OPEN", checks=None, **more):
    """PR n's facts at head sha, as prstate.states reads them, whose state carries flags: a failed unit check for
    ci-failed, a conflict, changes requested on the head, THREAD for review-threads and COMMENT for pr-comments unless
    more names its threads or comments; checks given are laid over the default. Never ready: its review is required."""
    failed = "ci-failed" in flags
    facts = {"state": state, "number": n, "title": "t", "url": URL.format(n), "branch": "feat", "head_repo": "o/r",
             "base": "main", "base_sha": "b" * 40, "base_oid": "b" * 40, "sha": sha,
             "mergeable": "CONFLICTING" if "conflict" in flags else "MERGEABLE", "merge_state": "BLOCKED",
             "review": "REVIEW_REQUIRED", "requested": [], "rerequest": [],
             "threads": [THREAD] if "review-threads" in flags else [], "changes_on_head": "changes-requested" in flags,
             "checks": dict({"rollup": "FAILURE" if failed else "SUCCESS", "pass": 0, "failed": [UNIT] if failed else [],
                             "pending": [], "blocked": [], "pending_ci_only": False}, **(checks or {})),
             "updated_at": None, "mark": None, "committed_at": None, "merged_at": None, "merged_by": "", "diff": None,
             "comments": [COMMENT] if "pr-comments" in flags else [], "feedback": []}
    return dict(facts, **more)


def pr_state(n, **kw):
    """The state a read of pr_facts(n, **kw) derives with no prior."""
    return prstate.derive(pr_facts(n, **kw), {}, time.time())


def after_do(wake):
    """The lines of a wake's text after its do: line."""
    return wake[wake.index("\ndo: "):].split("\n")[2:]


def footer(*nxt):
    """What after_do reads of a wake whose next subscriber is nxt, none for no next one."""
    return [*(f"next if you don't answer: {a}" for a in nxt),
            'no push: cos ack <url> "<why>" (--ask asks your human) · stop: cos unwatch <url>']


class Outside:
    """A fake fx. live: conv → the address of its live session here; resumable: convs whose gone session resumes;
    replies: conv → the result its deliver answers whatever else holds; closes: (close or close_idle, conv) →
    "<result>: <why>" (default delivered); failing: addresses whose send fails ("--notify" for pop-ups); down: Rex and
    Reason unreadable, every deliver unknown; gh_down: re-requests fail; during(request): runs before each deliver
    answers, as a hook that lands while it is out. log holds each send tried, "send <to> <text>"; requests each
    deliver request with its reply; gh each re-request's gh arguments."""

    def __init__(self):
        self.live, self.resumable, self.replies, self.closes, self.failing = {}, set(), {}, {}, set()
        self.down = self.gh_down = False
        self.during = None
        self.log, self.requests, self.gh = [], [], []

    def deliver(self, r):
        if self.during:
            self.during(r)
        who, kind, more = r["conv"], next((k for k in ("close", "close_idle") if k in r), None), {}
        if kind:
            result, _, why = self.closes.get((kind, who), "delivered").partition(": ")
            why = why or "the fake closes nothing"
        elif who in self.replies:
            result, why = self.replies[who], "the reply set"
        elif self.down:
            result, why = "unknown", "Rex or Reason could not be read here"
        elif who in self.live:
            sent = self.send(self.live[who], r["packet"])
            result, why = ("delivered", f"sent to {self.live[who]}") if sent else ("failed", "send failed")
        elif r["resume"] and who in self.resumable:
            result, why = "resumed", "claude --resume"
        else:
            result, why = "failed", "no transcript here"
            more = {} if r["resume"] else {"gone": True}
        self.requests.append({"request": r, "reply": dict(result=result, why=why, **more)})
        return (result, why, more) if more else (result, why)

    def send(self, address, text):
        self.log.append(f"send {address} {text}")
        return address not in self.failing

    def popup(self, text):
        self.log.append(f"send --notify me {text}")
        return "--notify" not in self.failing

    def rerequest(self, url, number, who):
        owner, repo, _ = keys.change_ref(url)[1]
        self.gh.append(f"api -X POST repos/{owner}/{repo}/pulls/{number}/requested_reviewers "
                       + " ".join(f"-f reviewers[]={r}" for r in who))
        return not self.gh_down

    def packet(self, s, ci):
        return effects.packet(s, ci)

    def moved(self, s):
        return REAL_EFFECTS.moved(self, s)  # the test's state root holds the records, and their clones are its repos

    def logs(self, s):
        return prstate.logs(s)

    def address(self, c):
        return self.live.get(c, "")


class Wakes:
    """A TestCase mixin: each test gets its own state root and Outside, and its clock starts at the real time. ACK_S,
    POLL_S and SETTLE_MIN set the ack delay, the cold read delay (the hot one is the lesser of it and 60 s) and the
    settle cap. Nothing reaches this machine: a call that falls back to the real outside (wakes.Effects) fails the
    test, and cos-gh runs a gh that does not exist, so a tick given no states reads nothing."""
    ACK_S, POLL_S, SETTLE_MIN = "600", "1", "0"

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cos-wakes-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        env = mock.patch.dict(os.environ, {"COS_STATE": str(self.dir / "state"), "COS_ACK_S": self.ACK_S,
                                           "COS_GH_BIN": str(self.dir / "no-gh")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LEDGER_DIR", None)  # machine.json and deliveries.json are claim.state_root's, LEDGER_DIR's first
        refuse = AssertionError("a call reached the real outside: pass it the test's fx")
        for patch in (mock.patch.object(wakes, "POLL", int(self.POLL_S)),
                      mock.patch.object(wakes, "HOT", min(int(self.POLL_S), 60)),
                      mock.patch.object(prstate, "SETTLE_MAX_S", float(self.SETTLE_MIN) * 60),
                      mock.patch.object(wakes, "Effects", side_effect=refuse)):
            patch.start()
            self.addCleanup(patch.stop)
        self.t, self.fx = time.time(), Outside()
        self.clock = lambda: self.t

    def run_pass(self, reads=None):
        """One pass on reads ({PR change key or tree URL: facts or None}) alone, as a tick applies what it read, holding
        <state root>/wakes.lock as a tick does."""
        verify.fetched.cache_clear()  # each pass is a process of its own
        lock = wakes.db_path().with_name("wakes.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        with open(lock, "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            wakes.apply(reads or {}, {}, self.clock, self.fx, {}, self.t)

    def later(self, seconds):
        """The clock moves seconds on, and a pass fires what is due."""
        self.t += seconds
        self.run_pass()

    def live(self, n, k, live=True):
        if live:
            self.fx.live[conv(n, k)] = f"a{n}/s{k}"
        else:
            self.fx.live.pop(conv(n, k), None)

    def subscribe(self, n, *ks, **more):
        for k in ks:
            self.live(n, k)
            self.call_subscribe(n, sub(n, k, **more))

    def call_subscribe(self, n, entry, take=False, branch=False):
        got = wakes.subscribe(URL.format(n), entry, take=take, now=self.t, branch=branch)
        self.run_pass()
        return got

    def decline(self, n, k):
        got = wakes.decline(URL.format(n), conv(n, k), now=self.t)
        self.run_pass()
        return got

    def session(self, n, k, live, **at):
        got = list(wakes.session(conv(n, k), live, now=self.t, **at))
        self.run_pass()
        return got

    def observe(self, n, cycle="c1", **kw):
        self.run_pass({URL.format(n): pr_facts(n, **kw)})
        return pr_state(n, **kw)

    def ack(self, n, k, reason="nothing to push", ask=False):
        return wakes.ack(URL.format(n), conv(n, k), reason, ask, fx=self.fx, now=self.t)

    def state(self, n):
        return wakes.read().get(("PR", URL.format(n)), {})

    def mine(self, n, k):
        """What PR n's doc keeps of session k: its wake, CI round and close."""
        return (self.state(n).get("sessions") or {}).get(conv(n, k))

    def put(self, n, change):
        with wakes.write() as tx:
            doc = tx.get("PR", URL.format(n))
            change(doc)
            tx.put("PR", URL.format(n), doc)

    def backoff_due(self, n):
        """The time a failed or unread offer's backoff waits passes: the next read offers that wake again."""
        self.put(n, lambda st: [b.update(until=0) for b in st["backoff"]["to"].values()])

    def statuses(self, n):
        return [(s["conv"][-1], s["status"], (s["offline"] or {}).get("why")) for s in self.state(n)["subscribers"]]

    def sends(self, n):
        url = re.escape(URL.format(n)) + r"(?!\d)"
        return [e for e in self.fx.log if re.search(url, e)]

    def popups(self, n):
        return [e for e in self.sends(n) if e.startswith("send --notify me ")]

    def deliveries(self, n, close=False):
        """Each deliver request (with close, each close request) for PR n, with its reply."""
        url = re.escape(URL.format(n)) + r"(?!\d)"
        of = (lambda r: r.get("close") or r.get("close_idle")) if close else (lambda r: r.get("packet"))
        return [r for r in self.fx.requests if re.search(url, of(r["request"]) or "")]

    def gh_posts(self, n):
        return [line for line in self.fx.gh if f"/pulls/{n}/requested_reviewers" in line]

    def machine_json(self, **fields):
        path = self.dir / "state" / "machine.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"reason": "mini", **fields}))
