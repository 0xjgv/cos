"""The processes a session runs (cos claim-hook, cos watch, cos unwatch, cos ack) and the pass cos serve runs each minute
(cos wakes), end to end on a scratch state root, with gh, reason-network and rex stubbed on PATH."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import wakes  # noqa: E402

GIT = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
# gh as prstate.states and prstate.state call it through cos-gh: each `api graphql` call's variables go to gh.log, and
# its batched reply comes from the fixtures in $STUB, pr-<owner>-<repo>-<n>.json a PR's node and
# branch-<owner>-<repo>-<branch>.json the open PR nodes of a branch; any other call fails.
GH = r'''
import json, os, sys
stub, args = os.environ["STUB"], sys.argv[1:]
if args[:2] != ["api", "graphql"]:
    sys.exit(1)
vals = dict(a.split("=", 1) for a in args[2:] if "=" in a and not a.startswith("query="))
with open(f"{stub}/gh.log", "a") as f:
    f.write(" ".join(f"{k}={v}" for k, v in sorted(vals.items())) + "\n")

def load(name):
    try:
        with open(f"{stub}/{name}.json") as f:
            return json.load(f)
    except OSError:
        return None

data, i = {"v": {"login": "me"}}, 0
while f"o{i}" in vals:
    repo = f"{vals[f'o{i}']}-{vals[f'r{i}']}"
    data[f"p{i}"] = ({"pullRequest": load(f"pr-{repo}-{vals[f'n{i}']}")} if f"n{i}" in vals else
                     {"pullRequests": {"nodes": load(f"branch-{repo}-{vals[f'h{i}']}") or []}})
    i += 1
print(json.dumps({"data": data}))
'''
# reason-network, its stub directory STUB baked in (effects.as_reason runs it with a bare environment): `who` reads
# who-<CLAUDE_CODE_SESSION_ID>.json, else no session; `send` appends its arguments to sends.jsonl.
REASON = r"""#!/usr/bin/env python3
import json, os, pathlib, sys
d, args = pathlib.Path(STUB), sys.argv[1:]
if args[:1] == ["who"]:
    f = d / f"who-{os.environ.get('CLAUDE_CODE_SESSION_ID', '')}.json"
    print(f.read_text() if f.exists() else json.dumps({"person": "me", "sessions": []}))
elif args[:1] == ["send"]:
    with (d / "sends.jsonl").open("a") as f:
        f.write(json.dumps(args[1:]) + "\n")
else:
    sys.exit(1)
"""
# rex: each call goes to rex.log, less leadpane's global flags; a block is a pane while pane-<id>.json holds what
# `rex block call` answers for it.
REX = r"""#!/usr/bin/env python3
import json, pathlib, sys
d, args = pathlib.Path(STUB), sys.argv[1:]
if args[:3] == ["--autostart=false", "--timeout", "8s"]:
    args = args[3:]
with (d / "rex.log").open("a") as f:
    f.write(" ".join(args) + "\n")
pane = lambda block: d / f"pane-{block.split(':', 1)[-1]}.json"
if args[:2] == ["session", "inspect"] and pane(args[2]).exists():
    print(json.dumps({"session_id": "session:p"}))
elif args[:2] == ["session", "inspect"]:
    sys.exit(print(f'Error: session target "{args[2]}" not found', file=sys.stderr) or 3)
elif args[:2] == ["block", "call"]:
    print(json.dumps(json.loads(pane(args[args.index("-b") + 1]).read_text())[args[-1]]))
else:
    sys.exit(print(f"stub rex: {args}", file=sys.stderr) or 1)
