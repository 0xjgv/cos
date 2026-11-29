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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from herdr_harness import herdr_server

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


def last(state, read_at="2026-11-25T10:00:00Z", url="https://github.com/owner/repo/pull/17", **extra):
    """A PR object's last read, as the poller keeps it (full: false for a lifecycle-only read)."""
    return state_rows("PR", url, last=dict({"url": url, "state": state, "read_at": read_at}, **extra))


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
                        HC_SOCKET=str(self.root / "no-core.sock"),
                        COS_RESTATE_ADMIN=f"http://127.0.0.1:{self.admin.server_port}")
        for key in ("LEDGER_AS", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID", "REX_BLOCK",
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
] if conv in ("new-lead", "new-owner", "starter", "solo-thread") else []}))
""")
        default_reason = self.root / ".reason/bin/reason-network"
        default_reason.parent.mkdir(parents=True)
        default_reason.symlink_to(reason)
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
    # rex-agents records no profile; cos start passes it as the COS_PROFILE env (as --profile team would).
    env = [args[i+1] for i, flag in enumerate(args) if flag == "--env"] + ["COS_PROFILE=team"]
    path.write_text(json.dumps({"kind": "claude", "id": "old-lead", "cwd": cwd, "env": env}))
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
        start_env = dict(self.env, CLAUDE_CODE_SESSION_ID="starter", COS_RUNNER="rex-agents")
        self.run_cos("start", "same", "--repo", str(repo), "--branch", "fixture",
                     "--title", "Fixture", "--brief", str(brief), "--done", "Fixture done", env=start_env)
        self.set("same", f"pr={PR}", "state=active")
        old = self.entry(PR)
        self.assertEqual(old["owner"]["conversation"], {"harness": "claude-code", "id": "old-lead"})
        self.assertEqual(old["owner"]["assigning_conversation"], {"harness": "claude-code", "id": "starter"})
        self.assertEqual(old["owner"]["profile"], "team")
        self.assertEqual(old["owner"]["status"], "offline")
        # A same-name worker record changes during a relaunch. Reads keep the durable assignment.
        record, = (self.root / "xdg/rex-agents/workers").glob("*/same.json")
        rec = json.loads(record.read_text())
        env = [item for item in rec["env"] if not item.startswith("COS_PROFILE=")] + ["COS_PROFILE=fast"]
        record.write_text(json.dumps(dict(rec, kind="codex", id="new-lead", env=env)))
        self.assertEqual(self.entry("same")["owner"], old["owner"])
        subprocess.run([sys.executable, "-c", "import json, sys; from cos.bin.identities import remember_worker; "
                        "sys.exit(not remember_worker(sys.argv[1], json.loads(sys.argv[2])))", str(self.ledger),
                        json.dumps(next(t for t in json.loads(self.run_cos("ledger", "board", "--all", "--json"))["tasks"]
                                        if t["id"] == "same"))], env=dict(self.env, PYTHONPATH=str(ROOT)), cwd=ROOT, check=True)
        self.admin.rows = last("OPEN", sha="abcd1111")
        record.unlink()
        (self.root / "workers").unlink()
        current = self.entry("same")
        self.assertEqual(current["owner"]["conversation"], {"harness": "codex", "id": "new-lead"})
        self.assertEqual(current["owner"]["profile"], "fast")
        self.assertEqual(current["owner"]["address"], "me/new-lead")
        self.assertIn(old["history"][-1], current["history"])
        self.assertEqual(current["pr"]["state"], "OPEN")
        self.assertIn("old-lead", self.run_cos("directory", PR))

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
        self.admin.rows = last("MERGED", full=False)
        entry = self.entry(PR, "--archive")
        self.assertEqual((entry["task_state"], entry["pr"]["state"]), ("done", "MERGED"))
        self.assertEqual(entry["owner"]["conversation"]["id"], "old-lead")

    def test_close_archive_and_reopen_follow_the_prs_last_read_after_its_task(self):
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=claude-code:driver", "lead_conversation=codex:old-lead", "state=active")
        # Ending the task alone keeps the PR in the working log.
        self.set("task", "state=dropped")
        precheck = self.entry("same")
        self.assertEqual((precheck["pr"]["state"], precheck["pr"]["status"]), (None, "unobserved"))
        self.assertEqual(self.listing(PR, "--archive"), [])
        self.admin.rows = last("OPEN", full=False)
        opened = self.entry(PR)["pr"]
        self.assertEqual((opened["state"], opened["status"], opened["checked_at"]),
                         ("OPEN", "observed", "2026-11-25T10:00:00Z"))
        self.assertIsInstance(opened["age_seconds"], int)
        self.admin.rows = last("CLOSED", full=False)
        self.assertEqual(self.listing(PR), [])
        archived = self.entry(PR, "--archive")
        self.assertEqual(archived["pr"]["state"], "CLOSED")
        self.assertEqual(archived["history"], precheck["history"])
        self.admin.rows = last("OPEN", sha="abcd1111", flags=[])
        self.assertEqual(self.listing(PR, "--archive"), [])
        self.assertEqual(self.entry(PR)["history"], archived["history"])
        self.admin.rows = last("MERGED", full=False)
        self.assertEqual(self.entry(PR, "--archive")["pr"]["state"], "MERGED")
        self.admin.shutdown()
        self.admin.server_close()
        down = json.loads(self.run_cos("directory", "--json", "same", status=0))["ledgers"][0]["entries"][0]["pr"]
        self.assertEqual((down["state"], down["status"]), (None, "unavailable"))
        self.assertFalse((self.root / "gh-calls").exists())
        self.assertFalse((self.root / "effects").exists())

    def test_legacy_same_names_and_unavailable_reads(self):
        other = self.root / "cos-two"
        other.mkdir()
        env = dict(self.env, LEDGER_DIR=str(other))
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=claude-code:old-owner")
        self.new_task("different", env=env)
        self.set("different", "owner=codex:assigner", "lead_conversation=codex:new-lead", env=env)
        self.admin.rows = last("OPEN", read_at="2020-01-01T00:00:00Z")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        first, second = self.listing("same", "--all")
        legacy, = first["entries"]
        self.assertEqual(legacy["owner"]["status"], "unknown")
        self.assertIsNone(legacy["owner"]["conversation"])
        self.assertEqual(legacy["owner"]["assigning_conversation"]["id"], "old-owner")
        self.assertEqual(legacy["pr"]["status"], "observed")
        self.assertGreater(legacy["pr"]["age_seconds"], 0)
        self.assertIsNone(second["entries"][0]["pr"])
        human = self.run_cos("directory", "same", "--all")
        for text in ("cos-one", "cos-two", "no PR recorded", "me/new-lead", "unknown", "checked"):
            self.assertIn(text, human)
        (self.root / "reason-down").touch()
        self.assertEqual(self.entry("different", env=env)["owner"]["status"], "unknown")
        (self.root / "reason-down").unlink()
        after = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertFalse((self.root / "gh-calls").exists())
        self.assertFalse((self.root / "effects").exists())
        (other / "events.jsonl").write_text("invalid\n")
        first, second = self.listing("same", "--all", status=1)
        self.assertEqual(first["entries"][0]["task"], "task")
        self.assertIn("malformed", second["errors"][0])

    def test_solo_owner_and_pr_replacement(self):
        (self.root / "solo").mkdir()
        env = dict(self.env, LEDGER_DIR=str(self.root / "solo"))
        self.new_task("owner-repo-17", lead="lead", env=env)
        self.set("owner-repo-17", f"pr={PR.lower()}", "kind=solo", "cwd=/w", "owner=codex:solo-thread", env=env)
        self.set("owner-repo-17", "owner=claude-code:new-owner", env=env)
        solo = self.entry(PR, "--all")
        self.assertEqual(solo["owner"]["role"], "solo")
        self.assertEqual(solo["owner"]["conversation"], {"harness": "claude-code", "id": "new-owner"})
        self.assertIn({"harness": "codex", "id": "solo-thread"}, [a["conversation"] for a in solo["history"]])
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=codex:assigner", "lead_conversation=codex:one")
        self.set("task", "pr=https://github.com/owner/repo/pull/18", "lead=next",
                 "owner=codex:new-assigner", "lead_conversation=codex:two")
        self.assertEqual(self.entry(PR)["owner"]["conversation"]["id"], "one")
        self.assertEqual(self.entry("next")["owner"]["conversation"]["id"], "two")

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
        self.assertEqual(json.loads(self.run_cos("directory", "--json", "--archive"))["restate"]["prs"], [])

    def test_herdr_owner_and_subscriber_share_a_verified_address_and_keep_their_recorded_pane(self):
        machine, launch, conv = "a" * 32, "b" * 32, "codex:terra"
        self.new_task("task")
        self.set("task", f"pr={PR}", "runner=hc", f"lead_machine={machine}", f"lead_launch={launch}",
                 f"lead_conversation={conv}", "lead_terminal=t1", "lead_pane=block:current")
        row = dict(subscriber(conv), address="", hc_machine=machine, hc_launch=launch,
                   hc_name="same", hc_terminal="t1", pane="block:recorded")
        self.admin.rows = state_rows("PR", PR.lower(), owner=conv, subscribers=[row])
        self.env["HC_SOCKET"], core = herdr_server(self)
        process = {"address": "t1", "name": "same", "state": "live", "keep": False,
                   "labels": {"cos.launch": launch, "cos.conv": conv}}
        core.results.update({"server.status": {"core": {"id": machine}}, "terminal.get": process})
        (self.root / "reason-down").touch()

        def owner_and_subscriber():
            view = json.loads(self.run_cos("directory", "--json", PR))
            return view["ledgers"][0]["entries"][0]["owner"], view["restate"]["prs"][0]["subscribers"][0]

        owner, watch = owner_and_subscriber()
        self.assertEqual((owner["status"], owner["address"], owner["herdr"]["pane"]), ("live", "t1", "block:current"))
        self.assertEqual(watch["herdr"], {"status": "live", "machine": machine, "terminal": "t1",
                                         "name": "same", "pane": "block:recorded"})
        self.assertEqual(watch["address"], "t1")
        self.assertIsNone(watch["reason"])
        self.assertEqual([r["method"] for r in core.requests], ["server.status", "terminal.get"])
        self.assertIn("Herdr same (live) · recorded pane block:recorded · t1", self.run_cos("directory", PR))

        process["labels"]["cos.launch"] = "c" * 32
        owner, watch = owner_and_subscriber()
        self.assertEqual((owner["status"], watch["herdr"]["status"]), ("offline", "offline"))
        self.assertIsNone(owner["address"])
        self.assertIsNone(watch["address"])
        self.assertEqual(watch["herdr"]["pane"], "block:recorded")

    def test_disconnected_herdr_branch_subscriber_keeps_location_but_has_no_live_address(self):
        conv = "claude-code:remote"
        machine = "a" * 32
        self.admin.rows = state_rows("Branch", "owner/repo feature", subscribers=[
            dict(subscriber(conv), address="", hc_machine=machine, hc_launch="b" * 32,
                 hc_name="remote", hc_terminal="t1", pane="remote")])
        self.env["HC_SOCKET"], core = herdr_server(self)
        connection = {"id": machine, "state": "disconnected", "name": "mini"}
        core.results.update({"server.status": {"core": {"id": "c" * 32}}, "machine.list": {"machines": [connection]},
                             "terminal.get": {"name": "remote", "state": "live", "keep": False, "address": "mini/t1",
                                              "labels": {"cos.launch": "b" * 32, "cos.conv": conv}}})

        def watch():
            view = json.loads(self.run_cos("directory", "--json"))
            return view["restate"]["prs"][0]["subscribers"][0]

        row = watch()
        self.assertEqual((row["herdr"]["status"], row["herdr"]["machine"], row["address"]), ("unknown", machine, None))
        self.assertEqual([r["method"] for r in core.requests], ["server.status", "machine.list"])
        connection["state"] = "connected"
        self.assertEqual(watch()["address"], "mini/t1")
        self.assertEqual(core.requests[-1]["params"], {"terminal": f"{machine}/t1"})

    def test_a_pr_confirmed_closed_or_merged_is_archived_when_restate_has_no_ended(self):
        merged, closed = "https://github.com/owner/repo/pull/17", "https://github.com/owner/repo/pull/18"
        self.admin.rows = (last("MERGED", url=merged) + last("CLOSED", url=closed, full=False)
                           + state_rows("PR", merged, subscribers=[subscriber("claude-code:new-lead")])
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
