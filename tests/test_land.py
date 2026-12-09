"""Covers cos land (cos/bin/land.py) against a bare scratch remote enrolled by a file:// URL; tests/test_land.md maps
each case to the done criteria, the guarantee table and the review findings of land-minimal.md."""
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LAND = ROOT / "cos/bin/land.py"
KEY = "0xjgv/cos"
LEDGER = "cos-cos"
# What aims git at another repo, index, object store or namespace than the one a fixture's command names.
SELECTORS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
             "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES")


def git_env(env, config):
    """env without SELECTORS and every GIT_CONFIG* variable, then with config, a file of the fixture's, as git's global
    config, no system config and git limited to file:// remotes: a land fixture's git acts on its temp dir alone,
    whatever the caller's environment names (a hook's GIT_DIR, say) or its home's config holds (an origin pushurl)."""
    return {**{k: v for k, v in env.items() if k not in SELECTORS and not k.startswith("GIT_CONFIG")},
            "GIT_ALLOW_PROTOCOL": "file", "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"}


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


class Land(unittest.TestCase):
    """A bare remote whose main holds one commit B, a clone of it to make branches in, a state root holding the land
    ledger and a machine.json naming this machine the orchestrator with the remote enrolled; ledger is the worktree's
    own, gh and reason-network are stubs, and ps the fixture's, so ledger decide takes the human's approval."""

    CHECK = "true"

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp(prefix="cos land "))
        self.addCleanup(shutil.rmtree, t, True)
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        # gh pr list --head <branch> --limit <n>: prs-<branch>.json's first n rows, else none; it fails while gh-fails
        # exists.
        stub(bin_, "gh", f'echo "$*" >>"{t}/gh.log"; [ "$1 $2" = "auth token" ] && exit 1; '
                         f'[ -e "{t}/gh-fails" ] && {{ echo "gh: offline" >&2; exit 1; }}; '
                         f'b=; n=; while [ $# -gt 0 ]; do case $1 in --head) b=$2 ;; --limit) n=$2 ;; esac; shift; done; '
                         f'[ -e "{t}/prs-$b.json" ] || {{ echo "[]"; exit 0; }}; {sys.executable} -c "import json, sys; '
                         f'print(json.dumps(json.load(open(sys.argv[1]))[:int(sys.argv[2])]))" "{t}/prs-$b.json" "$n"')
        # A pop-up logs its text, then the ledger's last event as it stands while the pop-up goes.
        stub(bin_, "reason-network", f'case $1 in who) echo \'{{"person": "me", "sessions": []}}\' ;; '
                                     f'send) [ -e "{t}/send-fails" ] && exit 1; echo "$4" >>"{t}/sent"; '
                                     f'tail -n 1 "{t}/state/{LEDGER}/events.jsonl" >>"{t}/sent-after" ;; esac')
        # git as itself, but for a push while before-push exists: that script runs first, once, as another session
        # moving the remote between the lander's last read and its push.
        stub(bin_, "git", f'for a; do [ "$a" = push ] && [ -e "{t}/before-push" ] && {{ mv "{t}/before-push" '
                          f'"{t}/before-push.ran"; sh "{t}/before-push.ran"; }}; done; exec {shutil.which("git")} "$@"')
        self.env = git_env({k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID", "GH_TOKEN", "GITHUB_TOKEN", "COS_LAND_KILL_AT")}, t / "gitconfig")
        self.env.update(PATH=f"{bin_}:{ROOT / 'tests/fixtures/bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"),
                        COS_GH_BIN=str(bin_ / "gh"), HOME=str(t / "home"), REASON_NETWORK=str(bin_ / "reason-network"),
                        COS_RESTATE_INGRESS="http://127.0.0.1:9", COS_RESTATE_ADMIN="http://127.0.0.1:9")
        (t / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n"
                                     "[init]\n\tdefaultBranch = main\n[advice]\n\tdetachedHead = false\n")
        (t / "home").mkdir()
        self.remote = t / "remote.git"
        self.git(t, "init", "-q", "--bare", str(self.remote))
        self.git(self.remote, "config", "receive.denyDeleteCurrent", "ignore")
        self.work = t / "work"
        self.git(t, "clone", "-q", str(self.remote), str(self.work))
        self.commit({"a.txt": "a\n"}, "B")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/main")
        self.ledger_dir = t / "state" / LEDGER
        self.ledger_dir.mkdir(parents=True)
        self.url = f"file://{self.remote}"
        self.enroll()

    def git(self, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args], env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, files, message="change"):
        for name, text in files.items():
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_text(text)
        self.git(self.work, "add", "-A")
        self.git(self.work, "commit", "-qm", message)
        return self.git(self.work, "rev-parse", "HEAD")

    def branch(self, name, files, start="origin/main"):
        """The head of branch name, files committed on start, pushed to the remote."""
        self.git(self.work, "fetch", "-q", "origin")
        self.git(self.work, "checkout", "-q", "-B", name, start)
        sha = self.commit(files, name)
        self.git(self.work, "push", "-q", "-f", "origin", f"HEAD:refs/heads/{name}")
        return sha

    def main(self):
        return subprocess.run(["git", "--git-dir", str(self.remote), "rev-parse", "-q", "--verify", "refs/heads/main"],
                              env=self.env, capture_output=True, text=True).stdout.strip()

    def parents(self, sha, repo=None):
        return self.git(repo or self.remote, "rev-list", "--no-walk", "--parents", sha).split()[1:]

    def enroll(self, check=None, **machine):
        entry = {"remote": self.url, "default": "main", "check": check or self.CHECK, "ledger": str(self.ledger_dir)}
        m = {"reason": "mini", "person": "p", "orchestrator": "p", "land_repos": {KEY: entry}}
        m.update(machine)
        (self.tmp / "state/machine.json").write_text(json.dumps({k: v for k, v in m.items() if v is not None}))

    def ledger(self, *args, human=False, ok=True):
        env = dict(self.env, LEDGER_DIR=str(self.ledger_dir))
        if not human:
            env["LEDGER_AS"] = "chief"
        done = subprocess.run(["ledger", *args], env=env, capture_output=True, text=True)
        if ok:
            self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def key(self, task, branch=None, base="main", repo=KEY, ledger=LEDGER):
        return f"https://github.com/{repo}/compare/{base}...{branch or task}#{ledger}/{task}"

    def task(self, name, state="review", **fields):
        self.ledger("new", name, f"Task {name}")
        self.ledger("set", name, "state=active")
        pairs = [f"{k}={v}" for k, v in {"pr": self.key(name), **fields}.items()]
        self.ledger("set", name, f"state={state}", *pairs)

    def approve(self, task, sha, pr=None):
        """The human's approval of task's ready item at sha; its seq, q."""
        done = self.ledger("decide", task, "approve", "--id", f"{LEDGER}:ready:{task}", "--kind", "ready", "--sha", sha,
                           "--pr", pr or self.key(task), "--json", human=True)
        return json.loads(done.stdout)["seq"]

    def change(self, name, files=None, **fields):
        """Task name in review on branch name, approved at its head: (head, q)."""
        sha = self.branch(name, files or {f"{name}.txt": f"{name}'s change\n"})
        self.task(name, **fields)
        return sha, self.approve(name, sha)

    def fields(self, task):
        return json.loads(self.ledger("show", task, "--json").stdout)["fields"]

    def events(self):
        return (self.ledger_dir / "events.jsonl").read_text().splitlines()

    def sent(self):
        path = self.tmp / "sent"
        return path.read_text().splitlines() if path.exists() else []

    def land(self, *args, env=None, timeout=300, **extra):
        return subprocess.run([str(LAND), *args], env=dict(env or self.env, **extra), cwd=self.tmp,
                              capture_output=True, text=True, timeout=timeout)

    def passed(self, **extra):
        done = self.land("--pass", **extra)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def after_ls_remote(self, script):
        """Run shell script once, as another session, right after the next pass's first git ls-remote."""
        (self.tmp / "after-ls-remote").write_text(script)
        stub(self.tmp / "bin", "git", f'for a; do [ "$a" = ls-remote ] && [ -e "{self.tmp}/after-ls-remote" ] && {{ '
                                      f'{shutil.which("git")} "$@"; rc=$?; mv "{self.tmp}/after-ls-remote" '
                                      f'"{self.tmp}/ran"; sh "{self.tmp}/ran"; exit $rc; }}; done; '
                                      f'exec {shutil.which("git")} "$@"')

    def record(self, sha):
        """The lander's record of its check at L sha, before any retry."""
        return json.loads((self.home() / "checks/0" / f"{sha}.json").read_text())

    def home(self):
        return self.tmp / "state/land/0xjgv-cos"


