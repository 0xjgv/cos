#!/usr/bin/env python3
"""cos distill: turn the week's closed-task retros into draft PRs on the cos source repo
($COS_SRC, default ~/Code/cos) and ~/.claude.

  distill.py [--dry-run]

First syncs each ledger's actions.jsonl (actions.py: what leads did after each wake; a
failure is a report line, never a failed run) and writes the counts to <date>.actions.md.
Runs `cos retro --since <last good run>` (seven days back on the first run) into
$COS_STATE/distill/<date>.jsonl. With no closed tasks it records the run and exits.
Otherwise it runs a headless Claude session on `cos prompt distill`, which writes
<date>.md, commits one distill-* branch per cause and lists them in <date>.prs.jsonl;
the session log is <date>.log. The session gets only the tools in ALLOWED below: no
merge, no push, no PR, no other repos. distill then pushes and opens a draft PR for each
listed branch of $COS_SRC or ~/.claude, at most MAX_PRS per run and each at most
MAX_LINES changed lines, and appends to the report every branch it did not open and why.
It records in outcomes.jsonl each PR it opens and each lesson cause the session names,
merges first, and reports unassigned lessons and failed fixes. A branch of a repo with no
origin remote stays local and is listed as such. Only a run whose session, PRs, outcome
rows and report all succeed moves the cursor, so a failed Saturday run is retried on
Sunday: a local step that fails (a file read or written, a row appended, a retro, a push,
a PR opened) fails the run with a notice; a GitHub read that fails is asked again next
run. A second run on the same state, dry or not, refuses while one holds the lease; no
child of distill holds it. Ends with a macOS notification of the PR links.
--dry-run prints the prompt instead of running it.
`cos install-launchd` installs the launchd job that runs it.
Runs under the system python3 (3.9); stdlib only.
"""

import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime

import actions
import prstate

HERE = os.path.dirname(os.path.realpath(__file__))
RETRO = os.path.join(HERE, "retro")
CLAUDE = os.path.expanduser("~/.claude")
ISO = "%Y-%m-%dT%H:%M:%SZ"
MAX_PRS, MAX_LINES = 3, 150
WINDOW_S = 30 * 86400  # a closed PR is asked again for this long
SLUG = re.compile(r"[a-z0-9-]+")
PULL = re.compile(r"https://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/pull/([0-9]+)")
ALLOWED = ["Read", "Grep", "Glob", "Edit", "Write", "Skill",
           "Bash(jq:*)", "Bash(cos retro:*)", "Bash(wt-impl:*)", "Bash(make test:*)", "Bash(bash tests/*)",
           "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git blame:*)", "Bash(git show:*)",
           "Bash(git add:*)", "Bash(git commit:*)", "Bash(gh pr view:*)"]


