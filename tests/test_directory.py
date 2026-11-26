import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
PR = "https://github.com/Owner/Repo/pull/17"


class Admin(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        data = json.dumps({"rows": self.server.rows}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def state_rows(kind, key, **values):
    return [{"service_name": kind, "service_key": key, "key": k, "value_utf8": json.dumps(v)} for k, v in values.items()]


def subscriber(conv, status="active", via="push"):
    return {"conv": conv, "address": "me/recorded", "worktree": "/w/x", "via": via, "status": status,
            "since": "2026-11-25T08:00:00Z", "push": None, "offline": None}


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.admin = ThreadingHTTPServer(("127.0.0.1", 0), Admin)
        self.admin.rows = []
        threading.Thread(target=self.admin.serve_forever, daemon=True).start()
        self.addCleanup(self.admin.server_close)
        self.addCleanup(self.admin.shutdown)
        temp = tempfile.TemporaryDirectory(prefix="cos-directory-test.")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.ledger = self.root / "cos-one"
        self.ledger.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, HOME=str(self.root), STUB=str(self.root), XDG_STATE_HOME=str(self.root / "xdg"),
                        LEDGER_DIR=str(self.ledger), COS_STATE=str(self.root), PYTHONPATH=str(ROOT),
                        PATH=str(self.bin) + os.pathsep + os.environ["PATH"], GIT_CONFIG_GLOBAL="/dev/null",
                        GIT_CONFIG_NOSYSTEM="1", REASON_NETWORK=str(self.bin / "reason-network"),
                        COS_RESTATE_ADMIN=f"http://127.0.0.1:{self.admin.server_port}")
        for key in ("LEDGER_AS", "COS_CHIEF_TOKEN", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
                    "GIT_DIR", "GIT_WORK_TREE"):
            self.env.pop(key, None)
        self.stub("ledger", """
from cos.ledger.cli import main
sys.exit(main())
""")
        reason = self.stub("reason-network", """
if sys.argv[1:] != ["who", "--json"]:
    (root / "effects").write_text(repr(sys.argv))
    sys.exit(99)
conv = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
if (root / "reason-down").exists():
    sys.exit(1)
print(json.dumps({"person": "me", "machine": "here", "sessions": [
    {"name": "same", "address": "me/wrong", "is_me": False, "status": "idle"},
    {"name": "lead", "address": "me/" + conv, "is_me": True, "status": "idle"}
] if conv in ("new-lead", "new-chief", "restart-chief", "solo-thread") else []}))
""")
        chief_reason = self.root / ".reason/bin/reason-network"
        chief_reason.parent.mkdir(parents=True)
        chief_reason.symlink_to(reason)
        self.stub("gh", """
if sys.argv[1] == "auth":
    sys.exit(1)
with (root / "gh-calls").open("a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
state_file = root / "github-state"
if not state_file.exists():
    sys.exit(1)
state = state_file.read_text()
if sys.argv[1:3] == ["pr", "view"]:
    print(state)
    sys.exit(0)
if sys.argv[1:3] != ["api", "graphql"]:
    sys.exit(99)
data = {"v": {"login": "me"}}
for arg in sys.argv:
    if arg.startswith("n") and "=" in arg and arg[1:arg.index("=")].isdigit():
        alias, number = arg.split("=")
        pull = {"state": state, "url": "https://github.com/Owner/Repo/pull/" + number,
                "headRefOid": "abcd1111", "number": int(number), "mergeable": "MERGEABLE"}
        data["p" + alias[1:]] = {"pullRequest": pull}
print(json.dumps({"data": data}))
""")
        self.stub("rex-agents", """
args = sys.argv[1:]
if args == ["status", "--all"]:
    workers = root / "workers"
    print(workers.read_text() if workers.exists() else '{"workers": []}')
elif args == ["launch", "--help"]:
    print("--append-system-prompt-file")
elif args[0] == "launch":
    import hashlib
    name = args[args.index("--name") + 1]
    cwd = args[args.index("--cwd") + 1]
    caller = "claude-code:" + os.environ["CLAUDE_CODE_SESSION_ID"]
    key = hashlib.sha256(caller.encode()).hexdigest()[:16]
    path = root / "xdg/rex-agents/workers" / key / (name + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"kind": "claude", "id": "old-lead", "cwd": cwd, "profile": "team",
                                "env": [args[i+1] for i, flag in enumerate(args) if flag == "--env"]}))
    (root / "workers").write_text(json.dumps({"workers": [{"owner": key, "name": name, "session": "s", "block": "b"}]}))
elif args[0] == "resume":
    sys.exit("No record for worker")
elif args[0] == "cleanup":
    (root / "workers").unlink()
    for path in (root / "xdg/rex-agents/workers").glob("*/" + args[-1] + ".json"):
        path.unlink()
else:
    (root / "effects").write_text(repr(sys.argv))
    sys.exit(99)
""")
        self.stub("rex", """
if "program_status" in sys.argv:
    print('{"records": []}')
else:
    (root / "effects").write_text(repr(sys.argv))
    sys.exit(99)
""")
        self.stub("wt-impl", """
import subprocess
dest = Path.cwd() / ".worktrees" / sys.argv[1]
if not dest.exists():
    subprocess.run(["git", "worktree", "add", "-qb", sys.argv[1], str(dest)], check=True)
print(dest)
""")

    def stub(self, name, code):
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\nimport json, os, sys\nfrom pathlib import Path\n"
                        "root = Path(os.environ.get('STUB', __file__)).resolve()\n"
                        "if not root.is_dir(): root = root.parents[1]\n" + code)
        path.chmod(0o755)
        return path

    def run_cos(self, *args, status=0, env=None, cwd=ROOT):
        got = subprocess.run([sys.executable, "-m", "cos.cli", *args], env=self.env if env is None else env,
                             cwd=cwd, capture_output=True, text=True, timeout=25)
        self.assertEqual(got.returncode, status, got.stdout + got.stderr)
        return got.stdout

    def set(self, *args, env=None):
        self.run_cos("ledger", "set", *args, env=env)

    def listing(self, *args, **kwargs):
        return json.loads(self.run_cos("directory", "--json", *args, **kwargs))["ledgers"]

    def entry(self, *args, **kwargs):
        section, = self.listing(*args, **kwargs)
        entry, = section["entries"]
        return entry

    def new_task(self, task, lead="same", env=None):
        self.run_cos("ledger", "new", task, "Directory fixture", "--lead", lead, env=env)

    def test_launch_records_native_worker_and_replacement_keeps_handoff(self):
        repo = self.root / "repo"
        subprocess.run(["git", "init", "-qb", "main", str(repo)], env=self.env, check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture", "-c", "user.email=f@example.com",
                        "commit", "-q", "--allow-empty", "-m", "start"], env=self.env, check=True)
        brief = self.root / "brief.md"
        brief.write_text("Fixture task\n")
        start_env = dict(self.env, CLAUDE_CODE_SESSION_ID="new-chief")
        self.run_cos("start", "same", "--repo", str(repo), "--branch", "fixture",
                     "--title", "Fixture", "--brief", str(brief), "--done", "Fixture done", env=start_env)
        self.set("same", f"pr={PR}", "state=active")
        old = self.entry(PR)
        self.assertEqual(old["owner"]["conversation"], {"harness": "claude-code", "id": "old-lead"})
        self.assertEqual(old["owner"]["assigning_conversation"], {"harness": "claude-code", "id": "new-chief"})
        self.assertEqual(old["owner"]["profile"], "team")
        self.assertEqual(old["owner"]["status"], "offline")
        # A same-name worker record changes during a relaunch. Reads keep the durable assignment.
        record, = (self.root / "xdg/rex-agents/workers").glob("*/same.json")
        rec = json.loads(record.read_text())
        record.write_text(json.dumps(dict(rec, kind="codex", id="new-lead", profile="fast")))
        self.assertEqual(self.entry("same")["owner"], old["owner"])
        (self.root / "github-state").write_text("OPEN")
        self.run_cos("heartbeat", "--once", "--all")
        record.unlink()
        (self.root / "workers").unlink()
        current = self.entry("same")
        self.assertEqual(current["owner"]["conversation"], {"harness": "codex", "id": "new-lead"})
        self.assertEqual(current["owner"]["profile"], "fast")
        self.assertEqual(current["owner"]["address"], "me/new-lead")
        self.assertIn(old["history"][-1], current["history"])
        self.assertEqual(current["pr"]["state"], "OPEN")
        self.assertIn("old-lead", self.run_cos("directory", PR))
        (self.ledger / "chief-address.json").write_text(json.dumps({
            "session_id": "restart-chief", "address": "me/stale-chief", "token": "restart",
        }))
        with (self.ledger / "chief.lock").open("w+") as lock:
            lock.write('{"token":"restart"}')
            lock.flush()
            fcntl.flock(lock, fcntl.LOCK_EX)
            section, = self.listing(PR)
            self.assertEqual(section["chief"]["address"], "me/restart-chief")
            self.assertEqual(section["entries"][0]["owner"]["assigning_conversation"]["id"], "new-chief")

    def test_close_preserves_verified_legacy_worker_before_cleanup(self):
        self.new_task("same")
        worktree = self.root / "gone-worktree"
        self.set("same", f"pr={PR}", "owner=claude-code:assigner", f"worktree={worktree}",
                 "branch=fixture", "state=active")
        key = hashlib.sha256(b"claude-code:assigner").hexdigest()[:16]
        record = self.root / "xdg/rex-agents/workers" / key / "same.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({"kind": "claude", "id": "old-lead", "cwd": str(worktree),
                                      "env": [f"LEDGER_DIR={self.ledger}", "LEDGER_AS=same"]}))
        (self.root / "workers").write_text(json.dumps({"workers": [{"owner": key, "name": "same"}]}))
        (self.root / "github-state").write_text("MERGED")
        self.run_cos("close", "same")
        self.assertFalse(record.exists())
        self.run_cos("heartbeat", "--once", "--all")
        entry = self.entry(PR, "--archive")
        self.assertEqual((entry["task_state"], entry["pr"]["state"]), ("done", "MERGED"))
        self.assertEqual(entry["owner"]["conversation"]["id"], "old-lead")

    def test_close_archive_and_reopen_outlive_snapshot_and_task(self):
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=claude-code:driver", "lead_conversation=codex:old-lead", "state=active")
        # Ending the task alone keeps the PR in the working log.
        self.set("task", "state=dropped")
        precheck = self.entry("same")
        self.assertIsNone(precheck["pr"]["state"])
        self.assertEqual(self.listing(PR, "--archive"), [])
        state = self.root / "github-state"
        state.write_text("OPEN")
        self.run_cos("heartbeat", "--once", "--all")
        self.assertEqual(self.entry(PR)["pr"]["state"], "OPEN")
        state.unlink()
        self.run_cos("heartbeat", "--once", "--all")
        read_failed = self.entry(PR)["pr"]
        self.assertEqual((read_failed["state"], read_failed["status"]), ("OPEN", "read_failed"))
        self.assertIsInstance(read_failed["age_seconds"], int)
        state.write_text("CLOSED")
        self.run_cos("heartbeat", "--once", "--all")
        (self.ledger / "pr-state.json").unlink(missing_ok=True)
        self.assertEqual(self.listing(PR), [])
        archived = self.entry(PR, "--archive")
        self.assertEqual(archived["pr"]["state"], "CLOSED")
        self.assertEqual(archived["history"], precheck["history"])
        state.unlink()
        self.run_cos("heartbeat", "--once", "--all")
        self.assertEqual(self.entry(PR, "--archive")["pr"]["status"], "read_failed")
        state.write_text("OPEN")
        self.run_cos("heartbeat", "--once", "--all")
        self.assertEqual(self.listing(PR, "--archive"), [])
        self.assertEqual(self.entry(PR)["history"], archived["history"])
        state.write_text("MERGED")
        self.run_cos("heartbeat", "--once", "--all")
        count = (self.root / "gh-calls").read_text()
        self.run_cos("heartbeat", "--once", "--all")
        self.assertEqual(self.entry(PR, "--archive")["pr"]["state"], "MERGED")
        self.assertEqual((self.root / "gh-calls").read_text(), count)
        self.assertFalse((self.root / "effects").exists())

    def test_legacy_same_names_chiefs_and_unavailable_reads(self):
        other = self.root / "cos-two"
        other.mkdir()
        env = dict(self.env, LEDGER_DIR=str(other))
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=claude-code:old-chief")
        self.new_task("different", env=env)
        self.set("different", "owner=codex:assigner", "lead_conversation=codex:new-lead", env=env)
        self.new_task("literal-chief", lead="chief", env=env)
        (self.ledger / "chief-address.json").write_text(json.dumps({
            "session_id": "old-chief", "address": "me/stale-chief", "token": "old",
        }))
        (other / "chief-address.json").write_text(json.dumps({
            "session_id": "new-chief", "address": "me/stale-chief", "token": "new",
        }))
        snapshot = {"prs": {"task": {"url": PR, "state": "OPEN", "checked_at": "2020-01-01T00:00:00Z"}}}
        (self.ledger / "pr-state.json").write_text(json.dumps(snapshot))
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with (other / "chief.lock").open("w+") as lock:
            lock.write('{"token":"new"}')
            lock.flush()
            fcntl.flock(lock, fcntl.LOCK_EX)
            first, second = self.listing("same", "--all")
            legacy, = first["entries"]
            self.assertEqual(legacy["owner"]["status"], "unknown")
            self.assertIsNone(legacy["owner"]["conversation"])
            self.assertEqual(legacy["owner"]["assigning_conversation"]["id"], "old-chief")
            self.assertEqual(legacy["pr"]["status"], "observed")
            self.assertGreater(legacy["pr"]["age_seconds"], 0)
            self.assertEqual(first["chief"]["status"], "offline")
            self.assertIsNone(first["chief"]["address"])
            self.assertEqual(second["chief"]["address"], "me/new-chief")
            self.assertIsNone(second["entries"][0]["pr"])
            old_chief, new_chief = self.listing("chief", "--all")
            self.assertEqual(old_chief["chief"]["status"], "offline")
            self.assertEqual(new_chief["chief"]["status"], "live")
            self.assertEqual(new_chief["entries"][0]["task"], "literal-chief")
            human = self.run_cos("directory", "same", "--all")
            for text in ("cos-one", "cos-two", "no PR recorded", "me/new-chief", "unknown", "checked"):
                self.assertIn(text, human)
            self.assertNotIn("me/stale-chief", human)
            (self.root / "reason-down").touch()
            self.assertEqual(self.entry("different", env=env)["owner"]["status"], "unknown")
            (self.root / "reason-down").unlink()
        after = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p != other / "chief.lock"}
        self.assertEqual(before, after)
        self.assertFalse((self.root / "gh-calls").exists())
        self.assertFalse((self.root / "effects").exists())
        (other / "events.jsonl").write_text("invalid\n")
        first, second = self.listing("same", "--all", status=1)
        self.assertEqual(first["entries"][0]["task"], "task")
        self.assertIn("malformed", second["errors"][0])

    def test_the_retired_solo_ledger_is_not_searched(self):
        self.new_task("task")
        solo = dict(self.env, LEDGER_DIR=str(self.root / "solo"), LEDGER_AS="lead")
        (self.root / "solo").mkdir()
        self.run_cos("ledger", "new", "owner-repo-17", PR, "--lead", "legacy", env=solo)
        self.assertEqual([s["entries"][0]["task"] for s in self.listing("task", "--all")], ["task"])
        self.assertEqual(self.listing("legacy", "--all"), [])

    def test_pr_replacement(self):
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=codex:assigner", "lead_conversation=codex:one")
        self.set("task", "pr=https://github.com/owner/repo/pull/18", "lead=next",
                 "owner=codex:new-assigner", "lead_conversation=codex:two")
        self.assertEqual(self.entry(PR)["owner"]["conversation"]["id"], "one")
        self.assertEqual(self.entry("next")["owner"]["conversation"]["id"], "two")

    def write_store(self, owner="claude-code:new-lead"):
        sub = {"address": None, "address_at": None, "worktree": "/w", "via": "push", "since": "2026-11-25T08:00:00Z"}
        entry = {"repo": "Owner/Repo", "head_repo": "Owner/Repo", "branch": "b", "number": 17, "state": "OPEN",
                 "ended_at": None, "owner": owner, "missed": None, "decisions": [], "subscribers": [
                     dict(sub, conv="claude-code:new-lead", status="active"),
                     dict(sub, conv="claude-code:old", status="offline", offline={"at": "2026-11-25T09:00:00Z", "why": "gone"}),
                     dict(sub, conv="claude-code:other", status="declined")]}
        path = self.root / ".sessions/subscriptions.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"v": 1, "migrated": {}, "branches": {}, "prs": {PR.lower(): entry}}))
        return path

    def test_subscribers_of_a_pr_with_no_task(self):
        self.write_store()
        got = json.loads(self.run_cos("directory", PR, "--json"))
        self.assertEqual(got["errors"], [])
        entry, = got["subscriptions"]
        self.assertEqual((entry["pr"], entry["owner"]), (PR.lower(), {"harness": "claude-code", "id": "new-lead"}))
        lead, old, other = entry["subscribers"]
        self.assertEqual((lead["status"], lead["owner"], lead["via"], lead["contact"]),
                         ("active", True, "push", {"status": "live", "address": "me/new-lead"}))
        self.assertEqual((old["status"], old["owner"], old["offline"], old["contact"]["status"]),
                         ("offline", False, {"at": "2026-11-25T09:00:00Z", "why": "gone"}, "offline"))
        self.assertEqual(other["status"], "declined")
        human = self.run_cos("directory", PR)
        self.assertIn(f"{PR.lower()} (OPEN), subscribed", human)
        self.assertIn("subscriber claude-code:new-lead · via push · active · owner · live · me/new-lead", human)
        self.assertEqual(json.loads(self.run_cos("directory", PR, "--archive", "--json"))["subscriptions"], [])
        self.assertEqual(json.loads(self.run_cos("directory", "task", "--json"))["subscriptions"], [])
        self.assertEqual(len(json.loads(self.run_cos("directory", "--json"))["subscriptions"]), 1)

    def test_a_corrupt_store_is_an_error_and_ledger_results_stay(self):
        self.new_task("task")
        self.set("task", f"pr={PR}")
        path = self.write_store()
        path.write_text("{")
        got = json.loads(self.run_cos("directory", PR, "--json", status=1))
        self.assertIn(str(path), got["errors"][0])
        self.assertEqual(got["subscriptions"], [])
        self.assertEqual(got["ledgers"][0]["entries"][0]["task"], "task")
        self.assertIn("subscriptions:", self.run_cos("directory", PR, status=1))
        self.assertEqual(json.loads(self.run_cos("directory", "task", "--json"))["errors"], [], "a task target skips the store")
        self.assertEqual(path.read_text(), "{")

    def test_restate_subscribers_show_with_resolved_addresses(self):
        key = "https://github.com/owner/repo/pull/17"
        self.admin.rows = (state_rows("PR", key, owner="claude-code:new-lead", pending={"key": "k", "to": "me/new-lead"},
                                      subscribers=[subscriber("claude-code:new-lead"),
                                                   subscriber("claude-code:gone", "declined", "watch")])
                           + state_rows("PR", "https://github.com/owner/repo/pull/18",
                                        subscribers=[subscriber("claude-code:other")])
                           + state_rows("Branch", "owner/repo feature", subscribers=[subscriber("claude-code:other")]))
        got = json.loads(self.run_cos("directory", "--json", PR))
        self.assertEqual(got["ledgers"], [])
        pr, = got["restate"]["prs"]
        self.assertEqual((pr["object"], pr["key"], pr["pending"]), ("PR", key, {"key": "k", "to": "me/new-lead"}))
        self.assertTrue(pr["timeline"].endswith("/ui/virtual-objects/PR/https%3A%2F%2Fgithub.com%2Fowner%2Frepo%2Fpull%2F17"))
        self.assertEqual([(p["conversation"]["id"], p["owner"], p["status"], p["reason"], p["address"], p["recorded_address"])
                          for p in pr["subscribers"]],
                         [("new-lead", True, "active", "live", "me/new-lead", "me/recorded"),
                          ("gone", False, "declined", "offline", None, "me/recorded")])
        text = self.run_cos("directory", PR)
        self.assertIn(f"restate PR {key} (timeline ", text)
        self.assertIn("  owner · claude-code:new-lead · active", text)
        self.assertNotIn("No tasks or working PRs match.", text)
        self.assertEqual(len(json.loads(self.run_cos("directory", "--json"))["restate"]["prs"]), 3)
        self.assertEqual(json.loads(self.run_cos("directory", "--json", "chief"))["restate"]["prs"], [])
        self.assertEqual(json.loads(self.run_cos("directory", "--json", "--archive"))["restate"]["prs"], [])

    def test_a_pr_confirmed_closed_or_merged_is_archived_when_restate_has_no_ended(self):
        merged, closed = "https://github.com/owner/repo/pull/17", "https://github.com/owner/repo/pull/18"
        at = {"checked_at": "2026-11-25T10:00:00Z"}
        (self.root / ".sessions").mkdir()
        (self.root / ".sessions/pr-state.json").write_text(json.dumps({"prs": {"a": dict(
            at, url=merged, state="MERGED")}}))
        (self.ledger / "pr-state.json").write_text(json.dumps({"prs": {"b": dict(at, url=closed, state="CLOSED")}}))
        self.admin.rows = (state_rows("PR", merged, subscribers=[subscriber("claude-code:new-lead")])
                           + state_rows("PR", closed, subscribers=[subscriber("claude-code:new-lead")])
                           + state_rows("PR", "https://github.com/owner/repo/pull/19",
                                        subscribers=[subscriber("claude-code:new-lead")]))

        def keys(*args):
            return [p["key"] for p in json.loads(self.run_cos("directory", "--json", *args))["restate"]["prs"]]
        self.assertEqual(keys(), ["https://github.com/owner/repo/pull/19"])
        self.assertEqual(keys(PR), [])
        self.assertEqual(keys("--archive"), [merged, closed])
        self.assertEqual(keys("--archive", PR), [merged])

    def test_a_task_target_shows_the_restate_subscribers_of_its_pr(self):
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=codex:assigner", "lead_conversation=codex:one")
        self.admin.rows = state_rows("PR", "https://github.com/owner/repo/pull/17", subscribers=[subscriber("claude-code:other")])
        got = json.loads(self.run_cos("directory", "--json", "task"))
        self.assertEqual([p["subscribers"][0]["conversation"]["id"] for p in got["restate"]["prs"]], ["other"])

    def test_an_unreachable_restate_is_shown_beside_the_ledger_entries_without_failing_them(self):
        self.new_task("task")
        self.admin.shutdown()
        self.admin.server_close()
        got = json.loads(self.run_cos("directory", "--json", "task"))
        self.assertTrue(got["restate"]["error"].startswith("POST "), got["restate"])
        self.assertEqual(len(got["ledgers"][0]["entries"]), 1)
        self.assertIn("restate: unreachable: POST ", self.run_cos("directory", "task"))


if __name__ == "__main__":
    unittest.main()