def script(test, name, body):
    """A check or hook script in the test's dir, run as `sh <path>`."""
    path = test.tmp / name
    path.write_text(body)
    return f'sh "{path}"'


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Landing(Land):
    def test_an_approved_head_lands_as_l_onto_b_checked_then_recorded_then_popped_up(self):
        base = self.main()
        head, q = self.change("feat")
        # The remote logs, as each push lands, whether the check's record is there and how many land_ fields the
        # ledger holds; the pop-up stub logs the ledger's last event as the pop-up goes.
        hook = self.remote / "hooks/post-receive"
        hook.write_text(f'#!/bin/sh\nread old new ref\necho "$ref record=$(test -e "{self.home()}/checks/0/$new.json"'
                        f' && echo yes || echo no) lands=$(grep -c land_ "{self.ledger_dir}/events.jsonl")" '
                        f'>>"{self.tmp}/pushes"\n')
        hook.chmod(0o755)
        self.passed()
        landed = self.main()
        self.assertEqual(self.parents(landed), [base, head])
        self.assertEqual((self.tmp / "pushes").read_text(), "refs/heads/main record=yes lands=0\n")
        r = self.record(landed)
        self.assertEqual((r["sha"], r["base"], r["verdict"], r["command"]), (landed, base, "pass", "true"))
        f = self.fields("feat")
        self.assertEqual(f[f"land_{q}"], f"landed {head} {base} {landed} #0")
        last = json.loads((self.tmp / "sent-after").read_text())
        self.assertEqual(last["fields"], {f"land_{q}": f[f"land_{q}"]}, "the outcome is written before its pop-up")
        self.assertEqual(f[f"told_{q}"], f[f"land_{q}"])
        self.assertEqual(self.sent(), [f"cos land: {LEDGER}/feat, your approval #{q} of {head[:7]}: landed on main "
                                       f"as {landed[:7]}"])
        message = self.git(self.remote, "log", "-1", "--format=%an <%ae>|%cn|%B", landed)
        self.assertEqual(message.strip(), f"cos land <cos-land@localhost>|cos land|Task feat\n\nLand-Task: {LEDGER}/feat"
                                          f"\nLand-Decision: {q}\nLand-Head: {head}")

    def test_ls_message_takes_the_title_as_of_the_approval_and_the_task_id_once_it_was_cleared(self):
        head = self.branch("feat", {"f.txt": "f\n"})
        self.task("feat")
        self.ledger("set", "feat", "title=")
        self.approve("feat", head)
        self.ledger("set", "feat", "title=Set after the approval")
        self.passed()
        self.assertEqual(self.git(self.remote, "log", "-1", "--format=%s", self.main()), "feat")

    def test_a_second_pass_lands_nothing_more_and_a_revert_of_l_leaves_it_landed(self):
        head, q = self.change("feat")
        self.passed()
        landed, told = self.main(), self.fields("feat")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat"), len(self.sent())), (landed, told, 1))
        self.git(self.work, "fetch", "-q", "origin")
        self.git(self.work, "checkout", "-q", "-B", "main", "origin/main")
        self.git(self.work, "revert", "-m", "1", "--no-edit", landed)
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/main")
        reverted = self.main()
        self.passed()
        self.assertEqual((self.main(), self.fields("feat"), len(self.sent())), (reverted, told, 1))

    def test_with_no_valid_entry_or_off_the_orchestrator_a_pass_refuses_and_pushes_nothing(self):
        base = self.main()
        self.change("feat")
        before = self.events()
        for setup, why in ((lambda: self.enroll(land_repos=None), "machine.json enrolls no repo (land_repos)"),
                           (lambda: self.enroll(land_repos={"o/r": {}}), "machine.json enrolls no repo (land_repos)"),
                           (lambda: self.enroll(land_repos={KEY: {"remote": self.url, "default": "main"}}),
                            "machine.json enrolls no repo (land_repos)"),
                           (lambda: self.enroll(orchestrator="q"), "a pass runs on the orchestrator alone")):
            with self.subTest(why=why):
                setup()
                done = self.land("--pass")
                self.assertEqual((done.returncode, done.stderr), (2, f"cos land: {why}\n"))
        self.assertEqual((self.main(), self.events(), self.sent()), (base, before, []))
        self.assertFalse(self.home().joinpath("repo.git").exists())

    def test_cos_land_wakes_the_loop_and_prints_each_candidates_state_and_does_nothing_else(self):
        held, qh = self.change("held")
        self.ledger("set", "held", f"held={held[:7]}")
        idle, qi = self.change("idle", state="active")
        self.assertIn("waits", self.passed())
        self.enroll(check=f'touch "{self.tmp}/checked"')
        head, q = self.change("ready")
        base, before = self.main(), self.events()
        done = self.land()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.splitlines(), [
            f"held #{qh} {held[:7]}: waits: held at {held[:7]}",
            f"idle #{qi} {idle[:7]}: waits: the task is active, not in review",
            f"ready #{q} {head[:7]}: lands at the next pass, unless GitHub shows a pull request for its branch"])
        self.assertTrue((self.tmp / "state/land/wake").exists())
        self.assertEqual((self.main(), self.events(), (self.tmp / "checked").exists()), (base, before, False))

    def test_cos_land_calls_each_state_unknown_until_a_pass_fetches_the_remotes_main(self):
        head, q = self.change("feat", state="active")
        unknown = f"feat #{q} {head[:7]}: unknown until the next pass fetches main\n"
        self.assertEqual(self.land().stdout, unknown, "no clone yet")
        self.passed()
        # Another session merges the head into main: a main tip the clone lacks, which holds the head.
        self.git(self.work, "fetch", "-q", "origin")
        self.git(self.work, "checkout", "-q", "-B", "main", "origin/main")
        self.git(self.work, "merge", "-q", "--no-ff", "-m", "M", head)
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/main")
        done = self.land()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, unknown, ""))
        self.passed()
        self.assertEqual(self.land().stdout, f"feat #{q} {head[:7]}: landed {head} #0\n")

    def test_the_check_runs_in_a_fresh_checkout_of_l_in_its_own_group_without_tokens(self):
        self.enroll(check=script(self, "check.sh", f'pwd >"{self.tmp}/pwd"; env >"{self.tmp}/env"; '
                                                   f'echo "$$ $(ps -o pgid= -p $$)" >"{self.tmp}/group"; '
                                                   f'git rev-parse HEAD >"{self.tmp}/at"; read x && echo "$x" '
                                                   f'>"{self.tmp}/stdin"; true\n'))
        self.change("feat")
        self.passed(GH_TOKEN="t1", GITHUB_TOKEN="t2", SSH_AUTH_SOCK="/s", GIT_ASKPASS="/a", KEEP_ME="1")
        env = dict(line.split("=", 1) for line in (self.tmp / "env").read_text().splitlines() if "=" in line)
        self.assertFalse({"GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK", "GIT_ASKPASS"} & set(env))
        self.assertEqual(env["KEEP_ME"], "1")
        pwd = Path((self.tmp / "pwd").read_text().strip())
        self.assertEqual(pwd.parent, (self.home() / "work").resolve())
        self.assertFalse(pwd.exists(), "its checkout goes once the check ends")
        pid, group = (self.tmp / "group").read_text().split()
        self.assertEqual(pid, group)
        self.assertEqual((self.tmp / "at").read_text().strip(), self.main())
        self.assertFalse((self.tmp / "stdin").exists(), "stdin is /dev/null")

    def test_a_check_that_fails_or_runs_past_its_bound_is_failed_check_and_lands_nothing(self):
        base = self.main()
        for check, minutes, token in (("exit 3", "30", "exit-3"), ("sleep 30", "0.02", "timeout")):
            with self.subTest(token=token):
                self.enroll(check=check)
                name = token.replace("-", "")
                head, q = self.change(name)
                self.passed(COS_LAND_CHECK_MIN=minutes)
                value = self.fields(name)[f"land_{q}"]
                outcome, h, b, built, tried = value.split()
                self.assertEqual((outcome, h, b, self.parents(built, self.home() / "repo.git"), tried),
                                 (f"failed:check:{token}", head, base, [base, head], "#0"))
                self.assertEqual(self.main(), base)
                self.assertTrue(self.sent()[-1].endswith(f"not landed: the check failed at {built[:7]} ({token}); "
                                                         f"`cos land --retry {name}` runs it again"), self.sent())

    def test_a_check_that_exits_0_but_leaves_l_altered_is_failed_check_altered_and_lands_nothing(self):
        base = self.main()
        for name, check in (("moved", "git checkout -q --detach HEAD^"), ("edited", "echo x >a.txt")):
            with self.subTest(name=name):
                self.enroll(check=check)
                head, q = self.change(name)
                self.passed()
                outcome, h, b, built, tried = self.fields(name)[f"land_{q}"].split()
                self.assertEqual((outcome, h, b, tried, self.main()), ("failed:check:altered", head, base, "#0", base))
                self.assertTrue(self.sent()[-1].endswith(f"not landed: the check failed at {built[:7]} (altered); "
                                                         f"`cos land --retry {name}` runs it again"), self.sent())

    def test_a_failed_check_whose_outcome_write_failed_is_written_by_the_next_pass_with_no_rerun(self):
        base = self.main()
        self.enroll(check=f'echo ran >>"{self.tmp}/checks"; exit 1')
        head, q = self.change("feat")
        # The pass's first ledger set, the outcome's, fails once.
        shutil.copy(self.tmp / "bin/ledger", self.tmp / "ledger.real")
        stub(self.tmp / "bin", "ledger", f'[ "$1" = set ] && rm "{self.tmp}/set-fails" 2>/dev/null && '
                                         f'{{ echo "ledger: down" >&2; exit 1; }}; exec "{self.tmp}/ledger.real" "$@"')
        (self.tmp / "set-fails").touch()
        self.assertIn(f"cos land: feat: land_{q} not written: ledger: down\n", self.passed())
        self.assertNotIn(f"land_{q}", self.fields("feat"))
        self.passed()
        outcome, h, b, built, tried = self.fields("feat")[f"land_{q}"].split()
        self.assertEqual((outcome, h, b, tried, self.main()), ("failed:check:exit-1", head, base, "#0", base))
        self.assertEqual((self.tmp / "checks").read_text(), "ran\n", "the check ran once")
        self.assertFalse((self.tmp / "state/verify").exists(), "cos verify's store holds nothing the lander wrote")

    def test_a_check_bound_that_is_no_finite_positive_number_stops_the_pass_before_any_decision(self):
        base = self.main()
        self.enroll(check=f'touch "{self.tmp}/checked"')
        self.change("feat")
        before = self.events()
        for bound in ("nan", "inf", "1e400", "1e307", "0", "-1", "soon"):
            with self.subTest(bound=bound):
                done = self.land("--pass", COS_LAND_CHECK_MIN=bound)
                self.assertEqual((done.returncode, done.stdout),
                                 (1, f"cos land: stopped: COS_LAND_CHECK_MIN is {bound}, not a positive number of "
                                     "minutes whose seconds are finite\n"))
        self.assertEqual((self.main(), self.events(), self.sent(), (self.tmp / "checked").exists()),
                         (base, before, [], False))

    def test_a_head_that_conflicts_with_main_is_failed_conflict_naming_its_paths(self):
        base = self.branch("main", {"a.txt": "main's\n", "b c.txt": "x\n"})
        head = self.branch("feat", {"a.txt": "feat's\n", "b c.txt": "y\n"}, start=self.parents(base)[0])
        self.task("feat")
        q = self.approve("feat", head)
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"failed:conflict:a.txt,b%20c.txt {head} {base} #0")
        self.assertEqual(self.main(), base)


