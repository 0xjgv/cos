import fcntl
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, ingress, lit, wait_until

from cos.bin import prstate
from cos.bin.identities import owner_hash

URL = "https://github.com/o/r/pull/{}"
RESUME_TEXT = ('Your pane ended and cos reopened this conversation. Check your worktree, your PR '
               '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
# Owners write their ledger through Ledger.append, not this CLI: a failed write is a log they cannot write.
LEDGER = f'PYTHONPATH="{ROOT}" exec "{sys.executable}" -c "import sys; from cos.ledger.cli import main; sys.exit(main())" "$@"'
COS = r"""echo "$*" >>"$STUB/cos.log"
case "$1" in
evidence)
  cat "$STUB/evidence.out" 2>/dev/null
  cat "$STUB/evidence.err" >&2 2>/dev/null
  exit "$(cat "$STUB/evidence.rc" 2>/dev/null || echo 0)" ;;
close)
  [ -e "$STUB/close-slow" ] && sleep 5
  if [ -e "$STUB/close.err" ]; then cat "$STUB/close.err" >&2; exit 1; fi
  echo "closed $2" ;;
esac
exit 0"""
REASON = r"""
echo "$*" >>"{d}/reason-network.log"
case "$1" in
who)
  [ -z "$CLAUDE_CODE_SESSION_ID" ] && [ -e "{d}/human-who-down" ] && exit 1
  f="{d}/who-$CLAUDE_CODE_SESSION_ID.json"
  if [ -e "$f" ]; then cat "$f"; else echo '{{"person": "me", "sessions": []}}'; fi ;;
send)
  [ -e "{d}/fail-$(echo "$2" | tr / _)" ] && exit 1 ;;
status)
  echo "$CLAUDE_CODE_SESSION_ID $2" >>"{d}/status.log"
  [ -e "{d}/status-down" ] && exit 1 ;;
esac
exit 0
"""
# rex-agents status --all lists $STUB/workers.json; a resume (placed by leadpane.py) logs the lead and the
# conversation it ran as, and its task text.
REX_AGENTS = r"""case "$1 $2" in
"status --all") [ -e "$STUB/rex-agents-down" ] && exit 1
  cat "$STUB/workers.json" 2>/dev/null || echo '{"workers": []}'; exit 0 ;;
esac
[ "$1 $3" = "--session --block" ] && shift 4
if [ "$1 $2 $4" = "resume --name --task" ]; then
  [ -e "$STUB/resume-down" ] && exit 1
  echo "$3 ${CLAUDE_CODE_SESSION_ID:-}" >>"$STUB/resumed.log"; printf '%s\n' "$5" >"$STUB/resume-task-$3"; exit 0
fi
exit 2"""
# leadpane.py's Rex calls, with no chief pane: a scratch tab to resume beside; and a lead's pane read, from
# $STUB/status-<block>.json (pane-down fails it).
REX = r"""[ "$1" = --autostart=false ] || exit 2
shift
if [ "$1 $2" = "--timeout 8s" ]; then
  shift 2
  case "$1 $3" in
  "ls ") echo '{"sessions": []}' ;;
  "new --json") echo '{"session_id": "session:leads", "initial_windows": [{"block_ids": ["block:scratch"]}]}' ;;
  "block -s") ;;
  *) echo "Error: session target \"$3\" not found" >&2; exit 3 ;;
  esac
  exit 0
fi
[ "$1 $2 $3 $5 $7" = "block call -s -b program_status" ] || exit 2
echo "$6" >>"$STUB/rex-calls.log"
[ -e "$STUB/pane-down" ] && exit 1
cat "$STUB/status-$6.json" 2>/dev/null || echo '{"records": []}'"""
STUB_FILES = ("evidence.out", "evidence.err", "evidence.rc", "close.err", "human-who-down", "fail---notify", "gh-down",
              "rex-agents-down", "resume-down", "pane-down", "status-down")


def conv_of(task):
    """The conversation of task's agent, which its SessionStart hook records as the task's conv."""
    return f"claude-code:conv-{task}"


def iso(at):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def pr_state(n, sha="aaaaaaa1", flags=("ci-failed",), state="OPEN", failed=("unit",), **more):
    red = "ci-failed" in flags
    s = {"state": state, "number": n, "title": "t", "url": URL.format(n), "branch": "feat", "base": "main",
         "base_sha": "b" * 40, "sha": sha, "flags": list(flags), "threads": [], "comments": [], "review": "NONE",
         "mergeable": "MERGEABLE", "rerequest": [], "ready": False, "updated_at": iso(time.time()),
         "merged_at": None, "merged_by": "", "viewer": "human",
         "checks": {"rollup": "FAILURE" if red else "SUCCESS", "pass": 0,
                    "failed": [{"name": f, "url": ""} for f in failed] if red else [], "pending": []}, **more}
    s["wake_key"] = prstate.wake_key(s)
    return s


class Leads:
    ENV = {}
    tasks = {}

    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_LEDGER_S": "1", "COS_POLL_S": "3600", "COS_SETTLE_MAX_MIN": "0",
                                         "COS_ACK_S": "600",
                                         "COS_WAKE_STALE_S": "3600", "COS_NO_CHECKS_S": "2",
                                         "CLAUDE_CODE_SESSION_ID": "", **cls.ENV})
        cls.h.env["XDG_STATE_HOME"] = str(cls.h.dir / "xdg")
        cls.h.stub("ledger", LEDGER)
        cls.h.stub("cos", COS)
        cls.h.stub("wt-impl", 'echo "$PWD $*" >>"$STUB/wt-impl.log"')
        cls.h.stub("reason-network", REASON.format(d=cls.h.stubs))
        cls.h.stub("rex-agents", REX_AGENTS)
        cls.h.stub("rex", REX)
        cls.h.restart_endpoint()

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def setUp(self):
        for name in STUB_FILES:
            (self.h.stubs / name).unlink(missing_ok=True)

    def run_ledger(self, folder, *args):
        env = {k: v for k, v in self.h.env.items() if k != "LEDGER_AS"}
        return subprocess.run(["ledger", *args], env=dict(env, LEDGER_DIR=str(folder)), check=True,
                              capture_output=True, text=True, timeout=30).stdout

    def live(self, native, address):
        (self.h.stubs / f"who-{native}.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def lead(self, task, n, state="active", record=True, where="live", unwritable=False, **fields):
        """task's lead in its own ledger, its pane where says."""
        folder = Path(self.h.env["COS_STATE"]) / f"cos-{task}"
        folder.mkdir(parents=True)
        (folder / "events.jsonl").touch()
        owner = f"claude-code:own-{task}"
        self.run_ledger(folder, "new", task, f"title {task}", "--lead", task)
        self.run_ledger(folder, "set", task, "state=active", f"pr={URL.format(n)}", f"owner={owner}",
                        f"conv={conv_of(task)}", *(f"{k}={v}" for k, v in fields.items()))
        if state != "active":
            self.run_ledger(folder, "set", task, f"state={state}")
        if record:
            self.worker(owner, task)
        if where != "gone":
            self.live(f"conv-{task}", f"me/{task}")
        if where == "live":
            self.pane(task)
        key = conv_of(task)
        self.tasks[key] = (folder.name, task)
        if unwritable:
            (folder / "events.jsonl").chmod(0o444)
        self.h.wait_completed(self.h.send("Ledger", folder.name, "start", {"dir": str(folder)}))
        self.addCleanup(self.h.send, "Ledger", folder.name, "stop")
        wait_until(lambda: (self.h.state("Owner", key).get("task") or {}).get("state") == state
                   and key in self.entries(n) and (self.h.state("Owner", key).get("seen") or {}).get("where") == where)
        return key, folder

    def entries(self, n):
        return {s["owner"]: s for s in self.h.state("PR", URL.format(n)).get("subscribers") or []}

    def panes(self):
        try:
            return json.loads((self.h.stubs / "workers.json").read_text())["workers"]
        except OSError:
            return []

    def pane(self, name, owner=None, block=None):
        """Lists a pane for lead name, run by owner (the task's own, claude-code:own-<name>, by default)."""
        w = {"name": name, "owner": owner_hash(owner or f"claude-code:own-{name}"), "session": "s1",
             "block": block or f"p-{name}"}
        (self.h.stubs / "workers.json").write_text(json.dumps({"workers": [*self.panes(), w]}))
        if owner is None:
            self.live(f"conv-{name}", f"me/{name}")

    def unpane(self, name):
        """name's pane closed, and with it its session: Reason lists it no more."""
        (self.h.stubs / "workers.json").write_text(json.dumps({"workers": [w for w in self.panes() if w["name"] != name]}))
        (self.h.stubs / f"who-conv-{name}.json").unlink(missing_ok=True)

    def pane_state(self, name, state, age=0, **more):
        (self.h.stubs / f"status-p-{name}.json").write_text(json.dumps({"records": [
            {"state": state, "updated_at": iso(time.time() - age), **more}]}))

    def seen(self, key):
        return self.h.state("Owner", key).get("seen") or {}

    def marks(self, key, n):
        return (self.h.state("Owner", key).get("prs") or {}).get(URL.format(n)) or {}

    def ticks(self, folder, n=2):
        name = folder.name
        last = self.h.state("Ledger", name)["slot"] + n - 1
        tick = f"SELECT status FROM sys_invocation WHERE idempotency_key = {lit(f'ltick:{name}:{last}')}"
        checks = (f"SELECT count(*) AS n FROM sys_invocation WHERE idempotency_key LIKE {lit(f'check:{name}/%:{last}')} "
                  "AND status = 'completed'")
        wait_until(lambda: [r for r in ingress.query(tick) if r["status"] == "completed"]
                   and ingress.query(checks)[0]["n"] >= len(self.h.state("Ledger", name).get("tasks") or []), timeout=30)

    def wait_check_after_live(self, key):
        wait_until(lambda: self.seen(key).get("where") == "live" and "resumed" not in self.h.state("Owner", key))

    def worker(self, owner, name):
        path = self.h.dir / "xdg" / "rex-agents" / "workers" / owner_hash(owner) / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"kind": "claude", "id": f"conv-{name}"}))

    def observe(self, key, n, cycle, **kw):
        s = pr_state(n, **kw)
        url = URL.format(n)
        self.h.wait_completed(self.h.send("PR", url, "observe", {"s": s, "cycle": cycle}, f"observe:{url}:{cycle}"))
        sql = f"SELECT status FROM sys_invocation WHERE idempotency_key = {lit(f'oobserve:{key}:{cycle}:{url}')}"
        wait_until(lambda: [r for r in ingress.query(sql) if r["status"] == "completed"])
        self.h.wait_undelayed(f"PR/{url}/")
        return s

    def flag(self, name, on=True):
        path = self.h.stubs / name
        path.touch() if on else path.unlink(missing_ok=True)

    def log(self, name):
        try:
            return (self.h.stubs / f"{name}.log").read_text()
        except OSError:
            return ""

    def sends(self, to):
        entries = re.split(r"^(?=(?:send|who|status) )", self.log("reason-network"), flags=re.M)
        return [e.rstrip("\n").split(" ", 2)[2] for e in entries if e.startswith(f"send {to} ")]

    def popups(self, text):
        return [e for e in self.sends("--notify") if text in e]

    def closes(self, task):
        return [line for line in self.log("cos").splitlines() if line == f"close {task}"]

    def wakes(self, folder):
        try:
            return [json.loads(line) for line in (folder / "wakes.jsonl").read_text().splitlines()]
        except OSError:
            return []

    def alerts(self, key):
        ledger, task = self.tasks.get(key) or (f"cos-{key.split('conv-', 1)[1]}", key.split("conv-", 1)[1])
        return ((self.h.state("Ledger", ledger).get("reports") or {}).get(task) or {}).get("alerts") or {}

    def unwritable(self, folder, on=True):
        """The ledger log read-only: each write fails every retry, as a write a full or broken disk refuses."""
        (folder / "events.jsonl").chmod(0o444 if on else 0o644)
        if on:
            self.addCleanup((folder / "events.jsonl").chmod, 0o644)

    def chief(self, folder, address):
        """A live chief for the ledger: its lease held here, its address recorded and online."""
        lock = open(folder / "chief.lock", "a+")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.write(json.dumps({"token": "tok"}))
        lock.flush()
        native = f"chief-{folder.name}"
        (folder / "chief-address.json").write_text(json.dumps({"session_id": native, "token": "tok", "address": address}))
        self.live(native, address)

    def inbox(self, folder):
        return json.loads(self.run_ledger(folder, "inbox", "--for", "driver", "--json"))

    def resumed(self):
        return self.log("resumed").splitlines()

    def session(self, n, name):
        self.live(name, f"a{n}/{name}")
        self.h.call("PR", URL.format(n), "subscribe", {"sub": {"conv": f"claude-code:{name}", "address": f"a{n}/{name}",
                                                               "worktree": "/w", "via": "watch"}})
        return f"claude-code:{name}"

    def hold_gone(self, task, n):
        self.flag("resume-down")
        key, folder = self.lead(task, n, where="gone")
        wait_until(lambda: f"no-worker:{task}" in self.alerts(key))
        self.flag("rex-agents-down")
        self.ticks(folder)
        return key, folder

    def pr(self, n):
        return self.h.state("PR", URL.format(n))

    def resume_task(self, name):
        return (self.h.stubs / f"resume-task-{name}").read_text()

    def board_task(self, folder, task):
        return json.loads(self.run_ledger(folder, "show", task, "--json"))

    def remind(self, folder, task, text):
        """A reminder for task that came due a minute ago: ledger remind's event with its due time moved back."""
        self.run_ledger(folder, "remind", task, "--in", "1m", text)
        events = folder / "events.jsonl"
        lines = events.read_text().splitlines()
        e = json.loads(lines[-1])
        tmp = folder / "events.jsonl.next"
        tmp.write_text("\n".join([*lines[:-1], json.dumps(dict(e, due=iso(time.time() - 60)))]) + "\n")
        os.replace(tmp, events)
        return e["seq"]


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class OwnerReadTests(Leads, unittest.TestCase):
    def test_a_wake_goes_to_the_lead_alone_once_and_is_logged_with_its_conversation(self):
        key, folder = self.lead("w", 201)
        self.live("x201", "a201/x")
        self.h.call("PR", URL.format(201), "subscribe", {"sub": {"conv": "claude-code:x201", "address": "a201/x",
                                                                 "worktree": "/w", "via": "watch"}})
        self.observe(key, 201, "c1")
        self.assertEqual([e.split("\n")[0] for e in self.sends("me/w")], ["WAKE ci-failed · PR #201 @ aaaaaaa"])
        self.assertEqual(self.sends("a201/x"), [])
        wait_until(lambda: self.wakes(folder))
        [w] = self.wakes(folder)
        self.assertEqual(sorted(w), ["at", "conv", "failed", "flags", "id", "kind", "lead", "number", "owner", "pr",
                                     "sha", "task", "threads", "v", "via"])
        self.assertRegex(w["id"], r"^[0-9a-f]{12}$")
        self.assertEqual({k: w[k] for k in ("v", "kind", "task", "lead", "owner", "conv", "via", "pr", "number",
                                            "sha", "flags", "failed", "threads")},
                         {"v": 1, "kind": "wake", "task": "w", "lead": "w", "owner": "claude-code:own-w",
                          "conv": "claude-code:conv-w", "via": "lead", "pr": URL.format(201), "number": 201,
                          "sha": "aaaaaaa1", "flags": ["ci-failed"], "failed": ["unit"], "threads": 0})
        self.observe(key, 201, "c2")
        time.sleep(0.5)
        self.assertEqual(len(self.sends("me/w")), 1)
        self.assertEqual(len(self.wakes(folder)), 1)
        self.assertEqual(self.marks(key, 201)["wake"]["key"], pr_state(201)["wake_key"])
        self.assertEqual(list(self.entries(201)), [key, "claude-code:x201"], "the lead's entry is pinned first")
        self.assertEqual(self.h.state("PR", URL.format(201))["owner"], key)

    def test_two_leads_from_two_ledgers_the_first_gets_the_wake_and_both_get_every_read(self):
        k1, _ = self.lead("ta", 238)
        k2, _ = self.lead("tb", 238)
        self.assertEqual(list(self.entries(238)), [k1, k2], "lead entries in bind order")
        self.observe(k1, 238, "c1", rerequest=["alice"])
        self.assertEqual([e.split("\n")[0] for e in self.sends("me/ta")], ["WAKE ci-failed · PR #238 @ aaaaaaa"])
        self.assertEqual(self.sends("me/tb"), [])
        wait_until(lambda: self.marks(k2, 238).get("s"))
        self.assertEqual((self.marks(k2, 238).get("duty"), "wake" in self.marks(k2, 238)), (False, False))
        self.assertEqual(len([x for x in self.log("gh").splitlines() if "/pulls/238/requested_reviewers" in x]), 1,
                         "only the duty Owner re-requests")
        self.flag("fail-me_ta")
        self.observe(k1, 238, "c2", sha="aaaaaaa2")
        self.assertEqual([e.split("\n")[0] for e in self.sends("me/tb")], ["WAKE ci-failed · PR #238 @ aaaaaaa"])
        self.assertEqual((self.entries(238)[k1]["status"], self.entries(238)[k1]["offline"]["why"], self.pr(238)["owner"]),
                         ("offline", "send failed", k2))

    def test_cos_board_shows_the_lead_its_pr_and_its_wake_from_the_real_objects(self):
        key, folder = self.lead("bd", 299)
        self.pane_state("bd", "working")
        self.ticks(folder)
        self.observe(key, 299, "c1", next="lead fixing")
        wait_until(lambda: (self.marks(key, 299).get("wake") or {}).get("open"))
        got = subprocess.run([sys.executable, "-m", "cos.cli", "board"], env=dict(self.h.env, LEDGER_DIR=str(folder)),
                             cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        lines = got.stdout.splitlines()
        self.assertRegex(lines[0], r"^restate: oldest PR read \d+s ago, oldest pane read \d+s ago$")
        self.assertEqual(lines[2], "leads working:")
        self.assertRegex(lines[3], re.escape(f"  bd - active [#299 t]({URL.format(299)}) ci=FAILURE review=NONE "
                                             "threads=0 worker=working next: lead fixing ci-failed, lead woken ")
                         + r"\d+s ago, no push since$")

    def test_a_failed_send_logs_nothing_and_alerts_then_the_next_read_delivers(self):
        key, folder = self.lead("f", 202)
        self.flag("fail-me_f")
        self.observe(key, 202, "c1")
        wait_until(lambda: "no-worker:f" in self.alerts(key))
        self.assertEqual(self.wakes(folder), [])
        self.flag("fail-me_f", False)
        self.observe(key, 202, "c2")
        wait_until(lambda: "no-worker:f" not in self.alerts(key) and self.wakes(folder))
        self.assertEqual([w["via"] for w in self.wakes(folder)], ["lead"])

    def test_one_outcome_per_wake_at_the_first_changed_read_on_the_next_wake_and_on_merge(self):
        key, folder = self.lead("o", 203)
        self.observe(key, 203, "c1")
        self.observe(key, 203, "c2", sha="bbbbbbb2", flags=())
        wait_until(lambda: len(self.wakes(folder)) == 2)
        wake, out = self.wakes(folder)
        self.assertEqual(sorted(out), ["after_s", "at", "cleared", "kind", "pushed", "sha", "state", "still", "v", "wake"])
        self.assertEqual({k: out[k] for k in ("v", "kind", "wake", "state", "sha", "pushed", "cleared", "still")},
                         {"v": 1, "kind": "outcome", "wake": wake["id"], "state": "OPEN", "sha": "bbbbbbb2",
                          "pushed": True, "cleared": ["ci-failed"], "still": []})
        self.assertGreaterEqual(out["after_s"], 0)
        self.observe(key, 203, "c3", sha="bbbbbbb2", flags=())
        self.observe(key, 203, "c4", sha="ccccccc3")
        thread = {"id": "t1", "seen": "", "path": "a.py", "line": 1, "author": "rev", "body": "fix", "url": "u"}
        self.observe(key, 203, "c5", sha="ccccccc3", flags=("ci-failed", "review-threads"), threads=[thread])
        self.observe(key, 203, "c6", sha="ccccccc3", flags=("ci-failed", "review-threads"),
                     threads=[thread, dict(thread, id="t2")])
        wait_until(lambda: len(self.wakes(folder)) == 7)
        rows = self.wakes(folder)
        self.assertEqual([r["kind"] for r in rows], ["wake", "outcome", "wake", "outcome", "wake", "wake", "outcome"])
        # A changed flag set closes the last wake at the read; a new key with the same flags closes it at the next wake.
        self.assertEqual((rows[3]["wake"], "next" in rows[3], rows[3]["pushed"], rows[3]["cleared"], rows[3]["still"]),
                         (rows[2]["id"], False, False, [], ["ci-failed"]))
        self.assertEqual((rows[4]["flags"], rows[4]["threads"], rows[5]["threads"]), (["ci-failed", "review-threads"], 1, 2))
        self.assertEqual((rows[6]["wake"], rows[6]["next"], rows[6]["still"]),
                         (rows[4]["id"], rows[5]["id"], ["ci-failed", "review-threads"]))
        self.observe(key, 203, "c7", sha="ccccccc3", flags=(), state="MERGED")
        wait_until(lambda: len(self.wakes(folder)) == 8)
        last = self.wakes(folder)[7]
        self.assertEqual((last["wake"], last["state"], last["pushed"], last["cleared"], last["still"]),
                         (rows[5]["id"], "MERGED", False, ["ci-failed", "review-threads"], []))

    def test_a_reviewer_past_the_head_is_re_requested_once_per_head_and_a_failure_alerts(self):
        key, _ = self.lead("r", 204)

        def posts():
            return [line for line in self.log("gh").splitlines() if "/pulls/204/requested_reviewers" in line]
        self.observe(key, 204, "c1", flags=(), rerequest=["alice", "bob"])
        self.observe(key, 204, "c2", flags=(), rerequest=["alice", "bob"])
        self.observe(key, 204, "c3", sha="bbbbbbb2", flags=(), rerequest=["alice"])
        post = "api -X POST repos/o/r/pulls/204/requested_reviewers"
        self.assertEqual(posts(), [f"{post} -f reviewers[]=alice -f reviewers[]=bob", f"{post} -f reviewers[]=alice"])
        self.flag("gh-down")
        self.observe(key, 204, "c4", sha="ccccccc3", flags=(), rerequest=["bob"])
        wait_until(lambda: "rerequest:r" in self.alerts(key))
        tried = len(posts())
        self.flag("gh-down", False)
        self.observe(key, 204, "c5", sha="ccccccc3", flags=(), rerequest=["bob"])
        wait_until(lambda: "rerequest:r" not in self.alerts(key))
        self.assertEqual(posts()[-1], f"{post} -f reviewers[]=bob")
        self.assertGreater(len(posts()), tried)

    def test_ci_rounds_count_a_shared_failed_check_on_each_new_head_and_alert_at_three(self):
        key, _ = self.lead("c", 205)
        self.observe(key, 205, "c1", sha="aaaaaaa1")
        self.observe(key, 205, "c2", sha="aaaaaaa2", flags=(), checks={"rollup": "PENDING", "pass": 0,
                                                                       "failed": [], "pending": ["unit"]})
        self.observe(key, 205, "c3", sha="aaaaaaa3", failed=("unit", "lint"))
        self.observe(key, 205, "c4", sha="aaaaaaa4", failed=("unit",))
        wakes = self.sends("me/c")
        self.assertEqual(len(wakes), 3)
        self.assertNotIn("round", wakes[0])
        self.assertEqual(wakes[1].split("\n")[1][:8], "round 2:")
        self.assertIn("round 3:", wakes[2])
        self.assertIn("the chief has been told", wakes[2])
        wait_until(lambda: "ci-rounds:c@aaaaaaa" in self.alerts(key))
        self.assertIn("round 3: unit failed again on PR #205 @ aaaaaaa", self.alerts(key)["ci-rounds:c@aaaaaaa"])
        self.observe(key, 205, "c5", sha="aaaaaaa5", flags=())
        wait_until(lambda: not self.alerts(key))
        self.assertNotIn("ci", self.marks(key, 205))
        self.observe(key, 205, "c6", sha="aaaaaaa6", flags=("ci-failed",))
        self.assertNotIn("round", self.sends("me/c")[3])

    def test_the_ready_notice_waits_for_cos_evidence_at_the_head_then_tells_the_human_and_the_chief(self):
        work = self.h.dir / "work-e"
        (work / ".cos").mkdir(parents=True)
        ev = work / ".cos" / "evidence.json"
        ev.write_text("{}")
        key, folder = self.lead("e", 206, state="review", worktree=str(work), evidence=".cos/evidence.json")
        (self.h.stubs / "evidence.rc").write_text("1")
        (self.h.stubs / "evidence.err").write_text("cos-evidence: e: criterion x failed\n")

        def runs():
            return [line for line in self.log("cos").splitlines() if line == "evidence e"]
        self.observe(key, 206, "c1", flags=(), ready=True)
        wait_until(lambda: "evidence:e" in self.alerts(key))
        self.assertEqual(self.alerts(key)["evidence:e"],
                         "PR #206 is ready but cos evidence fails at aaaaaaa: e: criterion x failed")
        told = [e for e in self.sends("me/e") if "cos evidence fails" in e]
        self.assertEqual(len(told), 1)
        self.assertIn("e: criterion x failed", told[0])
        self.assertEqual((len(runs()), self.popups("e: #206")), (1, []))
        time.sleep(2.5)  # ticks with no read keep the PR's alerts
        self.assertIn("evidence:e", self.alerts(key))
        self.observe(key, 206, "c2", flags=(), ready=True)
        self.assertEqual(len(runs()), 1)
        os.utime(ev, (time.time() + 5, time.time() + 5))
        self.observe(key, 206, "c3", flags=(), ready=True)
        self.assertEqual(len(runs()), 2)
        self.assertEqual(len([e for e in self.sends("me/e") if "cos evidence fails" in e]), 1)
        (self.h.stubs / "evidence.rc").write_text("0")
        (self.h.stubs / "evidence.err").unlink()
        (self.h.stubs / "evidence.out").write_text("review: cos/x.py:1 why\nunproven: load\n")
        os.utime(ev, (time.time() + 10, time.time() + 10))
        self.chief(folder, "me/chief")
        self.unwritable(folder)
        self.observe(key, 206, "c4", flags=(), ready=True)
        wait_until(lambda: "evidence:e" not in self.alerts(key))
        self.assertEqual(self.popups("e: #206"), [
            f"me cos-e e: #206 t {URL.format(206)} is ready to merge (review NONE, checks green); review cos/x.py:1 why; "
            "unproven: load"])
        self.assertEqual(self.sends("me/chief"), [
            f"cos cos-e: ready to merge, told the human: e #206 {URL.format(206)} @ aaaaaaa"])
        self.unwritable(folder, False)
        self.observe(key, 206, "c5", flags=(), ready=True)
        self.observe(key, 206, "c6", flags=(), ready=True)
        history = json.loads(self.run_ledger(folder, "show", "e", "--json"))["history"]
        self.assertEqual([x["text"] for x in history if x.get("kind") == "say"], ["ready: #206 @ aaaaaaa"])
        self.assertEqual((len(self.popups("e: #206")), len(self.sends("me/chief"))), (1, 1))

    def test_the_lessons_ask_goes_once_per_ready_head_to_a_woken_lead_with_no_lesson(self):
        asked = "your task has no lesson: line"
        for task, n, woken, lesson in (("l1", 207, True, False), ("l2", 208, False, False), ("l3", 209, True, True)):
            key, folder = self.lead(task, n, state="review")
            if woken:
                self.observe(key, n, "c1")
            if lesson:
                self.run_ledger(folder, "say", task, "lesson: x -> y; a.py:1")
            self.observe(key, n, "c2", sha="aaaaaaa2", flags=(), ready=True)
            self.observe(key, n, "c3", sha="aaaaaaa2", flags=(), ready=True)
            with self.subTest(task=task):
                self.assertEqual(len(self.popups(f"{task}: #{n}")), 1)
                self.assertEqual(len([e for e in self.sends(f"me/{task}") if asked in e]),
                                 1 if woken and not lesson else 0)

    def test_the_stalled_notice_goes_once_per_head_and_a_failed_one_alerts(self):
        key, _ = self.lead("s", 210, state="review")
        old = iso(time.time() - 3 * 3600)
        self.observe(key, 210, "c0", review="REVIEW_REQUIRED", updated_at=old)
        self.assertEqual(self.popups("no GitHub activity"), [], "a flagged PR is its lead's to fix, not stalled")
        self.observe(key, 210, "c1", flags=(), review="REVIEW_REQUIRED", updated_at=old)
        self.observe(key, 210, "c2", flags=(), review="REVIEW_REQUIRED", updated_at=old)
        self.assertEqual(self.popups("no GitHub activity"), [
            f"me cos-s PR {URL.format(210)} has had no GitHub activity for 120 minutes: checks SUCCESS, "
            "review REVIEW_REQUIRED"])
        self.flag("fail---notify")
        self.observe(key, 210, "c3", sha="bbbbbbb2", flags=(), review="REVIEW_REQUIRED", updated_at=old)
        wait_until(lambda: "stalled:s" in self.alerts(key))

    def test_a_head_with_no_checks_is_ready_only_after_the_no_checks_wait(self):
        key, _ = self.lead("n", 211, state="review")
        none = {"rollup": "NONE", "pass": 0, "failed": [], "pending": []}
        self.observe(key, 211, "c1", flags=(), checks=none)
        self.assertEqual(self.popups("#211"), [])
        time.sleep(2.2)
        self.observe(key, 211, "c2", flags=(), checks=none)
        self.assertEqual(len(self.popups("ready to merge (review NONE, no checks)")), 1)

    def test_a_merged_pr_tells_the_lead_once_asks_the_ended_item_with_the_root_note_and_closes(self):
        repo = self.h.dir / "not-a-repo"
        repo.mkdir()
        key, folder = self.lead("m", 212, state="review", repo=str(repo))
        self.chief(folder, "me/chief-m")
        self.observe(key, 212, "c1", flags=(), state="MERGED")
        self.assertEqual(self.sends("me/m"), [
            f"cos: m {URL.format(212)} merged; nothing more comes for it. Carry on with what waited on it, if anything."])
        [item] = self.inbox(folder)
        self.assertEqual(item["text"], f"ended:m: {URL.format(212)} merged; cos closes its lead. root {repo} "
                                       "left alone: not a git checkout; fast-forward it yourself once that is settled. "
                                       "Record its lessons, start what waited on it, then answer this item.")
        self.assertEqual(self.sends("me/chief-m"), [f"cos cos-m: ended:m {URL.format(212)} merged (ledger inbox #{item['n']})"])
        self.assertEqual(self.popups("ended:m"), [])
        self.assertEqual(self.closes("m"), ["close m"])
        self.assertEqual(self.popups("m merged:"), [f"me cos-m m merged: {URL.format(212)}; closed m"])
        self.observe(key, 212, "c2", flags=(), state="MERGED")
        self.assertEqual((len(self.sends("me/m")), len(self.inbox(folder)), len(self.closes("m")),
                          len(self.sends("me/chief-m"))), (1, 1, 1, 1))
        key, _ = self.lead("m2", 213, state="review")
        self.observe(key, 213, "c1", flags=(), state="MERGED", merged_by="human", merged_at=iso(time.time() - 60))
        self.assertEqual((self.closes("m2"), self.popups("m2 merged:")), (["close m2"], []))

    def test_a_refused_close_alerts_and_tells_the_lead_why_once(self):
        key, _ = self.lead("x", 214, state="review")
        (self.h.stubs / "close.err").write_text("x: worktree is dirty\n")
        self.observe(key, 214, "c1", flags=(), state="CLOSED")
        wait_until(lambda: "close-failed:x" in self.alerts(key))
        self.observe(key, 214, "c2", flags=(), state="CLOSED")
        self.assertEqual(self.closes("x"), ["close x", "close x"])
        self.assertEqual([e for e in self.sends("me/x") if "refused" in e], [
            "cos: cos close x refused: x: worktree is dirty. Fix what it names; cos runs it again each tick."])
        self.assertEqual(self.popups("x closed:"), [])

    def test_a_failed_ended_item_falls_back_to_the_humans_pop_up_and_the_close_waits_when_that_fails(self):
        repo = self.h.dir / "not-a-repo-a"
        repo.mkdir()
        key, folder = self.lead("a", 215, state="review", repo=str(repo))
        self.unwritable(folder)
        self.observe(key, 215, "c1", flags=(), state="MERGED")
        self.assertEqual(self.popups("ended:a"), [
            f"me cos-a the chief was not rung: ended:a {URL.format(215)} merged; its ledger inbox item failed; "
            f"root {repo} left alone: not a git checkout"])
        self.assertEqual(self.closes("a"), ["close a"])
        self.unwritable(folder, False)
        self.flag("fail---notify")
        key, folder = self.lead("b", 216, state="review", repo=str(repo))
        self.unwritable(folder)
        self.observe(key, 216, "c1", flags=(), state="CLOSED")
        self.assertEqual(self.closes("b"), [])
        self.flag("fail---notify", False)
        self.observe(key, 216, "c2", flags=(), state="CLOSED")
        self.assertEqual(len(self.popups("ended:b")), 2)
        self.assertEqual([p for p in self.popups("ended:b") if "root" in p], [], "a closed PR leaves the root")
        self.assertEqual(self.closes("b"), ["close b"])

    def test_a_failed_who_holds_the_close_three_reads_then_tells_only_the_lead(self):
        key, _ = self.lead("h", 217, state="review")
        self.flag("human-who-down")
        for cycle in ("c1", "c2", "c3"):
            self.observe(key, 217, cycle, flags=(), state="MERGED")
        self.assertEqual((self.closes("h"), self.sends("me/h")), ([], []))
        self.observe(key, 217, "c4", flags=(), state="MERGED")
        self.assertEqual(self.closes("h"), ["close h"])
        self.assertEqual(len(self.sends("me/h")), 1)
        self.assertEqual(self.popups("h merged:"), [])

    def test_a_live_wake_refreshes_the_includes_only_for_a_clean_worktree_at_origin(self):
        base = self.h.dir / "git-i"
        root, wt = base / "root", base / "wt"

        def git(*args, cwd=root):
            subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)
        git("init", "--bare", "-q", str(base / "origin.git"), cwd=self.h.dir)
        git("clone", "-q", str(base / "origin.git"), str(root), cwd=self.h.dir)
        (root / "f").write_text("1")
        git("add", "f")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "one")
        git("push", "-q", "origin", "HEAD:main", "HEAD:feat")
        git("fetch", "-q", "origin")
        git("worktree", "add", "-q", str(wt), "-b", "feat", "origin/feat")
        key, _ = self.lead("i", 218, worktree=str(wt), branch="feat")
        self.observe(key, 218, "c1")
        self.assertEqual(self.log("wt-impl").splitlines(), [f"{os.path.realpath(root)} feat"])
        self.assertEqual(len(self.sends("me/i")), 1)
        (wt / "f").write_text("2")
        self.observe(key, 218, "c2", sha="aaaaaaa2")
        self.assertEqual(len(self.log("wt-impl").splitlines()), 1)
        self.assertEqual(len(self.sends("me/i")), 2)

    def test_a_read_before_the_task_row_waits_for_the_first_check(self):
        url, key = URL.format(219), conv_of("d")
        self.h.call("PR", url, "bind", {"conv": key, "task": {"ledger": "cos-d", "id": "d"}})
        self.observe(key, 219, "c1")
        self.assertEqual(self.sends("me/d"), [])
        self.assertEqual(set(self.h.state("Owner", key)), {"prs"})
        self.assertEqual(set(self.marks(key, 219)), {"s", "cycle", "offer", "pinned"})
        _, folder = self.lead("d", 219)
        wait_until(lambda: self.sends("me/d"))
        wait_until(lambda: self.wakes(folder))
        time.sleep(1.5)
        self.assertEqual((len(self.sends("me/d")), len(self.wakes(folder))), (1, 1))

    def test_a_task_that_moves_to_another_pr_starts_its_marks_over(self):
        key, folder = self.lead("mv", 240)

        def move(n):
            self.run_ledger(folder, "set", "mv", f"pr={URL.format(n)}")
            wait_until(lambda: (self.h.state("Owner", key).get("task") or {}).get("fields", {}).get("pr") == URL.format(n)
                       and key in self.entries(n))
        # The same conversation also watches PR 239 as a session: that PR's marks are its own and stay.
        self.h.call("PR", URL.format(239), "subscribe", {"sub": {"conv": key, "address": "me/mv", "via": "watch"}})
        self.observe(key, 239, "c0")
        self.assertEqual(self.marks(key, 239)["wake"]["key"], pr_state(239)["wake_key"])
        self.observe(key, 240, "c1")
        move(241)
        self.observe(key, 241, "c2")
        self.assertEqual(set(self.h.state("Owner", key)["prs"]), {URL.format(239), URL.format(241)})
        move(240)
        self.observe(key, 240, "c3")
        self.assertEqual([e.split("\n")[0] for e in self.sends("me/mv")],
                         ["WAKE ci-failed · PR #239 @ aaaaaaa", "WAKE ci-failed · PR #240 @ aaaaaaa",
                          "WAKE ci-failed · PR #241 @ aaaaaaa", "WAKE ci-failed · PR #240 @ aaaaaaa"])
        self.assertEqual(set(self.h.state("Owner", key)["prs"]), {URL.format(239), URL.format(240)})
        self.assertNotIn("pinned", self.marks(key, 239))

    def test_a_dependency_wait_holds_the_wake(self):
        key, folder = self.lead("p", 220)
        self.run_ledger(folder, "new", "dep", "dep")
        self.run_ledger(folder, "set", "p", "state=blocked", "wait_for=dep")
        wait_until(lambda: (self.h.state("Owner", key).get("wait") or {}).get("status") == "waiting")
        self.observe(key, 220, "c1")
        self.assertEqual(self.sends("me/p"), [])

    def test_a_task_that_leaves_the_board_is_retired(self):
        key, folder = self.lead("t", 221)
        self.observe(key, 221, "c1", flags=(), state="MERGED")
        wait_until(lambda: "t" in (self.h.state("Ledger", "cos-t").get("reports") or {}))
        self.run_ledger(folder, "set", "t", "state=done")
        wait_until(lambda: self.h.state("Owner", key) == {})
        wait_until(lambda: "t" not in (self.h.state("Ledger", "cos-t").get("reports") or {}))

    def test_bad_input_fails_terminally(self):
        s = pr_state(222)
        z, mine = "claude-code:z", {"id": "z", "fields": {"conv": "claude-code:z"}}
        none = {"status": "none", "after": "-"}
        for key, handler, arg in (
                ("cos-z/z", "observe", {"s": s, "cycle": "c", "pr": URL.format(222), "pinned": True}),
                ("cos-z/z", "check", {"task": dict(mine, fields={"conv": "cos-z/z"}), "dir": "/s/cos-z", "wait": none}),
                ("cos-z/z", "stale", {"id": "w"}),
                (z, "observe", {"s": s, "cycle": "c", "pr": "https://github.com/O/r/pull/222", "pinned": True}),
                (z, "observe", {"s": dict(s, flags="x"), "cycle": "c", "pr": URL.format(222), "pinned": True}),
                (z, "observe", {"s": s, "cycle": "c", "pr": URL.format(222), "duty": "yes", "pinned": True}),
                (z, "offer", {"pr": URL.format(222), "key": s["wake_key"], "gen": "g", "packet": "p",
                              "next": "none", "s": None, "delivered": True, "pinned": True}),
                (z, "check", {"task": {"id": "z"}, "dir": "/s/cos-z", "wait": none}),
                (z, "check", {"task": {"id": "z", "fields": {"conv": "claude-code:y"}}, "dir": "/s/cos-z", "wait": none}),
                (z, "check", {"task": mine, "dir": "/s/bad name", "wait": none}),
                (z, "check", {"task": mine, "dir": "/s/cos-z", "wait": {"status": "maybe", "after": "-"}}),
                (z, "retire", None), (z, "retire", {"task": {"ledger": "cos-z"}})):
            with self.subTest(handler=handler, arg=arg), self.assertRaises(ingress.Error):
                self.h.call("Owner", key, handler, arg)
        self.assertEqual((self.h.state("Owner", "cos-z/z"), self.h.state("Owner", z)), ({}, {}))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class OwnerTickTests(Leads, unittest.TestCase):
    def test_a_blocked_pane_alerts_waiting_in_one_tick_kept_through_a_failed_read(self):
        self.pane_state("wa", "blocked", kind="permission", msg="approve Bash: touch probe")
        key, folder = self.lead("wa", 240)
        wait_until(lambda: "waiting:wa" in self.alerts(key))
        self.assertEqual((self.seen(key)["activity"], self.seen(key)["prompt"]), ("waiting_input", "approve Bash: touch probe"))
        self.flag("pane-down")
        self.ticks(folder)
        self.assertIn("waiting:wa", self.alerts(key))
        self.flag("pane-down", False)
        self.pane_state("wa", "working")
        wait_until(lambda: "waiting:wa" not in self.alerts(key))
        self.assertEqual(self.sends("me/wa"), [])
        # Only lead panes are read: another pane in the same listing is not.
        self.pane("stranger-wa")
        self.ticks(folder)
        self.assertNotIn("p-stranger-wa", self.log("rex-calls").splitlines())

    def test_each_live_leads_status_is_set_as_its_own_conversation_every_tick_and_none_once_gone(self):
        key, folder = self.lead("st", 241)

        def sets():
            return [line for line in self.log("status").splitlines() if line == "conv-st cos st (active): title st"]
        wait_until(lambda: len(sets()) >= 2)
        self.flag("status-down")
        self.ticks(folder)
        tried = len(sets())
        self.flag("status-down", False)
        wait_until(lambda: len(sets()) > tried)
        self.assertEqual(self.alerts(key), {})
        self.unpane("st")
        wait_until(lambda: self.seen(key)["where"] == "gone")
        self.ticks(folder)
        stopped = len(sets())
        self.ticks(folder)
        self.assertEqual(len(sets()), stopped)

    def test_a_pane_of_another_conversation_or_no_owner_alerts_owner_and_resumes_nothing(self):
        self.pane("ow", owner="claude-code:other")
        key, folder = self.lead("ow", 242, where="owner")
        wait_until(lambda: "owner:ow" in self.alerts(key))
        # A wake is not sent to an agent whose pane is not its owner's.
        self.observe(key, 242, "c1")
        self.assertEqual(self.sends("me/ow"), [])
        self.unpane("ow")
        self.pane("ow")
        wait_until(lambda: "owner:ow" not in self.alerts(key))
        # With no owner field the task names no conversation (the owner's change clears conv), so the tick raises it.
        self.run_ledger(folder, "set", "ow", "owner=")
        wait_until(lambda: "owner:ow" in (self.h.state("Ledger", folder.name).get("alerts") or {}))
        self.assertNotIn("conv", self.board_task(folder, "ow")["fields"])
        self.ticks(folder)
        self.assertEqual([r for r in self.resumed() if r.startswith("ow ")], [])
        self.assertEqual(self.entries(242), {}, "a task that names no conversation pins nobody")

    def test_a_gone_lead_is_resumed_once_as_its_owner_then_alerts_until_it_is_back(self):
        key, folder = self.lead("gn", 243, where="gone")
        wait_until(lambda: "gn own-gn" in self.resumed())
        self.assertEqual(self.resume_task("gn").strip(), RESUME_TEXT)
        wait_until(lambda: "no-worker:gn" in self.alerts(key))
        self.assertEqual(self.resumed().count("gn own-gn"), 1)
        self.pane("gn")
        wait_until(lambda: "no-worker:gn" not in self.alerts(key))
        self.assertNotIn("resumed", self.h.state("Owner", key))
        self.unpane("gn")
        wait_until(lambda: self.resumed().count("gn own-gn") == 2)

    def test_a_failed_resume_alerts_and_a_due_wake_resumes_the_lead_with_its_packet(self):
        self.flag("resume-down")
        key, folder = self.lead("gp", 244, where="gone")
        wait_until(lambda: "no-worker:gp" in self.alerts(key))
        self.observe(key, 244, "c1")
        self.assertEqual((self.sends("me/gp"), self.wakes(folder)), ([], []))
        self.flag("resume-down", False)
        wait_until(lambda: "gp own-gp" in self.resumed())
        self.assertEqual(self.resume_task("gp").split("\n")[0], "WAKE ci-failed · PR #244 @ aaaaaaa")
        wait_until(lambda: self.wakes(folder))
        [w] = self.wakes(folder)
        self.assertEqual((w["via"], w["conv"], w["sha"]), ("resume", "claude-code:conv-gp", "aaaaaaa1"))
        self.pane("gp")
        wait_until(lambda: self.seen(key)["where"] == "live")
        self.observe(key, 244, "c2")
        self.assertEqual((self.sends("me/gp"), len(self.wakes(folder))), ([], 1))

    def test_a_gone_lead_holds_its_wake_until_its_resume_carries_it(self):
        key, folder = self.hold_gone("gd", 252)
        self.session(252, "s252")
        self.observe(key, 252, "c1")
        self.ticks(folder)
        st = self.pr(252)
        self.assertEqual((st["pending"]["to"], st["pending"]["phase"], self.sends("a252/s252")), (key, "offered", []),
                         "deferred: no failover while the next check may resume it")
        self.flag("resume-down", False)
        self.flag("rex-agents-down", False)
        wait_until(lambda: "gd own-gd" in self.resumed())
        self.assertEqual(self.resume_task("gd").split("\n")[0], "WAKE ci-failed · PR #252 @ aaaaaaa")
        wait_until(lambda: self.pr(252).get("owner") == key)
        self.assertEqual(self.pr(252)["pending"]["phase"], "delivered")
        wait_until(lambda: self.wakes(folder))
        self.assertEqual([w["via"] for w in self.wakes(folder)], ["resume"])
        self.assertEqual(self.sends("a252/s252"), [])

    def test_a_gone_leads_held_offer_handed_on_by_its_session_end_is_not_resumed(self):
        key, folder = self.hold_gone("ge", 255)
        url, conv = URL.format(255), key
        self.h.call("PR", url, "subscribe", {"sub": {"conv": conv, "via": "push", "push": {"sha": "aaaaaaa1", "at": 1},
                                                     "task": {"ledger": "cos-ge", "id": "ge"}}})
        self.session(255, "s255")
        self.observe(key, 255, "c1")
        self.assertEqual((self.pr(255)["pending"]["to"], self.pr(255)["pending"]["phase"]), (key, "offered"))
        self.assertIn("offer", self.marks(key, 255))
        self.h.call("PR", url, "session", {"conv": conv, "live": False})
        self.h.wait_undelayed(f"PR/{url}/")
        self.assertEqual([e.split("\n")[0] for e in self.sends("a255/s255")], ["WAKE ci-failed · PR #255 @ aaaaaaa"])
        self.flag("resume-down", False)
        self.flag("rex-agents-down", False)
        wait_until(lambda: "ge own-ge" in self.resumed())
        self.assertEqual(self.resume_task("ge").strip(), RESUME_TEXT)
        self.ticks(folder)
        self.assertEqual((self.wakes(folder), self.marks(key, 255).get("offer")), ([], None))
        self.assertEqual(len(self.sends("a255/s255")), 1)

    def test_a_failed_resume_hands_the_wake_to_the_session_behind_and_the_lead_back_takes_the_next(self):
        key, folder = self.hold_gone("gf", 253)
        s = self.session(253, "s253")
        self.observe(key, 253, "c1")
        self.flag("rex-agents-down", False)
        wait_until(lambda: self.sends("a253/s253"))
        [got] = self.sends("a253/s253")
        self.assertEqual(got.split("\n")[0], "WAKE ci-failed · PR #253 @ aaaaaaa")
        self.assertIn("You own this wake. Next if you don't answer: none.", got)
        wait_until(lambda: self.pr(253).get("owner") == s)
        self.assertEqual((self.entries(253)[key]["status"], self.entries(253)[key]["offline"]["why"], self.pr(253)["owner"]),
                         ("offline", "resume failed", s))
        self.assertEqual(self.popups("needs ci-failed"), [])
        self.flag("resume-down", False)
        wait_until(lambda: "gf own-gf" in self.resumed())
        self.assertEqual(self.resume_task("gf").strip(), RESUME_TEXT, "the session holds the wake: nothing is missed")
        self.pane("gf")
        wait_until(lambda: self.entries(253)[key]["status"] == "active")
        self.observe(key, 253, "c2", sha="aaaaaaa2")
        self.assertEqual([e.split("\n")[0] for e in self.sends("me/gf")], ["WAKE ci-failed · PR #253 @ aaaaaaa"])
        wait_until(lambda: self.pr(253).get("owner") == key)
        self.assertEqual(len(self.sends("a253/s253")), 1)

    def test_a_lead_found_live_with_no_resume_gets_the_missed_wake_through_a_real_send(self):
        key, folder = self.hold_gone("gl", 254)
        self.observe(key, 254, "c1")
        self.flag("rex-agents-down", False)
        wait_until(lambda: "missed" in self.pr(254))
        self.assertEqual((self.entries(254)[key]["offline"]["why"], "owner" in self.pr(254)), ("resume failed", False))
        self.assertEqual(self.popups("needs ci-failed"), [], "an offline lead is left out of the pop-up")
        self.pane("gl")
        wait_until(lambda: self.sends("me/gl"))
        self.assertEqual([e.split("\n")[0] for e in self.sends("me/gl")], ["WAKE ci-failed · PR #254 @ aaaaaaa"])
        wait_until(lambda: self.pr(254).get("owner") == key and "missed" not in self.pr(254))
        wait_until(lambda: self.wakes(folder))
        self.assertEqual([w["via"] for w in self.wakes(folder)], ["lead"])
        self.assertEqual(self.resumed().count("gl own-gl"), 0)

    def test_a_due_reminder_goes_once_to_a_live_lead_and_a_failed_send_alerts_and_retries(self):
        key, folder = self.lead("rm", 245)
        self.flag("fail-me_rm")
        n = self.remind(folder, "rm", "check the deploy")
        wait_until(lambda: "no-worker:rm" in self.alerts(key))
        self.flag("fail-me_rm", False)
        wait_until(lambda: "no-worker:rm" not in self.alerts(key))
        sent = self.sends("me/rm")
        self.assertEqual(set(sent), {f"cos: reminder #{n}: check the deploy"})
        self.ticks(folder, 3)
        self.assertEqual(self.sends("me/rm"), sent)

    def test_a_due_reminder_rides_a_gone_leads_resume_once(self):
        key, folder = self.lead("rg", 246, where="gone")
        wait_until(lambda: "rg own-rg" in self.resumed())
        self.pane("rg")
        self.wait_check_after_live(key)
        self.unpane("rg")
        self.flag("resume-down")
        wait_until(lambda: self.seen(key)["where"] == "gone")
        n = self.remind(folder, "rg", "look at the PR")
        self.ticks(folder)
        self.flag("resume-down", False)
        wait_until(lambda: self.resumed().count("rg own-rg") == 2)
        self.assertTrue(self.resume_task("rg").startswith(RESUME_TEXT), self.resume_task("rg"))
        self.assertIn(f"Reminders you set, now due:\n#{n}: look at the PR", self.resume_task("rg"))
        self.pane("rg")
        self.ticks(folder, 3)
        self.assertEqual(self.sends("me/rg"), [])

    def wait_on_dep(self, task, n):
        key, folder = self.lead(task, n)
        self.run_ledger(folder, "new", "dep", "dep")
        self.run_ledger(folder, "set", "dep", "state=active")
        self.run_ledger(folder, "set", task, "state=blocked", "wait_for=dep")
        wait_until(lambda: (self.h.state("Owner", key).get("wait") or {}).get("status") == "waiting")
        self.observe(key, n, "c1")
        self.assertEqual(self.sends(f"me/{task}"), [])
        return key, folder

    def test_a_released_wait_sets_the_lead_active_before_its_wake_and_a_failed_delivery_parks_it_again(self):
        key, folder = self.wait_on_dep("rl", 247)
        self.flag("fail-me_rl")
        self.run_ledger(folder, "set", "dep", "state=done")
        wait_until(lambda: "no-worker:rl" in self.alerts(key))
        t = self.board_task(folder, "rl")
        self.assertEqual((t["state"], t["fields"].get("wait_for")), ("blocked", "dep"))
        sets = [(e["actor"], e["fields"]) for e in map(json.loads, (folder / "events.jsonl").read_text().splitlines())
                if e["kind"] == "set" and e["task"] == "rl" and "wait_for" in e["fields"] and e["actor"] == "heartbeat"]
        self.assertEqual(sets[:2], [("heartbeat", {"state": "active", "wait_for": ""}),
                                    ("heartbeat", {"state": "blocked", "wait_for": "dep"})])
        self.flag("fail-me_rl", False)
        wait_until(lambda: self.board_task(folder, "rl")["state"] == "active")
        self.assertNotIn("wait_for", self.board_task(folder, "rl")["fields"])
        wait_until(lambda: self.wakes(folder))
        sent = self.sends("me/rl")
        self.assertEqual(set(sent), {
            "cos: dependency dep is done; cos set you active and cleared wait_for. Verify its "
            "result; if it does not unblock you, set state=blocked wait_for=dep again."})
        self.assertEqual([(w["via"], w["flags"]) for w in self.wakes(folder)], [("release", ["ci-failed"])])
        wait_until(lambda: "no-worker:rl" not in self.alerts(key))
        self.ticks(folder, 3)
        self.observe(key, 247, "c2")
        self.assertEqual((self.sends("me/rl"), len(self.wakes(folder))), (sent, 1))

    def test_a_wait_the_lead_changed_first_is_left_alone_and_nothing_is_sent(self):
        key, folder = self.wait_on_dep("rc", 248)
        stale = self.board_task(folder, "rc")
        self.run_ledger(folder, "new", "fix", "fix")
        self.run_ledger(folder, "set", "fix", "state=active")
        self.run_ledger(folder, "set", "rc", "wait_for=fix", "--as", "rc")
        self.run_ledger(folder, "set", "dep", "state=done")
        # A check that read rc before its change: its release's condition fails, and nothing is sent.
        self.h.wait_completed(self.h.send("Owner", key, "check", {
            "slot": 0, "dir": str(folder), "task": {k: stale[k] for k in ("id", "title", "state", "lead", "fields",
                                                                          "reminders", "updated")},
            "wait": {"status": "ready", "after": "-"}, "panes": [w for w in self.panes() if w["name"] == "rc"]}))
        self.ticks(folder, 3)
        t = self.board_task(folder, "rc")
        self.assertEqual((t["state"], t["fields"].get("wait_for")), ("blocked", "fix"))
        self.assertEqual((self.sends("me/rc"), self.wakes(folder), self.alerts(key)), ([], [], {}))
        self.assertEqual((self.h.state("Owner", key).get("wait") or {}).get("status"), "waiting")

    def test_a_gone_lead_whose_wait_is_released_is_resumed_with_the_release(self):
        key, folder = self.wait_on_dep("rr", 249)
        self.unpane("rr")
        wait_until(lambda: self.seen(key)["where"] == "gone")
        self.assertEqual([r for r in self.resumed() if r.startswith("rr ")], [])
        self.run_ledger(folder, "set", "dep", "state=done")
        wait_until(lambda: "rr own-rr" in self.resumed())
        self.assertTrue(self.resume_task("rr").startswith("cos: dependency dep is done;"))
        self.assertEqual(self.board_task(folder, "rr")["state"], "active")

    def test_a_dropped_dependency_alerts_and_sends_nothing(self):
        key, folder = self.wait_on_dep("dm", 250)
        self.run_ledger(folder, "set", "dep", "state=dropped")
        wait_until(lambda: "dependency:dm" in self.alerts(key))
        self.observe(key, 250, "c2")
        self.ticks(folder)
        self.assertEqual(self.sends("me/dm"), [])

    def test_a_healthy_lead_is_left_alone_and_a_failed_rex_read_is_unknown_and_resumes_nothing(self):
        key, folder = self.lead("qt", 251)
        self.ticks(folder, 3)
        self.assertEqual((self.alerts(key), self.sends("me/qt")), ({}, []))
        self.flag("rex-agents-down")
        self.unpane("qt")
        self.ticks(folder, 3)
        self.assertEqual((self.seen(key)["where"], self.alerts(key)), ("unknown", {}))
        self.assertEqual([r for r in self.resumed() if r.startswith("qt ")], [])
        self.flag("rex-agents-down", False)
        wait_until(lambda: "qt own-qt" in self.resumed())

    def test_a_lead_on_a_machine_this_one_cannot_reach_is_unknown_holds_its_wake_and_resumes_nobody(self):
        key, folder = self.lead("nr", 257, where="unknown", machine="laptop")
        self.observe(key, 257, "c1")
        self.ticks(folder)
        self.assertEqual((self.sends("me/nr"), self.pr(257)["pending"]["phase"]), ([], "offered"))
        self.assertEqual([r for r in self.resumed() if r.startswith("nr ")], [])
        self.assertIn("cos: workers on laptop: no transport to that machine yet", self.h.log("durable"))
        # Its agent's machine is this one again: its pane is gone and Reason has no session, so it resumes.
        (self.h.stubs / "who-conv-nr.json").unlink()
        self.run_ledger(folder, "set", "nr", "machine=")
        wait_until(lambda: "nr own-nr" in self.resumed())

    def test_reason_alone_never_resumes_and_a_live_session_with_no_pane_is_elsewhere(self):
        key, folder = self.lead("ra", 259)
        (self.h.stubs / "who-conv-ra.json").unlink()
        self.ticks(folder, 3)
        self.assertEqual(self.seen(key)["where"], "live", "Reason gone with a live pane")
        self.unpane("ra")
        self.live("conv-ra", "me/ra")
        wait_until(lambda: "owner:ra" in self.alerts(key))
        self.assertEqual(self.seen(key)["where"], "elsewhere")
        self.ticks(folder)
        self.assertEqual([r for r in self.resumed() if r.startswith("ra ")], [])

    def test_the_vanished_guard_is_per_machine(self):
        """v1 and v2 run on a machine this one cannot read, so only v3 counts here: gone alone, it resumes. One
        guard over all three would read them all gone and resume none."""
        folder = Path(self.h.env["COS_STATE"]) / "cos-vm"
        folder.mkdir(parents=True)
        (folder / "events.jsonl").touch()
        for n, task in enumerate(("v1", "v2", "v3")):
            self.run_ledger(folder, "new", task, f"title {task}", "--lead", task)
            self.run_ledger(folder, "set", task, "state=active", f"pr={URL.format(530 + n)}",
                            f"owner=claude-code:own-{task}", f"conv={conv_of(task)}",
                            *(["machine=laptop"] if task != "v3" else []))
            self.worker(f"claude-code:own-{task}", task)
        self.pane("v3")
        self.h.wait_completed(self.h.send("Ledger", folder.name, "start", {"dir": str(folder)}))
        self.addCleanup(self.h.send, "Ledger", folder.name, "stop")
        wait_until(lambda: [self.seen(conv_of(t)).get("where") for t in ("v1", "v2", "v3")]
                   == ["unknown", "unknown", "live"])
        self.unpane("v3")
        wait_until(lambda: "v3 own-v3" in self.resumed())
        self.ticks(folder)
        self.assertEqual([r for r in self.resumed() if r.split()[0] in ("v1", "v2")], [])
        self.assertFalse({a for a in self.h.state("Ledger", "cos-vm").get("alerts") or {} if a.startswith("vanished:")})

