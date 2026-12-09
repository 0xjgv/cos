import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))
import wakes  # noqa: E402

PR = "https://github.com/Owner/Repo/pull/17"


def seed(root, docs):
    """docs ({(kind, key): doc}) written to root's wakes.db as the loop writes them; an empty doc deletes its row."""
    with mock.patch.dict(os.environ, {"COS_STATE": str(root)}):
        os.environ.pop("LEDGER_DIR", None)  # wakes resolves the state root from LEDGER_DIR first; the runner sets it to junk
        with wakes.write() as tx:
            for (kind, key), doc in docs.items():
                tx.put(kind, key, doc)


def last(state, read_at="2026-11-25T10:00:00Z", url="https://github.com/owner/repo/pull/17", **extra):
    """A PR doc's last read, as the loop keeps it (full: false for an earlier build's lifecycle-only read)."""
    return {"last": dict({"url": url, "state": state, "read_at": read_at}, **extra)}


def subscriber(conv, status="active", via="push"):
    return {"conv": conv, "address": "me/recorded", "worktree": "/w/x", "via": via, "status": status,
            "since": "2026-11-25T08:00:00Z", "push": None, "offline": None}


class DirectoryTests(unittest.TestCase):
    def setUp(self):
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
                        GIT_CONFIG_NOSYSTEM="1", REASON_NETWORK=str(self.bin / "reason-network"))
        for key in ("LEDGER_AS", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID", "REX_BLOCK",
                    "GIT_DIR", "GIT_WORK_TREE", "CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG", "XDG_CONFIG_HOME"):
            self.env.pop(key, None)
        # The pstack plugin the poteto lead needs, which every Claude `cos start` runs.
        plugin = self.root / "pstack"
        for file in ("skills/poteto-mode/SKILL.md", "docs/harness/claude-code.md"):
            (plugin / file).parent.mkdir(parents=True, exist_ok=True)
            (plugin / file).touch()
        (self.root / ".claude/plugins").mkdir(parents=True)
        (self.root / ".claude/plugins/installed_plugins.json").write_text(json.dumps(
            {"plugins": {"pstack@cursor-plugins": [{"scope": "user", "installPath": str(plugin)}]}}))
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
    # rex-agents records no profile; a lead's COS_PROFILE env names one (team, as an older cos start passed).
    env = [args[i+1] for i, flag in enumerate(args) if flag == "--env"] + ["COS_PROFILE=team"]
    rec = {"kind": "claude", "id": "old-lead", "cwd": cwd, "env": env}
    if "--permission-mode" in args:
        rec["permission_mode"] = args[args.index("--permission-mode") + 1]
    path.write_text(json.dumps(rec))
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
elif "ls" in sys.argv:
    print('{"sessions": []}')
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

    def wakes(self, docs):
        """The state root's wakes.db holding docs ({(kind, key): doc}) alone."""
        (self.root / "wakes.db").unlink(missing_ok=True)
        seed(self.root, docs)

    def unreadable(self):
        (self.root / "wakes.db").write_text("not a database\n" * 100)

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

    def test_launch_records_native_worker_and_permission_mode_and_replacement_keeps_handoff(self):
        repo = self.root / "repo"
        subprocess.run(["git", "init", "-qb", "main", str(repo)], env=self.env, check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture", "-c", "user.email=f@example.com",
                        "commit", "-q", "--allow-empty", "-m", "start"], env=self.env, check=True)
        brief = self.root / "brief.md"
        brief.write_text("## Goal\nFixture task\n\n## Done criteria\n- It runs. proof: this test.\n\n"
                         "## Open choices\n(none)\n\n## Scope\nThe fixture repo.\nfiles: fixture.txt\n")
        # A cap no load reaches, so this machine's load never holds the start.
        start_env = dict(self.env, CLAUDE_CODE_SESSION_ID="starter", COS_LOAD_MAX="999999")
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
        self.assertEqual(rec["permission_mode"], "bypassPermissions")
        self.assertIsNone(json.loads(self.run_cos("ledger", "show", "--json", "same"))["fields"].get("permission"))

        def remember(**change):
            record.write_text(json.dumps({k: v for k, v in dict(rec, **change).items() if v is not None}))
            task = next(t for t in json.loads(self.run_cos("ledger", "board", "--all", "--json"))["tasks"]
                        if t["id"] == "same")
            subprocess.run([sys.executable, "-c", "import json, sys; from cos.bin.identities import remember_worker; "
                            "sys.exit(not remember_worker(sys.argv[1], json.loads(sys.argv[2])))", str(self.ledger),
                            json.dumps(task)], env=dict(self.env, PYTHONPATH=str(ROOT)), cwd=ROOT, check=True)
            shown = json.loads(self.run_cos("ledger", "show", "--json", "same"))
            return shown["fields"].get("permission")

        # The task records the Claude worker's permission mode when it is not bypassPermissions.
        self.assertEqual(remember(permission_mode="auto"), "auto")
        # A record without the key (an older rex-agents) leaves the task's mode alone.
        self.assertEqual(remember(permission_mode=None), "auto")
        self.assertIsNone(remember(permission_mode="bypassPermissions"))
        env = [item for item in rec["env"] if not item.startswith("COS_PROFILE=")] + ["COS_PROFILE=fast"]
        rec = dict(rec, kind="codex", id="new-lead", env=env)
        record.write_text(json.dumps(rec))
        self.assertEqual(self.entry("same")["owner"], old["owner"])
        remember()
        self.wakes({("PR", PR.lower()): last("OPEN", sha="abcd1111")})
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
        self.wakes({("PR", PR.lower()): last("MERGED", full=False)})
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
        self.wakes({("PR", PR.lower()): last("OPEN", full=False)})
        opened = self.entry(PR)["pr"]
        self.assertEqual((opened["state"], opened["status"], opened["checked_at"]),
                         ("OPEN", "observed", "2026-11-25T10:00:00Z"))
        self.assertIsInstance(opened["age_seconds"], int)
        self.wakes({("PR", PR.lower()): last("CLOSED", full=False)})
        self.assertEqual(self.listing(PR), [])
        archived = self.entry(PR, "--archive")
        self.assertEqual(archived["pr"]["state"], "CLOSED")
        self.assertEqual(archived["history"], precheck["history"])
        self.wakes({("PR", PR.lower()): last("OPEN", sha="abcd1111", flags=[])})
        self.assertEqual(self.listing(PR, "--archive"), [])
        self.assertEqual(self.entry(PR)["history"], archived["history"])
        self.wakes({("PR", PR.lower()): last("MERGED", full=False)})
        self.assertEqual(self.entry(PR, "--archive")["pr"]["state"], "MERGED")
        self.unreadable()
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
        self.wakes({("PR", PR.lower()): last("OPEN", read_at="2020-01-01T00:00:00Z")})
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

    def test_a_request_is_no_entry(self):
        self.new_task("task")
        self.run_cos("ledger", "request", "--", "Ship the fix")
        self.set("task", "request=req-2")
        self.run_cos("ledger", "request", "--", "Closed by hand")
        self.set("req-4", "state=dropped")
        section, = self.listing("--all")
        self.assertEqual([e["task"] for e in section["entries"]], ["task"])
        section, = self.listing("--all", "--archive")
        self.assertEqual(section["entries"], [])

    def test_restate_subscribers_show_with_resolved_addresses(self):
        key = "https://github.com/owner/repo/pull/17"
        self.wakes({("PR", key): {"owner": "claude-code:new-lead", "pending": {"key": "k", "to": "claude-code:new-lead"},
                                  "subscribers": [subscriber("claude-code:new-lead"),
                                                  subscriber("claude-code:gone", "declined", "watch")]},
                    ("PR", "https://github.com/owner/repo/pull/18"): {"subscribers": [subscriber("claude-code:other")]},
                    ("Branch", "owner/repo feature"): {"subscribers": [subscriber("claude-code:other")]},
                    ("Loop", "pass"): {"at": "2026-11-25T12:00:00Z"}})
        got = json.loads(self.run_cos("directory", "--json", PR))
        self.assertEqual(got["ledgers"], [])
        pr, = got["restate"]["prs"]
        self.assertEqual(pr, {"object": "PR", "key": key, "pending": {"key": "k", "to": "claude-code:new-lead"},
                              "subscribers": pr["subscribers"]}, "no timeline link")
        self.assertEqual([(p["conversation"]["id"], p["owner"], p["status"], p["reason"], p["address"], p["recorded_address"])
                          for p in pr["subscribers"]],
                         [("new-lead", True, "active", "live", "me/new-lead", "me/recorded"),
                          ("gone", False, "declined", "offline", None, "me/recorded")])
        text = self.run_cos("directory", PR)
        self.assertIn(f"restate PR {key}\n", text)
        self.assertIn("  owner · claude-code:new-lead · active", text)
        self.assertNotIn("No tasks or working PRs match.", text)
        self.assertEqual(len(json.loads(self.run_cos("directory", "--json"))["restate"]["prs"]), 3,
                         "the PRs and the branch, not the loop's own row")
        self.assertEqual(json.loads(self.run_cos("directory", "--json", "--archive"))["restate"]["prs"], [])

    def test_a_pr_confirmed_closed_or_merged_is_archived_when_restate_has_no_ended(self):
        merged, closed = "https://github.com/owner/repo/pull/17", "https://github.com/owner/repo/pull/18"
        subs = [subscriber("claude-code:new-lead")]
        self.wakes({("PR", merged): dict(last("MERGED", url=merged), subscribers=subs),
                    ("PR", closed): dict(last("CLOSED", url=closed, full=False), subscribers=subs),
                    ("PR", "https://github.com/owner/repo/pull/19"): {"subscribers": subs}})

        def keys(*args):
            return [p["key"] for p in json.loads(self.run_cos("directory", "--json", *args))["restate"]["prs"]]
        self.assertEqual(keys(), ["https://github.com/owner/repo/pull/19"])
        self.assertEqual(keys(PR), [])
        self.assertEqual(keys("--archive"), [merged, closed])
        self.assertEqual(keys("--archive", PR), [merged])

    def test_a_task_target_shows_the_restate_subscribers_of_its_pr(self):
        self.new_task("task")
        self.set("task", f"pr={PR}", "owner=codex:assigner", "lead_conversation=codex:one")
        self.wakes({("PR", "https://github.com/owner/repo/pull/17"): {"subscribers": [subscriber("claude-code:other")]}})
        got = json.loads(self.run_cos("directory", "--json", "task"))
        self.assertEqual([p["subscribers"][0]["conversation"]["id"] for p in got["restate"]["prs"]], ["other"])

    def test_an_unreadable_wakes_db_is_shown_beside_the_ledger_entries_without_failing_them(self):
        self.new_task("task")
        self.unreadable()
        got = json.loads(self.run_cos("directory", "--json", "task"))
        cause = f"{self.root / 'wakes.db'}: file is not a database"
        self.assertEqual(got["restate"], {"error": cause, "prs": []})
        self.assertEqual(len(got["ledgers"][0]["entries"]), 1)
        self.assertIn(f"\nrestate: {cause}\n", self.run_cos("directory", "task"))


if __name__ == "__main__":
    unittest.main()