class Order(Land):
    def test_candidates_land_in_decision_order_each_onto_the_last(self):
        base = self.main()
        b = self.branch("b", {"b.txt": "b\n"})
        a = self.branch("a", {"a2.txt": "a\n"})
        self.task("a")
        self.task("b")
        qb, qa = self.approve("b", b), self.approve("a", a)
        self.passed()
        last = self.main()
        first = self.parents(last)[0]
        self.assertEqual((self.parents(first), self.parents(last)), ([base, b], [first, a]))
        self.assertEqual(self.fields("b")[f"land_{qb}"], f"landed {b} {base} {first} #0")
        self.assertEqual(self.fields("a")[f"land_{qa}"], f"landed {a} {first} {last} #0")

    def test_a_head_git_cannot_merge_onto_main_is_its_own_failed_conflict_and_the_next_approval_lands(self):
        base = self.main()
        self.git(self.work, "checkout", "-q", "--orphan", "orphan")
        self.git(self.work, "rm", "-q", "-rf", ".")
        orphan = self.commit({"o.txt": "o\n"}, "orphan")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/orphan")
        self.task("orphan")
        qo = self.approve("orphan", orphan)
        b, qb = self.change("b")
        self.passed()
        why = "git merge-tree failed: fatal: refusing to merge unrelated histories"
        self.assertEqual(self.fields("orphan")[f"land_{qo}"],
                         f"failed:conflict:git:{why.replace(' ', '%20').replace(':', '%3A')} {orphan} {base} #0")
        self.assertEqual(self.sent()[0], f"cos land: {LEDGER}/orphan, your approval #{qo} of {orphan[:7]}: not landed: "
                                         f"git cannot merge it onto main: {why}")
        self.assertEqual(self.parents(self.main()), [base, b])
        self.assertTrue(self.fields("b")[f"land_{qb}"].startswith(f"landed {b} "))

    def test_a_conflict_git_names_no_path_for_is_failed_conflict_with_its_message_and_the_next_approval_lands(self):
        # main splits dir/ evenly between x/ and y/ while the head adds dir/c: git cannot say where c goes.
        split = self.branch("main", {"dir/a": "a\n", "dir/b": "b\n"})
        head = self.branch("topic", {"dir/c": "c\n"}, start=split)
        self.git(self.work, "checkout", "-q", "-B", "main", split)
        for old, new in (("dir/a", "x/a"), ("dir/b", "y/b")):
            (self.work / new).parent.mkdir()
            self.git(self.work, "mv", old, new)
        self.git(self.work, "commit", "-qm", "split")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/main")
        base = self.main()
        self.task("topic")
        qt = self.approve("topic", head)
        b, qb = self.change("b")
        self.passed()
        outcome, h, b_, tried = self.fields("topic")[f"land_{qt}"].split()
        self.assertTrue(outcome.startswith("failed:conflict:git:CONFLICT%20%28directory%20rename%20split%29%3A%20"),
                        outcome)
        self.assertEqual((h, b_, tried), (head, base, "#0"))
        self.assertTrue(self.sent()[0].startswith(f"cos land: {LEDGER}/topic, your approval #{qt} of {head[:7]}: not "
                                                  "landed: git cannot merge it onto main: CONFLICT (directory rename "
                                                  "split): "), self.sent())
        self.assertEqual(self.parents(self.main()), [base, b])
        self.assertTrue(self.fields("b")[f"land_{qb}"].startswith(f"landed {b} "))

    def test_a_merge_tree_failure_with_main_unreadable_stops_the_pass_with_no_outcome(self):
        base = self.main()
        head, q = self.change("feat")
        # merge-tree fails, and from then on git cannot read the clone, so main itself is what fails.
        stub(self.tmp / "bin", "git", f'for a; do case $a in merge-tree) touch "{self.tmp}/broken"; '
                                      f'echo "fatal: bad tree" >&2; exit 128 ;; cat-file) [ -e "{self.tmp}/broken" ] && '
                                      f'{{ echo "fatal: bad object" >&2; exit 128; }} ;; esac; done; '
                                      f'exec {shutil.which("git")} "$@"')
        done = self.land("--pass")
        self.assertEqual((done.returncode, done.stdout),
                         (1, f"cos land: stopped: git cannot read {self.home() / 'repo.git'}: fatal: bad object\n"))
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}"), self.sent()), (base, None, []))

    def test_a_merge_tree_failure_that_names_no_conflict_or_unrelated_history_stops_the_pass_with_no_outcome(self):
        base, real = self.main(), shutil.which("git")
        a, qa = self.change("a")
        b, qb = self.change("b")
        # A full disk; main and both heads stay readable throughout.
        stub(self.tmp / "bin", "git", f'for a; do [ "$a" = merge-tree ] && {{ echo "fatal: failure to merge: No space '
                                      f'left on device" >&2; exit 128; }}; done; exec {real} "$@"')
        done = self.land("--pass")
        self.assertEqual((done.returncode, done.stdout),
                         (1, f"cos land: stopped: git cannot merge {a[:7]} onto main {base[:7]}: git merge-tree failed: "
                             "fatal: failure to merge: No space left on device\n"))
        self.assertEqual((self.main(), self.fields("a").get(f"land_{qa}"), self.fields("b").get(f"land_{qb}"),
                          self.sent()), (base, None, None, []))
        stub(self.tmp / "bin", "git", f'exec {real} "$@"')
        self.passed()
        self.assertEqual(self.parents(self.parents(self.main())[0]), [base, a])
        self.assertTrue(self.fields("b")[f"land_{qb}"].startswith(f"landed {b} "))

    def test_a_held_head_waits_while_a_later_approval_lands_then_lands_once_unheld(self):
        a, qa = self.change("a")
        b, qb = self.change("b")
        self.ledger("set", "a", f"held={a[:7]}")
        self.passed()
        self.assertEqual(self.parents(self.main())[1], b)
        self.assertNotIn(f"land_{qa}", self.fields("a"))
        self.ledger("set", "a", "held=")
        self.passed()
        self.assertEqual(self.parents(self.main())[1], a)
        self.assertTrue(self.fields("a")[f"land_{qa}"].startswith(f"landed {a} "))

    def test_one_missing_branch_waits_while_the_others_land(self):
        a, qa = self.change("a")
        b, qb = self.change("b")
        self.git(self.remote, "update-ref", "-d", "refs/heads/a")
        out = self.passed()
        self.assertIn(f"a #{qa}: waits: no branch a on the remote", out)
        self.assertEqual(self.parents(self.main())[1], b)
        self.assertNotIn(f"land_{qa}", self.fields("a"))

    def test_one_decisions_failure_and_retry_never_touch_anothers(self):
        self.enroll(check=f'test ! -e bad && test ! -e "{self.tmp}/flaky"')
        a, qa = self.change("a", {"bad": "x\n"})
        b, qb = self.change("b")
        self.passed()
        failed = self.fields("a")[f"land_{qa}"]
        self.assertTrue(failed.startswith(f"failed:check:exit-1 {a} "), failed)
        landed = self.fields("b")
        self.assertTrue(landed[f"land_{qb}"].startswith(f"landed {b} "))
        agent = self.land("--retry", "a", LEDGER_AS="lead")
        self.assertEqual(agent.returncode, 2)
        self.assertIn("only the human retries a landing, and LEDGER_AS is set (a lead)", agent.stderr)
        self.assertEqual(self.land("--retry", "b").returncode, 1, "b has no failed landing")
        done = self.land("--retry", "a")
        self.assertEqual(done.returncode, 0, done.stderr)
        f = self.fields("a")
        self.assertEqual(f[f"land_{qa}"], f"retry 1 {a}")
        self.assertNotIn(f"told_{qa}", f)
        self.assertEqual(self.fields("b"), landed)

    def test_a_retry_that_fails_the_same_way_pops_up_again_and_one_that_passes_lands(self):
        (self.tmp / "flaky").touch()
        self.enroll(check=f'test ! -e "{self.tmp}/flaky"')
        head, q = self.change("feat")
        self.passed()
        failed = self.fields("feat")[f"land_{q}"]
        self.assertEqual(self.land("--retry", "feat").returncode, 0)
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], failed.replace(" #0", " #1"), "the same L fails the same way, at retry 1")
        self.assertEqual(len(self.sent()), 2, "and the human hears it again")
        (self.tmp / "flaky").unlink()
        self.assertEqual(self.land("--retry", "feat").returncode, 0)
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"retry 2 {head}")
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"landed {head} {failed.split()[2]} {failed.split()[3]} #2")
        self.assertEqual(self.main(), failed.split()[3])


    def test_a_retry_that_read_an_earlier_failure_never_releases_a_later_one(self):
        self.enroll(check="exit 1")
        head, q = self.change("feat")
        self.passed()
        stale = self.ledger("show", "feat", "--json").stdout
        self.assertEqual(self.land("--retry", "feat").returncode, 0)
        self.passed()
        later = self.fields("feat")[f"land_{q}"]
        # A retry that read the task before the first one and writes only now: its show is that earlier read.
        shutil.copy(self.tmp / "bin/ledger", self.tmp / "ledger.real")
        (self.tmp / "stale").write_text(stale)
        stub(self.tmp / "bin", "ledger", f'[ "$1" = show ] && {{ cat "{self.tmp}/stale"; exit 0; }}; '
                                         f'exec "{self.tmp}/ledger.real" "$@"')
        done = self.land("--retry", "feat")
        shutil.copy(self.tmp / "ledger.real", self.tmp / "bin/ledger")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(f"feat: land_{q} not released:", done.stderr)
        self.assertEqual(self.fields("feat")[f"land_{q}"], later)
        self.assertEqual((json.loads(stale)["fields"][f"land_{q}"].split()[-1], later.split()[-1]), ("#0", "#1"))