"""
# claude and rex-agents: a resume is refused, so no test starts a session.
REFUSED = "#!/bin/sh\nexit 1\n"
AGENT = {"process": {"foreground": {"name": "2.1.332"}},
         "program_status": {"records": [{"state": "idle", "updated_at": "2026-11-28T14:45:00+01:00"}]}}
FIELDS = ("conv", "via", "worktree", "push", "pane", "cwd", "status")


def url(owner):
    return f"https://github.com/{owner}/r/pull/1"


def node(owner, state="OPEN", sha="a1", **more):
    """PR #1 of <owner>/r on branch feat as GitHub's GraphQL gives it: no checks, mergeable, no review."""
    return {"state": state, "number": 1, "title": "PR 1", "url": url(owner), "headRefName": "feat", "headRefOid": sha,
            "baseRefName": "main", "baseRefOid": "b0", "headRepository": {"nameWithOwner": f"{owner}/r"},
            "author": {"login": "me"}, "mergeable": "MERGEABLE", "reviewDecision": None, **more}


def failing(owner, **more):
    return node(owner, commits={"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {
        "nodes": [{"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""}]}}}}]}, **more)


def wake(key, sha):
    """The WAKE a failed unit check on PR key at head sha sends its one subscriber."""
    return (f"WAKE ci-failed · PR #1 @ {sha[:7]}\nfailed: unit\ndo: fix the failed checks; push once, then end your "
            f"turn.\nYou own this wake. Next if you don't answer: none.\n"
            f'Nothing to push? Answer with cos ack {key} "<why>"; add --ask to put a question to your human.\n'
            f"cos unwatch {key} stops these.")


def declined(key, who):
    return f"declined {key} for {who}: later pushes and watches stay declined until cos watch {key} --take\n"


class CutoverTests(unittest.TestCase):
    """Each test runs cos as a session would, from a `cos` on PATH, in an environment of PATH, the locale and what the
    test sets: its own state root, HOME and stubs, a one-second read delay, a 600 s ack delay and no settle wait."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cos-wakes-e2e-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.stubs, self.bin, self.cwd, self.state = (self.dir / d for d in ("stub", "bin", "session", "state"))
        for d in (self.stubs, self.bin, self.cwd, self.dir / "home"):
            d.mkdir()
        (self.dir / "gh.py").write_text(GH)
        for name, text in (("gh", f'#!/bin/sh\nexec "{sys.executable}" "{self.dir / "gh.py"}" "$@"\n'),
                           ("cos", f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(ROOT)!r})\n"
                                   "from cos.cli import main\nsys.exit(main())\n"),
                           ("reason-network", REASON.replace("STUB", repr(str(self.stubs)), 1)),
                           ("rex", REX.replace("STUB", repr(str(self.stubs)), 1)),
                           ("claude", REFUSED), ("rex-agents", REFUSED)):
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)
        self.env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TMPDIR") if k in os.environ}
        self.env.update(GIT, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", HOME=str(self.dir / "home"),
                        XDG_STATE_HOME=str(self.dir / "xdg"), COS_STATE=str(self.state), STUB=str(self.stubs),
                        REASON_NETWORK=str(self.bin / "reason-network"), COS_GH_BIN=str(self.bin / "gh"),
                        COS_ACK_S="600", COS_POLL_S="1", COS_SETTLE_MAX_MIN="0")
        env = mock.patch.dict(os.environ, {"COS_STATE": str(self.state)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LEDGER_DIR", None)  # claim.state_root, which wakes.read uses, reads LEDGER_DIR first

    def cos(self, *args, sid="", code=0, cwd=None, stdin=None, **more):
        got = subprocess.run([str(self.bin / "cos"), *args], cwd=cwd or self.cwd, input=stdin, capture_output=True,
                             text=True, timeout=120, env=dict(self.env, CLAUDE_CODE_SESSION_ID=sid, **more))
        self.assertEqual(got.returncode, code, got.stdout + got.stderr)
        return got

    def tick(self):
        """One pass, as cos serve runs it each minute: it exits 0 and prints nothing, so no step of it failed."""
        got = self.cos("wakes")
        self.assertEqual((got.stdout, got.stderr), ("", ""))

    def tick_due(self, kind, key):
        """A pass once kind key's doc is due its next read, which the pass makes."""
        doc = self.doc(kind, key)
        self.assertIn("due", doc, f"{kind} {key} is due a read")
        time.sleep(max(0.0, doc["due"] - time.time()) + 0.05)
        before = self.reads(kind)
        self.tick()
        self.assertEqual(self.reads(kind), before + 1, f"the pass read {kind} {key}")

    def reads(self, kind):
        """How many of the stub gh's calls read a PR (kind PR) or a branch's open PRs (kind Branch)."""
        try:
            lines = (self.stubs / "gh.log").read_text().splitlines()
        except OSError:
            return 0
        return sum(any(v.startswith("n" if kind == "PR" else "h") for v in line.split()) for line in lines)

    def doc(self, kind, key):
        return wakes.read().get((kind, key), {})

    def entries(self, kind, key):
        return [{k: s[k] for k in FIELDS} for s in wakes.subscribers(self.doc(kind, key))]

    def fixture(self, name, data):
        (self.stubs / f"{name}.json").write_text(json.dumps(data))

    def live(self, sid, address):
        (self.stubs / f"who-{sid}.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def sends(self):
        """The arguments of each reason-network send, in order: [to, text] for a message, [--notify, to, text] for a
        pop-up."""
        try:
            return [json.loads(line) for line in (self.stubs / "sends.jsonl").read_text().splitlines()]
        except OSError:
            return []

    def git(self, wt, *args):
        return subprocess.run(["git", "-C", str(wt), *args], env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def repo(self, owner):
        """A clone on branch feat whose origin's path names github.com/<owner>/r, as claim.py reads a GitHub remote."""
        remote, wt = self.dir / owner / "github.com" / owner / "r.git", self.dir / owner / "wt"
        remote.mkdir(parents=True)
        self.git(remote, "init", "-q", "--bare")
        wt.mkdir()
        self.git(wt, "init", "-q", "-b", "main")
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "init")
        self.git(wt, "remote", "add", "origin", str(remote))
        self.git(wt, "checkout", "-q", "-b", "feat")
        return wt

    def push(self, wt):
        """A new commit pushed to origin feat: its sha and the push's time, as git's reflog of origin/feat records it."""
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "work")
        self.git(wt, "push", "-q", "origin", "feat")
        entry = self.git(wt, "reflog", "show", "-n1", "--date=unix", "--format=%gd", "refs/remotes/origin/feat")
        return self.git(wt, "rev-parse", "HEAD"), int(re.search(r"@\{(\d+)\}", entry)[1])

    def hook(self, here, sid):
        """Claude Code's PostToolUse hook after session sid ran `git push origin feat` in here, in Rex pane
        block:<sid>."""
        payload = json.dumps({"session_id": sid, "hook_event_name": "PostToolUse", "tool_name": "Bash",
                              "cwd": str(here), "tool_input": {"command": "git push origin feat"}})
        got = self.cos("claim-hook", cwd=here, stdin=payload, REX_BLOCK=f"block:{sid}")
        self.assertEqual((got.stdout, got.stderr), ("", ""))
        self.assertFalse((self.state / ".sessions" / "hook.log").exists(), "the hook logged no failure")

    def test_a_push_hook_subscribes_its_branch_and_the_pr_wakes_the_pusher_whose_next_push_acks(self):
        key, wt, me = url("hk"), self.repo("hk"), "claude-code:s-1"
        (wt / "src").mkdir()
        here = self.dir / "here"  # the session runs in wt/src through a link
        here.symlink_to(wt / "src")
        sha, at = self.push(wt)
        pr = failing("hk", sha=sha)
        self.fixture("branch-hk-r-feat", [pr])
        self.fixture("pr-hk-r-1", pr)
        self.live("s-1", "me/s1")
        (self.stubs / "pane-s-1.json").write_text(json.dumps(AGENT))
        self.hook(here, "s-1")
        entry = {"conv": me, "via": "push", "worktree": str(wt), "push": {"sha": sha, "at": at}, "pane": "block:s-1",
                 "cwd": str(wt / "src"), "status": "active"}
        self.assertEqual(self.entries("Branch", "hk/r feat"), [entry],
                         "the hook records the push with its worktree, the session's pane and its real cwd")
        self.tick()
        self.assertEqual(self.doc("Branch", "hk/r feat"), {"pr": {"url": key, "at": at}}, "the pass found the PR")
        self.tick()
        self.assertEqual(self.sends(), [["me/s1", wake(key, sha)]])
        st = self.doc("PR", key)
        self.assertEqual(self.entries("PR", key), [entry])
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["phase"]), (me, me, "delivered"))
        self.assertRegex(st["sessions"][me]["wake"]["key"], rf"^{sha}/ci-failed//ci:[0-9a-f]{{12}}$")
        self.assertIn("session inspect block:s-1 --json", (self.stubs / "rex.log").read_text().splitlines(),
                      "deliver looked for the session in the pane its hook recorded")
        shutil.rmtree(self.state / ".sessions" / "pushes")
        self.hook(here, "s-1")
        self.assertEqual(self.doc("PR", key), st, "the same push again changes nothing on the PR")
        self.tick()
        self.assertEqual(len(self.sends()), 1)
        time.sleep(1.1)  # the next push lands in a later second of the reflog
        sha2, at2 = self.push(wt)
        self.hook(here, "s-1")
        st = self.doc("PR", key)
        self.assertNotIn("pending", st, "the pusher's next push acks the wake it holds")
        self.assertEqual((st["owner"], st["subscribers"][0]["push"]), (me, {"sha": sha2, "at": at2}))
        self.assertEqual(len(self.sends()), 1)

    def test_cos_watch_and_unwatch_toggle_back(self):
        key = url("wt")
        self.fixture("pr-wt-r-1", node("wt"))
        self.live("w-1", "me/w1")
        self.live("w-2", "me/w2")
        first = f"watching {key}: this session gets its wakes\n"
        self.assertEqual(self.cos("watch", "https://github.com/WT/r/pull/1/files", sid="w-1").stdout, first)
        st = self.doc("PR", key)
        self.assertEqual([(s["conv"], s["status"], s["via"], s["address"], s["worktree"]) for s in st["subscribers"]],
                         [("claude-code:w-1", "active", "watch", "me/w1", str(self.cwd))])
        self.tick()
        self.assertEqual((self.reads("PR"), self.sends()), (1, []), "a read of the healthy PR sends nothing")
        self.assertEqual(self.cos("watch", key, sid="w-1").stdout, first)
        self.assertEqual(self.doc("PR", key)["subscribers"], st["subscribers"])
        self.assertEqual(self.cos("watch", key, sid="w-2").stdout, f"watching {key}: me/w1 gets its wakes first, this "
                                                                   "session when it does not answer; --take puts this session first\n")
        for sid in ("w-2", "w-1", "w-2"):
            self.assertEqual(self.cos("watch", key, "--take", sid=sid).stdout, first)
            st = self.doc("PR", key)
            self.assertEqual((st["owner"], st["subscribers"][0]["conv"]), (f"claude-code:{sid}",) * 2)
        self.assertEqual(self.cos("unwatch", key, sid="w-1").stdout, declined(key, "this session"))
        self.assertIn(f"cos watch: this session declined {key} with cos unwatch",
                      self.cos("watch", key, sid="w-1", code=1).stderr)
        self.assertEqual(self.cos("watch", key, "--take", sid="w-1").stdout, first)
        self.assertEqual([(s["conv"], s["status"]) for s in self.doc("PR", key)["subscribers"]],
                         [("claude-code:w-1", "active"), ("claude-code:w-2", "active")])
        self.assertEqual(self.doc("PR", key)["owner"], "claude-code:w-1")
        self.assertEqual(self.cos("unwatch", key, sid="w-1").stdout, declined(key, "this session"))
        self.assertEqual([s["status"] for s in self.doc("PR", key)["subscribers"]], ["declined", "active"])
        self.assertNotIn("owner", self.doc("PR", key), "a decline gives up the PR")
        self.assertEqual(self.cos("unwatch", key).stdout, declined(key, "every subscriber"))
        self.assertEqual({s["status"] for s in self.doc("PR", key)["subscribers"]}, {"declined"})
        self.assertEqual(self.cos("unwatch", key).stdout, f"cos unwatch: {key} has no active subscriber to decline\n")
        self.assertEqual(self.sends(), [])

    def test_unwatch_outside_a_session_declines_a_branch_subscriber_before_its_promotion(self):
        key, wt = url("uw"), self.repo("uw")
        sha, _ = self.push(wt)
        pr = failing("uw", sha=sha)
        self.fixture("pr-uw-r-1", pr)
        self.live("u-1", "me/u1")
        self.hook(wt, "u-1")
        self.tick()
        self.assertEqual([s["conv"] for s in self.entries("Branch", "uw/r feat")], ["claude-code:u-1"],
                         "no open PR on the branch yet")
        self.assertEqual(self.cos("unwatch", key).stdout, declined(key, "every subscriber"))
        self.fixture("branch-uw-r-feat", [pr])
        self.tick_due("Branch", "uw/r feat")
        self.assertEqual([(s["conv"], s["status"]) for s in self.entries("PR", key)], [("claude-code:u-1", "declined")])
        self.assertEqual(self.entries("Branch", "uw/r feat"), [])
        self.tick_due("PR", key)
        self.assertEqual(self.sends(), [], "the failed check wakes nobody: its one subscriber declined")

    def test_cos_ack_answers_the_wake_this_session_holds_and_a_later_pass_sends_that_state_no_more(self):
        key = url("ak")
        self.fixture("pr-ak-r-1", failing("ak", sha="k1"))
        self.live("a-1", "me/a1")
        self.cos("watch", key, sid="a-1")
        self.tick()
        self.assertEqual(self.sends(), [["me/a1", wake(key, "k1")]])
        self.assertEqual(self.doc("PR", key)["pending"]["phase"], "delivered")
        got = self.cos("ack", key, "main fails unit too", sid="a-1")
        self.assertEqual(got.stdout, f"acked the wake on {key}: the same state does not wake this session again\n")
        st = self.doc("PR", key)
        self.assertEqual(("pending" in st, st["owner"], [a["reason"] for a in st["acks"]]),
                         (False, "claude-code:a-1", ["main fails unit too"]))
        self.assertIn("cos ack: this session holds no delivered wake",
                      self.cos("ack", key, "again", sid="a-1", code=1).stderr)
        self.tick_due("PR", key)
        self.assertEqual(len(self.sends()), 1, "the pass's read of the acked state sends nothing")

    def test_a_closed_then_reopened_pr_wakes_its_owner_once_it_watches_again(self):
        key = url("ro")
        self.live("o-1", "me/o1")
        self.fixture("pr-ro-r-1", failing("ro", sha="r1"))
        self.cos("watch", key, sid="o-1")
        self.tick()
        self.assertEqual(self.sends(), [["me/o1", wake(key, "r1")]])
        self.fixture("pr-ro-r-1", node("ro", state="CLOSED", sha="r1"))
        self.tick_due("PR", key)
        self.assertEqual(self.sends()[1:], [["me/o1", f"cos: ro/r#1 {key} closed; nothing more comes for it. Carry on "
                                                      "with what waited on it, if anything."]])
        st = self.doc("PR", key)
        self.assertEqual(("ended" in st, "due" in st), (True, False), "its owner told, the PR leaves the reads")
        self.fixture("pr-ro-r-1", failing("ro", sha="r1"))
        self.assertEqual(self.cos("watch", key, sid="o-1").stdout, f"watching {key}: this session gets its wakes\n")
        self.tick_due("PR", key)
        self.assertEqual(self.sends()[2:], [["me/o1", wake(key, "r1")]])
        self.assertNotIn("ended", self.doc("PR", key))


if __name__ == "__main__":
    unittest.main()
