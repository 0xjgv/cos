#!/usr/bin/env python3
"""cos verify: run a task's check on its worktree's HEAD merged onto the default branch's tip, in a clean worktree of
cos's own, and record the verdict at that HEAD; and cos evidence: the verdict on a task's PR head (judge), which cos
queue stalls a ready PR on.

usage: cos verify [<task>]
       cos evidence <task>

The task, $LEDGER_AS by default, is read with ledger show --json (task): its check and worktree fields. It refuses a
ledger show that fails (ledger show failed: <its message>), a done or dropped task (no open task), a request (a request,
not a lead's task), the chief's own (not a lead's task), one with no check field (nothing to verify: cos evidence stays
its gate), and a dirty worktree (commit first; .cos/ is added to the repo's info/exclude, so it is no dirt). At the
worktree's HEAD H, under <state root>/verify/ (COS_STATE, else ${XDG_STATE_HOME:-~/.local/state}/cos), it:
  - holds an exclusive flock on H.running while it runs (the file stays after): a second run at H refuses once a
    second of tries fails (a judge's shared lock lasts one read), and a marker no live run locks, as a SIGKILLed run
    leaves it, is no run;
  - fetches origin's default branch (origin/HEAD, else main) into a ref of its own: its tip B is the base, and M,
    the merge-base of B and H, is where H forked from it;
  - makes C, the commit the check runs on, what landing H on B lands: H itself when H holds B or B holds H, else H
    merged into B, as GitHub merges a PR into its base: git merge-tree --write-tree B H, which reads B's
    .gitattributes, not the checkout's (GIT_ATTR_SOURCE), its tree committed by git commit-tree with B the first
    parent and H the second, a fixed author and committer (MERGER) dated a second after the newer parent's committer
    date, and no signature, so the same H and B make the same C. A merge that conflicts fails H with no check run
    (conflicts with <default>@<B sha7>: <paths>, a path's bytes that are not UTF-8 escaped; exit, merged and log
    null);
  - checks C out with git worktree add --detach under work/ (hooks and sparse checkout off) and removes it with git
    worktree remove --force when it ends, interrupted or not; no git command, nor ledger show, nor the check, sees
    the caller's repository-local git variables (git rev-parse --local-env-vars: GIT_DIR, GIT_INDEX_FILE,
    GIT_SHALLOW_FILE, ...) or GIT_NAMESPACE, and replace objects are off;
  - runs the check in its checkout (bash -o pipefail -c, stdin /dev/null), in its own process group, its output to
    H.<attempt>.log (attempt: the UTC time and the pid), which only this run's record names: a run that publishes
    no record deletes it, so an interrupted run leaves an earlier record and its log as they were;
  - fails when the check exits non-zero, moves HEAD from C or changes tracked files, or leaves a checkout whose HEAD
    or status git cannot read or cannot start on (could not read the checkout after the check: <the error>);
  - then runs the proofs (read_evidence, prove) of the evidence file the task's evidence field names, written at H,
    each failing H as the check does or past PROOF_S seconds; on a task cos start set evidence_shape=2 on, no such
    field or file, one it cannot read or one at another sha fails H too;
  - writes H.json through a temp file: sha (H), clone (the repo's git dir), base (B), default_branch (its name),
    merge_base (M), merged (C), verifier (<cos version>@<commit>), command, exit, verdict (pass or fail), why (each
    failure), proofs, wall_s (the check and every proof), load (the 1-minute load average before and after the check),
    log (its path) and at (UTC). A record an older cos wrote held units and skipped, which stay null, and no proofs.
It prints `verify: pass|fail at <sha7> in <n>s: <record>`, then each why, one a line, and exits 0 on a pass, 1 on a
fail, 2 when it refuses or cannot run, 130 when interrupted (no record, unless one was published right before the
interrupt). Then, when GitHub reads the task's PR (change.live) at H, it posts judge's verdict there (post).

read is the one reader of a record file, and moved the one judge of whether the base moved over the PR's files since.

cos evidence <task> prints judge's lines on the open task's PR head, read from GitHub (change.read), exit 0, else
each problem as `cos-evidence: <task>: <problem>` on stderr, exit 1, as for bad usage, a refused task or no PR read;
after a judge it posts the verdict too, which changes neither command's exit.

Runs under the system python3 (3.9); stdlib only.
"""
import fcntl
import functools
import json
import locale
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from stat import S_ISREG

import change
import keys
import profiles
import prstate
import shell
import spec
import waiting

HERE = Path(__file__).resolve().parent
USAGE = "usage: cos verify [<task>]"
NO_RECORD, RUNNING = "no record", "running"
NEEDS = "needs fields pr, worktree and evidence"
EVIDENCE_MAX = 1 << 20  # bytes: the most of a lead's evidence file read
PROOF_S = 600  # seconds a proof runs before cos verify ends it
FETCH_S = 30  # seconds moved's fetch of the base's tip runs before it is ended: the wakes pass waits for it
SHA = re.compile(r"[0-9a-f]{40,64}")
TEAMMATE = re.compile(r"[a-z0-9][a-z0-9-]*")  # a teammate's name, its log's directory under <state root>/teammates
# The diff whose patch id names a change on the PR's base, in a repo with no config or attributes, its options pinned.
DIFF = ("-c", "core.attributesFile=/dev/null", "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--binary",
        "--full-index", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", "--unified=3", "--inter-hunk-context=0",
        "--diff-algorithm=myers", "--indent-heuristic", "--ignore-submodules=none", "--submodule=short")
# A judge reads the lead's repo and writes nothing there: a partial clone's missing object fails it, never fetched.
QUIET = {"GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}
# No hook of the lead's repo runs in a checkout or fetch of cos verify's, and a checkout holds the whole commit,
# whatever sparse checkout the lead's repo sets.
GIT = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.sparseCheckout=false")
# The author and committer of cos verify's merge commit, dated by its parents: the same head and base make the same
# commit.
MERGER = {"GIT_AUTHOR_NAME": "cos verify", "GIT_AUTHOR_EMAIL": "cos-verify@localhost",
          "GIT_COMMITTER_NAME": "cos verify", "GIT_COMMITTER_EMAIL": "cos-verify@localhost"}


class Refused(Exception):
    """Why this run cannot verify (exit 2)."""


@functools.lru_cache(maxsize=None)
def env():
    """The environment of every git command, of ledger show and of the check: without the caller's repository-local
    git variables, git's own list of them, or GIT_NAMESPACE, which would aim them at the caller's repo, index or
    history (a hook's GIT_DIR or GIT_INDEX_FILE, a GIT_SHALLOW_FILE), and with replace objects off, which would check
    out other contents than the SHA recorded."""
    done = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    if done.returncode:
        raise Refused("git rev-parse --local-env-vars failed")
    local = {*done.stdout.split(), "GIT_NAMESPACE"}
    return {**{k: v for k, v in os.environ.items() if k not in local}, "GIT_NO_REPLACE_OBJECTS": "1"}


def records():
    return profiles.state_root() / "verify"


def read(sha):
    """The record at sha, else None."""
    try:
        r = json.loads((records() / f"{sha}.json").read_text()) if SHA.fullmatch(sha) else None
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) else None


