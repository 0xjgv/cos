import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKERS = ("LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
           "ANTIGRAVITY_CONVERSATION_ID")


def iso(ago_s=0):
    return datetime.fromtimestamp(time.time() - ago_s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


class Restate(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        data = json.dumps({"rows": self.server.rows}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class MergeVerified(unittest.TestCase):
    """Real git repos: a bare origin, a clone that moves main, and each task's worktree; the PR heads live at
    refs/pull/<n>/head as on GitHub. gh, rex-agents and reason-network are stubs, ledger the real one."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.restate = ThreadingHTTPServer(("127.0.0.1", 0), Restate)
        self.restate.rows, self.reads = [], {}
        threading.Thread(target=self.restate.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.restate.server_close)
        self.addCleanup(self.restate.shutdown)
        restate, t, bin_ = f"http://127.0.0.1:{self.restate.server_port}", self.tmp, self.tmp / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        merge_method = '{"data":{"repository":{"viewerDefaultMergeMethod":"SQUASH"}}}'
        # gh pr view: cos evidence's head (the PR's live head, heads/<n>), else the PR's state.
        stub(bin_, "gh", f'echo "$*" >>{t}/gh.log; case "$1 $2" in "auth token") exit 1 ;; '
                         f"\"api graphql\") echo '{merge_method}' ;; "
                         f'"pr view") n=${{3##*/}}; case "$*" in *headRefOid*) echo "$(cat {t}/heads/$n) $3" ;; '
                         f'*) [ -e {t}/merged-$n ] && echo MERGED || echo OPEN ;; esac ;; '
                         f'"pr merge") [ -e {t}/merge-fails ] && {{ echo "head commit does not match" >&2; exit 1; }}; '
                         f'touch {t}/merged-${{3##*/}} ;; esac')
        stub(bin_, "rex-agents", "echo '{\"workers\": []}'")
        stub(bin_, "reason-network", 'case $1 in who) echo \'{"person":"me","sessions":[]}\' ;; esac')
        self.env = {k: v for k, v in os.environ.items() if k not in MARKERS}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), HOME=str(t / "home"),
                        XDG_STATE_HOME=str(t / "xdg"), REASON_NETWORK=str(bin_ / "reason-network"),
                        COS_RESTATE_ADMIN=restate, COS_RESTATE_INGRESS=restate, CLAUDE_CONFIG_DIR=str(t / "claude"),
                        COS_LEAD_CONFIG="", GIT_CONFIG_GLOBAL=str(t / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        (t / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n"
                                     "[init]\n\tdefaultBranch = main\n[advice]\n\tdetachedHead = false\n")
        (t / "heads").mkdir()
        self.ledger = t / "state/cos-x"
        self.ledger.mkdir(parents=True)
        (self.ledger / "events.jsonl").write_text("")
        self.git(t, "init", "-q", "--bare", "origin.git")
        self.git(t, "clone", "-q", "origin.git", "main")
        self.main = t / "main"
        for name in ("a.txt", "b.txt"):
            (self.main / name).write_text("".join(f"{name} line {i}\n" for i in range(1, 9)))
        self.git(self.main, "add", ".")
        self.git(self.main, "commit", "-qm", "init")
        self.git(self.main, "push", "-q", "origin", "main")
        self.head = self.task("a", 1)

    def git(self, where, *args):
        return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True,
                              env=self.env).stdout.strip()

    def append(self, **e):
        path = self.ledger / "events.jsonl"
        seq = len(path.read_text().splitlines()) + 1
        with path.open("a") as f:
            f.write(json.dumps({"seq": seq, "v": 3, "at": iso(), "actor": "driver", **e}) + "\n")
        return seq

    def task(self, name, n, after=None, approve=True):
        """Task name's worktree with one commit of its own on a.txt's first line, pushed as PR n's head; its
        evidence passing there, Restate's read of it ready, and the human's standing approval of it there."""
        wt = self.tmp / name
        self.git(self.tmp, "clone", "-q", "origin.git", name)
        (wt / ".git/info/exclude").write_text(".cos/\n")
        self.git(wt, "checkout", "-qb", f"feat-{name}")
        self.edit(wt, "a.txt", 1, f"{name}'s change")
        head = self.push(wt, n)
        fields = {"state": "active", "pr": f"https://github.com/o/r/pull/{n}", "worktree": str(wt),
                  "branch": f"feat-{name}", "evidence": str(self.tmp / f"evidence-{name}.json"),
                  **({"after": after} if after else {})}
        self.append(kind="new", task=name, title=f"Task {name}", lead=name)
        self.append(kind="set", task=name, fields=fields)
        self.evidence(name, n, head)
        self.read(n, head)
        if approve:
            self.standing(name, head)
        return head

    def standing(self, name, sha):
        """The decision event `ledger decide <name> approve --kind ready --sha <sha> --standing` writes."""
        return self.append(actor="human", kind="decision", by="human", via="terminal", task=name,
                           item=f"cos-x:ready:{name}", item_kind="ready", verdict="approve", reason="", sha=sha,
                           standing=True)

    def edit(self, wt, path, line, text):
        lines = (wt / path).read_text().splitlines(keepends=True)
        lines[line - 1] = text + "\n"
        (wt / path).write_text("".join(lines))
        self.git(wt, "add", path)
        self.git(wt, "commit", "-qm", f"{path}:{line}")

    def push(self, wt, n):
        self.git(wt, "push", "-qf", "origin", f"HEAD:refs/pull/{n}/head")
        return self.git(wt, "rev-parse", "HEAD")

    def base(self, path, line, text):
        """main moves: one commit on it, pushed."""
        self.edit(self.main, path, line, text)
        self.git(self.main, "push", "-q", "origin", "main")

    def merge_base(self, wt, n, resolve=None, also=None):
        """The lead merges main into its branch, resolving each conflicted path as resolve says, and, in an evil
        merge, also changing a path as also says ({path: (line, text)}); pushed as PR n's head."""
        self.git(wt, "fetch", "-q", "origin", "main")
        # Left open, conflicted or not, so an evil merge's extra change lands in the merge commit itself.
        subprocess.run(["git", "-C", str(wt), "merge", "-q", "--no-commit", "--no-ff", "origin/main"],
                       capture_output=True, env=self.env)
        for path, text in (resolve or {}).items():
            (wt / path).write_text(text)
            self.git(wt, "add", path)
        for path, (line, text) in (also or {}).items():
            lines = (wt / path).read_text().splitlines(keepends=True)
            lines[line - 1] = text + "\n"
            (wt / path).write_text("".join(lines))
            self.git(wt, "add", path)
        self.git(wt, "commit", "-q", "--no-edit")
        return self.push(wt, n)

    def evidence(self, name, n, sha, passing=True):
        (self.tmp / f"evidence-{name}.json").write_text(json.dumps({
            "pr": f"https://github.com/o/r/pull/{n}", "sha": sha, "assumptions": [], "open_risks": [],
            "criteria": [{"criterion": "works", "command": "true", "exit_code": 0 if passing else 1,
                          "output_tail": "", "pass": passing}],
            "review": [{"where": "a.txt:1", "why": "the change"}]}))

    def read(self, n, sha, **over):
        """Restate's last read of PR n at head sha, ready unless over says otherwise; GitHub's head is sha too."""
        url = f"https://github.com/o/r/pull/{n}"
        self.reads[n] = {"state": "OPEN", "number": n, "title": f"PR {n}", "url": url, "sha": sha, "base": "main",
                         "mergeable": "MERGEABLE", "review": "APPROVED", "ready": True, "flags": [], "threads": [],
                         "checks": {"rollup": "SUCCESS", "pass": 1, "failed": [], "pending": []},
                         "read_at": iso(30), **over}
        self.restate.rows = [{"service_name": "PR", "service_key": s["url"], "key": "last",
                              "value_utf8": json.dumps(s)} for s in self.reads.values()]
        (self.tmp / "heads" / str(n)).write_text(sha)

    def cos(self, *args, env=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env or self.env)

    def verdicts(self):
        """{task: its --dry-run line's verdict and why}."""
        r = self.cos("merge-verified", "--dry-run")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return {line.split()[1]: line.split(": ", 1)[1] for line in r.stdout.splitlines()}

    def log(self):
        return [json.loads(line) for line in (self.ledger / "events.jsonl").read_text().splitlines()]

    def merges(self):
        path = self.tmp / "gh.log"
        return [c for c in path.read_text().splitlines() if c.startswith("pr merge")] if path.exists() else []

    def test_a_merge_of_a_base_that_moved_cleanly_merges_at_the_new_head(self):
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(self.tmp / "a", 1)
        self.assertNotEqual(h2, self.head)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h2[:7]}"})
        self.assertEqual(self.merges(), [], "a dry run merges nothing")
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        url = "https://github.com/o/r/pull/1"
        self.assertEqual(r.stdout, f"cos-x a {url}: merged {url} at {h2[:7]} (squash)\n")
        self.assertEqual(self.merges(), [f"pr merge {url} --squash --match-head-commit {h2}"])
        text = f"cos merge-verified merged {url} at {h2[:7]} (squash) on the human's approval at {self.head[:7]}"
        said = [e for e in self.log() if e["kind"] == "say"]
        self.assertEqual([(e["task"], e["actor"], e["text"]) for e in said],
                         [("a", "merge-verified", f"standing-merged:3: {text}")])
        asks = {e["to"]: e for e in self.log() if e["kind"] == "ask"}
        self.assertEqual((asks["a"]["task"], asks["a"]["text"]), ("a", text))
        self.assertEqual((asks["human"]["task"], asks["human"]["text"], asks["human"]["key"]),
                         (None, text, "standing-merged:3"))
        # Merged once: the next run, its PR read still open, does nothing more.
        again = self.cos("merge-verified")
        self.assertEqual((again.returncode, again.stdout, again.stderr), (0, "", ""))
        self.assertEqual(len(self.merges()), 1)

    def test_a_merge_that_resolves_conflicts_in_the_conflicted_paths_alone_merges_and_names_them(self):
        self.base("a.txt", 1, "main's change")
        self.base("b.txt", 8, "main's other change")
        resolved = (self.tmp / "main/a.txt").read_text().replace("main's change", "both changes")
        h2 = self.merge_base(self.tmp / "a", 1, resolve={"a.txt": resolved})
        self.evidence("a", 1, h2)
        self.read(1, h2)
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn(f"merged https://github.com/o/r/pull/1 at {h2[:7]} (squash)", r.stdout)
        notice = next(e["text"] for e in self.log() if e["kind"] == "ask" and e["to"] == "human")
        self.assertRegex(notice, r"; conflicts resolved: a\.txt \(\+1 -\d+\)$")

    def test_an_evil_merge_that_changes_a_path_with_no_conflict_lapses(self):
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(self.tmp / "a", 1, also={"b.txt": (2, "slipped in")})
        self.evidence("a", 1, h2)
        self.read(1, h2)
        merge = self.git(self.tmp / "a", "rev-parse", "HEAD")[:7]
        self.assertEqual(self.verdicts(),
                         {"a": f"lapse: merge {merge} changes b.txt, which merging its parents does not"})

    def test_a_commit_of_the_leads_own_lapses_even_inside_a_series_of_merges_of_main(self):
        wt = self.tmp / "a"
        self.edit(wt, "a.txt", 5, "a later change")
        own = self.git(wt, "rev-parse", "HEAD")
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        self.assertEqual(self.verdicts(), {"a": f"lapse: its lead committed {own[:7]}"})

    def test_a_lapse_tells_the_human_once_and_ends_the_approval(self):
        wt = self.tmp / "a"
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        r = self.cos("merge-verified")
        url = "https://github.com/o/r/pull/1"
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, f"cos-x a {url}: lapsed {url} at {h2[:7]}: its lead committed {h2[:7]}\n", ""))
        human = [e for e in self.log() if e["kind"] == "ask"]
        self.assertEqual([(e["to"], e["key"], e["text"]) for e in human], [
            ("human", "standing-lapsed:3", f"{url}: your merge-when-verified approval at {self.head[:7]} lapsed at "
                                           f"{h2[:7]}: its lead committed {h2[:7]}; it is back in cos queue")])
        self.assertEqual(self.log()[-1]["text"], f"standing-lapsed:3: its lead committed {h2[:7]}")
        self.assertEqual(self.verdicts(), {}, "no live approval is left")
        self.assertEqual(self.merges(), [])
        # A new standing approval, at the new head, is live again.
        self.standing("a", h2)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h2[:7]}"})

    def test_evidence_failing_at_the_new_head_lapses_and_evidence_not_yet_there_waits(self):
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(self.tmp / "a", 1)
        self.read(1, h2)
        self.assertEqual(self.verdicts(), {"a": f"wait: no evidence at {h2[:7]} yet"})
        self.evidence("a", 1, h2, passing=False)
        self.assertEqual(self.verdicts(), {"a": f"lapse: cos evidence fails at {h2[:7]}: cos-evidence: a: fails: works "
                                                f"(exit 1): true"})

    def test_the_check_log_not_yet_written_waits_and_a_failed_one_lapses(self):
        self.append(kind="set", task="a", fields={"check": "make test"})
        self.assertEqual(self.verdicts(), {"a": f"wait: no check log at {self.head[:7]} yet"})
        log = self.tmp / "a/.cos/check" / f"{self.head}.log"
        log.parent.mkdir(parents=True)
        log.write_text("# command: make test\n# exit: 2 wall_seconds: 3\n")
        self.assertEqual(self.verdicts(), {"a": f"lapse: its check failed at {self.head[:7]} ({log})"})
        log.write_text("# command: make test\n# exit: 0 wall_seconds: 3\n")
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {self.head[:7]}"})

    def test_held_threads_changes_requested_or_closed_lapse(self):
        for over, why in (({"flags": ["review-threads"], "ready": False}, "a review opened threads or requested changes"),
                          ({"review": "CHANGES_REQUESTED", "ready": False},
                           "a review opened threads or requested changes"),
                          ({"state": "CLOSED"}, "its PR was closed")):
            with self.subTest(why):
                self.read(1, self.head, **over)
                self.assertEqual(self.verdicts(), {"a": f"lapse: {why}"})
        self.read(1, self.head)
        self.append(kind="set", task="a", fields={"held": self.head[:7]})
        self.assertEqual(self.verdicts(), {"a": f"lapse: its chief sent it back at {self.head[:7]} (held)"})

    def test_conflicting_unknown_pending_or_stale_waits(self):
        for over, why in (({"mergeable": "CONFLICTING", "ready": False, "flags": ["conflict"]},
                           "GitHub reads it CONFLICTING"),
                          ({"mergeable": "UNKNOWN", "ready": False}, "GitHub reads it UNKNOWN"),
                          ({"checks": {"rollup": "PENDING", "pass": 0, "failed": [], "pending": ["ci"]}, "ready": False},
                           "not ready: checks PENDING, review APPROVED"),
                          ({"read_at": iso(3600)}, "its PR read is stale (not read 1h)")):
            with self.subTest(why):
                self.read(1, self.head, **over)
                self.assertEqual(self.verdicts(), {"a": f"wait: {why}"})

    def test_a_head_past_the_last_read_waits_and_a_failed_fetch_waits_saying_so(self):
        wt = self.tmp / "a"
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(wt, 1)
        self.assertEqual(self.verdicts(), {"a": f"wait: its PR's head is {h2[:7]} now, past {self.head[:7]}, its last "
                                                "read"})
        self.git(wt, "remote", "set-url", "origin", str(self.tmp / "gone.git"))
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertRegex(r.stderr, r"^cos merge-verified: cos-x a https://github.com/o/r/pull/1: wait: git fetch "
                                   r"failed: .+\n$")
        self.assertEqual(self.merges(), [])

    def test_after_waits_until_the_first_pr_reads_merged_then_merges(self):
        second = self.task("b", 2, after="a")
        self.read(1, self.head, review="REVIEW_REQUIRED", ready=False)
        self.assertEqual(self.verdicts(), {"a": "wait: not ready: checks SUCCESS, review REVIEW_REQUIRED",
                                           "b": "wait: after a, whose PR has not merged"})
        self.read(1, self.head, state="MERGED")
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual(r.stdout, f"cos-x b https://github.com/o/r/pull/2: merged https://github.com/o/r/pull/2 at "
                                   f"{second[:7]} (squash)\n")
        self.assertEqual(self.merges(), [f"pr merge https://github.com/o/r/pull/2 --squash --match-head-commit {second}"])

    def test_auto_prints_only_what_it_did_and_a_failed_merge_waits(self):
        self.read(1, self.head, review="REVIEW_REQUIRED", ready=False)
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.read(1, self.head)
        (self.tmp / "merge-fails").touch()
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertIn("wait: https://github.com/o/r/pull/1 was not merged at", r.stderr)
        self.assertFalse([e for e in self.log() if e["kind"] in ("say", "ask")], "a failed merge records nothing")

    def test_only_a_standing_decision_is_an_approval(self):
        self.task("b", 2, approve=False)
        self.append(kind="set", task="b", fields={"standing": "true"})
        self.append(actor="human", kind="decision", by="human", via="terminal", task="b", item="cos-x:ready:b",
                    item_kind="ready", verdict="approve", reason="", sha=self.head)
        self.assertEqual(list(self.verdicts()), ["a"])

    def test_it_refuses_inside_an_agent_and_without_restate(self):
        for key in ("LEDGER_AS", "CLAUDECODE", "COS_ROLE"):
            r = self.cos("merge-verified", "--dry-run", env=dict(self.env, **{key: "x"}))
            self.assertEqual((r.returncode, r.stdout), (3, ""), key)
            self.assertIn(f"{key} is set", r.stderr)
        r = self.cos("merge-verified", env=dict(self.env, COS_RESTATE_ADMIN="http://127.0.0.1:9"))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("restate unreachable, nothing merged", r.stderr)
        self.assertEqual(self.merges(), [])


if __name__ == "__main__":
    unittest.main()
