import json
import platform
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
import effects

GIT = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def url(owner, n):
    return f"https://github.com/{owner}/r/pull/{n}"


def failing(owner, n, **more):
    return node(owner, n, commits={"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {
        "nodes": [{"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""}]}}}}]}, **more)


def derived(pr):
    """The state PR.observe derives from the GraphQL node pr with no last read."""
    return prstate.derive(prstate.github_facts(pr), {}, time.time())


def wake(pr, key):
    return f"{effects.packet(dict(derived(pr), viewer='me'))}\nYou own this wake. " \
           f"Next if you don't answer: none.\nNothing to push? Answer with cos ack {key} \"<why>\"; " \
           f"add --ask to put a question to your human.\ncos unwatch {key} stops these."


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class CutoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_ACK_S": "600"})
        (cls.h.dir / "gh.py").write_text(GH)
        cls.h.stub("gh", f'exec python3 "{cls.h.dir / "gh.py"}" "$@"')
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
                             capture_output=True, env=dict(self.env, **GIT, REX_BLOCK=f"block:{sid}"), timeout=60)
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
        wait_until(lambda: self.h.state("PR", key).get("pending", {}).get("phase") == "delivered")
        st = self.h.state("PR", key)
        self.assertEqual([(s["conv"], s["owner"], s["via"], s["worktree"], s["push"], s["status"])
                          for s in st["subscribers"]],
                         [("claude-code:s-1", "claude-code:s-1", "push", str(wt), {"sha": sha, "at": at}, "active")])
        self.assertEqual([(s["person"], s["pane"], s["cwd"]) for s in st["subscribers"]], [("me", "block:s-1", str(wt))],
                         "the hook records the session's machine, pane and real cwd")
        [delivery] = [json.loads(line) for line in (self.h.stubs / "deliver.jsonl").read_text().splitlines()
                      if key in line]
        self.assertEqual((delivery["to"], delivery["request"]["pane"], delivery["request"]["cwd"]),
                         ("me/cos-actions", "block:s-1", str(wt)))
        self.assertEqual((st["owner"], st["pending"]["to"]), ("claude-code:s-1", "claude-code:s-1"))
        self.assertEqual(self.h.state("Owner", "claude-code:s-1")["prs"][key]["wake"]["key"],
                         derived(pr)["wake_key"])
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

    def test_cos_ack_answers_the_wake_this_session_holds_and_the_poller_sends_that_state_no_more(self):
        key = url("ak", 1)
        self.fixture("pr-ak-r-1", failing("ak", 1, sha="k1"))
        self.live("a-1", "me/a1")
        self.cos("watch", key, sid="a-1")
        wait_until(lambda: self.h.state("PR", key).get("pending", {}).get("phase") == "delivered")
        got = self.cos("ack", key, "main fails unit too", sid="a-1")
        self.assertEqual(got.stdout, f"acked the wake on {key}: the same state does not wake this session again\n")
        st = self.h.state("PR", key)
        self.assertEqual(("pending" in st, st["owner"], [a["reason"] for a in st["acks"]]),
                         (False, "claude-code:a-1", ["main fails unit too"]))
        self.assertIn("cos ack: this session holds no delivered wake",
                      self.cos("ack", key, "again", sid="a-1", code=1).stderr)
        time.sleep(2)
        self.assertEqual(len(self.sends(key)), 1, "the poller's next reads send nothing for the acked state")

    def test_a_closed_then_reopened_pr_wakes_its_owner_once_it_watches_again(self):
        key = url("ro", 1)
        self.live("o-1", "me/o1")
        self.fixture("pr-ro-r-1", failing("ro", 1, sha="r1"))
        self.h.call("PR", key, "subscribe", {"sub": {"conv": "claude-code:o-1", "via": "watch"}})
        wait_until(lambda: len(self.sends(key)) == 1)
        self.assertEqual(self.sends(key), [f"send me/o1 {wake(failing('ro', 1, sha='r1'), key)}"])
        self.fixture("pr-ro-r-1", node("ro", 1, state="CLOSED", sha="r1"))
        wait_until(lambda: len(self.sends(key)) == 2)
        self.assertEqual(self.sends(key)[1], f"send me/o1 cos: ro/r#1 {key} closed; nothing more comes for "
                                             "it. Carry on with what waited on it, if anything.")
        wait_until(lambda: key not in self.h.state("Poller", "ro")["keys"])
        self.fixture("pr-ro-r-1", failing("ro", 1, sha="r1"))
        self.h.call("PR", key, "subscribe", {"sub": {"conv": "claude-code:o-1", "via": "watch"}})
        wait_until(lambda: len(self.sends(key)) == 3)
        self.assertEqual(self.sends(key)[2], f"send me/o1 {wake(failing('ro', 1, sha='r1'), key)}")
        self.assertNotIn("ended", self.h.state("PR", key))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
@unittest.skipUnless(platform.system() == "Darwin", "launchd is macOS only")
class DrainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_DELIVER_S": "5", "COS_POLL_S": "3600", "COS_SETTLE_MAX_MIN": "0",
                                         "COS_ACK_S": "600"})
        (cls.h.dir / "gh.py").write_text(GH)
        cls.h.stub("gh", f'exec python3 "{cls.h.dir / "gh.py"}" "$@"')

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def test_a_refresh_restarts_cos_serve_only_once_the_offer_in_flight_completes(self):
        root, key, offer = self.h.dir / "launchd", url("dr", 1), "Owner/claude-code:d-1/offer"
        for name in ("bin", "home", "state", "daemons"):
            (root / name).mkdir(parents=True)
        (root / "state/machine.json").write_text(json.dumps({"reason": "mini", "person": "me", "orchestrator": "me"}))
        (root / "query.json").write_text(json.dumps({"query": f"SELECT status FROM sys_invocation WHERE target = {lit(offer)}"}))
        self.h.stub("launchctl", f'echo "$*" >>"{root}/launchctl.log"\ncase $1 in\n'
                                 f'  print) case $2 in */*/*) [ -e "{root}/loaded" ];; esac; exit;;\n'
                                 f'  kickstart) curl -sf -H "content-type: application/json" -H "accept: application/json" '
                                 f'--data @"{root}/query.json" "$COS_RESTATE_ADMIN/query" >"{root}/at-kickstart.json";;\n'
                                 'esac')
        env = dict(self.h.env, HOME=str(root / "home"), COS_STATE=str(root / "state"))
        code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); sys.argv[0] = {str(root / 'cos')!r}; from cos import cli; "
                f"cli.LAUNCH_DAEMONS = cli.Path({str(root / 'daemons')!r}); sys.exit(cli.main(sys.argv[1:]))")
        install = lambda *args: subprocess.run([sys.executable, "-c", code, "install-launchd", *args], env=env,
                                               capture_output=True, text=True, timeout=120)
        got = install()
        self.assertEqual(got.returncode, 0, got.stderr)
        (root / "loaded").touch()
        (self.h.stubs / "reply-d-1").write_text("none")
        (self.h.stubs / "pr-dr-r-1.json").write_text(json.dumps(failing("dr", 1, sha="d1")))
        self.h.call("PR", key, "subscribe", {"sub": {"conv": "claude-code:d-1", "via": "watch", "person": "me"}})
        wait_until(lambda: [r for r in self.h.invocations(offer) if r["status"] in ("running", "suspended")], timeout=30)
        got = install("--refresh")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertRegex(got.stdout, r"\nWaited [1-9]\d* s for the Restate invocations in flight to finish\nRestarted ")
        self.assertEqual(json.loads((root / "at-kickstart.json").read_text())["rows"], [{"status": "completed"}])


if __name__ == "__main__":
    unittest.main()
