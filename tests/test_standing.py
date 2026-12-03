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
PASSED = "# command: make test\n# exit: 0 wall_seconds: 3\n"  # cos check's log of a passing make test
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
        # ledger ask fails while ask-fails exists, ledger show <task> --json (a task's history, as cos queue and
        # cos merge-verified read it) while show-fails does, and cos evidence's ledger show --json <task> while
        # evidence-show-fails does.
        stub(bin_, "ledger", f'[ "$1" = ask ] && [ -e {t}/ask-fails ] && {{ echo "ask refused" >&2; exit 1; }}; '
                             f'[ "$1 $3" = "show --json" ] && [ -e {t}/show-fails ] && '
                             f'{{ echo "show refused" >&2; exit 1; }}; '
                             f'[ "$1 $2" = "show --json" ] && [ -e {t}/evidence-show-fails ] && '
                             f'{{ echo "show refused" >&2; exit 1; }}; '
                             f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        merge_method = '{"data":{"repository":{"viewerDefaultMergeMethod":"SQUASH"}}}'
        tip = '{"data":{"repository":{"pullRequest":{"baseRef":{"target":{"oid":"%s"}}}}}}'
        # gh api graphql: the merge method, a page of PR n's comments (codex/<n>, the page after cursor c
        # codex/<n>.<c>, else none; that file's .next takes its place once read; failing, its output printed, while
        # codex-fails exists), the live tip of a PR's base branch (origin.git's main now, else the answer in base
        # while it exists; failing, with HTTP 502 on stderr, while base-fails exists), else the merge's read of PR n
        # right before it (live/<n>; failing, its output printed, while live-fails exists). gh pr view: cos
        # evidence's head (the PR's live head, heads/<n>), which first appends the event in pending to the ledger, if
        # any (one written while cos evidence reads), and makes ledger show fail from then on if fail-show-next
        # exists, else the PR's state. gh pr merge: fails, printing merge-fails, while it exists.
        no_comments = ('{"data":{"repository":{"pullRequest":{"comments":{"pageInfo":{"hasNextPage":false},'
                       '"nodes":[]}}}}}')
        stub(bin_, "gh", f'echo "$*" >>{t}/gh.log; case "$1 $2" in "auth token") exit 1 ;; '
                         f'"api graphql") case "$*" in *viewerDefaultMergeMethod*) echo \'{merge_method}\' ;; '
                         f'*"comments(first:100"*) args="$*"; n=${{args##* n=}}; f={t}/codex/${{n%% *}}; '
                         f'case "$args" in *" c="*) c=${{args##* c=}}; f=$f.${{c%% *}} ;; esac; '
                         f'cat $f 2>/dev/null || echo \'{no_comments}\'; [ ! -e $f.next ] || mv $f.next $f; '
                         f'[ ! -e {t}/codex-fails ] ;; '
                         f'*"baseRef{{"*) [ ! -e {t}/base-fails ] || {{ echo "HTTP 502" >&2; exit 1; }}; '
                         f'cat {t}/base 2>/dev/null || '
                         f'printf \'{tip}\\n\' "$(git -C {t}/origin.git rev-parse main)" ;; '
                         f'*) args="$*"; n=${{args##* n=}}; cat {t}/live/${{n%% *}}; [ ! -e {t}/live-fails ] ;; '
                         f'esac ;; '
                         f'"pr view") n=${{3##*/}}; case "$*" in *headRefOid*) [ -e {t}/pending ] && '
                         f'{{ cat {t}/pending >>{t}/state/cos-x/events.jsonl; rm {t}/pending; }}; '
                         f'[ ! -e {t}/fail-show-next ] || mv {t}/fail-show-next {t}/show-fails; '
                         f'echo "$(cat {t}/heads/$n) $3" ;; '
                         f'*) [ -e {t}/merged-$n ] && echo MERGED || echo OPEN ;; esac ;; '
                         f'"pr merge") [ -e {t}/merge-fails ] && {{ cat {t}/merge-fails >&2; exit 1; }}; '
                         f'touch {t}/merged-${{3##*/}} ;; esac')
        stub(bin_, "rex-agents", "echo '{\"workers\": []}'")
        stub(bin_, "reason-network", 'case $1 in who) echo \'{"person":"me","sessions":[]}\' ;; esac')
        self.env = {k: v for k, v in os.environ.items() if k not in MARKERS}
        # tests/fixtures/bin's ps: a human's terminal runs it (FAKE_PS_TTY and FAKE_PS_AGENT say otherwise).
        self.env.update(PATH=f"{bin_}:{ROOT / 'tests/fixtures/bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"),
                        HOME=str(t / "home"),
                        XDG_STATE_HOME=str(t / "xdg"), REASON_NETWORK=str(bin_ / "reason-network"),
                        COS_RESTATE_ADMIN=restate, COS_RESTATE_INGRESS=restate, CLAUDE_CONFIG_DIR=str(t / "claude"),
                        COS_LEAD_CONFIG="", GIT_CONFIG_GLOBAL=str(t / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        (t / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n"
                                     "[init]\n\tdefaultBranch = main\n[advice]\n\tdetachedHead = false\n")
        (t / "heads").mkdir()
        (t / "live").mkdir()
        (t / "codex").mkdir()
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
        """Task name's worktree with one commit of its own on a.txt's first line, pushed as PR n's head; its check
        and evidence passing there, Restate's and GitHub's read of it ready, and the human's standing approval of it
        there."""
        wt = self.tmp / name
        self.git(self.tmp, "clone", "-q", "origin.git", name)
        (wt / ".git/info/exclude").write_text(".cos/\n")
        self.git(wt, "checkout", "-qb", f"feat-{name}")
        self.edit(wt, "a.txt", 1, f"{name}'s change")
        head = self.push(wt, n)
        fields = {"state": "active", "pr": f"https://github.com/o/r/pull/{n}", "worktree": str(wt),
                  "branch": f"feat-{name}", "evidence": str(self.tmp / f"evidence-{name}.json"), "check": "make test",
                  **({"after": after} if after else {})}
        self.append(kind="new", task=name, title=f"Task {name}", lead=name)
        self.append(kind="set", task=name, fields=fields)
        self.evidence(name, n, head)
        self.read(n, head)
        if approve:
            self.standing(name, head, n)
        return head

    def standing(self, name, sha, n):
        """The decision event `ledger decide <name> approve --kind ready --sha <sha> --pr <PR n> --base main
        --standing` writes."""
        return self.append(**self.decision(name, sha, "approve", standing=True, pr=f"https://github.com/o/r/pull/{n}",
                                           base="main"))

    def decision(self, name, sha, verdict, **e):
        return dict(actor="human", kind="decision", by="human", via="terminal", task=name, item=f"cos-x:ready:{name}",
                    item_kind="ready", verdict=verdict, reason="" if verdict == "approve" else "no", sha=sha, **e)

    def grant(self, repo="o/r", verdict="approve"):
        """The decision event `ledger decide - <verdict> --kind repo --id cos-x:repo:<repo> --standing-repo <repo>`
        writes; its seq."""
        return self.append(**dict(self.decision(None, "", verdict), item=f"cos-x:repo:{repo}", item_kind="repo",
                                  standing_repo=repo))

    def covered(self):
        """Task a's PR covered by the ledger's grant for o/r alone: its own standing approval (#3) lapsed; the
        grant's seq."""
        self.append(kind="say", task="a", text="standing-lapsed:3: its lead committed 9999999")
        return self.grant()

    def codex(self, n, sha, status="completed", unresolved=False, author="chatgpt-codex-connector", before=(),
              ago=0, page=None):
        """PR n's comments (codex/<page>, else codex/<n>): before, then Codex's review state comment (by author, last
        updated ago seconds ago) on its code review of sha, then a person's comment."""
        state = {"code_review": {"commit_sha": sha, "has_any_findings": unresolved,
                                 "has_unresolved_findings": unresolved, "status": status},
                 "security_review": {"commit_sha": None, "has_any_findings": None, "has_unresolved_findings": None,
                                     "status": None}}
        nodes = [*before, {"author": {"login": author}, "updatedAt": iso(ago),
                           "body": f"Codex Review\n\n<!-- codex-review-state:v1 {json.dumps(state)} -->\n"},
                 {"author": {"login": "rev"}, "updatedAt": iso(), "body": "thanks"}]
        self.comments(page or str(n), nodes)
        return nodes

    def comments(self, page, nodes, more=None, **over):
        """codex/<page>: a page of a PR's comments as gh api graphql answers, nodes, then more, the next page's
        cursor, if any; over adds to the answer."""
        (self.tmp / "codex" / page).write_text(json.dumps({**over, "data": {"repository": {"pullRequest": {"comments": {
            "pageInfo": {"hasNextPage": more is not None, "endCursor": more}, "nodes": nodes}}}}}))

    def pending(self, **e):
        """e, as the ledger would number it next, appended by gh's stub while cos evidence reads (judge, before the
        merge)."""
        seq = len((self.ledger / "events.jsonl").read_text().splitlines()) + 1
        (self.tmp / "pending").write_text(json.dumps({"seq": seq, "v": 3, "at": iso(), "actor": "driver", **e}) + "\n")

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

    def plumb(self, parents, files, tree=None):
        """A commit in main's repo of parents, its tree tree's (else the first parent's) with files ({path: text})
        set; plumbing alone, so a path need be no name this file system takes."""
        env = dict(self.env, GIT_INDEX_FILE=str(self.tmp / "plumb.index"))

        def git(*args, text=None):
            return subprocess.run(["git", "-C", str(self.main), *args], check=True, capture_output=True, env=env,
                                  input=text and text.encode()).stdout.decode().strip()
        git("read-tree", tree or parents[0])
        for path, text in files.items():
            git("update-index", "--add", "--cacheinfo", "100644", git("hash-object", "-w", "--stdin", text=text), path)
        return git("commit-tree", git("write-tree"), *(x for p in parents for x in ("-p", p)), "-m", "plumbed")

    def evidence(self, name, n, sha, passing=True):
        """Task name's evidence at sha, passing or not, and its check log there, passing."""
        (self.tmp / f"evidence-{name}.json").write_text(json.dumps({
            "pr": f"https://github.com/o/r/pull/{n}", "sha": sha, "assumptions": [], "open_risks": [],
            "criteria": [{"criterion": "works", "command": "true", "exit_code": 0 if passing else 1,
                          "output_tail": "", "pass": passing}],
            "review": [{"where": "a.txt:1", "why": "the change"}]}))
        self.check_log(name, sha).write_text(PASSED)

    def check_log(self, name, sha):
        """Where cos check writes task name's log at sha."""
        log = self.tmp / name / ".cos/check" / f"{sha}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        return log

    def read(self, n, sha, **over):
        """Restate's last read of PR n at head sha, its base origin's main now, ready unless over says otherwise;
        GitHub's head is sha too, and its read of the PR (live) open and ready there."""
        url = f"https://github.com/o/r/pull/{n}"
        self.reads[n] = {"state": "OPEN", "number": n, "title": f"PR {n}", "url": url, "sha": sha, "base": "main",
                         "base_sha": self.git(self.tmp / "origin.git", "rev-parse", "main"), "mergeable": "MERGEABLE",
                         "review": "APPROVED", "ready": True, "flags": [], "threads": [],
                         "checks": {"rollup": "SUCCESS", "pass": 1, "failed": [], "pending": []},
                         "read_at": iso(30), **over}
        self.restate.rows = [{"service_name": "PR", "service_key": s["url"], "key": "last",
                              "value_utf8": json.dumps(s)} for s in self.reads.values()]
        (self.tmp / "heads" / str(n)).write_text(sha)
        self.live(n, sha)

    def live(self, n, sha, errors=None, **over):
        """GitHub's answer to the merge's read of PR n right before it (its recheck): open, ready, at head sha, unless
        over says otherwise, and holding errors, if any."""
        pr = {"state": "OPEN", "number": n, "url": f"https://github.com/o/r/pull/{n}", "headRefOid": sha,
              "baseRefName": "main", "mergeable": "MERGEABLE", "reviewDecision": "APPROVED",
              "reviewThreads": {"nodes": []},
              "commits": {"nodes": [{"commit": {"committedDate": iso(60), "statusCheckRollup": {
                  "state": "SUCCESS", "contexts": {"nodes": []}}}}]}, **over}
        (self.tmp / "live" / str(n)).write_text(json.dumps({**({"errors": errors} if errors else {}),
                                                            "data": {"repository": {"pullRequest": pr}}}))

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

    def waits(self):
        """The texts of cos merge-verified's notes of what it waits on, oldest first."""
        return [e["text"] for e in self.log() if e["kind"] == "say" and e["text"].startswith("standing-waits:")]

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
        self.assertRegex(notice, r"; conflicts resolved: a\.txt \(\+1 -1\)$")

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
        # The ask first, then the note that ends the approval: it never ends untold.
        self.assertEqual([e["kind"] for e in self.log()[-2:]], ["ask", "say"])
        self.assertEqual(self.log()[-1]["text"], f"standing-lapsed:3: its lead committed {h2[:7]}")
        # Told once: the next run finds no live approval and writes nothing.
        before = len(self.log())
        again = self.cos("merge-verified")
        self.assertEqual((again.returncode, again.stdout, again.stderr, len(self.log())), (0, "", "", before))
        self.assertEqual(self.verdicts(), {}, "no live approval is left")
        self.assertEqual(self.merges(), [])
        # A new standing approval, at the new head, is live again.
        self.standing("a", h2, 1)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h2[:7]}"})

    def test_a_lapse_whose_ask_fails_ends_nothing_and_the_next_run_asks_then_ends_it(self):
        wt = self.tmp / "a"
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        (self.tmp / "ask-fails").touch()
        r = self.cos("merge-verified")
        url, why = "https://github.com/o/r/pull/1", f"its lead committed {h2[:7]}"
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(r.stderr.splitlines(), [
            "cos: ledger ask - --to human failed: ask refused",
            f"cos merge-verified: cos-x a {url}: wait: ledger ask failed, so nothing lapsed: the next run asks again"])
        self.assertFalse([e for e in self.log()
                          if e["kind"] == "ask" or e.get("text", "").startswith("standing-lapsed:")])
        self.assertEqual(self.verdicts(), {"a": f"lapse: {why}"}, "untold, the approval stays live")
        (self.tmp / "ask-fails").unlink()
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x a {url}: lapsed {url} at {h2[:7]}: {why}\n",
                                                              ""))
        self.assertEqual([e["key"] for e in self.log() if e["kind"] == "ask"], ["standing-lapsed:3"])
        self.assertEqual(self.log()[-1]["text"], f"standing-lapsed:3: {why}")
        self.assertEqual(self.verdicts(), {}, "the PR is back in cos queue")

    def test_a_later_reject_of_the_approved_item_alone_ends_the_approval(self):
        # The human's reject of another of the task's items, an ask, leaves it live.
        self.append(**dict(self.decision("a", "", "reject"), item="cos-x:ask:#9", item_kind="ask"))
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {self.head[:7]}"})
        self.append(**self.decision("a", self.head, "reject"))
        self.assertEqual(self.verdicts(), {})
        # A standing approval after it is live.
        self.standing("a", self.head, 1)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {self.head[:7]}"})

    def test_an_approval_of_another_pr_lapses(self):
        # The task now names PR 2, at the head approved, with its checks and evidence passing.
        self.append(kind="set", task="a", fields={"pr": "https://github.com/o/r/pull/2"})
        self.evidence("a", 2, self.head)
        self.read(2, self.head)
        self.assertEqual(self.verdicts(),
                         {"a": "lapse: the human approved https://github.com/o/r/pull/1, not this one"})

    def test_a_merge_of_anything_but_the_base_lapses(self):
        wt, main = self.tmp / "a", self.main
        # main merges a side branch, resolving b.txt's conflict; other, never in main, merges the same two commits
        # its own way: no commit of its own, and its change stays in the path that conflicts.
        self.git(main, "checkout", "-qb", "side")
        self.edit(main, "b.txt", 5, "side's change")
        self.git(main, "checkout", "-q", "main")
        self.edit(main, "b.txt", 5, "main's change")
        self.git(main, "branch", "other")
        for branch, text in (("main", "both changes"), ("other", "slipped in")):
            self.git(main, "checkout", "-q", branch)
            subprocess.run(["git", "-C", str(main), "merge", "-q", "side"], capture_output=True, env=self.env)
            (main / "b.txt").write_text("".join(f"{text}\n" if i == 5 else f"b.txt line {i}\n" for i in range(1, 9)))
            self.git(main, "add", "b.txt")
            self.git(main, "commit", "-q", "--no-edit")
        self.git(main, "push", "-q", "origin", "main", "other")
        self.git(main, "checkout", "-q", "main")
        self.git(wt, "fetch", "-q", "origin", "other", "main")
        # The PR merges other; then the PR merged into main's tip, so its first parent is main's, not the PR's.
        for where, merge in (("feat-a", "origin/other"), ("origin/main", "feat-a")):
            with self.subTest(merge):
                self.git(wt, "checkout", "-q", "--detach", where)
                self.git(wt, "merge", "-q", "--no-ff", "--no-edit", merge)
                h2 = self.push(wt, 1)
                self.evidence("a", 1, h2)
                self.read(1, h2)
                self.assertEqual(self.verdicts(), {"a": f"lapse: merge {h2[:7]} merges something other than main"})

    def test_a_merge_that_moves_a_submodule_with_no_conflict_lapses_whatever_the_leads_config(self):
        wt = self.tmp / "a"
        # main gains a submodule, at its first commit; the lead's merge of main also moves it, to the lead's head.
        first = self.git(self.main, "rev-list", "--max-parents=0", "HEAD")
        self.git(self.main, "update-index", "--add", "--cacheinfo", f"160000,{first},sub")
        self.git(self.main, "commit", "-qm", "sub")
        self.git(self.main, "push", "-q", "origin", "main")
        self.git(wt, "fetch", "-q", "origin", "main")
        subprocess.run(["git", "-C", str(wt), "merge", "-q", "--no-commit", "--no-ff", "origin/main"],
                       capture_output=True, env=self.env)
        self.git(wt, "update-index", "--cacheinfo", f"160000,{self.head},sub")
        self.git(wt, "commit", "-q", "--no-edit")
        h2 = self.push(wt, 1)
        self.git(wt, "config", "diff.ignoreSubmodules", "all")
        self.evidence("a", 1, h2)
        self.read(1, h2)
        self.assertEqual(self.verdicts(),
                         {"a": f"lapse: merge {h2[:7]} changes sub, which merging its parents does not"})

    def test_paths_compare_as_bytes_so_a_cr_hides_no_change_and_a_byte_not_utf8_ends_no_sweep(self):
        # main gains p<LF>, p<CR> and q<0xff>; a's lead changes p<LF>, b's q<0xff>, then main both. a's merge of
        # main resolves p<LF> and also changes p<CR>, which neither side changed (read as text, a CR is a newline);
        # b's resolves q<0xff>, no UTF-8.
        self.task("b", 2, approve=False)
        x = self.plumb([self.git(self.main, "rev-parse", "HEAD")], {b"p\n": "x\n", b"p\r": "x\n", b"q\xff": "x\n"})
        ha, hb = self.plumb([x], {b"p\n": "a\n"}), self.plumb([x], {b"q\xff": "b\n"})
        m = self.plumb([x], {b"p\n": "main\n", b"q\xff": "main\n"})
        ha2 = self.plumb([ha, m], {b"p\n": "both\n", b"p\r": "slipped in\n"}, tree=m)
        hb2 = self.plumb([hb, m], {b"q\xff": "both\n"}, tree=m)
        self.git(self.main, "push", "-qf", "origin", f"{m}:refs/heads/main", f"{ha2}:refs/pull/1/head",
                 f"{hb2}:refs/pull/2/head")
        seq = {}
        for name, n, h, h2 in (("a", 1, ha, ha2), ("b", 2, hb, hb2)):
            seq[name] = self.standing(name, h, n)
            self.evidence(name, n, h2)
            self.read(n, h2)
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        url = "https://github.com/o/r/pull/2"
        self.assertEqual({e["task"]: e["text"] for e in self.log() if e["kind"] == "say"}, {
            "a": f"standing-lapsed:{seq['a']}: merge {ha2[:7]} changes p\r, which merging its parents does not",
            "b": f"standing-merged:{seq['b']}: cos merge-verified merged {url} at {hb2[:7]} (squash) on the human's "
                 f"approval at {hb[:7]}; conflicts resolved: q� (+1 -1)"})
        self.assertEqual(self.merges(), [f"pr merge {url} --squash --match-head-commit {hb2}"])

    def test_it_reads_the_pr_into_its_own_refs_and_leaves_the_leads_fetch_head_and_origin_alone(self):
        wt = self.tmp / "a"
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(wt, 1)
        self.base("b.txt", 2, "main's next change")  # past the lead's origin/main
        self.evidence("a", 1, h2)
        self.read(1, h2)
        (wt / ".git/FETCH_HEAD").unlink()
        origin = self.git(wt, "rev-parse", "origin/main")
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h2[:7]}"})
        self.assertFalse((wt / ".git/FETCH_HEAD").exists())
        self.assertEqual(self.git(wt, "rev-parse", "origin/main"), origin)
        self.assertEqual(self.git(wt, "rev-parse", "refs/cos/verify/1/head", "refs/cos/verify/1/base").split(),
                         [h2, self.git(self.main, "rev-parse", "HEAD")])

    def test_a_base_fetched_from_origin_that_is_not_githubs_live_tip_waits(self):
        # The lead points its origin at a copy of GitHub's repo whose main also holds its own commit, which GitHub's
        # main does not: subtracted as the base, that commit would hide.
        wt, base = self.tmp / "a", self.git(self.main, "rev-parse", "HEAD")
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        self.git(self.tmp, "clone", "-q", "--mirror", "origin.git", "liar.git")
        self.git(wt, "remote", "set-url", "origin", str(self.tmp / "liar.git"))
        self.git(wt, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(self.verdicts(), {"a": f"wait: the base fetched from origin is not GitHub's main "
                                                f"({h2[:7]}, not {base[:7]})"})
        self.assertEqual(self.merges(), [])

    def test_a_chained_pr_merges_after_the_first_though_its_base_oid_predates_that_merge(self):
        # GitHub moves a PR's baseRefOid only when the PR itself is updated: once a's PR merges, b's read, Restate's
        # as GitHub's, still names main from before.
        second, url2 = self.task("b", 2, after="a"), "https://github.com/o/r/pull/2"
        self.base("b.txt", 8, "a's PR, squashed")
        self.read(1, self.head, state="MERGED")
        self.assertNotEqual(self.reads[2]["base_sha"], self.git(self.main, "rev-parse", "HEAD"))
        self.assertEqual(self.verdicts(), {"b": f"merge: verified at {second[:7]}"})
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x b {url2}: merged {url2} at {second[:7]} "
                                                                 "(squash)\n", ""))

    def test_a_base_tip_github_cannot_read_waits(self):
        url, h = "https://github.com/o/r/pull/1", self.head[:7]
        why, deleted = "GitHub's main could not be read", '{"data":{"repository":{"pullRequest":{"baseRef":null}}}}'
        # gh fails; GitHub reads the PR with no base branch.
        for fail, text, said in (("base-fails", "", f"{why}: HTTP 502"),
                                 ("base", deleted, f"{why}: its answer holds no branch tip")):
            with self.subTest(said):
                (self.tmp / fail).write_text(text)
                r = self.cos("merge-verified")
                self.assertEqual((r.returncode, r.stdout, r.stderr),
                                 (0, "", f"cos merge-verified: cos-x a {url}: wait: {said}\n"))
                (self.tmp / fail).unlink()
        self.assertEqual(self.merges(), [])
        # Noted without gh's own words.
        self.assertEqual(self.waits(), [f"standing-waits:3@{h}: {why}",
                                        f"standing-waits:3@{h}: {why}: its answer holds no branch tip"])
        self.assertEqual(self.cos("merge-verified").stdout, f"cos-x a {url}: merged {url} at {h} (squash)\n")

    def test_no_check_lapses_and_a_check_log_that_is_not_utf8_ends_no_sweep(self):
        second = self.task("b", 2)
        command, footer = PASSED.encode().splitlines(keepends=True)
        self.check_log("a", self.head).write_bytes(command + b"\xff\xfe not utf-8\n" + footer)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {self.head[:7]}",
                                           "b": f"merge: verified at {second[:7]}"})
        self.append(kind="set", task="a", fields={"check": ""})
        self.assertEqual(self.verdicts()["a"], "lapse: no check configured, so nothing verifies it")

    def test_the_merge_waits_when_its_task_approval_or_pr_changed_since_it_was_judged(self):
        url = "https://github.com/o/r/pull/1"
        # Written while cos evidence reads: the chief's held=, then the human's reject.
        for e, why in (({"kind": "set", "task": "a", "fields": {"held": self.head}},
                        "its task changed since it was judged"),
                       (self.decision("a", self.head, "reject"),
                        "its standing approval changed since it was judged")):
            with self.subTest(why):
                self.pending(**e)
                r = self.cos("merge-verified")
                self.assertEqual((r.returncode, r.stdout, r.stderr),
                                 (0, "", f"cos merge-verified: cos-x a {url}: wait: not merged: {why}\n"))
                self.append(kind="set", task="a", fields={"held": ""})
                self.standing("a", self.head, 1)
        # GitHub, read again: the head moved since Restate's read.
        self.live(1, self.head, headRefOid="f" * 40)
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, "", f"cos merge-verified: cos-x a {url}: wait: not merged: GitHub reads it OPEN at "
                                 f"fffffff, ready\n"))
        self.assertEqual(self.merges(), [])
        self.live(1, self.head)
        self.assertEqual(self.cos("merge-verified").stdout,
                         f"cos-x a {url}: merged {url} at {self.head[:7]} (squash)\n")

    def test_the_last_github_read_lapses_it_on_another_base_open_threads_or_changes_requested(self):
        url, base = "https://github.com/o/r/pull/1", "its PR's base is release, not main, which the human approved"
        thread = {"nodes": [{"id": "t1", "isResolved": False, "path": "a.txt", "line": 1,
                             "comments": {"nodes": [{"author": {"login": "rev"}, "body": "why?", "url": "u"}]}}]}
        for over, why in (({"baseRefName": "release"}, base),
                          ({"reviewThreads": thread}, "a review opened threads or requested changes"),
                          ({"reviewDecision": "CHANGES_REQUESTED"}, "a review opened threads or requested changes")):
            with self.subTest(why):
                self.live(1, self.head, **over)
                r = self.cos("merge-verified")
                self.assertEqual((r.returncode, r.stdout, r.stderr),
                                 (0, f"cos-x a {url}: lapsed {url} at {self.head[:7]}: {why}\n", ""))
                self.assertEqual(self.verdicts(), {}, "no live approval is left")
                self.standing("a", self.head, 1)
        self.assertEqual(self.merges(), [])

    def test_the_last_github_read_waits_when_gh_fails_or_its_answer_holds_errors(self):
        url = "https://github.com/o/r/pull/1"
        # GitHub could not read the review threads, yet the rest of its answer, at the head and green, came; or gh
        # failed with a whole answer printed.
        for why, fail in (("errors", lambda: self.live(1, self.head, errors=[{"message": "timeout"}],
                                                       reviewThreads=None)),
                          ("gh failed", lambda: (self.tmp / "live-fails").touch())):
            with self.subTest(why):
                self.live(1, self.head)
                fail()
                r = self.cos("merge-verified")
                self.assertEqual((r.returncode, r.stdout), (0, ""))
                self.assertRegex(r.stderr, rf"^cos merge-verified: cos-x a {url}: wait: not merged: GitHub could not "
                                           r"be read: .+\n$")
                (self.tmp / "live-fails").unlink(missing_ok=True)
        self.assertEqual(self.merges(), [])
        self.live(1, self.head)
        self.assertEqual(self.cos("merge-verified").stdout, f"cos-x a {url}: merged {url} at {self.head[:7]} (squash)\n")

    def test_a_pr_with_no_checks_that_restate_reads_ready_merges(self):
        # Restate counts a PR with no checks green two minutes after it first read its head with none
        # (no_checks_since); GitHub, read again right before the merge, reads none too.
        url = "https://github.com/o/r/pull/1"
        self.read(1, self.head, checks={"rollup": "NONE", "pass": 0, "failed": [], "pending": []},
                  no_checks_since=iso(600))
        self.live(1, self.head, commits={"nodes": [{"commit": {"committedDate": iso(60), "statusCheckRollup": None}}]})
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, f"cos-x a {url}: merged {url} at {self.head[:7]} (squash)\n", ""))

    def test_it_runs_for_the_human_at_a_terminal_or_for_cos_serve_alone(self):
        self.read(1, self.head, review="REVIEW_REQUIRED", ready=False)
        waits = "cos-x a https://github.com/o/r/pull/1: wait: not ready: checks SUCCESS, review REVIEW_REQUIRED\n"
        no_tty, agent = dict(self.env, FAKE_PS_TTY="??"), dict(self.env, FAKE_PS_AGENT="claude")
        for args, env, want in (((), no_tty, "it has no terminal"), (("--auto",), agent, "claude (pid 4194305) runs it")):
            with self.subTest(args=args, env=want):
                r = self.cos("merge-verified", *args, env=env)
                self.assertEqual((r.returncode, r.stdout), (3, ""))
                self.assertIn(f"only cos serve or the human runs it, and {want}; nothing merged", r.stderr)
        # A dry run writes nothing, so an agent may run it; cos serve's run has no terminal.
        for env in (no_tty, agent, dict(self.env, LEDGER_AS="lead")):
            self.assertEqual(self.cos("merge-verified", "--dry-run", env=env).stdout, waits)
        self.assertEqual(self.cos("merge-verified", "--auto", "--dry-run", env=no_tty).stdout, waits)
        r = self.cos("merge-verified", "--auto", env=no_tty)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_evidence_failing_at_the_new_head_lapses_and_evidence_not_yet_there_waits(self):
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(self.tmp / "a", 1)
        self.read(1, h2)
        self.check_log("a", h2).write_text(PASSED)
        self.assertEqual(self.verdicts(), {"a": f"wait: no evidence at {h2[:7]} yet"})
        self.evidence("a", 1, h2, passing=False)
        self.assertEqual(self.verdicts(), {"a": f"lapse: cos evidence fails at {h2[:7]}: cos-evidence: a: fails: works "
                                                f"(exit 1): true"})

    def test_cos_evidence_that_cannot_read_the_open_task_waits(self):
        url = "https://github.com/o/r/pull/1"
        (self.tmp / "evidence-show-fails").touch()
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, "", f"cos merge-verified: cos-x a {url}: wait: cos evidence could not read the PR or the "
                                 "task: cos-evidence: a: no open task\n"))
        # Nothing lapses: what it waits on is noted, without cos evidence's own words.
        self.assertEqual([e["text"] for e in self.log() if e["kind"] in ("say", "ask")],
                         [f"standing-waits:3@{self.head[:7]}: cos evidence could not read the PR or the task"])
        self.assertEqual(self.merges(), [])

    def test_the_check_log_not_yet_written_waits_and_a_failed_one_lapses(self):
        log = self.check_log("a", self.head)
        log.unlink()
        self.assertEqual(self.verdicts(), {"a": f"wait: no check log at {self.head[:7]} yet"})
        log.write_text("# command: make test\n# exit: 2 wall_seconds: 3\n")
        self.assertEqual(self.verdicts(), {"a": f"lapse: its check failed at {self.head[:7]} ({log})"})
        log.write_text(PASSED)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {self.head[:7]}"})

    def test_held_threads_changes_requested_another_base_or_closed_lapse(self):
        for over, why in (({"flags": ["review-threads"], "ready": False}, "a review opened threads or requested changes"),
                          ({"review": "CHANGES_REQUESTED", "ready": False},
                           "a review opened threads or requested changes"),
                          ({"base": "release"}, "its PR's base is release, not main, which the human approved"),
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
                          ({"read_at": "2026-01-02T03:04:05Z"}, "its PR read is stale (read at 2026-01-02T03:04:05Z)")):
            with self.subTest(why):
                self.read(1, self.head, **over)
                self.assertEqual(self.verdicts(), {"a": f"wait: {why}"})

    def test_what_it_waits_on_is_noted_once_until_it_changes_and_never_by_a_dry_run(self):
        url, h = "https://github.com/o/r/pull/1", self.head[:7]
        self.read(1, self.head, checks={"rollup": "PENDING", "pass": 0, "failed": [], "pending": ["ci"]}, ready=False)
        self.assertEqual(self.verdicts(), {"a": "wait: not ready: checks PENDING, review APPROVED"})
        self.assertEqual(self.waits(), [], "a dry run notes nothing")
        for _ in range(2):
            r = self.cos("merge-verified", "--auto")
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(self.waits(), [f"standing-waits:3@{h}: not ready: checks PENDING, review APPROVED"])
        # A failed fetch: printed whole each run, noted once by what failed, since git's own words change from run
        # to run.
        self.git(self.tmp / "a", "remote", "set-url", "origin", str(self.tmp / "gone.git"))
        for _ in range(2):
            r = self.cos("merge-verified", "--auto")
            self.assertEqual((r.returncode, r.stdout), (0, ""))
            self.assertRegex(r.stderr, rf"^cos merge-verified: cos-x a {url}: wait: git fetch failed: .+\n$")
        self.assertEqual(self.waits()[1:], [f"standing-waits:3@{h}: git fetch failed"])
        # A stale read: noted by when it was read, which holds while it stays stale.
        self.read(1, self.head, read_at="2026-01-02T03:04:05Z")
        for _ in range(2):
            self.assertEqual(self.cos("merge-verified", "--auto").returncode, 0)
        self.assertEqual(self.waits()[2:],
                         [f"standing-waits:3@{h}: its PR read is stale (read at 2026-01-02T03:04:05Z)"])
        self.assertEqual([e for e in self.log() if e["kind"] == "ask"], [], "a wait asks no one")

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
        errors, printed = ("head commit does not match", "GraphQL: Base branch was modified (mergePullRequest)"), []
        for error in errors:
            (self.tmp / "merge-fails").write_text(f"{error}\n")
            r = self.cos("merge-verified", "--auto")
            self.assertEqual((r.returncode, r.stdout), (0, ""))
            printed.append(r.stderr)
        # A failed merge records no merge: only what each run waited on, noted once without gh's own words, which
        # each run prints.
        h = self.head[:7]
        self.assertEqual([e["text"] for e in self.log() if e["kind"] in ("say", "ask")], [
            f"standing-waits:3@{h}: not ready: checks SUCCESS, review REVIEW_REQUIRED",
            f"standing-waits:3@{h}: not merged: the merge failed"])
        for error, stderr in zip(errors, printed):
            self.assertIn(f"wait: not merged: the merge failed: {error}", stderr)

    def test_only_a_standing_decision_is_an_approval(self):
        self.task("b", 2, approve=False)
        self.append(kind="set", task="b", fields={"standing": "true"})
        self.append(actor="human", kind="decision", by="human", via="terminal", task="b", item="cos-x:ready:b",
                    item_kind="ready", verdict="approve", reason="", sha=self.head)
        self.assertEqual(list(self.verdicts()), ["a"])

    def test_it_refuses_inside_an_agent_and_without_restate(self):
        for key in ("LEDGER_AS", "CLAUDECODE", "COS_ROLE"):
            r = self.cos("merge-verified", env=dict(self.env, **{key: "x"}))
            self.assertEqual((r.returncode, r.stdout), (3, ""), key)
            self.assertIn(f"{key} is set", r.stderr)
        r = self.cos("merge-verified", env=dict(self.env, COS_RESTATE_ADMIN="http://127.0.0.1:9"))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("restate unreachable, nothing merged", r.stderr)
        self.assertEqual(self.merges(), [])

    def test_a_pr_its_repos_grant_covers_merges_at_the_head_codex_reviewed_clean(self):
        seq, url, h = self.covered(), "https://github.com/o/r/pull/1", self.head[:7]
        # The newest review state comment of Codex's decides: an older one, or one a person wrote, does not.
        older = self.codex(1, "f" * 40, unresolved=True, ago=600)[:1]
        self.codex(1, self.head, before=older)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h}, Codex-clean at {h}"})
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x a {url}: merged {url} at {h} (squash)\n", ""))
        self.assertEqual(self.merges(), [f"pr merge {url} --squash --match-head-commit {self.head}"])
        said = f"cos merge-verified merged {url} at {h} (squash) on"
        self.assertEqual([(e["task"], e["text"]) for e in self.log() if e["kind"] == "say"][-1:],
                         [("a", f"standing-merged:{seq}:#1: {said} the human's standing approval for o/r")])
        asks = {e["to"]: e for e in self.log() if e["kind"] == "ask"}
        self.assertEqual((asks["a"]["text"], asks["a"]["key"]),
                         (f"{said} the human's standing approval for o/r", f"standing-merged:{seq}:#1:lead"))
        self.assertEqual((asks["human"]["text"], asks["human"]["key"]),
                         (f"{said} your standing approval for o/r", f"standing-merged:{seq}:#1"))
        again = self.cos("merge-verified")
        self.assertEqual((again.returncode, again.stdout, again.stderr), (0, "", ""))
        self.assertEqual(len(self.merges()), 1)
        # The task's next PR, under the same grant, is judged afresh and merges, its notices keyed by it.
        url2 = "https://github.com/o/r/pull/2"
        self.append(kind="set", task="a", fields={"pr": url2})
        self.evidence("a", 2, self.head)
        self.read(2, self.head)
        self.codex(2, self.head)
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x a {url2}: merged {url2} at {h} (squash)\n",
                                                              ""))
        self.assertEqual([e["key"] for e in self.log() if e["kind"] == "ask"][-2:],
                         [f"standing-merged:{seq}:#2:lead", f"standing-merged:{seq}:#2"])

    def test_merge_every_merges_the_pr_on_its_own_approval_then_the_tasks_next_pr_on_the_grant(self):
        # The chief's Merge every records the PR's standing approval (#3), then the repo's grant.
        seq, url, url2 = self.grant(), "https://github.com/o/r/pull/1", "https://github.com/o/r/pull/2"
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, f"cos-x a {url}: merged {url} at {self.head[:7]} (squash)\n", ""))
        # Its merge ends the PR's own approval: the task's next PR is the grant's.
        self.read(1, self.head, state="MERGED")
        wt = self.tmp / "a"
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 2)
        self.append(kind="set", task="a", fields={"pr": url2})
        self.evidence("a", 2, h2)
        self.read(2, h2)
        self.codex(2, h2)
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x a {url2}: merged {url2} at {h2[:7]} (squash)\n",
                                                              ""))
        self.assertEqual([e["text"].split(": ", 1)[0] for e in self.log() if e["kind"] == "say"],
                         ["standing-merged:3", f"standing-merged:{seq}:#2"])

    def test_a_covered_pr_merges_on_the_codex_comment_github_updated_last_reading_every_page(self):
        self.covered()
        url, h = "https://github.com/o/r/pull/1", self.head[:7]
        # Codex edits its one review state comment in place: the comment updated last decides, not the one made last.
        edited = self.codex(1, self.head)[:1]
        self.codex(1, "f" * 40, unresolved=True, ago=600, before=edited)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h}, Codex-clean at {h}"})
        # Past 100 comments, none of them Codex's: the next page holds it.
        self.comments("1", [{"author": {"login": "rev"}, "updatedAt": iso(), "body": "ping"}] * 100, more="p2")
        self.codex(1, self.head, page="1.p2")
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h}, Codex-clean at {h}"})
        # A clean one on the first page, and on the next a newer one at the same head with unresolved findings: the
        # newer decides.
        self.comments("1", self.codex(1, self.head, ago=600), more="p2")
        self.codex(1, self.head, unresolved=True, page="1.p2")
        self.assertEqual(self.verdicts(), {"a": f"wait: Codex has unresolved findings at {h}"})
        # A next page GitHub cannot read waits, whatever the first holds.
        self.comments("1.p2", [], errors=[{"message": "timeout"}])
        r = self.cos("merge-verified", "--dry-run")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertRegex(r.stderr, rf"^cos merge-verified: cos-x a {url}: wait: Codex's review state could not be "
                                   r"read: .+\n$")
        self.assertEqual(self.merges(), [])

    def test_a_covered_pr_waits_when_github_fails_or_errs_reading_codexs_comments(self):
        self.covered()
        url = "https://github.com/o/r/pull/1"
        nodes = self.codex(1, self.head)
        for why, fail in (("gh failed", lambda: (self.tmp / "codex-fails").touch()),
                          ("a GraphQL error", lambda: self.comments("1", nodes, errors=[{"message": "timeout"}]))):
            with self.subTest(why):
                fail()
                r = self.cos("merge-verified", "--dry-run")
                self.assertEqual((r.returncode, r.stdout), (0, ""))
                self.assertRegex(r.stderr, rf"^cos merge-verified: cos-x a {url}: wait: Codex's review state could "
                                           r"not be read: .+\n$")
                (self.tmp / "codex-fails").unlink(missing_ok=True)
        self.assertEqual(self.merges(), [])

    def test_a_covered_pr_whose_codex_review_or_the_humans_verdict_changes_before_the_merge_waits(self):
        self.covered()
        url, h = "https://github.com/o/r/pull/1", self.head[:7]
        # Codex reads clean when judged, then holds findings at the same head when read again right before the merge.
        self.codex(1, self.head)
        self.codex(1, self.head, unresolved=True, page="1.next")
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, "", f"cos merge-verified: cos-x a {url}: wait: not merged: Codex has unresolved findings "
                                 f"at {h}\n"))
        # The human sends it back at its head while cos evidence reads: the merge waits, and so does the next run.
        self.codex(1, self.head)
        self.pending(**self.decision("a", self.head, "reject"))
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, "", f"cos merge-verified: cos-x a {url}: wait: not merged: the human sent it back at "
                                 f"{h}\n"))
        self.assertEqual(self.verdicts(), {"a": f"wait: the human sent it back at {h}"})
        self.assertEqual(self.merges(), [])

    def test_a_covered_pr_waits_while_its_tasks_history_cannot_be_read(self):
        url = "https://github.com/o/r/pull/1"
        # a's own standing approval and the grant both live: the lead's commit lapses the first, which wins.
        self.grant()
        wt = self.tmp / "a"
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        self.codex(1, h2)
        (self.tmp / "show-fails").touch()
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, "", f"cos merge-verified: cos-x a {url}: wait: its task's history could not be read\n"))
        (self.tmp / "show-fails").unlink()
        self.assertEqual(self.verdicts(), {"a": f"lapse: its lead committed {h2[:7]}"})
        # Covered by the grant alone, its history unreadable once cos evidence has read: the merge waits.
        self.append(kind="say", task="a", text="standing-lapsed:3: its lead committed 9999999")
        (self.tmp / "fail-show-next").touch()
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, "", f"cos merge-verified: cos-x a {url}: wait: not merged: its task's history could not "
                                 "be read\n"))
        self.assertEqual(self.merges(), [])
        self.assertEqual([e["text"] for e in self.log() if e["kind"] in ("say", "ask") and e["seq"] > 5],
                         [f"standing-waits:4:#1@{h2[:7]}: not merged: its task's history could not be read"])

    def test_a_covered_pr_merges_clean_merges_of_the_base_into_what_codex_reviewed_but_no_conflict_resolution(self):
        self.covered()
        self.codex(1, self.head)
        wt, url, c = self.tmp / "a", "https://github.com/o/r/pull/1", self.head[:7]
        self.base("b.txt", 8, "main's change")
        h2 = self.merge_base(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h2[:7]}, Codex-clean at {c}"})
        # main then changes a.txt's first line too: the lead's merge resolves that conflict, in the conflicted path
        # alone, and that resolution is code Codex never reviewed.
        self.base("a.txt", 1, "main's change")
        resolved = (self.tmp / "main/a.txt").read_text().replace("main's change", "both changes")
        h3 = self.merge_base(wt, 1, resolve={"a.txt": resolved})
        self.evidence("a", 1, h3)
        self.read(1, h3)
        self.assertEqual(self.verdicts(), {"a": f"wait: Codex has not reviewed {h3[:7]} (it reviewed {c}, and merge "
                                                f"{h3[:7]} resolves a conflict in a.txt)"})
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, f"cos-x a {url}: asked its lead for a Codex review of {h3[:7]}\n", ""))
        self.assertEqual(self.merges(), [])
        # The human's standing approval at the head Codex reviewed merges that same head: its rule takes a
        # resolution that stays in the conflicted paths.
        self.standing("a", self.head, 1)
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x a {url}: merged {url} at {h3[:7]} (squash)\n",
                                                              ""))
        notice = [e["text"] for e in self.log() if e["kind"] == "ask" and e["to"] == "human"][-1]
        self.assertRegex(notice, rf"on the human's approval at {c}; conflicts resolved: a\.txt \(\+1 -1\)$")

    def test_a_covered_pr_codex_has_not_reviewed_waits_and_tells_its_lead_once_per_head(self):
        self.covered()
        self.codex(1, self.head)
        wt, url = self.tmp / "a", "https://github.com/o/r/pull/1"
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        why = f"Codex has not reviewed {h2[:7]} (it reviewed {self.head[:7]}, and its lead committed {h2[:7]})"
        self.assertEqual(self.verdicts(), {"a": f"wait: {why}"})
        self.assertEqual([e for e in self.log() if e["kind"] == "ask"], [], "a dry run tells no one")
        for _ in range(2):
            r = self.cos("merge-verified", "--auto")
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            asks = [e for e in self.log() if e["kind"] == "ask"]
            self.assertEqual([(e["task"], e["to"], e["key"]) for e in asks],
                             [("a", "a", f"codex-unreviewed:a:#1:{h2[:7]}")])
            # Answered or not, the lead is told once at this head.
            subprocess.run(["ledger", "answer", str(asks[0]["seq"]), "done", "--as", "a"], env=dict(
                self.env, LEDGER_DIR=str(self.ledger)), capture_output=True)
        self.assertIn(f"but {why}: comment \"@codex review\" on your PR", asks[0]["text"])
        self.assertEqual(self.merges(), [])
        # No review state comment of Codex's at all, or one a person wrote: its lead is told too, at the next head.
        self.edit(wt, "a.txt", 6, "another change")
        h3 = self.push(wt, 1)
        self.evidence("a", 1, h3)
        self.read(1, h3)
        self.codex(1, h3, author="rev")
        self.assertEqual(self.verdicts(),
                         {"a": f"wait: Codex has not reviewed {h3[:7]} (no code review of Codex's on its PR)"})
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, f"cos-x a {url}: asked its lead for a Codex review of {h3[:7]}\n", ""))
        self.assertEqual(self.merges(), [])

    def test_a_covered_pr_whose_head_codex_did_not_review_asks_for_a_review_whatever_the_older_reviews_state(self):
        self.covered()
        wt, url = self.tmp / "a", "https://github.com/o/r/pull/1"
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        why = f"Codex has not reviewed {h2[:7]} (it reviewed {self.head[:7]}, and its lead committed {h2[:7]})"
        for status in ("failed", "in_progress"):
            with self.subTest(status):
                self.codex(1, self.head, status=status)
                self.assertEqual(self.verdicts(), {"a": f"wait: {why}"})
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, f"cos-x a {url}: asked its lead for a Codex review of {h2[:7]}\n", ""))
        self.assertEqual([e["key"] for e in self.log() if e["kind"] == "ask"], [f"codex-unreviewed:a:#1:{h2[:7]}"])

    def test_a_covered_pr_codex_has_not_reviewed_asks_again_for_the_tasks_next_pr_at_the_same_head(self):
        self.covered()
        url, url2, h = "https://github.com/o/r/pull/1", "https://github.com/o/r/pull/2", self.head[:7]
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x a {url}: asked its lead for a Codex review "
                                                                 f"of {h}\n", ""))
        # The task's next PR, at the same head: Codex has reviewed that PR no more than the first.
        self.append(kind="set", task="a", fields={"pr": url2})
        self.evidence("a", 2, self.head)
        self.read(2, self.head)
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"cos-x a {url2}: asked its lead for a Codex review "
                                                                 f"of {h}\n", ""))
        self.assertEqual([e["key"] for e in self.log() if e["kind"] == "ask"],
                         [f"codex-unreviewed:a:#1:{h}", f"codex-unreviewed:a:#2:{h}"])
        self.assertEqual(self.merges(), [])

    def test_a_covered_pr_waits_where_a_standing_approval_would_lapse_and_tells_the_human_once(self):
        seq = self.covered()
        self.codex(1, self.head)
        h = self.head[:7]
        for over, why in (({"flags": ["review-threads"], "ready": False}, "a review opened threads or requested changes"),
                          ({"review": "CHANGES_REQUESTED", "ready": False},
                           "a review opened threads or requested changes"),
                          ({"mergeable": "CONFLICTING", "ready": False, "flags": ["conflict"]},
                           "GitHub reads it CONFLICTING")):
            with self.subTest(why):
                self.read(1, self.head, **over)
                self.assertEqual(self.verdicts(), {"a": f"wait: {why}"})
        self.read(1, self.head)
        for codex, why in (({"unresolved": True}, f"Codex has unresolved findings at {h}"),
                           ({"status": "in_progress"}, "Codex's review is in_progress")):
            with self.subTest(why):
                self.codex(1, self.head, **codex)
                self.assertEqual(self.verdicts(), {"a": f"wait: {why}"})
        self.codex(1, self.head)
        log = self.check_log("a", self.head)
        log.write_text("# command: make test\n# exit: 2 wall_seconds: 3\n")
        self.assertEqual(self.verdicts(), {"a": f"wait: its check failed at {h} ({log})"})
        log.write_text(PASSED)
        self.evidence("a", 1, self.head, passing=False)
        self.assertEqual(self.verdicts(), {"a": f"wait: cos evidence fails at {h}: cos-evidence: a: fails: works "
                                                f"(exit 1): true"})
        self.evidence("a", 1, self.head)
        self.append(kind="set", task="a", fields={"held": h})
        self.assertEqual(self.verdicts(), {"a": f"wait: its chief sent it back at {h} (held)"})
        self.append(kind="set", task="a", fields={"held": ""})
        # b, after a, waits until a's PR merges.
        second = self.task("b", 2, after="a", approve=False)
        self.codex(2, second)
        self.read(1, self.head, review="REVIEW_REQUIRED", ready=False)
        self.assertEqual(self.verdicts(), {"a": "wait: not ready: checks SUCCESS, review REVIEW_REQUIRED",
                                           "b": "wait: after a, whose PR has not merged"})
        self.read(1, self.head, flags=["review-threads"], ready=False)
        url, threads = "https://github.com/o/r/pull/1", "a review opened threads or requested changes"
        before = len(self.log())
        for _ in range(2):
            r = self.cos("merge-verified")
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            self.assertEqual(r.stdout.splitlines(), [
                f"cos-x a {url}: wait: {threads}",
                "cos-x b https://github.com/o/r/pull/2: wait: after a, whose PR has not merged"])
        # Nothing lapses. What would lapse a standing approval asks the human, once, then is noted; a plain wait is
        # noted alone.
        told = [(e["kind"], e.get("to"), e.get("key"), e["text"]) for e in self.log()[before:]]
        self.assertEqual(told, [
            ("ask", "human", f"standing-waits:{seq}:#1@{h}",
             f"{url}: your standing approval for o/r waits at {h}: {threads}; cos queue lists it as merging when "
             "verified until that changes"),
            ("say", None, None, f"standing-asked:standing-waits:{seq}:#1@{h}"),
            ("say", None, None, f"standing-waits:{seq}:#1@{h}: {threads}"),
            ("say", None, None, f"standing-waits:{seq}:#2@{second[:7]}: after a, whose PR has not merged")])
        # Codex's review runs: a plain wait. Then GitHub, read again right before the merge, reads open threads: the
        # same would-be lapse, noted again, its ask still open, so the human is asked no more.
        self.read(1, self.head)
        self.codex(1, self.head, status="in_progress")
        self.assertEqual(self.cos("merge-verified", "--auto").returncode, 0)
        self.codex(1, self.head)
        thread = {"nodes": [{"id": "t1", "isResolved": False, "path": "a.txt", "line": 1,
                             "comments": {"nodes": [{"author": {"login": "rev"}, "body": "why?", "url": "u"}]}}]}
        self.live(1, self.head, reviewThreads=thread)
        r = self.cos("merge-verified", "--auto")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(self.waits()[-2:], [f"standing-waits:{seq}:#1@{h}: Codex's review is in_progress",
                                             f"standing-waits:{seq}:#1@{h}: {threads}"])
        self.assertEqual([e["key"] for e in self.log() if e["kind"] == "ask"], [f"standing-waits:{seq}:#1@{h}"])
        self.assertFalse([e for e in self.log() if e["kind"] == "say" and e["text"].startswith(
            ("standing-lapsed:", "standing-merged:")) and e["seq"] > before])
        self.assertEqual(self.merges(), [])

    def test_a_covered_pr_asks_the_human_once_per_head_though_its_wait_flaps_and_each_ask_is_answered(self):
        seq, h = self.covered(), self.head[:7]
        threads = "a review opened threads or requested changes"
        for _ in range(3):
            self.read(1, self.head, flags=["review-threads"], ready=False)
            self.codex(1, self.head)
            self.assertEqual(self.cos("merge-verified", "--auto").returncode, 0)
            answered = {e["item"] for e in self.log() if e["kind"] == "answer"}
            for e in self.log():
                if e["kind"] == "ask" and e["seq"] not in answered:
                    self.append(kind="answer", item=e["seq"], task=e["task"], text="seen", actor="human")
            self.read(1, self.head)
            self.codex(1, self.head, status="in_progress")
            self.assertEqual(self.cos("merge-verified", "--auto").returncode, 0)
        # Each change of what it waits on is noted, but the human is asked once at this head.
        self.assertEqual(self.waits(), [f"standing-waits:{seq}:#1@{h}: {why}"
                                        for why in [threads, "Codex's review is in_progress"] * 3])
        self.assertEqual([e["key"] for e in self.log() if e["kind"] == "ask"], [f"standing-waits:{seq}:#1@{h}"])
        # Task-less, so cos decide tells the chief the human's answer, not a lead that asked nothing.
        self.assertEqual([e.get("task") for e in self.log() if e["kind"] == "ask"], [None])

    def test_a_grant_withdrawn_changed_or_for_another_repo_covers_nothing_and_a_standing_approval_wins(self):
        url = "https://github.com/o/r/pull/1"
        self.grant()
        self.codex(1, self.head)
        wt = self.tmp / "a"
        self.edit(wt, "a.txt", 5, "a later change")
        h2 = self.push(wt, 1)
        self.evidence("a", 1, h2)
        self.read(1, h2)
        # a's own standing approval is live: its rules decide, so the lead's commit lapses it.
        self.assertEqual(self.verdicts(), {"a": f"lapse: its lead committed {h2[:7]}"})
        self.append(kind="say", task="a", text="standing-lapsed:3: gone")
        self.codex(1, h2)
        self.assertEqual(self.verdicts(), {"a": f"merge: verified at {h2[:7]}, Codex-clean at {h2[:7]}"})
        # The human's withdrawal, written while cos evidence reads, holds the merge back.
        self.pending(**dict(self.decision(None, "", "reject"), item="cos-x:repo:o/r", item_kind="repo",
                            standing_repo="o/r"))
        r = self.cos("merge-verified")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", f"cos merge-verified: cos-x a {url}: wait: not "
                                                                     "merged: its standing approval changed since it "
                                                                     "was judged\n"))
        self.assertEqual(self.verdicts(), {})
        r = self.cos("decide", "--standing-repo", "o/r")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.verdicts()), ["a"])
        r = self.cos("decide", "--standing-repo", "o/r", "--off", "--reason", "enough")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.verdicts(), {})
        self.grant("o/other")
        self.assertEqual(self.verdicts(), {})
        # A grant recorded under another ledger's id, as an older build allowed, covers nothing here.
        self.append(**dict(self.decision(None, "", "approve"), item="staging:repo:o/r", item_kind="repo",
                           standing_repo="o/r"))
        self.assertEqual(self.verdicts(), {})
        self.assertEqual(self.merges(), [])

    def test_covers_says_from_git_alone_whether_a_head_adds_only_clean_merges_of_the_base_to_a_commit(self):
        # A lead's shell: agent markers, no terminal, no restate-server, no ledger.
        lead = dict(self.env, CLAUDECODE="1", LEDGER_AS="a", COS_ROLE="lead", FAKE_PS_TTY="??",
                    COS_RESTATE_ADMIN="http://127.0.0.1:9", LEDGER_DIR="/nonexistent/x")
        wt, c = self.tmp / "a", self.head

        def covers(*args):
            r = self.cos("merge-verified", "--covers", *args, env=lead)
            return r.returncode, r.stdout, r.stderr

        def no(head, why):
            self.assertEqual(covers(str(wt), "origin/main", c, head),
                             (1, "", f"cos merge-verified --covers: {c[:7]} does not cover {head[:7]}: {why}\n"))
        self.assertEqual(covers(str(wt), "origin/main", c, c), (0, "", ""))
        self.base("b.txt", 8, "main's change")
        clean = self.merge_base(wt, 1)
        self.assertEqual(covers(str(wt), "origin/main", c[:7], clean), (0, "", ""))
        self.assertEqual(covers(str(wt), self.git(self.main, "rev-parse", "HEAD"), c, "HEAD"), (0, "", ""))
        # The evil merge: it also changes a path with no conflict.
        self.base("b.txt", 7, "main's next change")
        evil = self.merge_base(wt, 1, also={"b.txt": (2, "slipped in")})
        no(evil, f"merge {evil[:7]} changes b.txt, which merging its parents does not")
        # A resolution in the conflicted path alone, and a commit of the lead's own, cover nothing either.
        self.git(wt, "checkout", "-q", "-B", "feat-a", clean)
        self.base("a.txt", 1, "main's change")
        resolved = (self.tmp / "main/a.txt").read_text().replace("main's change", "both changes")
        resolution = self.merge_base(wt, 1, resolve={"a.txt": resolved})
        no(resolution, f"merge {resolution[:7]} resolves a conflict in a.txt")
        self.edit(wt, "a.txt", 5, "a later change")
        own = self.git(wt, "rev-parse", "HEAD")
        no(own, f"its lead committed {own[:7]}")
        # A replace ref in the lead's repo that dresses its own commit as a clean merge of the base changes nothing.
        fake = self.git(wt, "commit-tree", self.git(wt, "merge-tree", "--write-tree", clean, f"{clean}^2"),
                        "-p", clean, "-p", f"{clean}^2", "-m", "Merge main")
        self.git(wt, "replace", own, fake)
        no(own, f"its lead committed {own[:7]}")
        self.git(wt, "replace", "-d", own)
        # A commit the repo does not hold, as Codex's review of a head force-pushed away.
        r = self.cos("merge-verified", "--covers", str(wt), "origin/main", "f" * 40, clean, env=lead)
        self.assertEqual((r.returncode, r.stderr), (1, f"cos merge-verified --covers: fffffff does not cover "
                                                       f"{clean[:7]}: fffffff is not in {clean[:7]}: its branch was "
                                                       "rewritten\n"))
        # A base or head git cannot read, no worktree, or bad usage: 2.
        for args in ((str(wt), "no-such-ref", c, clean), (str(wt), "origin/main", c, "no-such-ref"),
                     (str(self.tmp / "gone"), "origin/main", c, clean), (str(wt), "origin/main", c)):
            with self.subTest(args=args):
                code, out, err = covers(*args)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.strip(), args)
        self.assertEqual(self.merges(), [])

    def test_cos_decide_standing_repo_refuses_inside_an_agent(self):
        before = len(self.log())
        r = self.cos("decide", "--standing-repo", "o/r", env=dict(self.env, CLAUDECODE="1"))
        self.assertEqual(r.returncode, 3)
        self.assertIn("only the human decides, and CLAUDECODE is set", r.stderr)
        self.assertEqual(len(self.log()), before)


if __name__ == "__main__":
    unittest.main()
