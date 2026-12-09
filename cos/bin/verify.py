#!/usr/bin/env python3
"""cos verify: run a task's check on its worktree's HEAD merged onto the default branch's tip, in a clean worktree of
cos's own, and record the verdict at that HEAD; and cos evidence: the verdict on a task's PR head (judge), which cos
queue stalls a ready PR on.

usage: cos verify [<task>]
       cos evidence <task>

The task, $LEDGER_AS by default, is read with ledger show --json (task): its check and worktree fields. It refuses a
ledger show that fails (ledger show failed: <its message>), a done or dropped task (no open task), a request, one with
no check field (nothing to verify: cos evidence stays its gate), and a dirty worktree (commit first; .cos/ is added to
the repo's info/exclude, as cos check adds it). At the worktree's HEAD H, under
<state root>/verify/ (COS_STATE, else ${XDG_STATE_HOME:-~/.local/state}/cos), it:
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
  - runs the check in its checkout as cos check does (bash -o pipefail -c, stdin /dev/null), in its own process
    group, its output to H.<attempt>.log (attempt: the UTC time and the pid), which only this run's record names: a
    run that publishes no record deletes it, so an interrupted run leaves an earlier record and its log as they were;
  - fails when the check exits non-zero, moves HEAD from C or changes tracked files, or leaves a checkout whose HEAD
    or status git cannot read or cannot start on (could not read the checkout after the check: <the error>);
  - writes H.json through a temp file: sha (H), base (B), default_branch (its name), merge_base (M), merged (C),
    verifier (<cos version>@<commit>), command, exit, verdict (pass or fail), why (each failure), wall_s, load (the
    1-minute load average before and after the check), log (its path) and at (UTC). A record an older cos wrote
    held units and skipped, which stay null.
It prints `verify: pass|fail at <sha7> in <n>s: <record>`, then each why, one a line, and exits 0 on a pass, 1 on a
fail, 2 when it refuses or cannot run, 130 when interrupted (no record, unless one was published right before the
interrupt).

read is the one reader of a record file, for checked, which judge asks, and cos/cli.py's doctor, which reads wall_s.

cos evidence <task> prints judge's lines on the open task's PR head, read from GitHub (change.read), exit 0, else
each problem as `cos-evidence: <task>: <problem>` on stderr, exit 1, as for bad usage, a task that task refuses or no PR
read.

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

import briefcheck
import keys
import profiles
import waiting

HERE = Path(__file__).resolve().parent
USAGE = "usage: cos verify [<task>]"
NO_RECORD, RUNNING = "no record", "running"
NEEDS = "needs fields pr, worktree and evidence"
EVIDENCE_MAX = 1 << 20  # bytes: the most of a lead's evidence file read
SHA = re.compile(r"[0-9a-f]{40,64}")
TEAMMATE = re.compile(r"[a-z0-9][a-z0-9-]*")  # a teammate's name, its log's directory under <state root>/teammates
RULE_ID, DECISION = re.compile(r"R[0-9]+"), re.compile(r"asked \S+|assumption|removed")
# The diff whose patch id names a change on the PR's base, in a repo with no config or attributes, its options pinned.
DIFF = ("-c", "core.attributesFile=/dev/null", "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--binary",
        "--full-index", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", "--unified=3", "--inter-hunk-context=0",
        "--diff-algorithm=myers", "--indent-heuristic", "--ignore-submodules=none", "--submodule=short")
# git's words for a commit or repo that is not there, which leave a brief check unverified, not failed.
ABSENT = r"not a git repository|bad revision|unknown revision|bad object|ambiguous argument|No such file"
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


def committed(wt, sha):
    """(epoch, UTC time) git dates commit sha to in worktree wt's repo, None when wt holds no such commit; Refused,
    naming git's last line, when git fails otherwise."""
    done = subprocess.run([*GIT, "-C", wt, "-c", "log.showSignature=false", "log", "-1", "--format=%ct %cd",
                           "--date=format-local:%Y-%m-%dT%H:%M:%SZ", sha, "--"], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env={**env(), **QUIET, "TZ": "UTC"}, timeout=60)
    m = re.fullmatch(r"([0-9]+) ([^ \n]+)", done.stdout.rstrip("\n")) if done.returncode == 0 else None
    # Each message git printed, one per error:, fatal: or warning: line and the lines it runs on to (a path's newline).
    said = re.split(r"\n(?=(?:error|fatal|warning): )", done.stderr.strip())
    if done.returncode and not all(re.search(ABSENT, x) for x in said):
        raise Refused(f"git log failed: {(done.stderr.strip().splitlines() or ['no output'])[-1]}")
    return m.groups() if m else None


