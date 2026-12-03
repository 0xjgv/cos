#!/usr/bin/env python3

import contextlib
import fcntl
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime

import actions
import ideas
import prstate

HERE = os.path.dirname(os.path.realpath(__file__))
RETRO = os.path.join(HERE, "retro")
CLAUDE = os.path.expanduser("~/.claude")
ISO = "%Y-%m-%dT%H:%M:%SZ"
MAX_PRS, MAX_LINES = 3, 150
CLOSED_RECHECK_S = 30 * 86400
SECRETS = (".env*", "*.pem", "*.key", "id_*", "*credentials*", "*secret*", ".npmrc", ".netrc")
SLUG = re.compile(r"[a-z0-9-]+")
PULL = re.compile(r"https://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/pull/([0-9]+)")
ALLOWED = ["Read", "Grep", "Glob", "Edit", "Write", "Skill",
           "Bash(jq:*)", "Bash(cos retro:*)", "Bash(wt-impl:*)", "Bash(make test:*)", "Bash(bash tests/*)",
           "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git blame:*)", "Bash(git show:*)",
           "Bash(gh pr view:*)"]


def notify(text):
    print(text, flush=True)
    with contextlib.suppress(OSError):
        subprocess.run(["osascript", "-e", 'display notification "%s" with title "distill"' % text.replace('"', "'")],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def secret(tree, name):
    """A path an unattended commit and push must not publish: one with a part named like a secret, or a file over
    1 MB."""
    full = os.path.join(tree, name)
    return (any(fnmatch.fnmatchcase(part, g) for part in name.lower().split("/") for g in SECRETS)
            or os.path.isfile(full) and not os.path.islink(full) and os.path.getsize(full) > 2 ** 20)


def tally(listed, urls, lines):
    return f"prepared {listed}, opened {len(urls)}: {'; '.join(line[2:] for line in lines)}"


def json_stream(text):
    decoder, values, i = json.JSONDecoder(), [], 0
    space = re.compile(r"[ \t\n\r]*")
    while True:
        i = space.match(text, i).end()
        if i == len(text):
            return values
        value, i = decoder.raw_decode(text, i)
        values.append(value)


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def key(*values):
    """A dict key for JSON values: 1 and true stay apart, as in jq."""
    return json.dumps(values, sort_keys=True)


def raw(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def epoch(at):
    try:
        return (datetime.strptime(at, ISO) - datetime(1970, 1, 1)).total_seconds()
    except (TypeError, ValueError):
        return 0


def nonempty(path):
    try:
        return os.stat(path).st_size > 0
    except FileNotFoundError:
        return False


def body_file(path):
    try:
        return nonempty(path)
    except OSError:
        return False


def utf8(text):
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def closed_tasks(state, since):
    """<ledger>/<task> for each task retro reads, straight from each ledger's events.jsonl (a dir not starting with a
    dot, as retro's glob): the last `set` of its state is done or dropped at or after since, and it is no request. A
    line that is no JSON object is skipped."""
    found = []
    for ledger in sorted(os.listdir(state)):
        path = os.path.join(state, ledger, "events.jsonl")
        if ledger.startswith(".") or not os.path.isfile(path):
            continue
        end, kind = {}, {}
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict) or e.get("task") is None:
                    continue
                task, fields = raw(e["task"]), e.get("fields") if isinstance(e.get("fields"), dict) else {}
                if e.get("kind") == "set" and fields.get("state") is not None:
                    end[task] = (fields["state"], e.get("at"))
                elif e.get("kind") == "new":
                    kind.setdefault(task, fields.get("kind"))
        found += [f"{ledger}/{task}" for task, (last, at) in end.items()
                  if last in ("done", "dropped") and isinstance(at, str) and at >= since
                  and kind.get(task) != "request"]
    return found


class Distill:
    def __init__(self, state, dry):
        self.dry, self.state = dry, state
        self.src = os.environ.get("COS_SRC") or os.path.expanduser("~/Code/cos")
        self.out = out = f"{state}/distill"
        self.cursor = f"{out}/last"
        self.now = time.strftime(ISO, time.gmtime())
        self.day = day = time.strftime("%Y-%m-%d")
        self.records, self.report, self.log = f"{out}/{day}.jsonl", f"{out}/{day}.md", f"{out}/{day}.log"
        self.manifest, self.causes = f"{out}/{day}.prs.jsonl", f"{out}/{day}.causes.jsonl"
        self.all_records, self.outcomes = f"{out}/{day}.all.jsonl", f"{out}/outcomes.jsonl"
        self.actions, self.teammates = f"{out}/{day}.actions.md", f"{out}/{day}.teammates.jsonl"
        self.ideas, self.suggestions = f"{out}/{day}.ideas.jsonl", f"{out}/{day}.suggestions.md"
        self.triaged = False

    def append(self, rows):
        if not rows:
            return
        data = "".join(json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n" for r in rows).encode()
        with open(self.outcomes, "a+b") as fh:
            size = fh.seek(0, os.SEEK_END)
            if size:
                fh.seek(size - 1)
                if fh.read(1) != b"\n":
                    data = b"\n" + data
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())

    def outcome_rows(self, kind):
        try:
            with open(self.outcomes, "rb") as fh:
                data = fh.read()
        except FileNotFoundError:
            return []
        rows = []
        for line in data.split(b"\n")[:-1]:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("v") == 1 and row.get("v") is not True and row.get("kind") == kind:
                rows.append(row)
        return rows

    def pr_row(self, cause, pr, state, code, merged_at=""):
        row = {"v": 1, "at": self.now, "kind": "pr", "cause": cause, "pr": pr, "state": state, "code": code}
        if merged_at != "":
            row["merged_at"] = merged_at
        self.append([row])

    def pr_state(self, pr):
        try:
            view = json.loads(prstate.gh(pr, "pr", "view", pr, "--json", "state,mergedAt,changedFiles") or "null")
        except ValueError:
            return None
        return view if isinstance(view, dict) else None

    @staticmethod
    def merged_code(pr, view):
        # shortcut: GitHub lists at most 3,000 files; a PR past that with no code in them stays
        # None and its cause watching. Read the PR's tree diff if that happens.
        count = view.get("changedFiles")
        if not isinstance(count, int) or isinstance(count, bool) or not isinstance(view.get("mergedAt"), str) \
                or not view["mergedAt"]:
            return None
        out = prstate.gh(pr, "api", "--paginate",
                         "repos/{}/{}/pulls/{}/files?per_page=100".format(*PULL.fullmatch(pr).groups()))
        try:
            pages = json_stream(out) if out is not None else None
        except ValueError:
            return None
        if pages is None or not all(isinstance(page, list) for page in pages):
            return None
        files = [f for page in pages for f in page]
        if not all(isinstance(f, dict) and isinstance(f.get("filename"), str) for f in files):
            return None
        if any(not f["filename"].endswith(".md") for f in files):
            return True
        return False if len(files) == count else None

    def refresh_prs(self):
        # shortcut: a PR is asked again only for 30 days after distill saw it closed; one
        # reopened and merged later needs a claimed-fix line. Widen the window if that happens.
        last = {key(r.get("cause"), r.get("pr")): r for r in self.outcome_rows("pr")}
        since = epoch(self.now) - CLOSED_RECHECK_S
        asked = sorted((r["cause"], r["pr"], r["code"], r["state"]) for r in last.values()
                       if (r.get("state") == "open" or r.get("state") == "closed" and epoch(r.get("at")) > since)
                       and isinstance(r.get("cause"), str) and SLUG.fullmatch(r["cause"])
                       and isinstance(r.get("code"), bool)
                       and isinstance(r.get("pr"), str) and PULL.fullmatch(r["pr"]))
        for cause, pr, code, state in asked:
            view = self.pr_state(pr) or {}
            if view.get("state") == "MERGED":
                merged = self.merged_code(pr, view)
                if merged is not None:
                    self.pr_row(cause, pr, "merged", merged, view["mergedAt"])
            elif view.get("state") == "CLOSED" and state != "closed":
                self.pr_row(cause, pr, "closed", code)

    def open_prs(self):
        # shortcut: a retry on a later day names new branches, so a cause opened before the
        # failure gets a second draft PR; dedupe by cause if that happens.
        if not nonempty(self.manifest):
            # The session may leave edits it never listed: name them, so the notice never says no changes.
            unlisted = [f"- {branch}: not opened, not in the manifest" for repo in (self.src, CLAUDE)
                        for branch, tree in self.worktrees(repo).items()
                        if branch.startswith(f"distill-{self.day}-") and self.git(tree, "status", "--porcelain") != ""]
            return len(unlisted), [], unlisted, False
        head, lines = ["", "## PRs opened by distill", ""], []
        bad = f"{self.manifest} is not JSON objects, one per line"
        try:
            entries = json_stream(read(self.manifest))
        except ValueError:
            entries = []
        if not entries or not all(isinstance(e, dict) for e in entries):
            self.write_report(head + [f"- none: {bad}"])
            raise RuntimeError(bad)

        def field(value):
            value = "" if value is None or value is False else value
            return re.sub("[\n\t\x1f]", " ", value if isinstance(value, str) else
                          json.dumps(value, separators=(",", ":"), ensure_ascii=False))

        urls, failed = [], False
        for e in entries:
            repo, branch, title, body, cause = (field(e.get(k)) for k in ("repo", "branch", "title", "body", "cause"))
            if any("\0" in v or not utf8(v) for v in (repo, branch, title, body, cause)):
                # No path or argument may hold a NUL or a lone surrogate: os.stat and subprocess raise.
                shown = branch.replace("\0", " ").encode("utf-8", "replace").decode()
                lines.append(f"- {shown}: not opened, a field holds a NUL byte or a lone surrogate")
            elif repo not in (self.src, CLAUDE) or not branch.startswith("distill-"):
                lines.append(f"- {branch}: not opened, not a distill-* branch of {self.src} or ~/.claude")
            elif not title or not body.startswith(self.out + "/") or ".." in body or not body_file(body):
                lines.append(f"- {branch}: not opened, no title or no body file in {self.out}")
            elif (changed := self.changed(repo, branch)) is None:
                failed = True
                lines.append(f"- {branch}: not opened, commit failed; see {self.log}")
            elif risky := [p for p in changed[1] if secret(changed[0], p)]:
                lines.append(f"- {branch}: not opened, {risky[0]} may be a secret or is over 1 MB")
            elif changed[1] and not self.commit(changed[0], title):
                failed = True
                lines.append(f"- {branch}: not opened, commit failed; see {self.log}")
            elif (origin := self.git(repo, "remote", "get-url", "origin")) is None:
                lines.append(f"- local only, no remote: {repo} {branch}")
            elif not (diff := self.diff(repo, branch))[0]:
                lines.append(f"- {branch}: not opened, missing or no diff against origin/main")
            elif diff[0] > MAX_LINES:
                lines.append(f"- {branch}: not opened, {diff[0]} changed lines (limit {MAX_LINES})")
            elif len(urls) >= MAX_PRS:
                lines.append(f"- {branch}: not opened, over the cap of {MAX_PRS} PRs")
            elif not SLUG.fullmatch(cause):
                lines.append(f"- {branch}: not opened, no cause slug")
            elif (url := self.push_and_open(repo, origin.rstrip("\n"), branch, title, body)) is None:
                failed = True
                lines.append(f"- {branch}: push or PR failed; see {self.log}")
            else:
                urls.append(url)
                lines.append(f"- {branch}: {url}")
                try:
                    self.pr_row(cause, url, "open", diff[1])
                except OSError as exc:
                    failed = True
                    print(f"distill: {exc}", file=sys.stderr)
        self.write_report(head + lines)
        return len(entries), urls, lines, failed

    @staticmethod
    def git(repo, *args):
        done = subprocess.run(["git", "-C", repo, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        return done.stdout if done.returncode == 0 else None

    def worktrees(self, repo):
        """Each linked worktree's path by its branch; never the main checkout, whose edits are not the session's."""
        blocks = [b.splitlines() for b in (self.git(repo, "worktree", "list", "--porcelain") or "").split("\n\n")]
        return {row.removeprefix("branch refs/heads/"): rows[0].removeprefix("worktree ")
                for rows in blocks[1:] for row in rows if row.startswith("branch refs/heads/")}

    def changed(self, repo, branch):
        """The worktree holding branch and the paths the session changed there (Claude Code refuses the session
        git in it, so distill commits them): (None, []) with no worktree, None when its status fails."""
        tree = self.worktrees(repo).get(branch)
        if tree is None:
            return None, []
        status = self.git(tree, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all")
        return None if status is None else (tree, [entry[3:] for entry in status.split("\0") if entry])

    def commit(self, tree, title):
        # A hook's output, and a process it leaves, go to the log, never a pipe.
        with open(self.log, "ab") as log:
            return all(subprocess.run(["git", "-C", tree, *args], stdin=subprocess.DEVNULL, stdout=log,
                                      stderr=subprocess.STDOUT).returncode == 0
                       for args in (["add", "-A"], ["commit", "-q", "-m", title]))

    def diff(self, repo, branch):
        out = self.git(repo, "diff", "--numstat", "-z", "--no-renames", f"origin/main...{branch}") or ""
        files = [f.split("\t", 2) for f in out.split("\0") if f]
        return (sum(10 ** 6 if a == "-" else int(a) + int(d) for a, d, _ in files),
                any(not name.endswith(".md") for _, _, name in files))

    def push_and_open(self, repo, origin, branch, title, body):
        # The push's output, and a process a hook leaves, go to the log, never a pipe.
        with open(self.log, "ab") as log:
            if subprocess.run(["git", "-C", repo, "push", "-q", "-u", "origin", branch],
                              stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT).returncode != 0:
                return None
            # The origin's owner need not be gh's active account; cos-gh runs gh as it.
            gh = os.path.join(HERE, "cos-gh")
            listed = subprocess.run([gh, origin, "pr", "list", "--head", branch, "--state", "open", "--json", "url",
                                     "-q", ".[0].url"], cwd=repo, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            url = listed.stdout.rstrip("\n")
            if url:
                return url
            made = subprocess.run([gh, origin, "pr", "create", "--draft", "--base", "main", "--head", branch,
                                   "--title", title, "--body-file", body], cwd=repo, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=log, text=True)
        return made.stdout.rstrip("\n") if made.returncode == 0 else None

    def write_report(self, lines):
        with open(self.report, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def cause_rows(self, tasks, box):
        """A row for outcomes.jsonl per line of the causes file: a lesson's, an idea's (box holds the key of each idea
        item; an idea takes a slug, never null), or a claimed fix's (cause, pr); False for a bad line, "unknown" for a
        seq that is neither a lesson of tasks nor an idea."""
        ids = {key(t.get("ledger"), lesson.get("seq")): {"task": t.get("task"), "created": t.get("created"),
                                                          "said": lesson.get("at")}
               for t in tasks for lesson in t["lessons"]}

        def slug(v):
            return isinstance(v, str) and SLUG.fullmatch(v) is not None

        out = []
        for line in read(self.causes).split("\n"):
            if not line.strip():
                continue
            try:
                c = json.loads(line)
            except ValueError:
                c = False
            if isinstance(c, dict) and "pr" in c and "ledger" not in c and "seq" not in c:
                pr = c["pr"]
                out.append((c.get("cause"), pr) if slug(c.get("cause")) and isinstance(pr, str) and PULL.fullmatch(pr)
                           else False)
            elif not isinstance(c, dict) or not {"ledger", "seq", "cause"} <= c.keys() or \
                    c["cause"] is not None and not slug(c["cause"]):
                out.append(False)
            elif key(c["ledger"], c["seq"]) in box:
                out.append({"v": 1, "at": self.now, "kind": "idea", "ledger": c["ledger"], "seq": c["seq"],
                            "cause": c["cause"]} if c["cause"] is not None else False)
            else:
                found = ids.get(key(c["ledger"], c["seq"]))
                out.append({"v": 1, "at": self.now, "kind": "lesson", "ledger": c["ledger"], "seq": c["seq"],
                            **found, "cause": c["cause"]} if found else "unknown")
        return out

    def record_causes(self):
        tasks = json_stream(read(self.records))
        box = {key(i["ledger"], i["seq"]) for i in ideas.items(self.state, [])}
        new = []
        if nonempty(self.causes):
            new = self.cause_rows(tasks, box)
            # shortcut: an older lesson is checked against a retro of every closed task,
            # two gh calls each; give retro a switch to skip PR counts if that gets slow.
            if "unknown" in new:
                with open(self.log, "ab") as log, open(self.all_records, "wb") as out:
                    subprocess.run([RETRO], stdout=out, stderr=log, check=True)
                new = self.cause_rows(json_stream(read(self.all_records)), box)
            self.append([r for r in new if isinstance(r, dict)])
        done = {key(r.get("ledger"), r.get("seq")) for r in self.outcome_rows("lesson")}
        window = [key(t.get("ledger"), lesson.get("seq")) for t in tasks for lesson in t["lessons"]]
        lines = ["", "## Outcomes recorded by distill", "",
                 f"- lessons left unassigned: {sum(k not in done for k in window)} of {len(window)}"]
        refused = sum(1 for r in new if r is False or r == "unknown")
        if refused:
            lines.append(f"- cause lines refused: {refused}")
        failed = None
        for cause, pr in (r for r in new if isinstance(r, tuple)):
            view = self.pr_state(pr)
            code = self.merged_code(pr, view) if view is not None and view.get("state") == "MERGED" else None
            if view is not None and view.get("state") != "MERGED":
                lines.append(f"- claimed fix {pr} for {cause}: not recorded, not merged")
            elif code is None:
                lines.append(f"- claimed fix {pr} for {cause}: not recorded, cannot read it")
            else:
                try:
                    self.pr_row(cause, pr, "merged", code, view["mergedAt"])
                except OSError as exc:
                    failed = failed or exc
        self.write_report(lines)
        if failed:
            raise failed

    def failed_fixes(self):
        # shortcut: a second retro costs two gh calls per task in the window; split the join out when that is slow.
        with open(self.log, "ab") as log:
            done = subprocess.run([RETRO, "--since", self.since], stdout=subprocess.PIPE, stderr=log, check=True)
        seen = {}
        for t in json_stream(done.stdout.decode("utf-8", errors="replace")):
            created = t.get("created")
            task = f"{raw(t.get('ledger'))}/{raw(t.get('task'))} ({raw(t.get('sha'))})"
            for lesson in t["lessons"]:
                o = lesson.get("outcome") or {}
                if o.get("failed_fix") is None or o.get("failed_fix") is False:
                    continue
                k = f"- {raw(o.get('cause'))}: {raw(o['failed_fix'])} did not remove it"
                tasks = seen.setdefault(k, set())
                merged = o.get("merged_at")
                if isinstance(created, str) and isinstance(merged, str) and created >= merged:
                    tasks.add(f"{k}; seen on {task}")
        found = [line for k in sorted(seen) for line in (sorted(seen[k]) or [k])]
        if not found:
            return ""
        self.write_report(["", "## Failed fixes", "", *found])
        return "; failed fix: " + " ".join(sorted({line.split()[2] for line in found}))

    def teammate_runs(self):
        """Tidy each teammate `cos teammates --report` names (never on a dry run), then write the window's report
        beside the records. A failure is a note for the report, never a failed run."""
        def cos(*args):
            try:
                done = subprocess.run(["cos", *args], stdin=subprocess.DEVNULL, capture_output=True,
                                      encoding="utf-8", errors="replace")
            except OSError as exc:
                return 1, "", str(exc)
            return done.returncode, done.stdout, (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]

        notes = []
        rc, report, err = cos("teammates", "--report", "--since", self.since)
        try:
            names = [json.loads(line)["name"] for line in report.splitlines() if line.strip()]
        except (ValueError, KeyError, TypeError) as exc:
            names = []
            notes.append(f"- teammates report unreadable: {type(exc).__name__}")
        if names and not self.dry:
            for name in names:
                code, _, why = cos("teammate", "tidy", name)
                if code:
                    notes.append(f"- tidy {name} failed: {why}")
            rc, report, err = cos("teammates", "--report", "--since", self.since)
        if rc:
            notes.append(f"- teammates report failed: {err}")
        try:
            with open(self.teammates, "w", encoding="utf-8") as f:
                f.write(report)
        except OSError as exc:
            notes.append(f"- {self.teammates}: not written, {type(exc).__name__}")
        return notes

    def triage(self):
        """The suggestion box's triage (ideas.py) on the causes outcomes.jsonl holds: printed on a dry run, else its
        asks and settles filed and its report written beside the main report, which links it, an empty box's too."""
        self.triaged = True
        lines, summary = ideas.triage(self.state, self.outcome_rows, self.append, self.suggestions, self.dry)
        if self.dry:
            print("\n".join(lines))
        else:
            with open(self.suggestions, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            self.write_report(["", "## Suggestion box", "", f"- {summary}"])

    def run(self):
        self.since = self.read_cursor()
        if self.dry:
            # The box does not wait on the window's tasks: preview it before the tasks part can return.
            self.triage()
        else:
            if os.path.exists(self.outcomes) and not os.access(self.outcomes, os.R_OK | os.W_OK):
                notify(f"distill: cannot read or write {self.outcomes}")
                return 1
            self.refresh_prs()
        try:
            rows, wakes, notes = actions.sync(self.state, write=not self.dry)
            repeated = actions.summary(rows, wakes, notes)
        except Exception as exc:
            notes, repeated = [f"- actions sync failed: {type(exc).__name__}"], None
        with open(self.records, "wb") as out:
            subprocess.run([RETRO, "--since", self.since], stdout=out, check=True)
        # A retro that reads nothing while the ledgers show tasks closed is a broken read, not an empty week.
        closed = [] if nonempty(self.records) else closed_tasks(self.state, self.since)
        if closed:
            shown = " ".join(closed[:5]) + (" ..." if len(closed) > 5 else "")
            text = (f"distill: retro read no closed task, but {len(closed)} closed since {self.since} ({shown}); "
                    "cursor kept")
            if self.dry:
                print(text)
                return 1
            with open(self.log, "a", encoding="utf-8") as log:
                log.write(f"distill: retro read no closed task, but these closed since {self.since}: "
                          f"{' '.join(closed)}\n")
            notify(f"{text}; see {self.log}")
            return 1
        if self.dry:
            tasks = json_stream(read(self.records))
            print(f"distill: {len(tasks)} closed tasks since {self.since}")
            for t in tasks:
                print(" ".join(raw(t.get(k)) for k in ("ledger", "task", "outcome", "title")))
        # A teammate's lessons do not wait on tasks closing: tidy them in an empty week too.
        teammate_notes = self.teammate_runs()
        # Nor do ideas: an open one with no cause filed in the window starts the session in an empty week too, to name
        # its cause; one the session skipped or whose line was refused waits in the ideas file of later sessions.
        box = ideas.items(self.state, self.outcome_rows("idea"))
        code = 1  # what review returns; a run that raises fails too
        try:
            code = self.review(box, repeated, notes, teammate_notes)
            return code
        finally:
            # A run that fails or returns once its session would start still triages, on the causes recorded so far;
            # a failed triage then goes in the log under the run's own failure, which stands, with its one notice.
            if not self.dry and not self.triaged:
                try:
                    self.triage()
                except Exception as exc:
                    if code == 0:
                        raise
                    with contextlib.suppress(OSError), open(self.log, "a", encoding="utf-8") as f:
                        f.write(f"distill: suggestion box: {type(exc).__name__}: {exc}\n")

    def review(self, box, repeated, notes, teammate_notes):
        """The run once the window's records are read: the session, its PRs and causes, the suggestion box's triage and
        the cursor, or the dry run's prompt; its exit code. box, every idea item as the session's ideas file holds it."""
        # shortcut: times are to the second, so an idea filed in the second the last run started is in this window
        # too, and one the session left with no cause starts one more session; keep the last seq read per ledger if
        # that costs.
        if not nonempty(self.records) and \
                not any(i["status"] == "open" and not i["cause"] and i["at"] >= self.since for i in box):
            if not self.dry:
                self.triage()
                self.write_cursor()
            print(f"distill: no closed tasks since {self.since}")
            for note in notes:
                print(f"distill: actions: {note[2:]}", file=sys.stderr)
            for note in teammate_notes:
                print(f"distill: teammates: {note[2:]}", file=sys.stderr)
            return 0

        earlier = "".join(self.git(repo, "log", "main", "--grep=^distill:", f"--format={repo} %h %ad %s",
                                   "--date=short") or "" for repo in (self.src, CLAUDE)).rstrip("\n")
        prompt = "\n".join([
            read(os.path.join(HERE, "..", "agents", "distill.md")).rstrip("\n"), "",
            f"Records: {self.records}", f"Report: {self.report}",
            f"Window start: {self.since}", f"PR manifest: {self.manifest}", f"Outcomes: {self.outcomes}",
            f"Causes: {self.causes}", f"Ideas: {self.ideas}",
            f"PR cap: {MAX_PRS} PRs, each at most {MAX_LINES} changed lines",
            f"Repeated fixes: {self.actions}", f"Teammates: {self.teammates}",
            "Earlier distill commits:", earlier or "none"])
        if self.dry:
            print(prompt)
            print(f"\nRepeated fixes (dry run, not written):\n{repeated or 'none, the actions sync failed'}")
            for note in teammate_notes:
                print(f"distill: teammates: {note[2:]}", file=sys.stderr)
            return 0
        try:
            with open(self.actions, "w", encoding="utf-8") as f:
                f.write(repeated or "none, the actions sync failed\n")
        except OSError as exc:
            notes.append(f"- {self.actions}: not written, {type(exc).__name__}")

        try:
            os.chdir(self.src)
        except OSError:
            notify(f"distill: no cos source repo at {self.src} (set COS_SRC)")
            return 1
        for path in (self.manifest, self.causes):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)
        with open(self.ideas, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(i, ensure_ascii=False) + "\n" for i in box)
        with open(self.log, "wb") as log:
            status = subprocess.run(["claude", "-p", prompt, "--model", "opus", "--effort", "high",
                                     "--permission-mode", "dontAsk", "--allowedTools", *ALLOWED,
                                     *(f"Bash(git -C {repo} show:*)" for repo in (self.src, CLAUDE)),
                                     "--add-dir", CLAUDE, "--add-dir", self.state],
                                    stdout=log, stderr=subprocess.STDOUT).returncode
        if status != 0:
            raise RuntimeError(f"the session exited {status}")
        if notes:
            self.write_report(["", "## Actions sync", "", *notes])
        if teammate_notes:
            self.write_report(["", "## Teammate runs", "", *teammate_notes])
        listed, urls, lines, failed = self.open_prs()
        if failed:
            # A failed commit, push, PR open or pr row keeps the cursor, so the next run tries again.
            notify(f"distill failed: {tally(listed, urls, lines)}; see {self.report}")
            return 1
        self.record_causes()
        self.triage()
        suffix = self.failed_fixes()
        if listed and not urls:
            notice = f"distill {tally(listed, urls, lines)}; see {self.report}{suffix}"
        else:
            notice = f"{' '.join(urls) or 'no changes'}{suffix}"
        self.write_cursor()
        notify(notice)
        return 0

    def read_cursor(self):
        try:
            with open(self.cursor) as f:
                return f.read().rstrip("\n")
        except FileNotFoundError:
            return time.strftime(ISO, time.gmtime(time.time() - 7 * 86400))

    def write_cursor(self):
        fd, tmp = tempfile.mkstemp(dir=self.out, prefix=".last.")
        dirfd = None
        try:
            with os.fdopen(fd, "w") as f:
                with contextlib.suppress(FileNotFoundError):
                    os.fchmod(f.fileno(), os.stat(self.cursor).st_mode & 0o777)
                f.write(self.now + "\n")
                f.flush()
                os.fsync(f.fileno())
            dirfd = os.open(self.out, os.O_RDONLY)
            os.replace(tmp, self.cursor)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            if dirfd is not None:
                os.close(dirfd)
            raise
        try:
            os.fsync(dirfd)
        except OSError as e:
            print(f"distill: cursor advanced; crash durability unconfirmed: {e}", file=sys.stderr)
        finally:
            os.close(dirfd)


def main(argv):
    arg = argv[0] if argv else ""
    if arg not in ("", "--dry-run"):
        print("usage: cos distill [--dry-run]", file=sys.stderr)
        return 2
    state = os.environ.get("COS_STATE") or \
        f"{os.environ.get('XDG_STATE_HOME') or os.path.expanduser('~') + '/.local/state'}/cos"
    run = Distill(state, arg == "--dry-run")
    os.makedirs(run.out, exist_ok=True)
    # The lease is this process's own open file; no child inherits it.
    lock = f"{run.out}/distill.lock"
    lease = open(lock, "a")
    try:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        notify(f"distill: another run holds {lock}")
        return 1
    try:
        return run.run()
    except Exception as exc:
        text = f"distill: {type(exc).__name__}: {exc}\n"
        sys.stderr.write(text)
        with contextlib.suppress(OSError), open(run.log, "a") as f:
            f.write(text)
        notify(f"distill failed; see {run.log}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