class Refusals(Land):
    def test_a_pr_with_the_branch_as_its_head_refuses_the_change_and_a_forks_pr_does_not(self):
        (self.tmp / "prs-feat.json").write_text('[{"number": 5, "isCrossRepository": false}]')
        (self.tmp / "prs-fork.json").write_text('[{"number": 6, "isCrossRepository": true}]')
        base = self.main()
        head, q = self.change("feat")
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"refused:pr {head} #0")
        self.assertEqual(self.main(), base)
        self.assertIn("pr list --repo 0xjgv/cos --head feat --state all", (self.tmp / "gh.log").read_text())
        fork, qf = self.change("fork")
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, fork])

    def test_a_pr_of_the_branch_opened_during_the_check_refuses_the_change_at_the_final_read(self):
        base = self.main()
        self.enroll(check=script(self, "check.sh", f'echo \'[{{"number": 7, "isCrossRepository": false}}]\' '
                                                   f'>"{self.tmp}/prs-feat.json"\n'))
        head, q = self.change("feat")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"]), (base, f"refused:pr {head} #0"))

    def test_a_pr_of_the_branch_opened_during_the_final_remote_read_refuses_the_change(self):
        # Once the check ran, the next git ls-remote, the final read's, opens a PR of the branch as it reads the remote.
        base = self.main()
        self.enroll(check=f'touch "{self.tmp}/checked"')
        stub(self.tmp / "bin", "git", f'for a; do [ "$a" = ls-remote ] && [ -e "{self.tmp}/checked" ] && echo '
                                      f'\'[{{"number": 7, "isCrossRepository": false}}]\' >"{self.tmp}/prs-feat.json"; '
                                      f'done; exec {shutil.which("git")} "$@"')
        head, q = self.change("feat")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"]), (base, f"refused:pr {head} #0"))

    def test_a_pr_list_that_may_miss_a_pr_or_types_no_fork_flag_waits_with_no_outcome(self):
        base = self.main()
        head, q = self.change("feat")
        # Newer fork PRs first, as gh lists them, then the branch's own: a list cut at its limit misses the last.
        forks = [{"number": n, "isCrossRepository": True} for n in range(2000, 1000, -1)]
        for rows in ([{"number": 5}], [{"number": 5, "isCrossRepository": "false"}],
                     forks + [{"number": 1, "isCrossRepository": False}]):
            with self.subTest(rows=len(rows)):
                (self.tmp / "prs-feat.json").write_text(json.dumps(rows))
                self.assertIn("gh pr list --head feat cannot say", self.passed())
                self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}")), (base, None))
        (self.tmp / "prs-feat.json").write_text(json.dumps(forks[:999]))
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])

    def test_a_row_that_shows_a_same_repo_pr_refuses_the_change_whatever_the_other_rows_hold(self):
        base, own = self.main(), {"number": 1, "isCrossRepository": False}
        forks = [{"number": n, "isCrossRepository": True} for n in range(2000, 1001, -1)]
        made = {}
        for name, rows in (("malformed", [{"number": 2}, own, {"number": 3, "isCrossRepository": "true"}, "x"]),
                           ("full", forks + [own])):
            self.assertLessEqual(len(rows), 1000)
            (self.tmp / f"prs-{name}.json").write_text(json.dumps(rows))
            made[name] = self.change(name)
        self.passed()
        self.assertEqual(self.main(), base)
        for name, (head, q) in made.items():
            self.assertEqual(self.fields(name)[f"land_{q}"], f"refused:pr {head} #0", name)

    def test_a_failed_gh_read_waits_with_no_outcome(self):
        (self.tmp / "gh-fails").touch()
        base = self.main()
        head, q = self.change("feat")
        self.assertIn("gh pr list --head feat failed: gh: offline", self.passed())
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}")), (base, None))
        (self.tmp / "gh-fails").unlink()
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])

    def test_a_decision_on_another_key_or_base_and_a_task_on_another_change_are_no_candidates(self):
        base = self.main()
        head = self.branch("feat", {"f.txt": "f\n"})
        self.task("feat")
        self.approve("feat", head, pr=self.key("feat", base="dev"))
        self.approve("feat", head, pr=self.key("feat", repo="0xjgv/other"))
        for name, key in (("dev", self.key("dev", base="dev")), ("other", self.key("other", repo="0xjgv/other")),
                          ("elsewhere", self.key("elsewhere", ledger="cos-x")), ("named", self.key("feat"))):
            self.branch(name, {f"{name}.txt": "x\n"})
            self.task(name, pr=key)
            self.approve(name, self.git(self.work, "rev-parse", "HEAD"), pr=key)
        self.passed()
        self.assertEqual(self.main(), base)
        self.assertEqual(self.sent(), [])

    def test_a_moved_branch_tip_supersedes_and_the_decision_stays_spent(self):
        base = self.main()
        self.enroll(check=f'touch "{self.tmp}/checked"')
        head, q = self.change("feat")
        newer = self.commit({"g.txt": "g\n"})
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/feat")
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"superseded {head} #0")
        self.assertIn("its branch moved past it", self.sent()[0])
        self.git(self.work, "push", "-q", "-f", "origin", f"{head}:refs/heads/feat")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"], len(self.sent())),
                         (base, f"superseded {head} #0", 1))
        self.assertNotEqual(newer, head)
        self.assertFalse((self.tmp / "checked").exists(), "a superseded head is never checked")

    def test_an_approved_head_its_branch_has_not_reached_waits_with_no_outcome_and_lands_once_pushed(self):
        # The human approves H, committed here, while the remote's branch is still at H^; later a check puts it back.
        base = self.main()
        parent = self.branch("feat", {"f.txt": "f\n"})
        self.task("feat")
        head = self.commit({"g.txt": "g\n"})
        q = self.approve("feat", head)
        self.assertIn(f"feat #{q}: waits: {head[:7]} is not fetched\n", self.passed())
        self.enroll(check=f'git -C "{self.work}" push -q -f origin {parent}:refs/heads/feat')
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/feat")
        self.assertIn(f"feat: not pushed: its branch is at {parent[:7]}, behind {head[:7]}\n", self.passed())
        self.assertIn(f"feat #{q}: waits: its branch is at {parent[:7]}, behind {head[:7]}\n", self.passed())
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}"), self.sent()), (base, None, []))
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/feat")
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])

    def test_a_branch_force_pushed_to_an_unrelated_commit_during_the_check_supersedes_at_the_final_read(self):
        base = self.main()
        self.git(self.work, "checkout", "-q", "-B", "u", base)
        unrelated = self.commit({"u.txt": "u\n"}, "U")
        self.enroll(check=f'git -C "{self.work}" push -q -f origin {unrelated}:refs/heads/feat')
        head, q = self.change("feat")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"]), (base, f"superseded {head} #0"))

    def test_a_head_pushed_and_approved_after_the_pass_read_the_ledger_waits_for_the_next_pass(self):
        base = self.main()
        self.branch("feat", {"f.txt": "f\n"})
        self.task("feat")
        later = self.commit({"g.txt": "g\n"})
        # Right after the pass's first ls-remote, the branch moves to later and the human approves later.
        self.after_ls_remote(f'git -C "{self.work}" push -q origin {later}:refs/heads/feat\n'
                             f'LEDGER_DIR="{self.ledger_dir}" ledger decide feat approve --id {LEDGER}:ready:feat '
                             f'--kind ready --sha {later} --pr "{self.key("feat")}" >/dev/null\n')
        out = self.passed()
        q = next(ev["seq"] for ev in json.loads(self.ledger("show", "feat", "--json").stdout)["history"]
                 if ev.get("kind") == "decision")
        self.assertNotIn(f"feat #{q}", out)
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}")), (base, None))
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, later])

    def test_main_moved_onto_the_head_during_the_check_writes_no_outcome_and_the_next_pass_records_landed(self):
        # Another session lands H on main and pushes the branch on: the final read shows both.
        base = self.main()
        self.enroll(check=f'git -C "{self.work}" push -q origin HEAD:refs/heads/main && '
                          f'git -C "{self.work}" commit -q --allow-empty -m later && '
                          f'git -C "{self.work}" push -q origin HEAD:refs/heads/feat')
        head, q = self.change("feat")
        done = self.land("--pass")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"cos land: stopped: main moved from {base[:7]} during the pass\n", done.stdout)
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}"), self.sent()), (head, None, []))
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"landed {head} #0")

    def test_main_moved_onto_the_head_and_a_pr_of_its_branch_opened_during_the_check_write_no_refused_pr(self):
        # Another session lands H on main and opens a PR of the branch, still at H: the final read shows both.
        base = self.main()
        self.enroll(check=f'git -C "{self.work}" push -q origin HEAD:refs/heads/main && '
                          f'echo \'[{{"number": 5, "isCrossRepository": false}}]\' >"{self.tmp}/prs-feat.json"')
        head, q = self.change("feat")
        done = self.land("--pass")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"cos land: stopped: main moved from {base[:7]} during the pass\n", done.stdout)
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}"), self.sent()), (head, None, []))
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"landed {head} #0")

    def test_main_reset_from_a_head_to_b_before_its_approval_writes_no_landed(self):
        # main moved onto H, then, right after the pass's first ls-remote, back to B, and the human approved H.
        base = self.main()
        head = self.branch("feat", {"f.txt": "f\n"})
        self.git(self.work, "push", "-q", "origin", f"{head}:refs/heads/main")
        self.task("feat")
        self.after_ls_remote(f'git -C "{self.work}" push -q -f origin {base}:refs/heads/main\n'
                             f'LEDGER_DIR="{self.ledger_dir}" ledger decide feat approve --id {LEDGER}:ready:feat '
                             f'--kind ready --sha {head} --pr "{self.key("feat")}" >/dev/null\n')
        self.passed()
        q = next(ev["seq"] for ev in json.loads(self.ledger("show", "feat", "--json").stdout)["history"]
                 if ev.get("kind") == "decision")
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}"), self.sent()), (base, None, []))
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])

    def test_a_task_dropped_during_the_first_github_read_gets_no_outcome(self):
        base = self.main()
        head, q = self.change("feat")
        stub(self.tmp / "bin", "gh", f'[ "$1 $2" = "auth token" ] && exit 1; LEDGER_DIR="{self.ledger_dir}" ledger set '
                                     f'feat state=dropped --as chief >/dev/null; '
                                     f'echo \'[{{"number": 5, "isCrossRepository": false}}]\'')
        self.assertIn(f'cos land: feat: land_{q} not written: {{"error": "condition_failed"', self.passed())
        self.passed()
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}"), self.sent()), (base, None, []))

    def test_a_done_tasks_approval_in_main_reopened_after_the_board_read_gets_no_landed_from_that_pass(self):
        head, q = self.change("feat")
        self.git(self.work, "push", "-q", "origin", f"{head}:refs/heads/main")
        self.ledger("set", "feat", "state=done")
        self.after_ls_remote(f'LEDGER_DIR="{self.ledger_dir}" ledger set feat state=active --as chief >/dev/null\n')
        self.assertIn(f'cos land: feat: land_{q} not written: {{"error": "condition_failed"', self.passed())
        self.assertEqual((self.fields("feat").get(f"land_{q}"), self.sent()), (None, []))
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"landed {head} #0")

    def test_a_push_to_the_branch_during_the_check_supersedes_at_the_final_read(self):
        base = self.main()
        self.enroll(check=f'git -C "{self.work}" commit -q --allow-empty -m later && '
                          f'git -C "{self.work}" push -q origin HEAD:refs/heads/feat')
        head, q = self.change("feat")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"]), (base, f"superseded {head} #0"))

    def test_an_insteadof_or_pushinsteadof_rule_matching_the_remote_stops_the_pass_and_others_do_not(self):
        base = self.main()
        head, q = self.change("feat")
        before, config = self.events(), (self.tmp / "gitconfig").read_text()
        for rule in ("insteadOf", "pushInsteadOf"):
            with self.subTest(rule=rule):
                (self.tmp / "gitconfig").write_text(config + f'[url "file:///elsewhere/"]\n\t{rule} = file://\n')
                done = self.land("--pass")
                self.assertEqual(done.returncode, 1)
                self.assertIn("stopped: git rewrites the remote by url.*.insteadOf or pushInsteadOf 'file://'",
                              done.stdout)
                self.assertEqual((self.main(), self.events()), (base, before))
                done = self.land()
                self.assertEqual((done.returncode, done.stdout), (1, "cos land: git rewrites the remote by "
                                                                     "url.*.insteadOf or pushInsteadOf 'file://'\n"))
        (self.tmp / "gitconfig").write_text(config + '[url "file:///elsewhere/"]\n\tinsteadOf = https://example.com/\n'
                                                     '\tpushInsteadOf = file:///nowhere/\n')
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])

    def test_a_remote_head_naming_another_branch_stops_the_pass(self):
        base = self.main()
        self.enroll(check=f'touch "{self.tmp}/checked"')
        self.change("feat")
        self.git(self.remote, "symbolic-ref", "HEAD", "refs/heads/trunk")
        done = self.land("--pass")
        self.assertEqual(done.returncode, 1)
        self.assertIn("stopped: the remote's HEAD is None, not refs/heads/main", done.stdout)
        self.git(self.remote, "update-ref", "refs/heads/trunk", base)
        done = self.land("--pass")
        self.assertIn("stopped: the remote's HEAD is refs/heads/trunk, not refs/heads/main", done.stdout)
        self.assertEqual(self.main(), base)
        self.assertFalse((self.tmp / "checked").exists(), "the pass stops before any check")
        why = "the remote's HEAD is refs/heads/trunk, not refs/heads/main"
        done = self.land()
        self.assertEqual((done.returncode, done.stdout), (1, f"cos land: {why}\n"), "cos land shows no state")
        done = subprocess.run([sys.executable, str(ROOT / "cos/bin/change.py"), "read", self.key("feat")],
                              env=self.env, capture_output=True, text=True, timeout=120)
        self.assertEqual((done.returncode, done.stdout), (1, ""), "a read publishes no state")
        self.assertIn(f"cos land: {self.key('feat')}: {why}\n", done.stderr)

    def test_a_pushinsteadof_rule_added_during_the_check_stops_the_push(self):
        base = self.main()
        other = self.tmp / "other.git"
        self.git(self.tmp, "clone", "-q", "--bare", str(self.remote), str(other))
        self.enroll(check=f'printf \'[url "file://{other}"]\\n\\tpushInsteadOf = {self.url}\\n\' '
                          f'>>"{self.tmp}/gitconfig"')
        head, q = self.change("feat")
        done = self.land("--pass")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"stopped: git rewrites the remote by url.*.insteadOf or pushInsteadOf {self.url!r}", done.stdout)
        self.assertEqual((self.main(), self.git(other, "rev-parse", "refs/heads/main")), (base, base))
        self.assertNotIn(f"land_{q}", self.fields("feat"))

    def test_a_remote_git_config_names_by_the_remotes_url_stops_the_pass_and_nothing_is_pushed_anywhere(self):
        # git push <url> takes the url as the name of a remote its config defines, and pushes to that remote's pushurl.
        base = self.main()
        other = self.tmp / "other.git"
        self.git(self.tmp, "clone", "-q", "--bare", str(self.remote), str(other))
        head, q = self.change("feat")
        before = self.events()
        with open(self.tmp / "gitconfig", "a") as config:
            config.write(f'[remote "{self.url}"]\n\tpushurl = file://{other}\n')
        done = self.land("--pass")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"stopped: git config defines a remote named {self.url!r}: remote.{self.url}.pushurl\n",
                      done.stdout)
        self.assertEqual((self.main(), self.git(other, "rev-parse", "refs/heads/main"), self.events(), self.sent()),
                         (base, base, before, []))

    def test_a_remote_whose_name_only_begins_with_the_remotes_url_never_stops_the_pass(self):
        base = self.main()
        head, q = self.change("feat")
        with open(self.tmp / "gitconfig", "a") as config:
            config.write(f'[remote "{self.url}.backup"]\n\turl = file:///elsewhere\n')
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])

    def test_a_git_that_cannot_say_whether_a_head_is_in_main_or_held_stops_the_pass(self):
        base = self.main()
        head, q = self.change("feat")
        before, clone = self.events(), self.home() / "repo.git"
        for failing, why in (("merge-base", f"git cannot say whether {head[:7]} is in {base[:7]}"),
                             ("cat-file", f"git cannot read {clone}")):
            with self.subTest(failing=failing):
                stub(self.tmp / "bin", "git", f'for a; do [ "$a" = {failing} ] && {{ echo "fatal: bad object" >&2; '
                                              f'exit 128; }}; done; exec {shutil.which("git")} "$@"')
                done = self.land("--pass")
                self.assertEqual((done.returncode, done.stdout), (1, f"cos land: stopped: {why}: fatal: bad object\n"))
                self.assertEqual((self.main(), self.events(), self.sent()), (base, before, []))

    def test_the_lease_refuses_main_moved_unrelated_moved_onto_the_heads_history_or_deleted_before_the_push(self):
        base = self.main()
        self.git(self.work, "checkout", "-q", "-B", "u", base)
        unrelated = self.commit({"u.txt": "u\n"}, "U")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/u")
        between = self.branch("feat", {"d.txt": "d\n"})
        head = self.commit({"h.txt": "h\n"}, "H")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/feat")
        self.task("feat")
        q = self.approve("feat", head)
        for name, move, left in (("unrelated", f"update-ref refs/heads/main {unrelated}", unrelated),
                                 ("on H's history", f"update-ref refs/heads/main {between}", between),
                                 ("deleted", "update-ref -d refs/heads/main", "")):
            with self.subTest(name=name):
                self.git(self.remote, "update-ref", "refs/heads/main", base)
                (self.tmp / "before-push").write_text(f'git --git-dir="{self.remote}" {move}\n')
                done = self.land("--pass")
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn(f"onto main@{base[:7]} was refused", done.stdout)
                self.assertEqual(self.main(), left)
                self.assertNotIn(f"land_{q}", self.fields("feat"))
        self.git(self.remote, "update-ref", "refs/heads/main", base)
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])