def notify(text):
    print(text, flush=True)
    with contextlib.suppress(OSError):
        subprocess.run(["osascript", "-e", 'display notification "%s" with title "distill"' % text.replace('"', "'")],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def json_stream(text):
    """Every top-level JSON value in text, as `jq -s` reads a file. Raises ValueError."""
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
    """jq's text of a value inside a string: a string as is, anything else as JSON."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def epoch(at):
    """Seconds of an ISO time, or 0 when it is not one (jq's `fromdate? // 0`)."""
    try:
        return (datetime.strptime(at, ISO) - datetime(1970, 1, 1)).total_seconds()
    except (TypeError, ValueError):
        return 0


def nonempty(path):
    """Whether path holds bytes. A missing path holds none; any other stat error (a symlink
    loop, no permission) raises, so a run input that cannot be read fails the run."""
    try:
        return os.stat(path).st_size > 0
    except FileNotFoundError:
        return False


def body_file(path):
    """Whether a body file the session named holds bytes; a stat error refuses its line."""
    try:
        return nonempty(path)
    except OSError:
        return False


def utf8(text):
    """True when text encodes as UTF-8; a lone surrogate (JSON "\\ud800") does not."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


class Distill:
    def __init__(self, state, dry):
        self.dry, self.state = dry, state
        self.src = os.environ.get("COS_SRC") or os.path.expanduser("~/Code/cos")
        self.out = out = f"{state}/distill"
        self.cursor = f"{out}/last"
        self.since = None  # read by run(), under main's failed-run handler
        self.now = time.strftime(ISO, time.gmtime())
        day = time.strftime("%Y-%m-%d")
        self.records, self.report, self.log = f"{out}/{day}.jsonl", f"{out}/{day}.md", f"{out}/{day}.log"
        self.manifest, self.causes = f"{out}/{day}.prs.jsonl", f"{out}/{day}.causes.jsonl"
        self.all_records, self.outcomes = f"{out}/{day}.all.jsonl", f"{out}/outcomes.jsonl"
        self.actions = f"{out}/{day}.actions.md"

    def append(self, rows):
        """Appends rows to outcomes.jsonl in one write and fsyncs it. A torn last line gets
        its newline first, so it stays its own (skipped) line and never swallows a row."""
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
        """outcomes.jsonl's v1 rows of kind, skipping a torn last line and lines that do not
        parse. A missing file has none; one that cannot be read raises."""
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
        """gh's answer on pr as a dict, or None when gh fails or it is not a JSON object."""
        try:
            view = json.loads(prstate.gh(pr, "pr", "view", pr, "--json", "state,mergedAt,changedFiles") or "null")
        except ValueError:
            return None
        return view if isinstance(view, dict) else None

    @staticmethod
    def merged_code(pr, view):
        """Whether merged PR pr holds code, from every page of its files: True when a name does
        not end .md (prose is never fixed-by), False only when no name does and the list is as
        long as the view's changedFiles, None (no list) otherwise, when the read fails or when
        the view has no mergedAt (a merged row needs its time).
        shortcut: GitHub lists at most 3,000 files; a PR past that with no code in them stays
        None and its cause watching. Read the PR's tree diff if that happens."""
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
        """Asks gh about each PR whose last row is open, or closed (it may be reopened), and
        appends a merged row, code from the merged PR's files, or a closed row on an open one,
        code carried over. A failed read appends nothing, so the PR is asked again next run.
        A malformed row (its cause not a slug, its pr not a pull URL) is never asked: a row
        it would append could not be written. A failed append raises.
        shortcut: a PR is asked again only for 30 days after distill saw it closed; one
        reopened and merged later needs a claimed-fix line. Widen the window if that happens."""
        last = {key(r.get("cause"), r.get("pr")): r for r in self.outcome_rows("pr")}
        since = epoch(self.now) - WINDOW_S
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
        """Pushes and opens a draft PR for each manifest line {"repo","branch","title","body",
        "cause"} that passes the checks, appends to the report what it opened and refused,
        and returns whether the manifest held lines, and the PR URLs. Raises when the manifest
        is not JSON objects, or, after every line, when a push, open or pr row failed. A
        same-day rerun keeps a branch's open PR.
        shortcut: a retry on a later day names new branches, so a cause opened before the
        failure gets a second draft PR; dedupe by cause if that happens."""
        if not nonempty(self.manifest):
            return False, []
        lines = ["", "## PRs opened by distill", ""]
        bad = f"{self.manifest} is not JSON objects, one per line"
        try:
            entries = json_stream(read(self.manifest))
        except ValueError:
            entries = []
        if not entries or not all(isinstance(e, dict) for e in entries):
            self.write_report(lines + [f"- none: {bad}"])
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
            elif (origin := self.git(repo, "remote", "get-url", "origin")) is None:
                # A repo with no remote yet: the branch stays for Juan, the run stays good.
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
        self.write_report(lines)
        if failed:
            raise RuntimeError(f"a push, PR open or pr row failed; see {self.report}")
        return True, urls

    @staticmethod
    def git(repo, *args):
        """git's stdout, or None when it fails."""
        done = subprocess.run(["git", "-C", repo, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        return done.stdout if done.returncode == 0 else None

    def diff(self, repo, branch):
        """(changed lines, whether a path does not end .md) of branch against origin/main;
        0 lines when the diff fails or is empty. A binary file counts a million lines. Paths
        are split on NUL, never on lines."""
        out = self.git(repo, "diff", "--numstat", "-z", "--no-renames", f"origin/main...{branch}") or ""
        files = [f.split("\t", 2) for f in out.split("\0") if f]
        return (sum(10 ** 6 if a == "-" else int(a) + int(d) for a, d, _ in files),
                any(not name.endswith(".md") for _, _, name in files))

    def push_and_open(self, repo, origin, branch, title, body):
        """Pushes branch and returns the URL of its open PR, opened as a draft when there is
        none, or None when the push or the open fails. The push's output, and a process a
        hook leaves, go to the log, never a pipe."""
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

    def cause_rows(self, tasks):
        """Per causes line: its lesson row; "unknown" when tasks lack the lesson; False when
        it is not an object, lacks a ledger, seq or cause key, or the cause is neither null
        nor a slug; for a claimed fix (a line with pr naming no lesson) (cause, pr), or False
        unless its cause is a slug and its pr a GitHub pull URL."""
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
            else:
                found = ids.get(key(c["ledger"], c["seq"]))
                out.append({"v": 1, "at": self.now, "kind": "lesson", "ledger": c["ledger"], "seq": c["seq"],
                            **found, "cause": c["cause"]} if found else "unknown")
        return out

    def record_causes(self):
        """Appends the causes file's rows to outcomes.jsonl and reports the window's lessons
        left with no row, the lines refused, and each claimed fix not recorded. A refused
        line never fails the run; a failed claim append raises after the others."""
        tasks = json_stream(read(self.records))
        new = []
        if nonempty(self.causes):
            new = self.cause_rows(tasks)
            # shortcut: an older lesson is checked against a retro of every closed task,
            # two gh calls each; give retro a switch to skip PR counts if that gets slow.
            if "unknown" in new:
                with open(self.log, "ab") as log, open(self.all_records, "wb") as out:
                    subprocess.run([RETRO], stdout=out, stderr=log, check=True)
                new = self.cause_rows(json_stream(read(self.all_records)))
            self.append([r for r in new if isinstance(r, dict)])
        done = {key(r.get("ledger"), r.get("seq")) for r in self.outcome_rows("lesson")}
        window = [key(t.get("ledger"), lesson.get("seq")) for t in tasks for lesson in t["lessons"]]
        lines = ["", "## Outcomes recorded by distill", "",
                 f"- lessons left unassigned: {sum(k not in done for k in window)} of {len(window)}"]
        refused = sum(1 for r in new if r is False or r == "unknown")
        if refused:
            lines.append(f"- cause lines refused: {refused}")
        failed = None
        # Each claimed fix accepted: a merged PR distill did not open, code from its files.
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
        """Adds to the report each cause a fresh retro shows back after its merged fix, with
        each window task created at or after the merge (merged_at from retro), or none when
        every window task with it is older, and returns the notice's suffix naming those PRs.
        shortcut: a second retro costs two gh calls per task in the window; split the join out when that is slow."""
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

    def run(self):
        """The run, in order; the cursor write is its last step. Returns the exit status."""
        self.since = self.read_cursor()
        if not self.dry:
            if os.path.exists(self.outcomes) and not os.access(self.outcomes, os.R_OK | os.W_OK):
                notify(f"distill: cannot read or write {self.outcomes}")
                return 1
            self.refresh_prs()
        # What leads did after each wake, as labels; a failure costs only a note, never the run.
        try:
            rows, wakes, notes = actions.sync(self.state, write=not self.dry)
            repeated = actions.summary(rows, wakes, notes)
        except Exception as exc:
            notes, repeated = [f"- actions sync failed: {type(exc).__name__}"], None
        with open(self.records, "wb") as out:
            subprocess.run([RETRO, "--since", self.since], stdout=out, check=True)
        if not nonempty(self.records):
            if not self.dry:
                self.write_cursor()
            print(f"distill: no closed tasks since {self.since}")
            for note in notes:
                print(f"distill: actions: {note[2:]}", file=sys.stderr)
            return 0

        # Earlier distill commits on main in both repos, so the session needs no git log
        # outside a worktree to find the lines it may retire.
        earlier = "".join(self.git(repo, "log", "main", "--grep=^distill:", f"--format={repo} %h %ad %s",
                                   "--date=short") or "" for repo in (self.src, CLAUDE)).rstrip("\n")
        prompt = "\n".join([
            read(os.path.join(HERE, "..", "agents", "distill.md")).rstrip("\n"), "",
            f"Records: {self.records}", f"Report: {self.report}",
            f"Window start: {self.since}", f"PR manifest: {self.manifest}", f"Outcomes: {self.outcomes}",
            f"Causes: {self.causes}", f"PR cap: {MAX_PRS} PRs, each at most {MAX_LINES} changed lines",
            f"Repeated fixes: {self.actions}",
            "Earlier distill commits:", earlier or "none"])
        if self.dry:
            print(prompt)
            print(f"\nRepeated fixes (dry run, not written):\n{repeated or 'none, the actions sync failed'}")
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
        with open(self.log, "wb") as log:
            status = subprocess.run(["claude", "-p", prompt, "--model", "opus", "--effort", "high",
                                     "--permission-mode", "dontAsk", "--allowedTools", *ALLOWED,
                                     "--add-dir", CLAUDE, "--add-dir", self.state],
                                    stdout=log, stderr=subprocess.STDOUT).returncode
        if status != 0:
            raise RuntimeError(f"the session exited {status}")
        if notes:
            self.write_report(["", "## Actions sync", "", *notes])
        listed, urls = self.open_prs()
        self.record_causes()
        suffix = self.failed_fixes()
        if listed and not urls:
            notice = f"distill opened no PRs; see {self.report}{suffix}"
        else:
            notice = f"{' '.join(urls) or 'no changes'}{suffix}"
        self.write_cursor()  # the last step; only the notice, built above, comes after it
        notify(notice)
        return 0

    def read_cursor(self):
        """The last good run's time; seven days back when there is none. A cursor that
        cannot be read raises: a fallback window would skip tasks once the run moves it."""
        try:
            with open(self.cursor) as f:
                return f.read().rstrip("\n")
        except FileNotFoundError:
            return time.strftime(ISO, time.gmtime(time.time() - 7 * 86400))

    def write_cursor(self):
        """Moves the cursor: the new time goes to a new temp file beside it (no name to follow),
        with the old cursor's mode (0600 for a first one), made durable, then renamed over it and
        the rename made durable. The rename is the commit point: a failure before it leaves the old
        cursor whole, removes only the temp file and fails the run; after it, the cursor has moved,
        so a failed directory fsync is only a warning."""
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
    out = f"{state}/distill"
    os.makedirs(out, exist_ok=True)
    # One run per state: a second run, dry or not, would share the run files and the cursor.
    # The lease is this process's own open file; no child inherits it.
    lock = f"{out}/distill.lock"
    lease = open(lock, "a")
    try:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        notify(f"distill: another run holds {lock}")
        return 1
    run = Distill(state, arg == "--dry-run")
    try:
        return run.run()
    except Exception as exc:  # any local failure: the run fails and the cursor stays
        text = f"distill: {type(exc).__name__}: {exc}\n"
        sys.stderr.write(text)
        with contextlib.suppress(OSError), open(run.log, "a") as f:
            f.write(text)
        notify(f"distill failed; see {run.log}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