def checked(sha, command):
    """(why, record) of one read of the record at sha, under a shared lock on sha's marker that no run can take while
    it reads, and no record with no marker: why is None when no run holds the marker and the record at exactly sha is
    a pass of command throughout, and record is that pass, else why is one line and record None."""
    try:
        fd = os.open(records() / f"{sha}.running", os.O_RDONLY) if SHA.fullmatch(sha) else None
    except OSError:
        fd = None
    if fd is None:  # a run makes its marker before its record: read with none, a record could be a run's mid-way
        return NO_RECORD, None
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        r = read(sha)
    except BlockingIOError:
        return RUNNING, None
    finally:
        os.close(fd)
    if r is None:
        return NO_RECORD, None
    if r.get("sha") != sha:
        return "for another head", None
    if r.get("command") != command:
        return "for another command", None
    why = r.get("why")
    if isinstance(why, list) and why:
        return str(why[0]) or "failed", None
    if r.get("verdict") == "pass" and r.get("exit") == 0 and why == []:
        return None, r
    return ("failed" if r.get("verdict") == "fail" else "not a consistent pass"), None


def read_regular(p, limit, follow=False):
    """p's bytes, when p is a regular file of at most limit bytes as opened, its last part no symlink unless follow;
    else OSError. The open never blocks, so a FIFO named p is refused, not waited on."""
    fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK | (0 if follow else os.O_NOFOLLOW))
    try:
        st, data = os.fstat(fd), b""
        if S_ISREG(st.st_mode) and st.st_size <= limit:
            while len(data) <= limit:  # one byte past limit: grown since fstat
                chunk = os.read(fd, limit + 1 - len(data))
                if not chunk:
                    return data
                data += chunk
    finally:
        os.close(fd)
    raise OSError(f"{p}: not a regular file of at most {limit} bytes")


def escaped(text):
    """text with each character that cannot be shown escaped: \\xNN below U+0100, else \\uNNNN or \\UNNNNNNNN (a lone
    surrogate, a byte that was no UTF-8, as \\udcNN), so no field moves the cursor or starts a line of its own."""
    return "".join(c if c.isprintable() else f"\\x{ord(c):02x}" if ord(c) < 0x100 else
                   f"\\u{ord(c):04x}" if ord(c) < 0x10000 else f"\\U{ord(c):08x}" for c in text)


def line(value):
    """value, a string, else its JSON, with each run of whitespace one space."""
    return re.sub(r"\s+", " ", value if isinstance(value, str) else json.dumps(value))


def family(model):
    """The model family a model ID names by its first part, claude, gpt or gemini, else ""."""
    first = model.split("-")[0] if isinstance(model, str) else ""
    return first if first in ("claude", "gpt", "gemini") else ""