class FinalRead(Land):
    def test_a_hold_during_the_check_stops_the_push_and_once_lifted_it_lands_on_the_recorded_pass(self):
        base = self.main()
        head = self.branch("feat", {"f.txt": "f\n"})
        self.enroll(check=f'echo ran >>"{self.tmp}/checks"; LEDGER_DIR="{self.ledger_dir}" ledger set feat '
                          f'held={head[:7]} --as chief')
        self.task("feat")
        q = self.approve("feat", head)
        self.assertIn(f"feat: not pushed: held at {head[:7]}", self.passed())
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}")), (base, None))
        self.ledger("set", "feat", "held=")
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])
        self.assertEqual((self.tmp / "checks").read_text(), "ran\n", "the pass recorded at L stands")

    def test_a_hold_or_a_drop_during_a_failing_check_writes_no_outcome_and_the_next_pass_decides(self):
        # The check holds one change's head and drops the other's task, then fails: neither outcome is written.
        base = self.main()
        (head, q), (_, qd) = self.change("holds"), self.change("drops")
        self.enroll(check=f'echo ran >>"{self.tmp}/runs"; export LEDGER_DIR="{self.ledger_dir}"; '
                          f'ledger set holds held={head[:7]} --as chief >/dev/null; '
                          f'ledger set drops state=dropped --as chief >/dev/null; exit 1')
        out = self.passed()
        for name, n in (("holds", q), ("drops", qd)):
            self.assertIn(f"cos land: {name}: land_{n} not written: ", out)
        self.assertEqual((self.main(), self.fields("holds").get(f"land_{q}"), self.fields("drops").get(f"land_{qd}"),
                          self.sent()), (base, None, None, []))
        self.assertIn(f"holds #{q}: waits: held at {head[:7]}", self.passed())
        self.ledger("set", "holds", "held=")
        self.passed()
        outcome, *_, tried = self.fields("holds")[f"land_{q}"].split()
        self.assertEqual((outcome, tried, self.fields("drops").get(f"land_{qd}"), self.main()),
                         ("failed:check:exit-1", "#0", None, base))
        self.assertEqual((self.tmp / "runs").read_text(), "ran\nran\n", "the next pass takes the recorded fail")

    def test_a_pass_in_cos_verifys_store_at_l_is_never_taken_and_l_is_checked_itself(self):
        base = self.main()
        head = self.branch("feat", {"f.txt": "f\n"})
        self.enroll(check=f'echo ran >>"{self.tmp}/checks"; [ -e "{self.tmp}/once" ] || {{ touch "{self.tmp}/once"; '
                          f'LEDGER_DIR="{self.ledger_dir}" ledger set feat held={head[:7]} --as chief; }}')
        self.task("feat")
        self.approve("feat", head)
        self.assertIn(f"feat: not pushed: held at {head[:7]}", self.passed())
        # The pass at L moves to cos verify's store, its marker beside it, as a cos verify run at L leaves it.
        built, records = next(self.home().glob("checks/0/*.json")), self.tmp / "state/verify"
        records.mkdir(parents=True)
        built.rename(records / built.name)
        (records / f"{built.stem}.running").touch()
        self.ledger("set", "feat", "held=")
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])
        self.assertEqual((self.tmp / "checks").read_text(), "ran\nran\n", "L is checked itself")

    def test_a_land_field_written_during_the_check_stops_the_push(self):
        base = self.main()
        head, q = self.change("feat")
        self.enroll(check=f'LEDGER_DIR="{self.ledger_dir}" ledger set feat land_{q}=withheld --as chief')
        self.assertIn(f"feat: not pushed: land_{q} changed during the pass", self.passed())
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"], self.sent()), (base, "withheld", []))

    def test_the_final_read_of_the_task_comes_after_githubs_so_a_hold_set_meanwhile_stops_the_push(self):
        base = self.main()
        head = self.branch("feat", {"f.txt": "f\n"})
        self.enroll(check=f'touch "{self.tmp}/checked"')
        # gh, once the check ran, holds the head before it answers: a hold set while the gate waits on GitHub.
        stub(self.tmp / "bin", "gh", f'[ "$1 $2" = "auth token" ] && exit 1; [ -e "{self.tmp}/checked" ] && '
                                     f'LEDGER_DIR="{self.ledger_dir}" ledger set feat held={head[:7]} --as chief >/dev/null; '
                                     f'echo "[]"')
        self.task("feat")
        q = self.approve("feat", head)
        self.assertIn(f"feat: not pushed: held at {head[:7]}", self.passed())
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}")), (base, None))

    def test_an_after_set_during_the_check_stops_the_push_until_its_task_is_done(self):
        base = self.main()
        self.task("other", pr=self.key("other"))
        self.enroll(check=f'LEDGER_DIR="{self.ledger_dir}" ledger set feat after=other --as chief')
        head, q = self.change("feat")
        self.assertIn("feat: not pushed: after other", self.passed())
        self.assertEqual(self.main(), base)
        self.ledger("set", "other", "state=done")
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])

    def test_a_row_entry_or_orchestrator_change_during_the_check_writes_no_outcome_for_a_pr_the_final_read_finds(self):
        # Each check opens a PR of the branch, which the final read finds, and changes what the pass read.
        base, machine = self.main(), self.tmp / "state/machine.json"
        self.task("other")
        writes = {"entry": f'echo \'{{"reason": "mini", "person": "p", "orchestrator": "p"}}\' >"{machine}"',
                  "orchestrator": f'sed "s/\\"orchestrator\\": \\"p\\"/\\"orchestrator\\": \\"q\\"/" "{machine}" '
                                  f'>"{machine}.new" && mv "{machine}.new" "{machine}"'}
        for n, edit in enumerate(("state=dropped", "held=<head>", "after=other", "land_<q>=withheld", "pr=<key>",
                                  "entry", "orchestrator")):
            with self.subTest(edit=edit):
                name = f"t{n}"
                head, q = self.change(name)
                value = edit.replace("<head>", head[:7]).replace("<q>", str(q)).replace(
                    "<key>", self.key(name, branch="elsewhere"))
                self.enroll(check=f'echo \'[{{"number": 5, "isCrossRepository": false}}]\' >"{self.tmp}/prs-{name}.json"'
                                  "; " + writes.get(edit, f'LEDGER_DIR="{self.ledger_dir}" ledger set {name} "{value}" '
                                                          "--as chief"))
                done = self.land("--pass")
                self.assertEqual(done.returncode, int(edit in writes), done.stdout)
                self.assertEqual((self.main(), self.fields(name).get(f"land_{q}"), self.sent()),
                                 (base, "withheld" if edit.startswith("land_") else None, []))
                if edit != "state=dropped":
                    self.ledger("set", name, "state=dropped")

    def test_land_repos_changed_during_the_check_stops_the_pass(self):
        base = self.main()
        machine = self.tmp / "state/machine.json"
        self.enroll(check=f'echo \'{{"reason": "mini", "person": "p", "orchestrator": "p"}}\' >"{machine}"')
        self.change("feat")
        done = self.land("--pass")
        self.assertEqual(done.returncode, 1)
        self.assertIn("stopped: land_repos changed during the pass", done.stdout)
        self.assertEqual(self.main(), base)

    def test_this_machine_no_longer_the_orchestrator_during_the_check_stops_the_pass(self):
        base = self.main()
        machine = self.tmp / "state/machine.json"
        self.enroll(check=f'sed "s/\\"orchestrator\\": \\"p\\"/\\"orchestrator\\": \\"q\\"/" "{machine}" >"{machine}.new" && '
                          f'mv "{machine}.new" "{machine}"')
        head, q = self.change("feat")
        done = self.land("--pass")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("stopped: machine.json no longer names this machine the orchestrator during the pass", done.stdout)
        self.assertEqual((self.main(), json.loads(machine.read_text())["orchestrator"]), (base, "q"))
        self.assertNotIn(f"land_{q}", self.fields("feat"))

    def test_a_pass_whose_entry_or_orchestrator_changed_before_it_took_the_land_lock_touches_nothing(self):
        head, q = self.change("feat")
        self.commit({"g.txt": "g\n"})
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/feat")
        told, qt = self.change("told")
        self.ledger("set", "told", f"land_{qt}=landed {told} #0")
        entry = json.loads((self.tmp / "state/machine.json").read_text())["land_repos"][KEY]
        before = self.events()
        code = (f"import json, sys; sys.path.insert(0, {str(LAND.parent)!r}); import land; "
                f"sys.exit(land.run_pass(json.loads(sys.argv[1])))")
        for setup, why in ((lambda: self.enroll(land_repos=None), "land_repos changed"),
                           (lambda: self.enroll(orchestrator="q"),
                            "machine.json no longer names this machine the orchestrator")):
            with self.subTest(why=why):
                setup()
                got = subprocess.run([sys.executable, "-c", code, json.dumps(entry)], env=self.env, cwd=self.tmp,
                                     capture_output=True, text=True, timeout=120)
                self.assertEqual((got.returncode, got.stdout),
                                 (1, f"cos land: stopped: {why} before the pass took the land lock\n"), got.stderr)
        self.assertEqual((self.events(), self.sent()), (before, []))
        self.assertFalse(self.home().joinpath("repo.git").exists())

    def test_off_and_a_second_pass_during_a_pass_are_refused_by_its_land_lock(self):
        base = self.main()
        machine = ROOT / "cos/bin/machine.py"
        self.enroll(check=script(self, "check.sh", f'"{machine}" --write --land 0xjgv/cos --off >"{self.tmp}/off" 2>&1\n'
                                                   f'echo "exit $?" >>"{self.tmp}/off"\n'
                                                   f'"{LAND}" --pass >"{self.tmp}/second" 2>&1\n'))
        head, q = self.change("feat")
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])
        lock = self.home() / "land.lock"
        self.assertEqual((self.tmp / "off").read_text(),
                         f"cos machine: a land pass holds {lock}; nothing written, run it again once it ends\nexit 1\n")
        self.assertEqual((self.tmp / "second").read_text(), "cos land: another pass runs\n")
        done = subprocess.run([str(machine), "--write", "--land", "0xjgv/cos", "--off"], env=self.env,
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.land("--pass").returncode, 2, "off, no pass runs")

    def test_an_after_waits_until_its_tasks_current_tip_is_in_main(self):
        base = self.main()
        a, qa = self.change("a")
        b = self.branch("b", {"b.txt": "b\n"})
        self.task("b", after="a")
        qb = self.approve("b", b)
        self.assertIn(f"b #{qb}: waits: after a", self.passed())
        self.assertEqual(self.parents(self.main()), [base, a])
        self.git(self.work, "checkout", "-q", "a")
        self.commit({"a3.txt": "more\n"})
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/a")
        self.assertIn(f"b #{qb}: waits: after a", self.passed())
        self.git(self.work, "push", "-q", "-f", "origin", f"{a}:refs/heads/a")
        self.passed()
        self.assertEqual(self.parents(self.main())[1], b)