def needs(t):
    """(pr, worktree, evidence file) of task t, the file under the worktree unless its path is absolute; None unless
    each field is a string, not empty."""
    f = t.get("fields") or {}
    pr, wt, ev = f.get("pr"), f.get("worktree"), f.get("evidence")
    if not all(isinstance(v, str) and v for v in (pr, wt, ev)):
        return None
    return pr, wt, ev if ev.startswith("/") else f"{wt}/{ev}"


def judge(t, pr):
    """(problems, lines, record, brief_check) on task t's PR head: t as ledger show --json gives it, pr as change.read
    does. No problem: verified, lines what cos evidence prints, record the passing cos verify record (checked) or None,
    brief_check briefcheck.at_head's events or []. It never raises: a failure is a problem naming it."""
    try:
        return verdict(t, pr)
    except Exception as e:  # a judge that cannot finish verifies nothing
        return [escaped(f"could not judge: {type(e).__name__}: {e}")], [], None, []


def verdict(t, pr):
    """judge's verdict: the evidence file, read once (read_regular), must be one JSON object of the shape cos
    evidence's help names, for the task's PR, or that alone is the problem; then each check below adds its own, in the
    order cos evidence prints them."""
    tid, f = t["id"], t.get("fields") or {}
    got = needs(t)
    if got is None:
        return [NEEDS], [], None, []
    task_pr, wt, ev = got
    head, url = pr["sha"], pr["url"]
    try:
        doc = json.loads(read_regular(ev, EVIDENCE_MAX, follow=True))
    except FileNotFoundError:
        return [escaped(f"no evidence file {ev}")], [], None, []
    except OSError as e:
        return [escaped(str(e))], [], None, []
    except (ValueError, RecursionError):
        doc = None
    if not isinstance(doc, dict):
        return [escaped(f"{ev} is not one JSON object")], [], None, []
    criteria = doc.get("criteria")
    if not (isinstance(doc.get("pr"), str) and isinstance(doc.get("sha"), str)
            and isinstance(doc.get("assumptions"), list) and isinstance(doc.get("open_risks"), list)
            and isinstance(criteria, list) and criteria
            and all(isinstance(c, dict) and isinstance(c.get("criterion"), str) and isinstance(c.get("command"), str)
                    and isinstance(c.get("exit_code"), (int, float)) and not isinstance(c.get("exit_code"), bool)
                    and isinstance(c.get("output_tail"), str) and isinstance(c.get("pass"), bool) for c in criteria)):
        return [escaped(f"{ev} lacks pr, sha, criteria[{{criterion, command, exit_code, output_tail, pass}}], "
                        "assumptions or open_risks")], [], None, []
    sha, key = doc["sha"], keys.change_key(doc["pr"])
    if doc["pr"] != url and not (key and key in (keys.change_key(task_pr), keys.change_key(url))):
        return [escaped(f"evidence is for {doc['pr']}, task PR is {url}")], [], None, []

    problems = []
    stale = len(sha) < 7 or not head.startswith(sha)
    if stale:
        problems.append(f"stale: evidence at {sha}, PR head {head}")
    problems += [f"fails: {c['criterion']} (exit {c['exit_code']}): {c['command']}" for c in criteria if not c["pass"]]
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
    ran, record = None, None
    if f.get("check"):
        why, record = checked(head, f["check"])
        if why is None:
            ran = f"verify: {f['check']} passed at {head[:7]} ({records() / f'{head}.json'})"
        else:
            problems.append(f"verify: {why}; run cos verify")

    check = None
    if not stale:
        check, when = "unverified: brief check: a Code Mode lead's subagent calls are not read", None
        if f.get("mode") != "codemode":
            check, when = f"unverified: brief check: {sha} is not a commit in {wt}", committed(wt, sha)
        if when:
            import actions  # here, not at load: cos verify's own run needs none of them
            import audit
            import effects
            conv = effects.lead_conversation(t)
            path = actions.transcript(conv) if conv else None
            if path is None:
                check = f"unverified: brief check: no Claude Code transcript of {tid}'s lead on this machine"
            else:
                try:
                    agent = audit.agent_after(path, int(when[0]))
                except (OSError, ValueError) as e:
                    check = f"unverified: brief check: cos audit failed: {type(e).__name__}: {e}"
                else:
                    check = "brief check: {} {}:{}".format(*agent) if agent else None
                    if not agent:
                        problems.append(f"brief check: no fresh-context Agent call in {path} after {sha} was "
                                        f"committed ({when[1]})")

    brief_check = briefcheck.at_head(f.get("brief"), wt, head)
    if brief_check is None:
        brief_check, rules = [], [f"unverified: rules: {tid} has no brief"]
    else:
        listed = doc.get("rules", [])
        if not (isinstance(listed, list) and all(
                isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("id", "rule", "decision"))
                and RULE_ID.fullmatch(r["id"]) and DECISION.fullmatch(r["decision"]) for r in listed)):
            problems.append("rules: needs a list of {id, rule, decision}, each a string, its id R<n>, its decision "
                            "asked <item>, assumption or removed")
            listed = []
        ids = [r["id"] for r in listed]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            problems.append(f"rules: the evidence's rules hold {', '.join(twice)} more than once")
        decisions, carried = {r["id"]: r["decision"] for r in reversed(listed)}, []  # an id's first entry
        for kind, *ev in brief_check:
            decision = decisions.get(ev[0]) if kind != "problem" else None
            if kind == "problem":
                problems.append(f"rules: {ev[0]}")
            elif decision == "removed":
                problems.append(f"rules: {ev[0]} is removed in the evidence, yet the brief check at {head[:7]} still "
                                "names it" + (f" UNASKED: {ev[1]}" if kind == "unasked" else ""))
            elif kind == "unasked" and decision:
                carried.append(f"unasked: {ev[0]} ({decision}): {ev[1]}")
            elif kind == "unasked":
                problems.append(f"rules: the evidence's rules lack UNASKED {ev[0]}: {ev[1]}")
        asked, unasked = (sum(kind == k for kind, *_ in brief_check) for k in ("asked", "unasked"))
        rules = [f"rules: {asked} asked, {unasked} unasked", *carried]

    waiver = None
    if "review_waived" in f:
        waived = f["review_waived"]
        waived = line(waived.strip()) if isinstance(waived, str) else ""
        by = next((e.get("actor") or "" for e in reversed(t.get("history") or [])
                   if isinstance(e.get("fields"), dict) and "review_waived" in e["fields"]), "")
        if not waived:
            problems.append("review_waived is blank; the chief waives with a reason")
        elif by != "driver":
            problems.append(f"review_waived set by {by}; only the chief (driver) may waive")
        else:
            waiver = f"review waived by {by}: {waived}"

    # A model that names no family, as an alias (opus) does, leaves the harness's: agy's only when it runs a gemini one.
    harness = f.get("harness") if isinstance(f.get("harness"), str) else ""
    mine = family(f.get("model")) or ("claude" if harness.startswith("claude:") else "gpt" if harness.startswith(
        "codex:") else "gemini" if re.fullmatch(r"agy:gemini(?:[-:].*)?", harness, re.S) else "")
    teammates, consulted, independent, unjudged = profiles.state_root() / "teammates", [], None, None
    for c in consults:
        name, thread, outcome = line(c["teammate"]), line(c["thread"]), line(c["outcome"])
        log = teammates / name / "requests.jsonl"
        found = [e for e in waiting.entries(log)[0] if e.get("session") == thread and e.get("outcome") == "answered"
                 and (e.get("from") == tid or str(e.get("from")).startswith(tid + " via "))] \
            if TEAMMATE.fullmatch(name) and log.is_file() else []
        if not found:
            consulted.append(f"unverified: consult: {name} {thread}: {outcome} (no answer to {tid} on that thread in "
                             "this machine's teammate log)")
            continue
        consulted.append(f"consult: {name} {thread}: {outcome}")
        if name != "reviewer" and not name.startswith("reviewer-"):  # only a reviewer's answer is a review
            continue
        for e in found:
            model, at, other = str(e.get("model") or ""), str(e.get("head") or ""), family(e.get("model"))
            if independent or not mine or not other or other == mine:
                continue
            try:
                if keeps(wt, pr.get("base_oid"), at, head):
                    independent = f"independent review: {name} {thread} ({model}) at {at[:7]}"
            except (Refused, OSError) as why:  # a scratch repo it could not make, too
                unjudged = f"{at[:7]}: {why}"
    if not independent and not waiver:
        if unjudged:  # a git failure is no verdict on the review
            problems.append(f"independent review: could not judge the answer at {unjudged}")
        elif not mine:
            problems.append(f"independent review: {tid}'s model and harness name no family (claude, gpt or gemini) to "
                            "tell another by; the chief sets review_waived=<reason>")
        else:
            problems.append(f"independent review: none at {head[:7]}: no reviewer (a teammate named reviewer or "
                            f"reviewer-<x>) of another model family than {mine} answered a consult in this machine's "
                            "teammate log, at that head or at an earlier one whose diff on the base has its patch id; "
                            "ask one here (cos teammate ask reviewer, or reviewer-<x>) with the diff, "
                            "or the chief sets review_waived=<reason>")
    if problems:
        return [escaped(p) for p in problems], [], None, brief_check
    lines = [f"ok {tid}: {len(criteria)} criteria pass at {sha}", *filter(None, (ran, check, independent, waiver)),
             *consulted, *rules, *(f"review: {line(p['where'])}: {line(p['why'])}" for p in review),
             *(f"unproven: {line(risk)}" for risk in doc["open_risks"])]
    return [], [escaped(x) for x in lines], record, brief_check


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


