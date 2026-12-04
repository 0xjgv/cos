#!/usr/bin/env python3
"""cos merge-verified: merge each PR the human approved to merge when verified, at a later head once it is verified,
with no further question; or end that approval and tell the human why.

usage: cos merge-verified [--auto] [--dry-run]
       cos merge-verified --covers <H> <H'> [--base <ref>]

An approval is the human's `ledger decide <task> approve --kind ready --sha H --pr <url> --base <branch> --standing`
(cos decide --standing, cos queue --serve's Merge when verified, the chief's question) on a PR whose repo is on the
merge list in the state root its ledger is found under (machine.json's merge_repos beside the ledger's path, a
linked ledger's link, human.merge_repos, which never admits a Corgea repo; the ledger refuses one off it): the task's
latest decision event with standing true, live while its repo stays listed, the task is open and its PR reads open,
until a standing-lapsed:<seq> note on the task (ledger say), its merge's standing-merged:<seq> note or the human's
later reject of the same queue item ends it. cos queue lists the task's PR as merging when verified while it is
live. For each ledger and each open task with a live one, at the head H' Restate last read on its PR (PR.last),
after fetching its head and base into the task's worktree as refs/cos/verify/<n>/head and base (no FETCH_HEAD,
origin/* untouched), its base commit B the one Restate read with H' (base_sha), never what the worktree's origin
serves:
  lapse  the task's pr not the PR approved, its base not the one approved, H' not keeping the approval at H
         (survives), no check field, the check log at H' failed or of another command than that field (its
         # command: header), cos evidence --strict failing at H' (its check log's # sha: header included), which
         passes only on a reviewer's answer (its independent review), never the chief's review_waived, held= at H',
         open review threads or changes requested, the PR closed
  wait   the PR read stale or behind the fetched head, no B in that read or none the fetch brought, after= on a task
         whose PR has not merged, GitHub CONFLICTING or UNKNOWN, checks pending or failed, the review not done, the
         check log or the evidence not written at H' yet, a git, gh or ledger call that failed (one stderr line; cos
         evidence's included)
  merge  none of these, the PR ready, and, read again right before it, the task's held, pr and after, its live
         approval (its repo still listed), its check log at H' and its PR on GitHub (open, ready, at H', its base at
         B, a PR with no checks ready from Restate's no_checks_since at H' as the poller reads it; a failed gh call or
         an answer with errors waits; review threads past the first 100 read a page at a time, a page unread waiting)
         as judged, else a wait, or a lapse when the check log is not of the task's check field as read then, GitHub
         names the PR in another repo than the task's (a moved repo), reads another base, an open review thread on
         any page or changes requested, or its merge queue or auto-merge holds the PR: cos decide's merge at H'
         (--match-head-commit H'), then, once GitHub reads the PR merged at H', a standing-merged:<seq> note on the
         task, an item for its lead (sent to its session as cos decide sends one) and one for the human, each naming
         H, H' and the method
After the merge exits 0 GitHub is read once: a PR not merged at H' (its merge queue took it, say) lapses the approval
at once, its note written before the human's ask, saying "GitHub queued #<n> to merge at <H' sha7>; watch it or
dequeue it": no run waits on it or submits it again.
A lapse wins over a wait, but for a stale read, a head past it or a check log not yet written. A lapse asks the human
(key standing-lapsed:<seq>), then writes its note, which ends the approval: a failed ask ends nothing, so the next
run asks again. The PR returns to cos queue to decide, its row saying why until the human decides it. A wait notes
what it waits on, standing-waits:<seq>@<H' sha7>: why (a failed call's why without its own words, which change from
run to run), only when that differs from the latest such note; cos queue and cos board show it. Evidence and the
check log are read, never rerun.

H' keeps the approval at H (survives) when H is in H', each commit on H''s first-parent line back to H is a merge of
two parents whose second is in B, and each such merge C, of parents P1 and P2, is git's merge of them and nothing
more: each path git merge-tree --write-tree P1 P2 merges cleanly is in C as merge-tree writes it (blob and mode, no
path more or fewer), and each it reports conflicted is a text file (no NUL byte) of one regular mode (100644 or
100755) in P1 and P2's one merge-base, P1, P2 and C, holding in C both parents' line edits from that merge-base
(git diff's histogram diff with no context, as merge-tree aligns lines, each option that shapes a hunk pinned), which
must not overlap: both editing one base line, or both inserting at one place, overlaps, while edits to adjacent
lines, which git calls a conflict, are both applied in base order, but for a line left with no newline at its end
followed by another. A merge git conflicts on is judged so only while each message git merge-tree -z --messages
reports is Auto-merging or a CONFLICT (contents) in a file it reports conflicted: any other (a directory renamed to
more than one place, a file one side deleted, one both renamed) voids, beside a text conflict or alone, as does
anything else, naming the merge and the path. So a merge that resolves a conflict beside the PR's change by
keeping both keeps it; one that resolves a conflict any other way, edits any path, or moves a line does not. It is
judged in a bare repo of the verifier's own, deleted after, whose objects are the lead's repo's: no system, global or
lead config, no system attributes file, no info/attributes, attributes from the empty tree, so nothing of the lead's
picks a merge driver or shapes a diff. cos evidence takes a review at an earlier head by the same rule (--covers).

--covers runs that rule alone, from git alone (no restate-server, ledger or human check), in the repo of the current
directory, --base (a ref or oid, origin/HEAD unless given) as B: it prints keep: or void: and why, and exits 0 to
keep, 1 to void, 2 on bad usage or a git failure (one stderr line); it writes nothing in that repo. Bare, it acts and prints each verdict; --auto (cos serve on the orchestrator, each minute, unless
machine.json's auto_merge is off) prints only what it did; --dry-run prints each verdict and writes (no note, no
ask) and merges nothing, so anyone may run it (it still fetches each PR into refs/cos/verify/ of its task's
worktree, and runs cos evidence). Bare or --auto, it refuses
unless the human runs it (human.py's check: no agent marker, no agent CLI above it, a terminal); --auto, which cos
serve runs with no terminal, skips the terminal alone.

Runs under the system python3 (3.9); stdlib only.
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import board
import effects
import human
import ingress
import prstate
import review_queue
from effects import run

HERE = Path(__file__).resolve().parent
ACTOR = "merge-verified"
PASSED = re.compile(r"# exit: 0 wall_seconds: [0-9]+")
# cos evidence's lines for a read that failed, not for evidence that fails: the next run reads again. It judges only a
# task the merger's own ledger read found open, so its "no open task" is a ledger read that failed too; "could not
# judge" is git failing on a review at an earlier head (--covers' exit 2).
UNREAD = re.compile(r": gh pr view \S+ failed$|: stale: evidence at |: no open task$|: independent review: could not "
                    r"judge ", re.M)
# The PR as the poller reads it, read again right before the merge and after it; whether GitHub's merge queue or
# auto-merge holds it; and where more review threads follow the page it reads: the same field as the fragment's, so the
# same page.
PR = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){...pr "
      "isInMergeQueue autoMergeRequest{enabledAt} reviewThreads(first:100){pageInfo{hasNextPage endCursor}}}}}\n"
      + prstate.FRAGMENT)
# The PR's review threads after cursor $c, a page at a time.
THREADS = ("query($o:String!,$r:String!,$n:Int!,$c:String!){repository(owner:$o,name:$r){pullRequest(number:$n){"
           "reviewThreads(first:100,after:$c){pageInfo{hasNextPage endCursor} nodes{isResolved}}}}}")
OPENED = "a review opened threads or requested changes"
# The empty tree, which a merge's attributes come from.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# The kinds of git merge-tree -z's messages that leave a merge to the line rule: an informational one, and a conflict in
# a file's lines.
AUTO, CONTENTS = b"Auto-merging", b"CONFLICT (contents)"
# The header of cos check's log that names the command it ran.
COMMAND = b"# command: "
# A hunk header of git diff --unified=0, @@ -<start>[,<count>] +...: where it sits in the old text and how many of
# its lines it removes (1 when it names no count).
HUNK = re.compile(rb"@@ -(\d+)(?:,(\d+))? ")


class Wait(Exception):
    """A git, gh or ledger call that failed, or a read that changed right before the merge: the task waits for the
    next run. why, what failed, is noted (note); detail, the call's own words, is printed alone, since it changes from
    run to run (a timing, a request id)."""

    def __init__(self, why, detail=None):
        super().__init__(why if detail is None else f"{why}: {detail}")
        self.why = why


def git(repo, *args, codes=(0,), timeout=effects.GIT_S, raw=False):
    """(git's exit code, its stdout: bytes when raw, else text, a byte not UTF-8 replaced) in repo: a lead's worktree
    (a path), with this process's environment, replace refs off; or the verifier's own repo (its environment, from
    verifier), with that alone. Wait for an exit code not in codes."""
    where, env = ([], repo) if isinstance(repo, dict) else \
        (["-C", repo], dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1"))
    try:
        done = subprocess.run(["git", *where, *args], capture_output=True, stdin=subprocess.DEVNULL, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Wait(f"git {args[0]} failed", exc) from None
    if done.returncode not in codes:
        err = " ".join(done.stderr.decode(errors="replace").split())
        raise Wait(f"git {args[0]} failed", err[-300:] or f"exit {done.returncode}")
    return done.returncode, done.stdout if raw else done.stdout.decode(errors="replace")


@contextmanager
def verifier(wt):
    """The environment of a bare repo of the verifier's own for one judgment, deleted after it: its objects are the
    lead's repo's at wt (objects/info/alternates), and git merge-tree writes its own there. The lead's repo could
    name a merge driver (its info/attributes, its config's merge.<driver>) or shape a diff (diff.algorithm), and so
    resolve a conflict or move a line; here no system, global or lead config and no system attributes file is read,
    no info/attributes exists, and attributes come from the empty tree (git 2.42 on), not from any tree's
    .gitattributes."""
    objects = git(wt, "rev-parse", "--path-format=absolute", "--git-path", "objects")[1].strip()
    with tempfile.TemporaryDirectory(prefix="cos-verify-") as tmp:
        home, own = Path(tmp, "home"), Path(tmp, "repo.git")
        home.mkdir()
        env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ATTR_NOSYSTEM": "1", "GIT_ATTR_SOURCE": EMPTY_TREE}
        # No template: nothing but the bare layout, so no info/attributes from a template directory either.
        git(env, "init", "--quiet", "--bare", "--template=", str(own))
        (own / "objects/info/alternates").write_text(objects + "\n")
        yield dict(env, GIT_DIR=str(own))


def commits(wt, s, head):
    """(lapse, wait or None, why) for whether the PR's head s["sha"], fetched with its base into the worktree wt's
    refs/cos/verify/<n>/, keeps the approval at head (survives), its base the commit Restate read with that head
    (s["base_sha"]): a commit the worktree's origin serves as the base, which the lead may point anywhere, could hide
    one of its own. Wait when git fails."""
    sha, base, at = s["sha"], s.get("base") or "", s.get("base_sha") or ""
    if not (wt and Path(wt).is_dir() and base):
        raise Wait(f"no worktree ({wt or 'none'}) or base ({base or 'none'}) to read its commits in")
    if not at:
        return "wait", f"no base commit in its PR read at {sha[:7]}"
    # Private refs alone: no FETCH_HEAD, and --refmap= keeps git from moving origin/<base> as well.
    ref = f"refs/cos/verify/{s['number']}"
    git(wt, "fetch", "--quiet", "--no-write-fetch-head", "--refmap=", "origin",
        f"+pull/{s['number']}/head:{ref}/head", f"+{base}:{ref}/base", timeout=120)
    fetched = git(wt, "rev-parse", f"{ref}/head")[1].strip()
    if fetched != sha:
        return "wait", f"its PR's head is {fetched[:7]} now, past {sha[:7]}, its last read"
    if git(wt, "rev-parse", "--verify", "--quiet", f"{at}^{{commit}}", codes=(0, 1))[0]:
        return "wait", f"{base} at {at[:7]}, as Restate read it, is not in what origin serves yet"
    why = survives(wt, at, head, sha, base)
    return ("lapse", why) if why else (None, "")


def survives(wt, base, h, sha, name=None):
    """None when head sha keeps the human's approval at h in the lead's repo at wt, base the PR's base commit, a ref
    or oid (name, else base, in why); else why not. It keeps it when h is in sha, each commit on sha's first-parent
    line back to h is a merge of two parents whose second is in base, and each such merge is git's merge of its
    parents (merged), judged in the verifier's own repo. Wait when git fails."""
    name = name or base
    # A commit the repo does not hold is in no head: merge-base would fail on it (exit 128) rather than say so.
    missing, found = git(wt, "rev-parse", "--verify", "--quiet", f"{h}^{{commit}}", codes=(0, 1))
    if missing:
        return f"{h[:7]} is not in {sha[:7]}: its branch was rewritten"
    h, oid = found.strip(), None
    with verifier(wt) as v:
        if git(v, "merge-base", "--is-ancestor", h, sha, codes=(0, 1))[0]:
            return f"{h[:7]} is not in {sha[:7]}: its branch was rewritten"
        # The first-parent line, not the commits the base lacks: once the PR merges, the base holds its commits too.
        to, own, merges = sha, [], []
        for row in git(v, "rev-list", "--first-parent", "--parents", f"{h}..{sha}")[1].splitlines():
            c, *parents = row.split()
            if len(parents) == 2:
                # The base read in the lead's repo, which alone holds its refs, once a merge needs it.
                oid = oid or git(wt, "rev-parse", "--verify", f"{base}^{{commit}}")[1].strip()
            if len(parents) == 1:
                own.append(c)
            elif len(parents) == 2 and not git(v, "merge-base", "--is-ancestor", parents[1], oid, codes=(0, 1))[0]:
                merges.append((c, *parents))
            else:
                return f"merge {c[:7]} merges something other than {name}"
            to = parents[0]
        if own:
            return f"its lead committed {own[-1][:7]}" + (f" and {len(own) - 1} more" if len(own) > 1 else "")
        if to != h:
            return f"{h[:7]} is not on {sha[:7]}'s first-parent line"
        # Oldest first, so why names the first merge that went wrong.
        for c, p1, p2 in reversed(merges):
            why = merged(v, c, p1, p2)
            if why:
                return why
    return None


def merged(v, c, p1, p2):
    """None when commit c is git's merge of its parents p1 and p2 and nothing more, judged in the verifier's repo v,
    else why not, naming a path: each path git merges cleanly (git merge-tree) as git merges it, with no path more or
    fewer, and each it conflicts on a regular text file of one mode in p1 and p2's one merge-base, p1, p2 and c,
    holding both parents' line edits from that merge-base (merge_lines). A merge git conflicts on is judged only while
    each message merge-tree reports is Auto-merging or a conflict in the lines of files it reports conflicted: any other
    (a directory renamed to more than one place, a file one side deleted, one both renamed) leaves git no merge to
    match, beside a text conflict too."""
    code, out = git(v, "merge-tree", "--write-tree", "--name-only", "--messages", "-z", p1, p2, codes=(0, 1),
                    raw=True)

    def say(path, why):
        return f"merge {c[:7]}: {shown(path)} {why}"
    # -z: the tree, each conflicted path, an empty field, then each message: its number of paths, those paths, its kind
    # and its text.
    fields, notes = out.split(b"\0"), []
    try:
        end = fields.index(b"", 1)
        tree, conflicted, rest = fields[0], fields[1:end], fields[end + 1:-1]
        while rest:
            n = int(rest[0])
            notes.append((rest[1:n + 1], rest[n + 1]))
            rest = rest[n + 3:]
    except (ValueError, IndexError):
        return f"merge {c[:7]}: git merge-tree's report of its parents' merge could not be read"
    if code:
        for paths, kind in notes:
            if kind != AUTO and not (kind == CONTENTS and paths and set(paths) <= set(conflicted)):
                return say(paths[0] if paths else b"its tree",
                           f"is in a conflict git reports as {kind.decode(errors='replace')}")
        if not conflicted:
            return f"merge {c[:7]}: git's merge of its parents conflicts in no one file"
    want, got = entries(v, tree), entries(v, c)
    for path in sorted(want.keys() | got.keys()):
        if path not in conflicted and want.get(path) != got.get(path):
            return say(path, "is not git's merge of its parents")
    if not conflicted:
        return None
    # Two merge-bases (each parent merged the other's earlier commit) leave no one base to merge lines from.
    bases = git(v, "merge-base", "--all", p1, p2, codes=(0, 1))[1].split()
    if len(bases) != 1:
        return say(conflicted[0], f"conflicts and its parents have {len(bases)} merge-bases")
    trees = [entries(v, x) for x in (bases[0], p1, p2)] + [got]
    for path in conflicted:
        found = [t.get(path) for t in trees]
        if None in found or len(set(mode for mode, _ in found)) > 1 or found[0][0] not in (b"100644", b"100755"):
            return say(path, "conflicts and is not a regular file of one mode in the merge-base, both parents and the "
                             "merge")
        ids = [oid.decode() for _, oid in found]
        base, ours, theirs, mine = (git(v, "cat-file", "blob", oid, raw=True)[1] for oid in ids)
        if any(b"\0" in text for text in (base, ours, theirs)):
            return say(path, "conflicts and is not text")
        both = merge_lines(base, edits(v, ids[0], ids[1]) + edits(v, ids[0], ids[2]))
        if both is None:
            return say(path, "conflicts where both parents change the same lines")
        # A line one side leaves with no newline at its end, then a line of the other's: joined, a line neither wrote.
        if any(not line.endswith(b"\n") for line in both[:-1]):
            return say(path, "conflicts where a line with no newline at its end would run into the next")
        if b"".join(both) != mine:
            return say(path, "is not both parents' changes applied to their merge-base")
    return None


def entries(v, tree):
    """{path, its bytes as git stores them: (mode, blob or commit id)} for each file and submodule in tree, a tree or
    commit, read in the verifier's repo v."""
    found = {}
    for line in git(v, "ls-tree", "-r", "-z", "--full-tree", tree, raw=True)[1].split(b"\0"):
        if line:
            meta, path = line.split(b"\t", 1)
            mode, _, oid = meta.split()
            found[path] = (mode, oid)
    return found


def shown(path):
    """path, bytes, on one line: quoted and escaped, as git quotes a path, when it holds a character not printable."""
    text = path.decode(errors="backslashreplace")
    return text if text.isprintable() else json.dumps(text)


def edits(v, a, b):
    """The line edits from blob a to blob b, each (start, end, lines): a's lines start to end (counted from 0, end
    excluded; start == end for an insertion before line start) replaced by lines. git diff's histogram diff, which
    git merge-tree aligns lines by, with no context, in the verifier's repo v; each option that shapes a hunk is
    pinned on the command line too."""
    out = git(v, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--text", "--unified=0",
              "--inter-hunk-context=0", "--histogram", "--no-indent-heuristic", a, b, raw=True)[1]
    found, last = [], b""
    # Only hunks follow the first @@ header: a line in one is @@ (the next hunk), -, + or \ No newline at end of file.
    for line in out.split(b"\n"):
        hunk = HUNK.match(line)
        if hunk:
            start, count = int(hunk[1]), int(hunk[2] or 1)
            # A hunk that removes no line inserts after line start (counted from 1); one that does starts at it.
            start = start - 1 if count else start
            found.append((start, start + count, []))
        elif found and line.startswith(b"+"):
            found[-1][2].append(line[1:] + b"\n")
        elif found and line.startswith(b"\\") and last.startswith(b"+"):
            found[-1][2][-1] = found[-1][2][-1][:-1]
        last = line
    return found


def merge_lines(base, changes):
    """The lines of the text base with changes, both sides' line edits from it (edits), applied; None when the runs of
    base lines the two sides edit overlap, an insertion by both at one place included. Runs that only touch, which
    git calls a conflict, are fine, applied in base order: an insertion goes before a run that starts where it is."""
    lines = io.BytesIO(base).readlines()
    out, at, last = [], 0, None
    for start, end, new in sorted(changes, key=lambda e: e[:2]):
        if start < at or (start, end) == last == (start, start):
            return None
        out += lines[at:start] + new
        at, last = end, (start, end)
    return out + lines[at:]


def checked(wt, sha, cmd):
    """None when cos check's log at sha in the worktree wt ran cmd, the task's check field (its # command: header),
    and passed; else (lapse or wait, why), waiting while no log is written."""
    log = Path(wt) / ".cos" / "check" / f"{sha}.log"
    try:
        # As bytes: a byte that is not UTF-8 in the command's output must not end the sweep.
        lines = log.read_bytes().splitlines()
    except OSError:
        lines = []
    if not lines:
        return "wait", f"no check log at {sha[:7]} yet"
    ran = next((x[len(COMMAND):].decode(errors="replace") for x in lines if x.startswith(COMMAND)), "")
    if ran != cmd:
        return "lapse", f"its check is {cmd or 'none'}, and its check log at {sha[:7]} ran {ran or 'none'}"
    if not PASSED.fullmatch(lines[-1].decode("ascii", "replace")):
        return "lapse", f"its check failed at {sha[:7]} ({log})"
    return None


def verified(ledger, t, sha):
    """None when the task's check log for its check field (checked) and its evidence pass at sha, the evidence by cos
    evidence --strict's exit, which takes a reviewer's answer (its independent review) and never the chief's
    review_waived: the human, not cos, merges on a waiver. Else (lapse or wait, why); wait when cos evidence could not
    read the PR, the task or the repo."""
    f = t["fields"]
    wt = f.get("worktree") or ""
    if not f.get("check"):
        return "lapse", "no check configured, so nothing verifies it"
    got = checked(wt, sha, f["check"])
    if got:
        return got
    ev = f.get("evidence") or ""
    try:
        at = json.loads((Path(wt) / ev).read_text()).get("sha") if ev else ""
    except (OSError, ValueError, AttributeError):
        at = ""
    if not (isinstance(at, str) and len(at) >= 7 and sha.startswith(at)):
        return "wait", f"no evidence at {sha[:7]} yet"
    ok, _, err = run(str(HERE / "cos-evidence"), "--strict", t["id"], env=dict(os.environ, LEDGER_DIR=ledger),
                     timeout=300)
    if ok:
        return None
    if UNREAD.search(err):
        raise Wait("cos evidence could not read the PR, the task or the repo", err.strip().splitlines()[-1])
    return "lapse", f"cos evidence fails at {sha[:7]}: {(err.strip().splitlines() or ['no output'])[0]}"


def pull(url, query, why, *args):
    """PR url's pullRequest in GitHub's answer to the GraphQL query ($o, $r and $n its owner, repo and number; args
    more of gh api graphql's fields); Wait, with why first, when gh fails or the answer holds errors: either may come
    with partial data, and none of it is read."""
    m = prstate.URL.search(url)
    ok, out, err = run(str(HERE / "cos-gh"), url, "api", "graphql", "-f", f"o={m[1]}", "-f", f"r={m[2]}", "-F",
                       f"n={m[3]}", "-f", f"query={query}", *args, timeout=60)
    try:
        data = json.loads(out)
        pr = data["data"]["repository"]["pullRequest"]
        if ok and "errors" not in data and isinstance(pr, dict):
            return pr
    except (ValueError, KeyError, TypeError):
        pass
    raise Wait(why, (err or out).strip()[-300:] or "no output")


def objection(d, s):
    """Why the PR read s, Restate's or GitHub's right before the merge, ends approval d: its base not the one
    approved, or a review's open threads or changes requested; else None."""
    if s.get("base") != d.get("base"):
        return f"its PR's base is {s.get('base') or 'none'}, not {d.get('base') or 'none'}, which the human approved"
    if {"review-threads", "changes-requested"} & set(s.get("flags") or []) or s.get("review") == "CHANGES_REQUESTED":
        return OPENED
    return None


def queued(url, sha):
    """Why a merge GitHub took but has not made (its merge queue's, or auto-merge's) ends the approval to merge PR url
    at head sha: the human, told, follows it from there."""
    return f"GitHub queued #{prstate.URL.search(url)[3]} to merge at {sha[:7]}; watch it or dequeue it"


def threads(url, page):
    """OPENED when a review thread of PR url after its first page, whose pageInfo is page, is open, as one on the first
    page is; None once every page reads resolved. Wait when a page cannot be read."""
    try:
        while page["hasNextPage"] is not False:
            got = pull(url, THREADS, "not merged: GitHub could not be read", "-f", f"c={page['endCursor']}")
            page = got["reviewThreads"]["pageInfo"]
            if not all(x.get("isResolved") for x in got["reviewThreads"]["nodes"]):
                return OPENED
    except (KeyError, TypeError, AttributeError):
        raise Wait("not merged: GitHub's answer is not a PR as asked") from None
    return None


def judge(ledger, t, after, d, s, objects):
    """(lapse, wait or merge, why) for task t's approval d at its PR's last read s; Wait when a read failed."""
    f, sha = t["fields"], s["sha"]
    flags = s.get("flags") or []
    if d.get("pr") != f["pr"]:
        return "lapse", f"the human approved {d.get('pr') or 'no PR'}, not this one"
    raw = board.raw_last(objects, f["pr"])
    stale = prstate.stale(raw, time.time())
    if stale:
        # When it was read, not how long ago: the note of a wait changes only with what it waits on.
        return "wait", f"its PR read is stale ({stale if stale == 'never read' else 'read at ' + raw['read_at']})"
    if s.get("state") == "CLOSED":
        return "lapse", "its PR was closed"
    if review_queue.held(f, sha):
        return "lapse", f"its chief sent it back at {sha[:7]} (held)"
    objected = objection(d, s)
    if objected:
        return "lapse", objected
    verdict, why = commits(f.get("worktree") or "", s, d["sha"])
    if verdict:
        return verdict, why
    got = verified(ledger, t, sha)
    if got:
        return got
    if after != "-":
        return "wait", f"after {after}, whose PR has not merged"
    if s.get("mergeable") != "MERGEABLE":
        return "wait", f"GitHub reads it {s.get('mergeable') or 'UNKNOWN'}"
    if not s.get("ready"):
        return "wait", f"not ready: checks {s['checks']['rollup']}, review {s.get('review') or 'NONE'}" \
            + (f", {'+'.join(flags)}" if flags else "")
    return "merge", f"verified at {sha[:7]}"


def recheck(env, t, after, d, s, objects):
    """None when task t (its held and pr fields, its after), the live approval d that covers it, its check log at
    s["sha"] (checked, for its check field as read now) and its PR on GitHub (in the repo approved, open, ready, at
    s["sha"], its base at s["base_sha"], no merge queue or auto-merge holding it, every page of its review threads
    resolved), read again right before the merge, are as judge read them; why it lapses when the check log is not of
    the check field read now, or GitHub names the PR in another repo, reads an objection to d (objection), holds it to
    merge later (queued) or reads an open review thread on a later page (threads); else Wait."""
    found = effects.read_board(env)
    if found is None:
        raise Wait("not merged: the ledger read failed")
    rows = effects.open_rows(found, board.reads(objects, found["tasks"]))
    now = next(((x, a) for x, a, _, _ in rows if x.get("id") == t["id"]), None)
    kept = lambda x: [(x.get("fields") or {}).get(k) for k in ("held", "pr")]
    if now is None or kept(now[0]) != kept(t) or now[1] != after:
        raise Wait("not merged: its task changed since it was judged")
    events = review_queue.history(t["id"], env)
    if events is None:
        raise Wait("not merged: its task's history could not be read")
    if (review_queue.covering(env["LEDGER_DIR"], t, events) or {}).get("seq") != d["seq"]:
        raise Wait("not merged: its standing approval changed since it was judged")
    # The check the task names now: cos evidence passed on the log of the one it named when it read.
    got = checked(t["fields"].get("worktree") or "", s["sha"], (now[0].get("fields") or {}).get("check") or "")
    if got and got[0] == "wait":
        raise Wait(f"not merged: {got[1]}")
    if got:
        return got[1]
    url = t["fields"]["pr"]
    # Read whole, unlike the poller's read, which keeps the rest of an answer with a GraphQL error (on its review
    # threads, say).
    pr = pull(url, PR, "not merged: GitHub could not be read")
    try:
        live, page = prstate.derive(pr), pr["reviewThreads"]["pageInfo"]
    except (KeyError, TypeError, AttributeError, ValueError):
        raise Wait("not merged: GitHub's answer is not a PR as asked") from None
    # A PR with no checks reads ready as the poller reads it: from when Restate first read this head with none.
    prstate.no_checks(live, board.last(objects, url) or {}, time.time())
    # GitHub follows a moved repo's old name to its PR and names the repo it is in now, which the merge list and
    # Corgea's exclusion, judged on the task's URL, never saw.
    repo = review_queue.repo_of(url)
    if review_queue.repo_of(live["url"]) != repo:
        return f"GitHub reads its PR as {live['url'] or 'no URL'}, in another repo than {repo}, the one approved"
    objected = objection(d, live)
    if objected:
        return objected
    # A merge GitHub will make later, which the human queued, or gh pr merge took on a run that died before its note.
    if pr.get("isInMergeQueue") or pr.get("autoMergeRequest"):
        return queued(url, live["sha"])
    objected = threads(url, page)
    if objected:
        return objected
    # A base reset since Restate's read could drop a commit the merges since H brought in.
    if live["base_sha"] != s.get("base_sha"):
        raise Wait(f"not merged: GitHub reads {live['base']} at {live['base_sha'][:7] or 'none'}, not "
                   f"{(s.get('base_sha') or 'none')[:7]}, which it was judged against")
    if (live["sha"], live["state"], live["ready"]) != (s["sha"], "OPEN", True):
        raise Wait(f"not merged: GitHub reads it {live['state']} at {live['sha'][:7]}, "
                   f"{'ready' if live['ready'] else 'not ready'}"
                   + (f" ({'+'.join(live['flags'])})" if live["flags"] else ""))


def note(env, t, d, sha, why, events):
    """Note on task t what approval d waits on at head sha (standing-waits:<seq>@<sha7>: why), what cos queue shows,
    unless its latest such note among events says so already. An error line, else None."""
    head = f"{review_queue.WAITS}{d['seq']}@"
    text = f"{head}{sha[:7]}: {why}"
    if review_queue.noted(events, head) == text:
        return None
    ok, _, err = run("ledger", "say", t["id"], text, "--as", ACTOR, env=env)
    return None if ok else f"ledger say failed: {err.strip()}"


def tell(ledger, env, t, text, key):
    """Give text to task t's lead: an inbox item keyed key, sent to its session as cos decide sends one."""
    n = effects.ask(t["id"], text, t.get("lead") or t["id"], key, env)
    if n is not None:
        with review_queue.in_ledger(ledger):
            review_queue.deliver(ledger, n, t, text, effects.live_workers())


def landed(url, sha):
    """Whether GitHub reads PR url merged at head sha; None when the read fails."""
    try:
        pr = pull(url, PR, "")
    except Wait:
        return None
    return pr.get("state") == "MERGED" and pr.get("headRefOid") == sha


def act(ledger, env, t, d, s, verdict, why):
    """Lapse or merge task t's approval d at s, a merge recorded only once GitHub reads the PR merged at s["sha"]. A
    merge GitHub took but has not made (its merge queue's, say) lapses d at once, its note written first, so no run
    waits on it or submits it again. The line saying what it did."""
    url, head, sha, seq = t["fields"]["pr"], d["sha"][:7], s["sha"][:7], d["seq"]
    key = f"{review_queue.LAPSED}{seq}"

    def notice(why):
        return f"{url}: your merge-when-verified approval at {head} lapsed at {sha}: {why}; it is back in cos queue"
    if verdict == "lapse":
        # The human is told first, the note that ends the approval written next: a failed ask (effects.ask's stderr
        # line) leaves it live, so the next run asks again (the ask's key reuses an item still open).
        if effects.ask("-", notice(why), "human", key, env) is None:
            raise Wait("ledger ask failed, so nothing lapsed: the next run asks again")
        ok, _, err = run("ledger", "say", t["id"], f"{key}: {why}", "--as", ACTOR, env=env)
        if not ok:
            raise Wait("ledger say failed, so nothing lapsed: the next run tries again", err.strip())
        return f"lapsed {url} at {sha}: {why}"
    merged, method = review_queue.merge({"pr": url, "sha": s["sha"]})
    if not merged:
        raise Wait("not merged: the merge failed", method)
    # gh pr merge exits 0 too when the branch's merge queue takes the PR, which may merge it later or evict it.
    done = landed(url, s["sha"])
    if not done:
        why = queued(url, s["sha"]) if done is False else \
            f"gh pr merge took #{prstate.URL.search(url)[3]} at {sha}, and GitHub could not be read after it; " \
            "watch it or dequeue it"
        # The note first: it ends the approval, so no run submits the merge again; a failed ask leaves the PR in cos
        # queue, saying why.
        ok, _, err = run("ledger", "say", t["id"], f"{key}: {why}", "--as", ACTOR, env=env)
        effects.ask("-", notice(why), "human", key, env)
        return f"lapsed {url} at {sha}: {why}" + ("" if ok else f"; ledger say failed: {err.strip()}")
    key = f"{review_queue.MERGED}{seq}"
    text = f"cos merge-verified merged {url} at {sha} ({method}) on the human's approval at {head}"
    ok, _, err = run("ledger", "say", t["id"], f"{key}: {text}", "--as", ACTOR, env=env)
    tell(ledger, env, t, text, f"{key}:lead")
    effects.ask("-", text, "human", key, env)
    return f"merged {url} at {sha} ({method})" + ("" if ok else f"; ledger say failed: {err.strip()}")


def covers(h, head, base):
    """cos merge-verified --covers: keep (0) or void (1), printed with why, as survives judges head against the
    approval at h in the repo here, base a ref or oid; 2 when git fails, with one stderr line."""
    try:
        sha = git(".", "rev-parse", "--verify", f"{head}^{{commit}}")[1].strip()
        why = survives(".", base, h, sha)
    except Wait as exc:
        print(f"cos merge-verified --covers: {exc}", file=sys.stderr)
        return 2
    print(f"void: {why}" if why else f"keep: {sha[:7]} keeps the approval at {h[:7]}")
    return 1 if why else 0


def main(argv):
    p = argparse.ArgumentParser(prog="cos merge-verified", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--auto", action="store_true", help="print only what it did (cos serve)")
    p.add_argument("--dry-run", action="store_true", help="print each verdict; write and merge nothing; anyone may run it")
    p.add_argument("--covers", nargs=2, metavar=("H", "HEAD"),
                   help="keep (exit 0) or void (1) the approval at H for HEAD in this directory's repo, with why; 2 "
                        "when git fails; git alone, writing nothing")
    p.add_argument("--base", help="--covers' base, a ref or oid (default origin/HEAD)")
    a = p.parse_args(argv)
    if a.covers:
        if a.auto or a.dry_run:
            p.error("--covers takes neither --auto nor --dry-run")
        return covers(*a.covers, a.base or "origin/HEAD")
    if a.base is not None:
        p.error("--base goes with --covers")
    # cos serve's --auto run has no terminal; every other check holds for it too.
    why = None if a.dry_run else human.not_human(terminal=not a.auto)
    if why:
        print(f"cos merge-verified: only cos serve or the human runs it, and {why}; nothing merged", file=sys.stderr)
        return 3
    try:
        objects = board.read()
    except ingress.Error as exc:
        print(f"cos merge-verified: restate unreachable, nothing merged: {exc}", file=sys.stderr)
        return 1
    code = 0
    for ledger in effects.ledgers()[1]:
        env, name = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
        found = effects.read_board(env)
        if found is None:
            print(f"cos merge-verified: {name}: ledger read failed", file=sys.stderr)
            code = 1
            continue
        prs = board.reads(objects, found["tasks"])
        for t, after, _, _ in effects.open_rows(found, prs):
            s = review_queue.matched(prs.get(t["id"]), (t.get("fields") or {}).get("pr"))
            if s.get("state") not in prstate.PR_STATES:
                continue
            url = t["fields"]["pr"]
            where = f"{name} {t['id']} {url}"
            events = review_queue.history(t["id"], env)
            if events is None:
                # Unread is not empty: an approval in it may rule out the one the board alone shows.
                print(f"cos merge-verified: {where}: wait: its task's history could not be read", file=sys.stderr)
                continue
            d = review_queue.covering(ledger, t, events)
            # A PR merged without a standing-merged note on d is the human's or GitHub's merge, not d's.
            if d is None or s["state"] == "MERGED" or review_queue.noted(events, f"{review_queue.MERGED}{d['seq']}:"):
                continue
            try:
                verdict, why = judge(ledger, t, after, d, s, objects)
                if verdict == "merge" and not a.dry_run:
                    objected = recheck(env, t, after, d, s, objects)
                    if objected:
                        verdict, why = "lapse", objected
                if a.dry_run or verdict == "wait":
                    if not a.auto or a.dry_run:
                        print(f"{where}: {verdict}: {why}")
                else:
                    print(f"{where}: {act(ledger, env, t, d, s, verdict, why)}")
                    continue
            except Wait as exc:
                print(f"cos merge-verified: {where}: wait: {exc}", file=sys.stderr)
                why = exc.why
            failed = None if a.dry_run else note(env, t, d, s["sha"], why, events)
            if failed:
                print(f"cos merge-verified: {where}: {failed}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