class Killed(Land):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.reap)

    def reap(self):
        for name in ("leader", "child"):
            path = self.tmp / name
            if path.exists():
                try:
                    os.killpg(int(path.read_text().split()[0]), signal.SIGKILL)
                except (ProcessLookupError, ValueError):
                    pass

    def killed(self, point):
        done = self.land("--pass", COS_LAND_KILL_AT=point)
        self.assertEqual(done.returncode, -signal.SIGKILL, done.stdout + done.stderr)

    def test_a_pass_killed_once_l_is_built_is_repeated_by_the_next(self):
        base = self.main()
        head, q = self.change("feat")
        self.killed("built")
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}")), (base, None))
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])
        self.assertEqual(len(self.sent()), 1)

    def test_a_pass_killed_during_its_check_leaves_it_running_and_the_next_kills_it_by_its_group(self):
        base = self.main()
        self.enroll(check=script(self, "check.sh", f'echo $$ >"{self.tmp}/leader"\n'
                                                   f'[ -e "{self.tmp}/once" ] && exit 0\n'
                                                   f'touch "{self.tmp}/once"\nsleep 300 &\n'
                                                   f'echo $! >"{self.tmp}/child"\nwait\n'))
        head, q = self.change("feat")
        self.killed("check")
        attempt = json.loads((self.home() / "attempt.json").read_text())
        # The check outlives the pass, so on a loaded machine it may write its pids after the kill.
        for _ in range(100):
            if (self.tmp / "child").exists() and (self.tmp / "child").read_text().strip():
                break
            time.sleep(0.1)
        leader, child = int((self.tmp / "leader").read_text()), int((self.tmp / "child").read_text())
        self.assertEqual((attempt["pid"], attempt["group"], attempt["q"]), (leader, leader, q))
        self.assertTrue(alive(leader) and alive(child) and Path(attempt["checkout"]).is_dir())
        with open(self.home() / "land.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # the check holds no land lock
        out = self.passed()
        self.assertIn(f"killed the check a killed pass left running (group {leader}); removed {attempt['checkout']}",
                      out)
        self.assertFalse(alive(leader) or alive(child))
        self.assertFalse(Path(attempt["checkout"]).exists() or (self.home() / "attempt.json").exists())
        self.assertEqual(self.parents(self.main()), [base, head])
        self.assertEqual(self.fields("feat")[f"land_{q}"].split()[0], "landed")

    def test_a_pass_killed_after_its_push_records_landed_at_the_next(self):
        base = self.main()
        head, q = self.change("feat")
        self.killed("pushed")
        landed = self.main()
        self.assertEqual((self.parents(landed), self.fields("feat").get(f"land_{q}"), self.sent()),
                         ([base, head], None, []))
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"]), (landed, f"landed {head} #0"))
        self.assertEqual(len(self.sent()), 1)

    def test_a_pass_killed_after_its_push_records_landed_at_the_next_once_the_task_is_closed_too(self):
        self.enroll(check=f'echo ran >>"{self.tmp}/checks"')
        head, q = self.change("feat")
        self.killed("pushed")
        landed = self.main()
        self.ledger("set", "feat", "state=done")
        gone, qg = self.change("gone")
        self.ledger("set", "gone", "state=dropped")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"]), (landed, f"landed {head} #0"))
        self.assertEqual(self.sent(), [f"cos land: {LEDGER}/feat, your approval #{q} of {head[:7]}: landed on main"])
        self.assertNotIn(f"land_{qg}", self.fields("gone"))
        self.assertEqual((self.tmp / "checks").read_text(), "ran\n", "a dropped task's approval is never checked")

    def test_a_pass_killed_after_its_push_records_landed_at_the_next_once_the_tasks_pr_changed_and_it_closed(self):
        head, q = self.change("feat")
        self.killed("pushed")
        landed = self.main()
        self.ledger("set", "feat", "pr=https://github.com/0xjgv/cos/pull/9", "state=done")
        self.passed()
        self.assertEqual((self.main(), self.fields("feat")[f"land_{q}"]), (landed, f"landed {head} #0"))
        self.assertEqual(self.sent(), [f"cos land: {LEDGER}/feat, your approval #{q} of {head[:7]}: landed on main"])

    def test_a_pass_killed_after_its_outcome_pops_it_up_at_the_next_once_the_tasks_pr_changed_and_it_closed(self):
        head, q = self.change("feat")
        self.killed("recorded")
        f = self.fields("feat")
        self.assertEqual((f[f"land_{q}"].split()[0], f.get(f"told_{q}"), self.sent()), ("landed", None, []))
        self.ledger("set", "feat", "pr=https://github.com/0xjgv/cos/pull/9", "state=done")
        self.passed()
        f = self.fields("feat")
        self.assertEqual((len(self.sent()), f[f"told_{q}"]), (1, f[f"land_{q}"]))

    def test_a_recorded_check_of_another_identity_is_left_alone_and_named_and_an_unreleased_one_removed(self):
        self.passed()  # the clone
        stranger = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(stranger.wait)
        self.addCleanup(stranger.kill)
        for pid, start in ((stranger.pid, "Thu Jan  1 00:00:00 1970"), (2 ** 22 + 1, "Thu Jan  1 00:00:00 1970")):
            with self.subTest(pid=pid):
                checkout = self.home() / "work" / f"left-{pid}"
                checkout.mkdir(parents=True)
                (self.home() / "attempt.json").write_text(json.dumps({"pid": pid, "group": pid, "start": start,
                                                                      "checkout": str(checkout)}))
                out = self.passed()
                self.assertIn(f"the check a killed pass left, leader {pid}, is gone or is another process now; its "
                              f"group and its checkout {checkout} are left as they are", out)
                self.assertTrue(checkout.is_dir())
                self.assertFalse((self.home() / "attempt.json").exists())
        self.assertIsNone(stranger.poll())
        unreleased = self.home() / "work" / "unreleased"
        self.git(self.home() / "repo.git", "worktree", "add", "-q", "--detach", str(unreleased), "refs/land/main")
        (self.home() / "attempt.json").write_text(json.dumps({"checkout": str(unreleased)}))
        self.passed()
        self.assertFalse(unreleased.exists())

    def test_recovery_deletes_only_a_checkout_it_made_and_signals_only_a_group_its_leader_heads(self):
        self.ledger("new", "kept", "A task, so the ledger holds its events.jsonl")
        self.passed()  # the clone
        clone, work = self.home() / "repo.git", self.home() / "work"
        stray = work / "stray"
        stray.mkdir(parents=True)
        (stray / "kept").write_text("x\n")
        (work / "link").symlink_to(self.ledger_dir)
        for checkout in (self.ledger_dir, stray, work / "link"):
            with self.subTest(checkout=checkout):
                (self.home() / "attempt.json").write_text(json.dumps({"checkout": str(checkout)}))
                out = self.passed()
                self.assertIn(f"cos land: {checkout}, the checkout of a check a killed pass never released, is left: "
                              f"it is no checkout of {clone} in {work}\n", out)
                self.assertTrue((self.ledger_dir / "events.jsonl").exists() and (stray / "kept").exists())
        leader, other = (subprocess.Popen(["sleep", "60"], start_new_session=True) for _ in range(2))
        for proc in (leader, other):
            self.addCleanup(proc.wait)
            self.addCleanup(proc.kill)
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(leader.pid)], capture_output=True, text=True,
                               check=True).stdout.strip()
        checkout = work / "grouped"
        self.git(clone, "worktree", "add", "-q", "--detach", str(checkout), "refs/land/main")
        (self.home() / "attempt.json").write_text(json.dumps({"pid": leader.pid, "start": start, "group": other.pid,
                                                              "checkout": str(checkout)}))
        out = self.passed()
        self.assertIn(f"cos land: the check a killed pass left names group {other.pid}, not its leader {leader.pid}'s; "
                      f"its group and its checkout {checkout} are left as they are\n", out)
        self.assertEqual((leader.poll(), other.poll(), checkout.is_dir()), (None, None, True))

    def test_a_check_whose_leaders_start_ps_cannot_read_never_runs_and_waits_with_no_outcome(self):
        base = self.main()
        self.enroll(check=f'touch "{self.tmp}/checked"')
        head, q = self.change("feat")
        # ps -o lstart= -p <pid> shows nothing, as for a process ps cannot see; every other ps is the fixture's.
        stub(self.tmp / "bin", "ps", f'[ "$1 $2" = "-o lstart=" ] && {{ echo "$4" >"{self.tmp}/unread"; exit 1; }}; '
                                     f'exec "{ROOT}/tests/fixtures/bin/ps" "$@"')
        out = self.passed()
        leader = int((self.tmp / "unread").read_text())
        self.assertRegex(out, rf"cos land: feat: the check at [0-9a-f]{{7}} cannot run: ps cannot read when the "
                              rf"check's leader {leader} started\n")
        self.assertFalse(alive(leader) or (self.tmp / "checked").exists())
        self.assertEqual((self.main(), self.fields("feat").get(f"land_{q}"), self.sent()), (base, None, []))
        self.assertEqual([*(self.home() / "work").iterdir(), *self.home().glob("checks/*/*.json")], [])
        self.assertFalse((self.home() / "attempt.json").exists())
        (self.tmp / "bin/ps").unlink()
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, head])
        self.assertTrue((self.tmp / "checked").exists())