@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class OwnerChaseTests(Leads, unittest.TestCase):
    ENV = {"COS_SILENT_S": "5"}
    CHASE = ('cos: no ledger event from you for 90 minutes. Record where you are with ledger say '
             '"$LEDGER_AS" "<status>"; do not answer this message.')

    def chases(self, task):
        return [e for e in self.sends(f"me/{task}") if e == self.CHASE]

    def test_a_silent_lead_is_chased_once_then_alerted_after_three_ignored_ticks_until_it_answers(self):
        key, folder = self.lead("ch", 260)
        wait_until(lambda: self.chases("ch"))
        wait_until(lambda: "silent:ch" in self.alerts(key))
        self.assertEqual(len(self.chases("ch")), 1)
        self.run_ledger(folder, "say", "ch", "on it")
        wait_until(lambda: "silent:ch" not in self.alerts(key))
        wait_until(lambda: len(self.chases("ch")) == 2)

    def test_a_failed_chase_alerts_silent(self):
        self.flag("fail-me_cf")
        key, folder = self.lead("cf", 261)
        wait_until(lambda: "silent:cf" in self.alerts(key))
        self.assertEqual(self.h.state("Owner", key).get("chase"), None)
        self.flag("fail-me_cf", False)
        wait_until(lambda: self.h.state("Owner", key).get("chase"))

    def test_a_working_pane_is_not_chased_until_hung_and_an_unreadable_one_is(self):
        self.pane_state("hw", "working")
        key, folder = self.lead("hw", 262)
        time.sleep(5)
        self.ticks(folder, 3)
        self.assertEqual(self.chases("hw"), [])
        self.pane_state("hw", "working", age=31 * 60)
        wait_until(lambda: self.chases("hw"))
        self.pane_state("hu", "working")
        key, folder = self.lead("hu", 263)
        self.flag("pane-down")
        wait_until(lambda: self.chases("hu"))
        self.flag("pane-down", False)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class OwnerAbortTests(Leads, unittest.TestCase):
    """restate-server aborts and reruns an attempt silent past its inactivity plus abort timeouts (1 s + 2 s here,
    1 min + 10 min by default): Owner's own abort timeout keeps a long effect from running twice."""
    ENV = {"RESTATE_WORKER__INVOKER__INACTIVITY_TIMEOUT": "1s", "RESTATE_WORKER__INVOKER__ABORT_TIMEOUT": "2s"}

    def test_an_effect_longer_than_the_servers_timeouts_runs_once(self):
        key, _ = self.lead("ab", 270, state="review")
        self.flag("close-slow")
        self.addCleanup(self.flag, "close-slow", False)
        self.observe(key, 270, "c1", flags=(), state="MERGED")
        self.assertEqual(self.closes("ab"), ["close ab"])
        self.assertTrue(self.marks(key, 270)["end"]["closed"])


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class OwnerTimerTests(Leads, unittest.TestCase):
    ENV = {"COS_SETTLE_MAX_MIN": "0.1", "COS_WAKE_STALE_S": "3"}

    def test_a_delivered_wake_still_unresolved_after_the_stale_time_alerts_until_a_push(self):
        key, _ = self.lead("u", 231)
        self.observe(key, 231, "c1")
        self.assertEqual(self.sends("me/u"), [])
        self.observe(key, 231, "c2")
        delivered = time.time()
        self.assertEqual(len(self.sends("me/u")), 1)
        time.sleep(1.5)
        self.assertEqual(self.alerts(key), {})
        wait_until(lambda: "unresolved:u@aaaaaaa" in self.alerts(key), timeout=10)
        self.assertGreaterEqual(time.time() - delivered, 3)
        self.assertRegex(self.alerts(key)["unresolved:u@aaaaaaa"], r"^WAKE ci-failed · PR #231 delivered \ds ago$")
        self.observe(key, 231, "c3")
        self.assertEqual(list(self.alerts(key)), ["unresolved:u@aaaaaaa"])
        self.observe(key, 231, "c4", sha="aaaaaaa2", flags=())
        wait_until(lambda: self.alerts(key) == {})

    def test_an_unresolved_wake_is_kept_through_ticks_with_no_read_and_cleared_when_the_pr_ends(self):
        key, folder = self.lead("ue", 232)
        self.observe(key, 232, "c1")
        self.observe(key, 232, "c2")
        wait_until(lambda: "unresolved:ue@aaaaaaa" in self.alerts(key), timeout=10)
        self.ticks(folder)
        self.assertIn("unresolved:ue@aaaaaaa", self.alerts(key))
        self.observe(key, 232, "c3", flags=(), state="MERGED")
        wait_until(lambda: "unresolved:ue@aaaaaaa" not in self.alerts(key))


if __name__ == "__main__":
    unittest.main()