def patch_id(wt, base, x):
    """The id git patch-id --verbatim gives the diff (DIFF), run in an empty repo borrowing worktree wt's objects, from
    the one merge-base of base and x to x, as bytes: b"" for an empty diff, one that holds a NUL (patch-id reads no byte
    past it) or a count of merge-bases other than one; Refused when git fails."""
    plain = {**{k: v for k, v in env().items() if k not in ("GIT_DIFF_OPTS", "GIT_EXTERNAL_DIFF", "GIT_ATTR_SOURCE")},
             **QUIET}
    alone = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1"}  # no config

    def run(what, args, data=b"", where=wt, **more):
        try:
            done = subprocess.run([*GIT, "-C", where, *args], input=data, capture_output=True, env={**plain, **more},
                                  timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Refused(f"git {what}: {e}") from None
        if done.returncode:
            err = done.stderr.decode(errors="replace").strip().splitlines() or ["no output"]
            raise Refused(f"git {what} failed: {err[-1]}")
        return done.stdout

    forks = run("merge-base", ("merge-base", "--all", base, x)).split()
    if len(forks) != 1:
        return b""
    objects = os.fsdecode(run("rev-parse", ("rev-parse", "--path-format=absolute", "--git-path", "objects"))[:-1])
    with tempfile.TemporaryDirectory() as empty:  # an OSError of its own is the caller's to catch
        run("init", ("init", "-q", "--bare", "--template=", f"--object-format=sha{1 if len(base) == 40 else 256}", empty),
            **alone)
        diff = run("diff", (*DIFF, forks[0].decode(), x, "--"), where=empty, GIT_OBJECT_DIRECTORY=objects, **alone)
    return b"" if b"\0" in diff else (run("patch-id", ("patch-id", "--verbatim"), diff).split() or [b""])[0]


def keeps(wt, base, at, head):
    """Whether head keeps a review given at commit at: at is head, or a commit (40 to 64 hex digits) whose change on
    the PR's base commit base has head's patch id, neither empty (patch_id); Refused when git cannot say."""
    if at == head:
        return True
    if not SHA.fullmatch(at):
        return False
    if not isinstance(base, str) or not SHA.fullmatch(base):
        raise Refused("the PR names no base commit")
    mine = patch_id(wt, base, at)
    return bool(mine) and mine == patch_id(wt, base, head)


def needs(t):
    """(pr, worktree, evidence file) of task t, the file under the worktree unless its path is absolute; None unless
    each field is a string, not empty."""
    f = t.get("fields") or {}
    pr, wt, ev = f.get("pr"), f.get("worktree"), f.get("evidence")
    if not all(isinstance(v, str) and v for v in (pr, wt, ev)):
        return None
    return pr, wt, ev if ev.startswith("/") else f"{wt}/{ev}"


def read_evidence(ev, legacy):
    """(evidence file ev's JSON, from one read (read_regular), None), else (None, the problem): not there, unreadable,
    not one JSON object, or of no shape cos evidence's help names. Its criteria come back as {criterion, command,
    tests ([] when absent)} for one cos verify runs and {criterion, command, claimed: {exit, tail}} for one marked
    run: false, as a legacy task's older {criterion, command, exit_code, output_tail, pass} reads too."""
    try:
        doc = json.loads(read_regular(ev, EVIDENCE_MAX, follow=True))
    except FileNotFoundError:
        return None, f"no evidence file {ev}"
    except OSError as e:
        return None, str(e)
    except (ValueError, RecursionError):
        doc = None
    if not isinstance(doc, dict):
        return None, f"{ev} is not one JSON object"
    lacks = None, (f"{ev} lacks pr, sha, criteria[{{criterion, command, optional tests}} or {{criterion, command, "
                   "run: false, claimed: {exit, tail}}], assumptions or open_risks")
    if not (isinstance(doc.get("pr"), str) and isinstance(doc.get("sha"), str)
            and isinstance(doc.get("assumptions"), list) and isinstance(doc.get("open_risks"), list)):
        return lacks
    found = []
    for c in doc["criteria"] if isinstance(doc.get("criteria"), list) else [None]:
        if not (isinstance(c, dict) and isinstance(c.get("criterion"), str) and c["criterion"].strip()
                and isinstance(c.get("command"), str)):
            return lacks
        said, tests, kept = c.get("claimed"), c.get("tests", []), {"criterion": c["criterion"], "command": c["command"]}
        old = c.get("exit_code")
        if {"exit_code", "output_tail", "pass"} & c.keys():  # main's shape whole, its exit kept as given
            if not (legacy and isinstance(old, (int, float)) and not isinstance(old, bool)
                    and isinstance(c.get("output_tail"), str) and isinstance(c.get("pass"), bool)):
                return lacks
            found.append({**kept, "claimed": {"exit": old, "tail": c["output_tail"]}, "pass": c["pass"]})
        elif "run" in c or "claimed" in c:
            if not (c.get("run") is False and isinstance(said, dict) and type(said.get("exit")) is int
                    and isinstance(said.get("tail"), str)):
                return lacks
            found.append(dict(kept, claimed={"exit": said["exit"], "tail": said["tail"]}))
        elif c["command"].strip() and isinstance(tests, list) and all(isinstance(t, str) and t for t in tests):
            found.append(dict(kept, tests=tests))
        else:
            return lacks
    return (dict(doc, criteria=found), None) if found else lacks


@functools.lru_cache(maxsize=None)
def fetched(clone, tip):
    """Why a fetch of commit tip into clone, onto no ref, failed, else "": tried once a process, as a wakes pass is."""
    try:
        git("-C", clone, "fetch", "-q", "--no-tags", "--no-write-fetch-head", "origin", tip, extra=QUIET, timeout=FETCH_S)
        return ""
    except (Refused, subprocess.TimeoutExpired) as e:
        return str(e) if isinstance(e, Refused) else f"git fetch ran past {FETCH_S} s"


def moved(r, pr, fetch=False):
    """None for no rule: r, the head's record, is no pass, its base is pr's base's tip, pr's base is another branch or r
    names no clone (an older cos's); else {sha, base, branch, tip, paths, change, why}: paths what both the head, from
    where it forked, and the branch, since base, change, compared as bytes, shown escaped, change the branch's newest
    commit to a file of the head's, else its tip, why what failed. pr's own moved of these commits stands unless it
    failed. fetch gets a tip the clone lacks."""
    m = {"sha": r.get("sha"), "base": r.get("base"), "branch": r.get("default_branch"), "tip": pr.get("base_sha")}
    if r.get("verdict") != "pass" or not r.get("clone") or m["branch"] != pr.get("base") or m["tip"] == m["base"]:
        return None
    had = pr.get("moved") if m.items() <= (pr.get("moved") or {}).items() else None
    if had and not had["why"]:
        return had
    run = functools.partial(git, "-C", r["clone"], extra={**QUIET, "GIT_LITERAL_PATHSPECS": "1"}, raw=True)

    def changed(*trees):
        out = run("diff-tree", "-r", "-z", "--name-only", "--no-renames", "--ignore-submodules=none", *trees)
        return set(filter(None, out.split(b"\0")))
    paths, change, why = [], (m["tip"] or "")[:12], ""
    try:
        if not SHA.fullmatch(m["tip"] or ""):
            raise Refused(f"GitHub named no tip of {m['branch']}")
        try:
            run("cat-file", "-e", m["tip"] + "^{commit}")
        except Refused as lacks:
            cause = fetched(r["clone"], m["tip"]) if fetch else (had or {}).get("why") or str(lacks)
            if cause:
                raise Refused(cause) from None
        # From their merge-base, so a tip GitHub read before base, an ancestor of it, changed nothing.
        mine = changed(r["merge_base"], r["sha"])
        both = sorted(mine & changed("--merge-base", m["base"], m["tip"]))
        paths = [escaped(p.decode(errors="backslashreplace")) for p in both]
        if paths:
            change = run("rev-list", "-1", "--first-parent", m["tip"], "^" + m["base"], "--", *mine).decode()[:12]
    except (Refused, OSError) as e:  # paths found stand, whatever failed after
        why = "" if paths else escaped(str(e))
    return dict(m, paths=paths, change=change, why=why)


def judge(t, pr, fetch=False):
    """(problems, lines, record, rules, labels, status) on task t's PR head: t as ledger show --json gives it, pr as
    change.read does. No problem: verified, lines what cos evidence prints, record the passing cos verify record
    (checked) or None, rules the rows ({id, rule, kind}) of the counted review on a task with a brief, labels the
    lines among them cos queue shows, and status the description post gives. It never raises and posts nothing."""
    try:
        return verdict(t, pr, fetch)
    except Exception as e:  # a judge that cannot finish verifies nothing
        return [escaped(f"could not judge: {type(e).__name__}: {e}")], [], None, [], [], ""


def verdict(t, pr, fetch):
    """judge's verdict: the evidence file (read_evidence) must be read, for the task's PR, or that alone is the
    problem; then each check below adds its own, in the order cos evidence prints them. A legacy task, which cos start
    began before it set evidence_shape=2, needs no red-green proof."""
    tid, f = t["id"], t.get("fields") or {}
    if not prstate.has_lead(t):
        return ["not a lead's task"], [], None, [], [], ""
    got = needs(t)
    if got is None:
        return [NEEDS], [], None, [], [], ""
    task_pr, wt, ev = got
    head, url, legacy = pr["sha"], pr["url"], f.get("evidence_shape") != "2"
    doc, problem = read_evidence(ev, legacy)
    if problem:
        return [escaped(problem)], [], None, [], [], ""
    sha, key = doc["sha"], keys.change_key(doc["pr"])
    if doc["pr"] != url and not (key and key in (keys.change_key(task_pr), keys.change_key(url))):
        return [escaped(f"evidence is for {doc['pr']}, task PR is {url}")], [], None, [], [], ""

    problems = []
    if len(sha) < 7 or not head.startswith(sha):
        problems.append(f"stale: evidence at {sha}, PR head {head}")
    problems += [f"fails: {c['criterion']} (exit {c['claimed']['exit']}): {c['command']}" for c in doc["criteria"]
                 if c.get("pass") is False]  # a legacy criterion its lead said fails
    review = doc.get("review")
    if not (isinstance(review, list) and 1 <= len(review) <= 3 and all(
            isinstance(p, dict) and all(isinstance(p.get(k), str) and re.search(r"\S", p[k]) for k in ("where", "why"))
            for p in review)):
        problems.append("review: needs 1 to 3 {where: <file:line>, why: <what to check there>}, the places a reviewer "
                        "should read first")
    consults = doc.get("consults", [])
    if not (isinstance(consults, list) and all(
            isinstance(c, dict) and all(isinstance(c.get(k), str) for k in ("teammate", "thread", "question", "outcome"))
            for c in consults)):
        problems.append("consults: needs a list of {teammate, thread, question, outcome}, each a string: the teammates "
                        "the lead asked")
        consults = []
    ran, record, proven, reason, briefed = None, None, [], None, isinstance(f.get("brief"), str) and f["brief"]
    if f.get("check"):
        why, record = checked(head, f["check"])
        if why is None:
            ran = f"verify: {f['check']} passed at {head[:7]} ({records() / f'{head}.json'})"
            proven = [p for p in record.get("proofs") or [] if "claimed" not in p]  # an older cos wrote no proofs
            if [(p.get("criterion"), p.get("command"), p.get("tests")) for p in proven] != [
                    (c["criterion"], c["command"], c["tests"]) for c in doc["criteria"] if "tests" in c]:
                problems.append(f"verify: the record at {head[:7]} ran other criteria than {ev} lists; run cos verify")
        else:
            problems.append(f"verify: {why}; run cos verify")
    over = moved(record or {}, pr, fetch) or {}
    red = [p for p in proven if "base" in p]  # in a passing record, red on the base
    if record and briefed and not legacy and not red:
        try:
            reason, unread = spec.red_green(Path(f["brief"]).read_text(encoding="utf-8", errors="replace")), ""
        except OSError as e:
            unread = f" (brief {f['brief']}: {e})"
        if not reason:
            problems.append("red-green: no proof went red on the base and green at the head; give a criterion that "
                            "proves the change its tests (cos help evidence), or the brief states red-green: none, "
                            f"<reason> under ## Done criteria{unread}")

    asked, skills = str(f.get("done_items") or ""), len([s for s in (f.get("requires") or "").split(",") if s])
    asked = int(asked) if asked.isdecimal() else asked and problems.append(f"done_items is {line(asked)}, not a number")
    if isinstance(asked, int) and len(doc["criteria"]) < asked + skills:  # an older cos set no done_items
        problems.append(f"criteria: {len(doc['criteria'])} in {ev}, fewer than the {asked + skills} asked: one per done "
                        f"criterion, in order ({asked}, done_items), then one skill <name> per skill ({skills}, requires)")

    # A model that names no family, as an alias (opus) does, leaves the harness's: agy's only when it runs a gemini one.
    harness = f.get("harness") if isinstance(f.get("harness"), str) else ""
    mine = family(f.get("model")) or ("claude" if harness.startswith("claude:") else "gpt" if harness.startswith(
        "codex:") else "gemini" if re.fullmatch(r"agy:gemini(?:[-:].*)?", harness, re.S) else "")
    teammates, consulted, reviews, independent, unjudged = profiles.state_root() / "teammates", [], [], None, None
    for c in consults:
        name, thread, outcome = line(c["teammate"]), line(c["thread"]), line(c["outcome"])
        log = teammates / name / "requests.jsonl"
        logged = waiting.entries(log)[0] if TEAMMATE.fullmatch(name) and log.is_file() else []
        found = [(n, e) for n, e in enumerate(logged) if e.get("session") == thread and e.get("outcome") == "answered"
                 and (e.get("from") == tid or str(e.get("from")).startswith(tid + " via "))]
        if not found:
            consulted.append(f"unverified: consult: {name} {thread}: {outcome} (no answer to {tid} on that thread in "
                             "this machine's teammate log)")
            continue
        consulted.append(f"consult: {name} {thread}: {outcome}")
        if name == "reviewer" or name.startswith("reviewer-"):  # only a reviewer's answer is a review
            reviews += [(n, name, thread, e) for n, e in found if mine and family(e.get("model")) not in ("", mine)]
    # The latest answer whose head keeps accepts counts (by time, place in its log, teammate: never the consults' order)
    # and, with a brief, none older past one keeps cannot judge. After the break, name, thread, at and e stay its own.
    for _, name, thread, e in sorted(reviews, key=lambda r: (str(r[3].get("time") or ""), *r[:2]), reverse=True):
        at = str(e.get("head") or "")
        try:
            if keeps(wt, pr.get("base_oid"), at, head):
                independent = f"independent review: {name} {thread} ({e.get('model') or ''}) at {at[:7]}"
                break
        except (Refused, OSError) as why:  # a scratch repo it could not make, too
            unjudged = f"{at[:7]}: {why}"
            if briefed:  # its rules are the counted answer's; with no brief, an older answer at the head still counts
                break
    if not independent and f.get("needs_review"):
        if unjudged:  # a git failure is no verdict on the review
            problems.append(f"independent review: could not judge the answer at {unjudged}")
        elif not mine:
            problems.append(f"independent review: {tid}'s model and harness name no family (claude, gpt or gemini) to "
                            "tell another by")
        else:
            problems.append(f"independent review: none at {head[:7]}: no reviewer (a teammate named reviewer or "
                            f"reviewer-<x>) of another model family than {mine} answered a consult in this machine's "
                            "teammate log, at that head or at an earlier one whose diff on the base has its patch id; "
                            "ask one here (cos teammate ask reviewer, or reviewer-<x>) with the diff")
    rows, rules = [], []
    if not briefed:
        rules = [f"unverified: rules: {tid} has no brief"]
    elif independent and isinstance(e.get("rules"), list):
        rows = e["rules"]
        unasked = [f"unasked: {r['id']}{' (deletes data)' * (r['kind'] == 'deletes data')}: {r['rule']}"
                   for r in rows if r["kind"] != "asked"]
        rules = [f"rules: {len(rows) - len(unasked)} asked, {len(unasked)} unasked", *unasked]
    elif independent:
        none = f"answer at {at[:7]} parsed none: {e.get('rules_error') or 'it was logged before cos read one'}"
        if f.get("needs_review"):
            problems.append(f"rules: ask {name} --thread {thread} per cos help teammate (new thread: full review, add "
                            f"to consults) to end its answer with <<<cos-rules>>>, ## Rules, ## Writers, ## Deleting "
                            f"paths and <<<end-cos-rules>>>; its {none}")
        else:
            rules = [f"unverified: rules: {name}'s {none}"]
    if over.get("paths"):
        problems.append(prstate.moved_line(over))
    if problems:
        return [escaped(p) for p in problems], [], None, rows, [], ""

    def count(n):
        return f"{n} criterion" if n == 1 else f"{n} criteria"

    def shown(p):
        if p not in red:
            return f"ran: {p['criterion']}: {p['command']}"
        return f"red-green: {p['criterion']}: exit 0 at the head, exit {p['base']['exit']} on the base: {p['command']}"

    word = [c["criterion"] for c in doc["criteria"] if "claimed" in c or not f.get("check")]  # no check: none ran
    parts = ((len(proven) - len(red), "run"), (len(red), "red-green"), (len(word), "on the lead's word"))
    labels = [f"{count(len(word))} on the lead's word: {'; '.join(word)}"] if word else []
    if over.get("why"):
        labels.append(f"base check could not run: {over['why']}")
    if reason:
        labels.append(f"red-green: none, {reason}")
    if legacy and briefed and f.get("check") and not red:
        labels.append(f"red-green: not required: {tid} was started before cos ran proofs")
    skipped = "independent review: not required: no needs_review on the task" + (
        f"; could not judge the answer at {unjudged}" if unjudged else "")
    lines = [f"ok {tid}: {count(len(doc['criteria']))} at {sha} ({', '.join(f'{n} {w}' for n, w in parts if n)})",
             *filter(None, (ran,)), *map(shown, proven), independent or skipped, *consulted, *rules,
             *labels, *(f"review: {line(p['where'])}: {line(p['why'])}" for p in review),
             *(f"unproven: {line(risk)}" for risk in doc["open_risks"])]
    status = " · ".join(["check ok" if record else "no check", *(f"{n} {w}" for n, w in (
        (len(red), "red-green"), (len(proven) - len(red), "run"), (len(word), "claimed")) if n),
        f"review {family(e.get('model'))}" if independent else "no review",
        *[f"{n} unasked" for n in [sum(r["kind"] != "asked" for r in rows)] if n]])
    return [], [escaped(x) for x in lines], record, rows, [escaped(x) for x in labels], status


def post(pr, problems, status):
    """Post a judge's verdict on pr (change.live's state) as its head's commit status cos, success described by status
    or failure by `failed: <the first problem>`, cut to 139 characters, as cos-gh's account of an owner gh auth status
    lists logged in, once per verdict at a head of a repo (<head>.<owner>.<repo>.status, under its lock); print what
    came of it, and a status file it could not write after a post as `(not kept: <why>)`."""
    owner, repo = keys.change_ref(pr["url"], strict=True)[1][:2]
    done = None
    try:
        done = subprocess.run([os.environ.get("COS_GH_BIN") or "gh", "auth", "status", "--hostname", "github.com",
                               "--json", "hosts"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        mine = {h["login"].lower() for h in json.loads(done.stdout)["hosts"]["github.com"] if h["state"] == "success"}
    except (OSError, ValueError, LookupError, TypeError, AttributeError, subprocess.TimeoutExpired) as e:
        err = (done.stderr.strip().splitlines() if done else []) or [str(e)]
        return shell.write(1, escaped(f"status: not posted: gh auth status failed: {err[-1]}") + "\n")
    if owner not in mine:
        return
    state, desc = ("failure", f"failed: {problems[0]}") if problems else ("success", status)
    desc = desc if len(desc) <= 139 else desc[:138] + "…"
    kept, said = {"state": state, "description": desc, "posted": True, "error": None}, ""
    try:
        records().mkdir(parents=True, exist_ok=True)
        with open(records() / f"{pr['sha']}.{owner}.{repo}.status", "a+b") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.seek(0)
            if fh.read() == json.dumps(kept).encode():
                return
            try:
                prstate.gh(pr["url"], "api", "-X", "POST", f"repos/{owner}/{repo}/statuses/{pr['sha']}", "-f",
                           f"state={state}", "-f", "context=cos", "-f", f"description={desc}", check=True)
                said = f"status: posted {state}: {desc}"
            except prstate.Failed as e:
                kept.update(posted=False, error=escaped(str(e)))
                said = f"status: not posted: {kept['error']}"
            fh.truncate(0)  # the file opened to append: the write lands at its start
            fh.write(json.dumps(kept).encode())  # shortcut: no fsync, as a lost file only posts the same status again
    except OSError as e:  # a status file it cannot keep: posted or not, the verdict stands
        said = f"{said} (not kept: {escaped(str(e))})" if said else f"status: not posted: {escaped(str(e))}"
    shell.write(1, said + "\n")


def verified_on(r, wt):
    """`verified on <default>@<base sha7>` of record r, `, <n> behind` after it while origin's default branch, as
    worktree wt's clone last fetched it, is n > 0 commits past that base (omitted when git cannot answer); None for a
    record that names no default branch, one written before cos verify ran the merge onto the base."""
    base, branch = r.get("base"), r.get("default_branch")
    if not isinstance(base, str) or not SHA.fullmatch(base) or not isinstance(branch, str) or not branch:
        return None
    n = 0
    try:
        if wt:  # git -C "" would count in the caller's own directory
            # The range starts with the SHA, so no field of the record reads as an option.
            done = subprocess.run([*GIT, "-C", wt, "rev-list", "--count", f"{base}..refs/remotes/origin/{branch}"],
                                  capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env(), timeout=10)
            n = int(done.stdout) if done.returncode == 0 else 0
    except (OSError, ValueError, subprocess.TimeoutExpired, Refused):
        pass
    return f"verified on {branch}@{base[:7]}" + (f", {n} behind" if n > 0 else "")


def git(*args, extra=None, raw=False, timeout=None):
    """git's stdout, stripped and decoded as a path (os.fsdecode), its environment env() and extra; its bytes
    unstripped when raw; Refused naming its stderr's last line, with ssh's cause before it and not the advice after it
    when a fetch fails there, a byte the locale cannot decode replaced, when it fails; TimeoutExpired past timeout s."""
    done = subprocess.run([*GIT, *args], capture_output=True, stdin=subprocess.DEVNULL, env={**env(), **(extra or {})},
                          timeout=timeout)
    if done.returncode:
        err = done.stderr.decode(locale.getpreferredencoding(False), "replace").strip()
        err, ssh, _ = err.partition("\n\nPlease make sure you have the correct access rights")
        raise Refused(f"git {' '.join(args[2:4])} failed: "
                      + "; ".join((err.splitlines() or ["no output"])[-2 if ssh else -1:]))
    return done.stdout if raw else os.fsdecode(done.stdout).strip()


def task(name):
    """Open task name of a lead, no request, per ledger show --json, else Refused saying why, without the name."""
    try:
        done = subprocess.run(["ledger", "show", "--json", name], capture_output=True, text=True, errors="replace",
                              env=env())
        t = json.loads((done.stderr.strip() or done.stdout) if done.returncode else done.stdout)  # errors go to stderr
    except OSError as e:
        raise Refused(f"ledger show failed: {escaped(str(e))}") from None
    except ValueError:  # output that is not JSON
        t = None
    if done.returncode:
        why = t.get("message") if isinstance(t, dict) else None
        if not isinstance(why, str) or not why.strip():
            why = (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]
        raise Refused(f"ledger show failed: {escaped(why)}")
    if not isinstance(t, dict) or t.get("id") != name or t.get("state") in ("done", "dropped"):
        raise Refused("no open task")
    if (t.get("fields") or {}).get("kind") == "request":
        raise Refused("a request, not a lead's task")
    if not prstate.has_lead(t):
        raise Refused("not a lead's task")
    return t


def clean(name, wt):
    """HEAD of worktree wt, refusing a dirty one. .cos/ goes in the repo's info/exclude first, so the lead's evidence
    there is no dirt."""
    try:
        sha = git("-C", wt, "rev-parse", "--verify", "-q", "HEAD")
    except Refused:
        raise Refused(f"{name}: {wt} is not a git worktree with a commit") from None
    x = Path(git("-C", wt, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "info" / "exclude"
    try:
        if ".cos/" not in (x.read_text().splitlines() if x.exists() else []):
            x.parent.mkdir(parents=True, exist_ok=True)
            with x.open("a") as f:
                f.write(".cos/\n")
    except OSError:
        raise Refused(f"{name}: cannot write {x}") from None
    if git("-C", wt, "status", "--porcelain", "-z", "--untracked-files=all", raw=True):
        raise Refused(f"{name}: {wt} has uncommitted changes: commit first")
    return sha


def claim(marker):
    """marker's descriptor, holding its exclusive lock until it is closed or this process ends, else None while
    another run holds it. The file stays: unlinked, a run could lock its old inode while the next locks a new one.
    A judge's shared lock lasts one read, so a second of tries outlasts it."""
    fd = os.open(marker, os.O_RDWR | os.O_CREAT, 0o644)
    for _ in range(20):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            time.sleep(0.05)
    os.close(fd)
    return None


def base_tip(wt):
    """(the tip of origin's default branch, fetched now into a ref of this run's own, which no other fetch moves, that
    branch's name)."""
    ref = subprocess.run([*GIT, "-C", wt, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
                         capture_output=True, text=True, env=env()).stdout.strip()
    default = ref[len("origin/"):] if ref.startswith("origin/") else "main"
    mine = f"refs/cos-verify/base-{os.getpid()}"
    try:
        # No FETCH_HEAD: the lead's own, of a fetch of its own, stays what it merges next.
        git("-C", wt, "fetch", "-q", "--no-write-fetch-head", "origin", f"+refs/heads/{default}:{mine}")
        return git("-C", wt, "rev-parse", "--verify", f"{mine}^{{commit}}"), default
    finally:
        subprocess.run([*GIT, "-C", wt, "update-ref", "-d", mine], capture_output=True, env=env())


def merge(wt, sha, base, fork):
    """(the commit that landing sha on base lands, []): base when it holds sha already, sha when sha holds base (fork,
    their merge-base, is one of them), else sha merged into base, as GitHub merges a PR into its base: git merge-tree
    --write-tree's tree of base, then sha, by base's own attributes (GIT_ATTR_SOURCE), not the checkout's, committed by
    git commit-tree with base the first parent, by MERGER, unsigned, dated a second after the newer parent's committer
    date; (None, the paths the merge conflicts on, a byte that is not UTF-8 escaped) when it conflicts. No worktree is
    touched: only objects are written."""
    if fork == sha:
        return base, []
    if fork == base:
        return sha, []
    done = subprocess.run([*GIT, "-C", wt, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", base,
                           sha], capture_output=True, stdin=subprocess.DEVNULL, env={**env(), "GIT_ATTR_SOURCE": base})
    # The tree, then, on a conflict (exit 1), each path it conflicts on once, each NUL-terminated, as git stores it.
    tree, *paths = [p.decode(errors="backslashreplace") for p in done.stdout.split(b"\0")[:-1]] or [""]
    if done.returncode not in (0, 1) or not SHA.fullmatch(tree):
        err = done.stderr.decode(errors="replace").strip().splitlines() or ["no output"]
        raise Refused(f"git merge-tree failed: {err[-1]}")
    if done.returncode:
        return None, paths
    # A second after both parents, so a check that reads recent history (git log --since) finds the merge.
    when = max(map(int, git("-C", wt, "rev-list", "--no-walk", "--no-commit-header", "--format=%ct", sha,
                            base).split())) + 1
    return git("-C", wt, "commit-tree", "--no-gpg-sign", "-p", base, "-p", sha, "-m", "cos verify: the head merged",
               tree, extra=dict(MERGER, GIT_AUTHOR_DATE=f"@{when} +0000", GIT_COMMITTER_DATE=f"@{when} +0000")), []


def execute(command, tree, log, header=None, limit=None):
    """{exit, tail, wall_s} of command run in tree in its own process group, its output appended to log after the line
    header, if any: exit None past limit seconds, tail its last 20 lines, at most 2000 characters. An interrupt, or
    the limit, ends the group."""
    start = time.monotonic()
    with open(log, "a+b") as out:  # appended, so a process the command leaves running never writes over the tail
        if header:
            out.write(header.encode(errors="backslashreplace") + b"\n")
            out.flush()
        mine = out.tell()
        proc = subprocess.Popen(["bash", "-o", "pipefail", "-c", command], cwd=tree, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env=env())
        try:
            code = proc.wait(limit)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
        out.seek(max(mine, out.seek(0, os.SEEK_END) - 8000))  # 2000 characters are at most 8000 bytes
        lines = out.read().decode(errors="backslashreplace").splitlines()
    return {"exit": code, "tail": "\n".join(lines[-20:])[-2000:], "wall_s": round(time.monotonic() - start)}


def left(tree, commit, who):
    """Why checkout tree of commit is not as who, the check or a proof, found it: HEAD moved, tracked files changed,
    or git cannot read it; [] when it is. A file git does not track (a build, a cache) is who's output."""
    try:
        now = git("-C", tree, "rev-parse", "--verify", "HEAD")
        return ([f"{who} moved HEAD from {commit[:7]} to {now[:7]}"] if now != commit else []) \
            + ([f"{who} changed tracked files"]
               if git("-C", tree, "status", "--porcelain", "-z", "--untracked-files=no", raw=True) else [])
    except (Refused, OSError) as e:
        return [f"could not read the checkout after {who}: {e}"]


def prove(found, check, wt, sha, fork, work, merged, log, added):
    """(proofs, why) of criteria found, once the check passed in work, the checkout of merged: a claimed one is copied,
    one naming wt fails unrun, any other runs there (one equal to the check takes the check's run) and fails as the
    check does (left), naming .cos/ when its command does; a moved HEAD or changed file runs no later one. One with
    tests, each changed from fork to sha, that passed runs again in a checkout of fork of its own with sha's version of
    its tests alone laid over, committed by MERGER so left holds, and fails there unless it exits other than 0, 126 or
    127 (it could not run) within PROOF_S. added: the checkouts run removes."""
    lacks = "which the merged checkout lacks: write it to run in a clean checkout, or mark it run: false"
    proofs, why, laid = [], [], []
    for n, c in enumerate(found, 1):
        if "claimed" in c:  # as the record's format gives it, without a legacy criterion's pass
            proofs.append({k: c[k] for k in ("criterion", "command", "claimed")})
            continue
        proofs.append(c)
        who = f"proof {n} ({c['criterion']})"
        if re.search(re.escape(wt) + r"(?![\w.-])", c["command"]):  # the path, not a sibling it begins
            c.update(exit=None, tail="not run: it names the lead's worktree", wall_s=0)
            why.append(escaped(f"{who}: names the lead's worktree {wt}, {lacks}"))
            continue
        c.update(execute(c["command"], work, log, f"### proof {n} at the head: {escaped(c['command'])}", PROOF_S)
                 if c["command"] != check else {"exit": 0, "tail": "the check's run", "wall_s": 0})
        dirt = left(work, merged, who)
        fails = ([f"{who}: ran past {PROOF_S} s"] if c["exit"] is None else
                 [f"{who}: exited {c['exit']}"] if c["exit"] else []) + dirt
        why += [escaped(x + (f" (it names .cos/, {lacks})" if ".cos/" in c["command"] else "")) for x in fails]
        if dirt:
            break
        if fails or not c["tests"]:
            continue
        bad = []
        for t in c["tests"]:
            try:
                if t.startswith("/") or ".." in t.split("/"):
                    bad.append(f"{who}: {t} is no repo-relative path")
                elif not git("-C", wt, "diff-tree", "-r", "-z", "--name-only", fork, sha, "--",
                             t.encode(errors="surrogateescape"), extra={"GIT_LITERAL_PATHSPECS": "1"}, raw=True):
                    bad.append(f"{who}: {t} is unchanged in the PR")
            except Refused as e:
                bad.append(f"{who}: {e}")
        why += map(escaped, bad)
        if not bad:
            laid.append((who, n, c))
    for who, n, c in laid:
        base = work.with_name(f"{work.name}-base{n}")
        git("-C", wt, "worktree", "add", "-q", "--detach", str(base), fork)
        added.append(base)
        try:
            try:
                git("-C", base, "checkout", sha, "--", *(t.encode(errors="surrogateescape") for t in c["tests"]),
                    extra={"GIT_LITERAL_PATHSPECS": "1"})
            except Refused as e:
                why.append(escaped(f"{who}: its tests could not be laid over the base: {e}"))
                continue
            over = git("-C", wt, "commit-tree", "--no-gpg-sign", "-p", fork, "-m",
                       "cos verify: the base with the head's tests", git("-C", base, "write-tree"), extra=MERGER)
            git("-C", base, "reset", "-q", "--soft", over)
            c["base"] = execute(c["command"], base, log, f"### proof {n} on the base: {escaped(c['command'])}",
                                PROOF_S)
            code, last = c["base"]["exit"], (c["base"]["tail"].splitlines() or [""])[-1]
            if code in (0, None, 126, 127):  # red is a test that ran and failed
                why.append(escaped(f"{who}: " + (f"passed on the base {fork[:7]} with its tests laid over: {last}"
                                                 if code == 0 else f"ran past {PROOF_S} s on the base" if code is None
                                                 else f"could not run on the base (exit {code}): {last}")))
            why += map(escaped, left(base, over, f"{who} on the base"))
        finally:  # one base checkout at a time on disk; run removes one this could not
            if not subprocess.run([*GIT, "-C", wt, "worktree", "remove", "--force", str(base)], capture_output=True,
                                  env=env()).returncode:
                added.remove(base)
    return proofs, why


def verifier():
    """<cos version>@<commit> of the package this file is in."""
    found = dict(re.findall(r'^(__version__|__commit__) = "(.*)"$', (HERE.parent / "__init__.py").read_text(), re.M))
    return f"{found.get('__version__', '')}@{found.get('__commit__', '')}"


def run(name):
    """(record, its path, the task) of a run at task name's HEAD."""
    try:
        t = task(name)
    except Refused as e:
        raise Refused(f"{name}: {e}") from None
    f = t.get("fields") or {}
    check, wt = f.get("check") or "", f.get("worktree") or ""
    if not check:
        raise Refused(f"{name}: no check field, so nothing to verify: cos evidence stays its gate")
    if not wt:
        raise Refused(f"{name}: no worktree field")
    sha = clean(name, wt)
    ev, legacy = f.get("evidence") or "", f.get("evidence_shape") != "2"
    doc, problem = read_evidence(ev if ev.startswith("/") else f"{wt}/{ev}", legacy) if ev else \
        (None, f"no evidence field: ledger set {name} evidence=.cos/evidence.json, then cos verify")
    if ev and problem:
        problem += "; write it before cos verify"
    elif doc and (len(doc["sha"]) < 7 or not sha.startswith(doc["sha"])):  # as judge holds it to the PR head
        doc, problem = None, f"at {doc['sha']}, head {sha[:7]}: write it for this head"
    root = records()
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{sha}.json"
    held = claim(root / f"{sha}.running")
    if held is None:
        raise Refused(f"{name}: a run at {sha[:7]} is in progress")
    # This attempt's own log, which only its record names: no rerun at sha writes over the log of a record standing.
    log = root / f"{sha}.{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{os.getpid()}.log"
    added = []
    try:
        base, default = base_tip(wt)
        fork = git("-C", wt, "merge-base", base, sha)
        merged, conflicts = merge(wt, sha, base, fork)
        record = {"sha": sha, "clone": git("-C", wt, "rev-parse", "--path-format=absolute", "--git-common-dir"),
                  "base": base, "default_branch": default, "merge_base": fork, "merged": merged,
                  "verifier": verifier(), "command": check, "units": None, "skipped": None, "proofs": []}
        if merged is None:  # nothing lands to run the check on
            return (*publish(path, dict(record, exit=None, verdict="fail",
                                        why=[f"conflicts with {default}@{base[:7]}: {', '.join(conflicts)}"],
                                        wall_s=0, load=[], log=None)), t)
        work = root / "work" / f"{sha[:7]}-{os.getpid()}"
        work.parent.mkdir(parents=True, exist_ok=True)
        git("-C", wt, "worktree", "add", "-q", "--detach", str(work), merged)
        added.append(work)
        load = [os.getloadavg()[0]]
        start = time.monotonic()
        code = execute(check, work, log)["exit"]
        load.append(os.getloadavg()[0])
        # The check ran the merged commit only if it left it as it found it. Once it ran, a checkout git cannot read,
        # or a git that cannot start, fails the record too: raising here would leave an earlier record standing.
        why = ([f"the check exited {code}"] if code else []) + left(work, merged, "the check")
        proofs, failed = ([], []) if why or doc is None else \
            prove(doc["criteria"], check, wt, sha, fork, work, merged, log, added)
        if problem and not legacy:  # a lead started before cos ran proofs may write its evidence after cos verify
            why.append(escaped(f"evidence: {problem}"))
        why += failed
        return (*publish(path, dict(record, exit=code, verdict="fail" if why else "pass", why=why, proofs=proofs,
                                    wall_s=round(time.monotonic() - start), load=[round(x, 2) for x in load],
                                    log=str(log))), t)
    except BaseException:
        # The log goes unless the record names it: an interrupt can land right after this run published it.
        if (read(sha) or {}).get("log") != str(log):
            log.unlink(missing_ok=True)
        raise
    finally:
        for tree in added:
            gone = subprocess.run([*GIT, "-C", wt, "worktree", "remove", "--force", str(tree)], capture_output=True,
                                  text=True, env=env())
            if gone.returncode:
                print(f"cos verify: could not remove {tree}: {gone.stderr.strip()}", file=sys.stderr)
        os.close(held)


def publish(path, record):
    """(record, stamped with the UTC time, path) once it is written to path through a temp file."""
    record = dict(record, at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(record, indent=1) + "\n")
    os.replace(tmp, path)
    return record, path


def main(argv):
    # A path this locale cannot encode prints escaped, not as a traceback after the record is published.
    sys.stdout.reconfigure(errors="backslashreplace")
    name = argv[0] if argv else os.environ.get("LEDGER_AS") or ""
    if len(argv) > 1 or not name or name.startswith("-"):
        print(USAGE, file=sys.stderr)
        return 2
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    try:
        record, path, t = run(name)
    except Refused as e:
        print(f"cos verify: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"cos verify: {name}: interrupted; no record written", file=sys.stderr)
        return 130
    print(f"verify: {record['verdict']} at {record['sha'][:7]} in {record['wall_s']}s: {path}")
    for why in record["why"]:
        print(why)
    sys.stdout.flush()  # post writes past this buffer
    s, why = change.live((t.get("fields") or {}).get("pr"))  # no pr field: no change key, so nothing is read
    if not why and s["sha"] == record["sha"]:
        problems, _, _, _, _, status = judge(t, s, fetch=True)
        post(s, problems, status)
    return 0 if record["verdict"] == "pass" else 1


def evidence(argv):
    """cos evidence <task>: judge's verdict on the open task's PR head, as the module docstring says."""
    if len(argv) != 1 or argv[0].startswith("-"):
        shell.write(2, "cos-evidence: usage: cos evidence <task>\n")
        return 1
    tid = escaped(argv[0])

    def refused(why):
        shell.write(2, f"cos-evidence: {tid}: {why}\n")
        return 1

    try:
        t = task(argv[0])
    except Refused as e:
        return refused(e)
    got = needs(t)
    if got is None:
        return refused(NEEDS)
    s, why = change.live(got[0])
    if why:
        return refused(escaped(why))
    problems, lines, _, _, _, status = judge(t, s, fetch=True)
    all(shell.write(2, f"cos-evidence: {tid}: {p}\n") for p in problems)
    ok = not problems and all(shell.write(1, f"{x}\n") for x in lines)
    post(s, problems, status)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit((evidence if os.environ.get("COS_INVOKED_AS") == "cos evidence" else main)(sys.argv[1:]))