class Bound(Land):
    """Every claim is bound to the task ledger show returns and to a decision in its history."""

    def read(self, key):
        return subprocess.run([sys.executable, str(ROOT / "cos/bin/change.py"), "read", key], env=self.env,
                              capture_output=True, text=True, timeout=120)

    def test_a_read_takes_a_key_only_as_its_tasks_own_pr(self):
        head = self.branch("feat", {"f.txt": "f\n"})
        self.task("feat", state="active")
        done = self.read(self.key("feat"))
        self.assertEqual((done.returncode, json.loads(done.stdout or "{}").get("state")), (0, "OPEN"), done.stderr)
        alias = self.key("feat", branch="main")
        done = self.read(alias)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"cos land: {alias}: its task feat's pr is another change\n", done.stderr)
        self.assertNotEqual(head, self.main())

    def test_a_land_field_on_no_approval_never_reads_as_cos_lands_merge(self):
        base = self.main()
        tip = self.branch("feat", {"f.txt": "f\n"})
        self.task("feat", state="active", land_999=f"landed {tip} {base} {tip} #0")
        self.git(self.work, "push", "-q", "origin", f"{tip}:refs/heads/main")
        done = self.read(self.key("feat"))
        s = json.loads(done.stdout or "{}")
        self.assertEqual((s.get("state"), s.get("merged_at"), s.get("merged_by")), ("MERGED", "", ""), done.stderr)

    def test_an_outcome_on_no_approval_of_its_task_is_never_popped_up_or_retried(self):
        head = self.branch("feat", {"f.txt": "f\n"})
        self.task("feat", state="active")
        base = self.main()
        q = self.approve("feat", head)
        other = self.git(self.work, "rev-parse", "HEAD~1")
        self.ledger("new", "pr", "Task pr")
        self.ledger("set", "pr", "pr=https://github.com/0xjgv/cos/pull/5")
        self.ledger("set", "pr", f"land_999=landed {head} {base} {head} #0")
        self.ledger("set", "feat", f"land_1=landed {head} #0", f"land_{q}=failed:check:exit-1 {other} {base} {head} #0")
        out = self.passed()
        self.assertEqual(self.sent(), [])
        for task, q_ in (("pr", 999), ("feat", 1), ("feat", q)):
            self.assertIn(f"cos land: {task}: land_{q_} answers no approval of its change at that head; not popped "
                          f"up\n", out)
            self.assertNotIn(f"told_{q_}", self.fields(task))
        for task in ("feat", "pr"):
            done = self.land("--retry", task)
            self.assertEqual((done.returncode, done.stderr), (1, f"cos land: {task} has no failed landing to retry\n"))
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"failed:check:exit-1 {other} {base} {head} #0")