def git(*args, extra=None, raw=False):
    """git's stdout, stripped, its environment env() and extra; its bytes unstripped when raw; Refused naming its
    stderr's last line when it fails."""
    done = subprocess.run([*GIT, *args], capture_output=True, text=not raw, stdin=subprocess.DEVNULL,
                          env={**env(), **(extra or {})})
    if done.returncode:
        err = done.stderr.decode(locale.getpreferredencoding(False), "replace") if raw else done.stderr
        raise Refused(f"git {' '.join(args[2:4])} failed: {(err.strip().splitlines() or ['no output'])[-1]}")
    return done.stdout if raw else done.stdout.strip()


def task(name):
    """Open task name as ledger show --json reads it; Refused saying why not, without the name: a failed show (its JSON
    message, else its stderr's last line, else its exit), a done or dropped task, or a request."""
    try:
        done = subprocess.run(["ledger", "show", "--json", name], capture_output=True, text=True, env=env())
    except OSError as e:
        raise Refused(f"ledger show failed: {escaped(str(e))}") from None
    try:
        t = json.loads(done.stdout)
    except ValueError:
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
    return t


def clean(name, wt):
    """HEAD of worktree wt, refusing a dirty one. .cos/ goes in the repo's info/exclude first, as cos check adds it, so
    the lead's evidence there is no dirt."""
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


