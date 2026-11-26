import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, ingress, lit, wait_until
from test_durable_poller import GH, node
from cos.bin import prstate

sys.path.append(str(ROOT / "cos" / "bin"))
import heartbeat

REASON = r"""
echo "$*" >>"{d}/reason-network.log"
if [ "$1" = who ]; then
  f="{d}/who-$CLAUDE_CODE_SESSION_ID.json"
  if [ -e "$f" ]; then cat "$f"; else echo '{{"person": "me", "sessions": []}}'; fi
fi
exit 0
"""
GIT = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def url(owner, n):
    return f"https://github.com/{owner}/r/pull/{n}"


def failing(owner, n, **more):
    return node(owner, n, commits={"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {
        "nodes": [{"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""}]}}}}]}, **more)


def wake(pr, key):
    return f"{heartbeat.Cycle.packet(dict(prstate.derive(pr), viewer='me'))}\nYou own this wake. " \
           f"Next if you don't answer: none.\ncos unwatch {key} stops these."


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class CutoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_ACK_S": "600"})
        (cls.h.dir / "gh.py").write_text(GH)
        cls.h.stub("gh", f'exec python3 "{cls.h.dir / "gh.py"}" "$@"')
        cls.h.stub("reason-network", REASON.format(d=cls.h.stubs))
        cls.h.stub("ledger", f'PYTHONPATH="{ROOT}" exec "{sys.executable}" -c '
                             '"import sys; from cos.ledger.cli import main; sys.exit(main())" "$@"')
        cls.env = {k: v for k, v in cls.h.env.items() if k not in ("LEDGER_DIR", "LEDGER_AS", "CODEX_THREAD_ID")}
        cls.state = Path(cls.env["COS_STATE"])

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def fixture(self, name, data):
        (self.h.stubs / f"{name}.json").write_text(json.dumps(data))

    def live(self, sid, address):
        (self.h.stubs / f"who-{sid}.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def sends(self, key):
        try:
            log = (self.h.stubs / "reason-network.log").read_text()
        except OSError:
            return []
        return [e.rstrip("\n") for e in re.split(r"^(?=(?:send|who) )", log, flags=re.M)
                if e.startswith("send ") and re.search(re.escape(key) + r"(?!\d)", e)]

    def cos(self, *args, sid=None, code=0):
        env = dict(self.env, CLAUDE_CODE_SESSION_ID=sid or "")
        got = subprocess.run([*durable_harness.python_argv(), "-m", "cos.cli", *args], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(got.returncode, code, got.stdout + got.stderr)
        return got

    def subs(self, obj, key):
        return self.h.state(obj, key).get("subscribers", [])

    def git(self, wt, *args):
        return subprocess.run(["git", "-C", str(wt), *args], env=dict(self.env, **GIT), check=True,
                              capture_output=True, text=True).stdout.strip()

    def repo(self, owner):
        remote, wt = self.h.dir / owner / "github.com" / owner / "r.git", self.h.dir / owner / "wt"
        remote.mkdir(parents=True)
        self.git(remote, "init", "-q", "--bare")
        wt.mkdir()
        self.git(wt, "init", "-q", "-b", "main")
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "init")
        self.git(wt, "remote", "add", "origin", str(remote))
        self.git(wt, "checkout", "-q", "-b", "feat")
        return wt.resolve()

    def push(self, wt):
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "work")
        self.git(wt, "push", "-q", "origin", "feat")
        entry = self.git(wt, "reflog", "show", "-n1", "--date=unix", "--format=%gd", "refs/remotes/origin/feat")
        return self.git(wt, "rev-parse", "HEAD"), int(re.search(r"@\{(\d+)\}", entry)[1])

    def hook(self, wt, sid):
        payload = json.dumps({"session_id": sid, "cwd": str(wt), "tool_input": {"command": "git push origin feat"}})
        got = subprocess.run(["python3", str(ROOT / "cos" / "bin" / "claim.py")], input=payload, text=True,
                             capture_output=True, env=dict(self.env, **GIT), timeout=60)
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "", ""))

    def test_a_push_hook_subscribes_its_branch_and_the_pr_wakes_the_pusher_whose_next_push_acks(self):
        key, wt = url("hk", 1), self.repo("hk")
        sha, at = self.push(wt)
        pr = failing("hk", 1, sha=sha)
        self.fixture("branch-hk-r-feat", [pr])
        self.fixture("pr-hk-r-1", pr)
        self.live("s-1", "me/s1")
        self.hook(wt, "s-1")
        wait_until(lambda: self.sends(key))
        self.assertEqual(self.sends(key), [f"send me/s1 {wake(pr, key)}"])
        st = self.h.state("PR", key)
        self.assertEqual([(s["conv"], s["via"], s["worktree"], s["push"], s["status"]) for s in st["subscribers"]],
                         [("claude-code:s-1", "push", str(wt), {"sha": sha, "at": at}, "active")])
        self.assertEqual((st["owner"], st["pending"]["to"]), ("claude-code:s-1", "claude-code:s-1"))
        self.assertEqual(self.h.state("Branch", "hk/r feat"), {"pr": {"url": key, "at": at}})
        shutil.rmtree(self.state / ".sessions" / "pushes")
        self.hook(wt, "s-1")
        idem = f"sub:hk/r:feat:claude-code:s-1:{sha}:{at}"
        self.assertEqual(len(ingress.query("SELECT id FROM sys_invocation WHERE target = 'Branch/hk/r feat/subscribe' "
                                           f"AND idempotency_key = {lit(idem)}")), 1)
        time.sleep(2)
        self.assertEqual((self.subs("Branch", "hk/r feat"), len(self.sends(key))), ([], 1))
        time.sleep(1.1)
        sha2, at2 = self.push(wt)
        self.hook(wt, "s-1")
        wait_until(lambda: "pending" not in self.h.state("PR", key))
        self.assertEqual(self.subs("PR", key)[0]["push"], {"sha": sha2, "at": at2})
        self.assertEqual(len(self.sends(key)), 1)

    def test_cos_watch_and_unwatch_go_through_restate_and_toggle_back(self):
        key = url("wt", 1)
        self.fixture("pr-wt-r-1", node("wt", 1))
        self.live("w-1", "me/w1")
        self.live("w-2", "me/w2")
        first = f"watching {key}: this session gets its wakes\n"
        self.assertEqual(self.cos("watch", "https://github.com/WT/r/pull/1/files", sid="w-1").stdout, first)
        st = self.h.state("PR", key)
        self.assertEqual([(s["conv"], s["status"], s["via"], s["address"], s["worktree"]) for s in st["subscribers"]],
                         [("claude-code:w-1", "active", "watch", "me/w1", str(ROOT))])
        self.assertEqual(self.cos("watch", key, sid="w-1").stdout, first)
        self.assertEqual(self.subs("PR", key), st["subscribers"])
        self.assertEqual(self.cos("watch", key, sid="w-2").stdout, f"watching {key}: me/w1 gets its wakes first, this "
                                                                   "session when it does not answer; --take puts this session first\n")
        for sid in ("w-2", "w-1", "w-2"):
            self.assertEqual(self.cos("watch", key, "--take", sid=sid).stdout, first)
            self.assertEqual(self.h.state("PR", key)["owner"], f"claude-code:{sid}")
        declined = f"declined {key} for this session: later pushes and watches stay declined until cos watch {key} --take\n"
        self.assertEqual(self.cos("unwatch", key, sid="w-1").stdout, declined)
        self.assertIn(f"cos watch: this session declined {key} with cos unwatch",
                      self.cos("watch", key, sid="w-1", code=1).stderr)
        self.assertEqual(self.cos("watch", key, "--take", sid="w-1").stdout, first)
        self.assertEqual([(s["conv"], s["status"]) for s in self.subs("PR", key)],
                         [("claude-code:w-1", "active"), ("claude-code:w-2", "active")])
        self.assertEqual(self.h.state("PR", key)["owner"], "claude-code:w-1")
        self.assertEqual(self.cos("unwatch", key, sid="w-1").stdout, declined)
        self.assertEqual([s["status"] for s in self.subs("PR", key)], ["declined", "active"])
        self.assertEqual(self.cos("unwatch", key).stdout, f"declined {key} for every subscriber: later pushes and "
                                                          f"watches stay declined until cos watch {key} --take\n")
        self.assertEqual({s["status"] for s in self.subs("PR", key)}, {"declined"})
        self.assertEqual(self.cos("unwatch", key).stdout, f"cos unwatch: {key} has no active subscriber to decline\n")
        self.assertEqual(self.sends(key), [])

    def test_unwatch_outside_a_session_declines_a_branch_subscriber_before_its_promotion(self):
        key, wt = url("uw", 1), self.repo("uw")
        sha, _ = self.push(wt)
        pr = failing("uw", 1, sha=sha)
        self.fixture("pr-uw-r-1", pr)
        self.live("u-1", "me/u1")
        self.hook(wt, "u-1")
        wait_until(lambda: self.subs("Branch", "uw/r feat"))
        self.assertEqual(self.cos("unwatch", key).stdout, f"declined {key} for every subscriber: later pushes and "
                                                          f"watches stay declined until cos watch {key} --take\n")
        self.fixture("branch-uw-r-feat", [pr])
        wait_until(lambda: self.subs("PR", key) and not self.subs("Branch", "uw/r feat"))
        self.assertEqual([(s["conv"], s["status"]) for s in self.subs("PR", key)], [("claude-code:u-1", "declined")])
        time.sleep(2)
        self.assertEqual(self.sends(key), [])

    def test_migrate_moves_claims_and_solo_watches_once(self):
        home, wt = self.state / ".sessions", self.repo("mg")
        claims = home / "claims"
        claims.mkdir(parents=True)
        for branch, conv, worktree, more in (("feat", "m-1", wt, {}), ("fix", "m-2", wt, {"declined": True}),
                                             ("gone", "m-4", wt, {"declined": True}), ("main", "m-5", wt, {}),
                                             ("other", "m-6", "/nonexistent", {})):
            (claims / (hashlib.sha256(f"mg/r\n{branch}".encode()).hexdigest()[:16] + ".json")).write_text(json.dumps(dict(
                {"v": 1, "repo": "mg/r", "branch": branch, "conv": f"claude-code:{conv}", "worktree": str(worktree),
                 "sha": f"s-{branch}", "pushed": 1700000000, "at": "2026-11-23T00:00:00Z", "via": "push"}, **more)))
        self.fixture("branch-mg-r-fix", [node("mg", 2, branch="fix")])
        prstate.save(home / "heartbeat-sent.json", {f"watch:{url('mg', 3)}": "1", f"{url('mg', 3)}:offered:me/x": "1"})
        ledger = dict(self.env, LEDGER_DIR=str(self.state / "solo"), LEDGER_AS="m3")
        for argv in (["new", "--lead", "m3", "mg-r-3", url("mg", 3)],
                     ["set", "mg-r-3", f"pr={url('mg', 3)}", "kind=solo", "cwd=/w/m3", "owner=claude-code:m-3"],
                     ["set", "mg-r-3", "state=active"], ["set", "mg-r-3", "state=review"]):
            subprocess.run([str(self.h.bin / "ledger"), *argv], env=ledger, check=True, capture_output=True)
        pr3 = failing("mg", 3, branch="solo")
        self.fixture("pr-mg-r-2", node("mg", 2, branch="fix"))
        self.fixture("pr-mg-r-3", pr3)
        self.live("m-3", "me/m3")
        got = self.cos("durable", "migrate")
        self.assertEqual((got.stdout.splitlines(), got.stderr), ([
            "moved claim mg/r feat (claude-code:m-1) to its Branch",
            f"moved declined claim mg/r fix (claude-code:m-2) to {url('mg', 2)}",
            "dropped declined claim mg/r gone (claude-code:m-4): no open PR on GitHub for it",
            f"dropped claim mg/r main (claude-code:m-5): its worktree {wt} has no GitHub remote for it, or it is the "
            "default branch",
            "moved claim mg/r other (claude-code:m-6) to its Branch",
            f"moved cos watch task mg-r-3 {url('mg', 3)} (claude-code:m-3)",
            "dropped the heartbeat's 1 watch: marks"], ""))
        wait_until(lambda: self.sends(url("mg", 3)))

        def snapshot():
            return [[(s["conv"], s["status"], s["worktree"], s["push"]) for s in self.subs(obj, key)]
                    for obj, key in (("Branch", "mg/r feat"), ("Branch", "mg/r other"), ("PR", url("mg", 2)),
                                     ("PR", url("mg", 3)))]
        moved = snapshot()
        self.assertEqual(moved, [[("claude-code:m-1", "active", str(wt), {"sha": "s-feat", "at": 1700000000})],
                                 [("claude-code:m-6", "active", "/nonexistent", {"sha": "s-other", "at": 1700000000})],
                                 [("claude-code:m-2", "declined", str(wt), {"sha": "s-fix", "at": 1700000000})],
                                 [("claude-code:m-3", "active", "/w/m3", None)]])
        self.assertEqual(list(claims.iterdir()), [])
        self.assertEqual(prstate.load(home / "heartbeat-sent.json"), {f"{url('mg', 3)}:offered:me/x": "1"})
        board = subprocess.run([str(self.h.bin / "ledger"), "board", "--all", "--json"], env=ledger, check=True,
                               capture_output=True, text=True).stdout
        self.assertEqual([(t["id"], t["state"]) for t in json.loads(board)["tasks"]], [("mg-r-3", "dropped")])
        self.assertEqual(self.sends(url("mg", 3)), [f"send me/m3 {wake(pr3, url('mg', 3))}"])
        again = self.cos("durable", "migrate")
        self.assertEqual((again.stdout, again.stderr), ("", ""))
        time.sleep(3)
        self.assertEqual((snapshot(), len(self.sends(url("mg", 3)))), (moved, 1))

    def test_a_merged_then_reopened_pr_wakes_its_owner(self):
        key = url("ro", 1)
        self.live("o-1", "me/o1")
        self.fixture("pr-ro-r-1", failing("ro", 1, sha="r1"))
        self.h.call("PR", key, "subscribe", {"sub": {"conv": "claude-code:o-1", "via": "watch"}})
        wait_until(lambda: len(self.sends(key)) == 1)
        self.assertEqual(self.sends(key), [f"send me/o1 {wake(failing('ro', 1, sha='r1'), key)}"])
        self.fixture("pr-ro-r-1", node("ro", 1, state="MERGED", sha="r1"))
        wait_until(lambda: len(self.sends(key)) == 2)
        self.assertEqual(self.sends(key)[1], f"send me/o1 cos-heartbeat: ro/r#1 {key} merged; nothing more comes for "
                                             "it. Carry on with what waited on it, if anything.")
        self.assertIn(key, self.h.state("Poller", "ro")["keys"])
        self.fixture("pr-ro-r-1", failing("ro", 1, sha="r1"))
        wait_until(lambda: len(self.sends(key)) == 3)
        self.assertEqual(self.sends(key)[2], f"send me/o1 {wake(failing('ro', 1, sha='r1'), key)}")
        self.assertNotIn("ended", self.h.state("PR", key))


if __name__ == "__main__":
    unittest.main()