class Isolation(Land):
    """The harness as a caller whose environment names another gh (cos-gh runs COS_GH_BIN)."""

    def setUp(self):
        outer = mock.patch.dict(os.environ, COS_GH_BIN=str(Path(tempfile.gettempdir()) / "no such gh"))
        outer.start()
        self.addCleanup(outer.stop)
        super().setUp()

    def test_a_gh_the_callers_environment_names_never_replaces_the_stub(self):
        (self.tmp / "prs-feat.json").write_text('[{"number": 5, "isCrossRepository": false}]')
        head, q = self.change("feat")
        self.passed()
        self.assertEqual(self.fields("feat")[f"land_{q}"], f"refused:pr {head} #0")


class Decoy(Land):
    """The harness as a caller whose GIT_DIR names another repo, as a hook's does, with a remote of its own, and whose
    home's git config sends every push to origin to a bare repo of its own (pushed.git)."""

    def setUp(self):
        self.decoy = Path(tempfile.mkdtemp(prefix="cos land decoy "))
        self.addCleanup(shutil.rmtree, self.decoy, True)
        self.config = self.decoy / "gitconfig"
        home = mock.patch.dict(os.environ, HOME=str(self.decoy))
        home.start()
        self.addCleanup(home.stop)
        for name in [k for k in os.environ if k.startswith("GIT_CONFIG")]:
            del os.environ[name]
        (self.decoy / ".gitconfig").write_text(f'[remote "origin"]\n\tpushurl = {self.decoy / "pushed.git"}\n')
        git = ["git", "-c", "user.name=d", "-c", "user.email=d@d", "-c", "commit.gpgsign=false"]
        for args in (["init", "-q", "--bare", "-b", "main", "remote.git"], ["init", "-q", "--bare", "pushed.git"],
                     ["init", "-q", "-b", "main", "repo"], ["-C", "repo", "commit", "-q", "--allow-empty", "-m", "seed"],
                     ["-C", "repo", "remote", "add", "origin", str(self.decoy / "remote.git")],
                     ["-C", "repo", "push", "-q", "origin", "HEAD:refs/heads/main"]):
            subprocess.run([*git, *args], cwd=self.decoy, env=git_env(os.environ, self.config), check=True,
                           capture_output=True)
        self.seen = self.refs()
        outer = mock.patch.dict(os.environ, GIT_DIR=str(self.decoy / "repo/.git"))
        outer.start()
        self.addCleanup(outer.stop)
        super().setUp()

    def refs(self):
        """Every ref of the decoy repo and of its remote, with HEAD."""
        return [subprocess.run(["git", "--git-dir", str(self.decoy / where), "for-each-ref", "--format=%(refname) "
                                "%(objectname)"], env=git_env(os.environ, self.config), capture_output=True,
                               text=True).stdout
                + subprocess.run(["git", "--git-dir", str(self.decoy / where), "rev-parse", "HEAD"],
                                 env=git_env(os.environ, self.config), capture_output=True, text=True).stdout
                for where in ("repo/.git", "remote.git")]

    def test_no_fixture_push_reaches_the_repo_the_callers_home_config_sends_origins_pushes_to(self):
        self.change("feat")
        self.passed()
        got = subprocess.run(["git", "--git-dir", str(self.decoy / "pushed.git"), "for-each-ref"],
                             env=git_env(os.environ, self.config), capture_output=True, text=True)
        self.assertEqual((got.returncode, got.stdout), (0, ""))

    def test_a_landing_leaves_the_repo_the_callers_git_dir_names_and_its_remote_as_they_were(self):
        self.assertEqual(len(self.seen[0].splitlines()), 3, self.seen)
        base = self.main()
        head, q = self.change("feat")
        self.assertEqual(self.refs(), self.seen, "the fixture's own git")
        self.passed(GIT_DIR=str(self.decoy / "repo/.git"))
        self.assertEqual(self.parents(self.main()), [base, head])
        self.assertTrue(self.fields("feat")[f"land_{q}"].startswith(f"landed {head} {base} "))
        self.assertEqual(self.refs(), self.seen, "the lander's git")


class Carried(Land):
    def test_work_carried_by_another_change_lands_with_it_and_its_own_approval_reads_landed(self):
        base = self.main()
        a = self.branch("a", {"a2.txt": "a\n"})
        b = self.branch("b", {"b.txt": "b\n"}, start="a")
        self.task("a")
        self.task("b")
        self.approve("b", b)
        self.passed()
        landed = self.main()
        self.assertEqual(self.parents(landed), [base, b])
        qa = self.approve("a", a)
        self.passed()
        self.assertEqual((self.main(), self.fields("a")[f"land_{qa}"]), (landed, f"landed {a} #0"))

    def test_a_land_field_another_session_writes_holds_that_decision_alone(self):
        base = self.main()
        a, qa = self.change("a")
        b, qb = self.change("b")
        self.ledger("set", "a", f"land_{qa}=withheld")
        self.passed()
        self.assertEqual(self.parents(self.main()), [base, b])
        self.assertEqual(self.fields("a")[f"land_{qa}"], "withheld")


if __name__ == "__main__":
    unittest.main()