def check_out(wt, tree, commit, added):
    tree.parent.mkdir(parents=True, exist_ok=True)
    git("-C", wt, "worktree", "add", "-q", "--detach", str(tree), commit)
    added.append(tree)


def execute(check, tree, log):
    """The check's exit, run in tree in its own process group, its output to log; an interrupt ends the group."""
    with open(log, "wb") as out:
        proc = subprocess.Popen(["bash", "-o", "pipefail", "-c", check], cwd=tree, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env=env())
        try:
            return proc.wait()
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


def verifier():
    """<cos version>@<commit> of the package this file is in."""
    found = dict(re.findall(r'^(__version__|__commit__) = "(.*)"$', (HERE.parent / "__init__.py").read_text(), re.M))
    return f"{found.get('__version__', '')}@{found.get('__commit__', '')}"


def run(name):
    """(record, its path) of a run at task name's HEAD."""
    try:
        f = task(name).get("fields") or {}
    except Refused as e:
        raise Refused(f"{name}: {e}") from None
    check, wt = f.get("check") or "", f.get("worktree") or ""
    if not check:
        raise Refused(f"{name}: no check field, so nothing to verify: cos evidence stays its gate")
    if not wt:
        raise Refused(f"{name}: no worktree field")
    sha = clean(name, wt)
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
        record = {"sha": sha, "base": base, "default_branch": default, "merge_base": fork, "merged": merged,
                  "verifier": verifier(), "command": check, "units": None, "skipped": None}
        if merged is None:  # nothing lands to run the check on
            return publish(path, dict(record, exit=None, verdict="fail",
                                      why=[f"conflicts with {default}@{base[:7]}: {', '.join(conflicts)}"],
                                      wall_s=0, load=[], log=None))
        work = root / "work" / f"{sha[:7]}-{os.getpid()}"
        check_out(wt, work, merged, added)
        load = [os.getloadavg()[0]]
        start = time.monotonic()
        code = execute(check, work, log)
        wall = round(time.monotonic() - start)
        load.append(os.getloadavg()[0])
        # The check ran the merged commit only if it left it as it found it. A file it writes that git does not track
        # (a build, a cache) is its output, not the commit's. Once it ran, a checkout git cannot read, or a git that
        # cannot start, fails the record too: raising here would leave an earlier record standing.
        try:
            now = git("-C", work, "rev-parse", "--verify", "HEAD")
            left = ([f"the check moved HEAD from {merged[:7]} to {now[:7]}"] if now != merged else []) \
                + (["the check changed tracked files"]
                   if git("-C", work, "status", "--porcelain", "-z", "--untracked-files=no", raw=True) else [])
        except (Refused, OSError) as e:
            left = [f"could not read the checkout after the check: {e}"]
        why = ([f"the check exited {code}"] if code else []) + left
        return publish(path, dict(record, exit=code, verdict="fail" if why else "pass", why=why, wall_s=wall,
                                  load=[round(x, 2) for x in load], log=str(log)))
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
        record, path = run(name)
    except Refused as e:
        print(f"cos verify: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"cos verify: {name}: interrupted; no record written", file=sys.stderr)
        return 130
    print(f"verify: {record['verdict']} at {record['sha'][:7]} in {record['wall_s']}s: {path}")
    for why in record["why"]:
        print(why)
    return 0 if record["verdict"] == "pass" else 1


def evidence(argv):
    """cos evidence <task>: judge's verdict on the open task's PR head, as the module docstring says."""
    import shell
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
    import change  # here, not at load: only cos evidence reads GitHub
    s, why = change.live(got[0])
    if why:
        return refused(escaped(why))
    problems, lines, _, _ = judge(t, s)
    if problems:
        all(shell.write(2, f"cos-evidence: {tid}: {p}\n") for p in problems)
        return 1
    return 0 if all(shell.write(1, f"{x}\n") for x in lines) else 1


if __name__ == "__main__":
    sys.exit((evidence if os.environ.get("COS_INVOKED_AS") == "cos evidence" else main)(sys.argv[1:]))
